#!/usr/bin/env python3
"""MTZ-Engine: Aether bundled live wallpaper validator & packer (`aether_wallpapers/`).

Parallel to `pack_widgets.py` (`aether_widgets/`). Keeps live video wallpapers
strictly inside the outer `.mtz` (`ZIP_STORED`) `aether_wallpapers/` folder so
Xiaomi / HyperOS Theme Manager never touches or rejects them, while Aether
Android auto-imports and restores them cleanly into its Wallpapers tab.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

LIVE_WALLPAPER_EXTS = {".mp4", ".webm", ".mov", ".mkv"}
MAX_SINGLE_LIVE_BYTES = 50 * 1024 * 1024   # 50 MB
MAX_TOTAL_LIVE_BYTES = 100 * 1024 * 1024   # 100 MB
WARN_SINGLE_LIVE_BYTES = 20 * 1024 * 1024  # 20 MB

AUTO_HOME_STEMS = ("wallpaper_live", "live_wallpaper", "home_live")
AUTO_LOCK_STEMS = ("wallpaper_lock_live", "lock_live_wallpaper", "lock_live")
AUTO_EXT_ORDER = (".mp4", ".webm", ".mov", ".mkv")

SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")
JUNK_NAMES = {".ds_store", "__macosx", "thumbs.db", "desktop.ini"}


@dataclass
class PackagedLiveWallpaper:
    arcname: str          # filename inside aether_wallpapers/, e.g. "wallpaper_live.mp4"
    data: bytes           # raw video bytes
    source_path: Path
    role: str             # "home", "lock", or "extra"
    warnings: list[str] = field(default_factory=list)


def _is_junk_name(name: str) -> bool:
    for part in PurePosixPath(name.replace("\\", "/")).parts:
        low = part.lower()
        if low.startswith("._") or low in JUNK_NAMES:
            return True
    return False


def _sanitize_filename(name: str, fallback: str = "wallpaper_live.mp4") -> str:
    cleaned = SAFE_SLUG_RE.sub("-", name).strip("-.")
    return cleaned or fallback


def _has_valid_container_magic(header: bytes, ext: str) -> bool:
    ext = ext.lower()
    if ext in {".mp4", ".mov"}:
        return len(header) >= 8 and header[4:8] == b"ftyp"
    if ext in {".webm", ".mkv"}:
        return len(header) >= 4 and header[:4] == b"\x1a\x45\xdf\xa3"
    return False


def _probe_video_stream(path: Path) -> tuple[bool | None, list[str]]:
    """Run optional ffprobe check. Returns (has_video_stream_or_None, warnings)."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None, []
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,pix_fmt,width,height",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0:
            return None, [f"ffprobe could not inspect {path.name}; skipping codec check"]
        payload = json.loads(proc.stdout or "{}")
        streams = payload.get("streams") or []
        if not streams:
            return False, []
        st = streams[0]
        codec = str(st.get("codec_name") or "").lower()
        pix_fmt = str(st.get("pix_fmt") or "").lower()
        warnings: list[str] = []
        if codec and codec != "h264":
            warnings.append(
                f"{path.name} uses video codec '{codec}' (recommend h264 yuv420p for best Android/HyperOS playback)"
            )
        elif pix_fmt and pix_fmt != "yuv420p":
            warnings.append(
                f"{path.name} uses pixel format '{pix_fmt}' (recommend yuv420p for widest hardware decoder support)"
            )
        return True, warnings
    except (subprocess.TimeoutExpired, OSError, json.JSONDecodeError):
        return None, []


def validate_live_wallpaper_file(path: Path, run_ffprobe: bool = True) -> list[str]:
    """Validate one live wallpaper file. Raises ValueError on hard errors; returns warnings."""
    if not path.is_file():
        raise FileNotFoundError(f"Live wallpaper not found: {path}")
    ext = path.suffix.lower()
    if ext not in LIVE_WALLPAPER_EXTS:
        raise ValueError(
            f"Unsupported live wallpaper extension '{ext}' for {path.name} "
            f"(allowed: {', '.join(sorted(LIVE_WALLPAPER_EXTS))})"
        )
    size = path.stat().st_size
    if size <= 0:
        raise ValueError(f"Live wallpaper is empty: {path.name}")
    if size > MAX_SINGLE_LIVE_BYTES:
        mb = size / (1024 * 1024)
        raise ValueError(
            f"Live wallpaper {path.name} is {mb:.2f} MB (exceeds {MAX_SINGLE_LIVE_BYTES // (1024 * 1024)} MB limit)"
        )
    with path.open("rb") as f:
        header = f.read(16)
    if not _has_valid_container_magic(header, ext):
        raise ValueError(f"Invalid {ext} container header in live wallpaper: {path.name}")

    warnings: list[str] = []
    if size > WARN_SINGLE_LIVE_BYTES:
        mb = size / (1024 * 1024)
        warnings.append(
            f"{path.name} is {mb:.2f} MB (> {WARN_SINGLE_LIVE_BYTES // (1024 * 1024)} MB recommended budget)"
        )
    if run_ffprobe:
        has_video, probe_warnings = _probe_video_stream(path)
        if has_video is False:
            raise ValueError(f"Live wallpaper contains no video stream: {path.name}")
        warnings.extend(probe_warnings)
    return warnings


def _find_auto_candidate(theme_dir: Path, stems: tuple[str, ...]) -> Path | None:
    for stem in stems:
        for ext in AUTO_EXT_ORDER:
            candidate = theme_dir / f"{stem}{ext}"
            if candidate.is_file():
                return candidate
    return None


def _unique_arcname(desired: str, used_lower: set[str]) -> str:
    p = PurePosixPath(desired)
    stem = _sanitize_filename(p.stem, "wallpaper_live")
    suffix = p.suffix.lower() or ".mp4"
    candidate = f"{stem}{suffix}"
    idx = 2
    while candidate.lower() in used_lower:
        candidate = f"{stem}_{idx}{suffix}"
        idx += 1
    used_lower.add(candidate.lower())
    return candidate


def collect_live_wallpapers(
    theme_dir: Path,
    cfg: dict,
    resolve_path_fn: Callable[[str | None, Path], Path | None],
    run_ffprobe: bool = True,
) -> list[PackagedLiveWallpaper]:
    """Resolve, validate, and load optional live wallpapers for `aether_wallpapers/`."""
    discovered: list[tuple[Path, str, str]] = []  # (path, desired_arcname, role)
    seen_resolved: set[Path] = set()

    def _add(p: Path, arcname: str, role: str) -> None:
        key = p.resolve()
        if key in seen_resolved:
            return
        seen_resolved.add(key)
        discovered.append((p, arcname, role))

    raw_home = cfg.get("liveWallpaper")
    raw_lock = cfg.get("lockLiveWallpaper")
    raw_dir = cfg.get("liveWallpapersDir")

    if raw_home:
        home_path = resolve_path_fn(str(raw_home), theme_dir)
        if home_path is None or not home_path.is_file():
            raise FileNotFoundError(f"liveWallpaper not found: {raw_home}")
        _add(home_path, f"wallpaper_live{home_path.suffix.lower()}", "home")
    else:
        auto_home = _find_auto_candidate(theme_dir, AUTO_HOME_STEMS)
        if auto_home is not None:
            _add(auto_home, f"wallpaper_live{auto_home.suffix.lower()}", "home")

    if raw_lock:
        lock_path = resolve_path_fn(str(raw_lock), theme_dir)
        if lock_path is None or not lock_path.is_file():
            raise FileNotFoundError(f"lockLiveWallpaper not found: {raw_lock}")
        _add(lock_path, f"wallpaper_lock_live{lock_path.suffix.lower()}", "lock")
    else:
        auto_lock = _find_auto_candidate(theme_dir, AUTO_LOCK_STEMS)
        if auto_lock is not None:
            _add(auto_lock, f"wallpaper_lock_live{auto_lock.suffix.lower()}", "lock")

    dir_path: Path | None = None
    if raw_dir:
        dir_path = resolve_path_fn(str(raw_dir), theme_dir)
        if dir_path is None or not dir_path.is_dir():
            raise FileNotFoundError(f"liveWallpapersDir not found: {raw_dir}")
    elif not discovered:
        default_dir = theme_dir / "live_wallpapers"
        if default_dir.is_dir():
            dir_path = default_dir

    if dir_path is not None:
        files = sorted(
            p for p in dir_path.iterdir()
            if p.is_file() and not _is_junk_name(p.name) and p.suffix.lower() in LIVE_WALLPAPER_EXTS
        )
        for p in files:
            low = p.stem.lower()
            if "lock" in low:
                role = "lock"
            elif "home" in low or low in AUTO_HOME_STEMS:
                role = "home"
            else:
                role = "extra"
            _add(p, _sanitize_filename(p.name), role)

    if not discovered:
        return []

    packaged: list[PackagedLiveWallpaper] = []
    used_lower: set[str] = set()
    total_bytes = 0
    for path, desired_arcname, role in discovered:
        warnings = validate_live_wallpaper_file(path, run_ffprobe=run_ffprobe)
        file_size = path.stat().st_size
        total_bytes += file_size
        if total_bytes > MAX_TOTAL_LIVE_BYTES:
            mb = total_bytes / (1024 * 1024)
            raise ValueError(
                f"Total bundled live wallpapers size {mb:.2f} MB exceeds "
                f"{MAX_TOTAL_LIVE_BYTES // (1024 * 1024)} MB limit"
            )
        data = path.read_bytes()
        arcname = _unique_arcname(desired_arcname, used_lower)
        packaged.append(
            PackagedLiveWallpaper(
                arcname=arcname,
                data=data,
                source_path=path,
                role=role,
                warnings=warnings,
            )
        )
    return packaged


def verify_bundled_live_wallpapers_in_mtz(zf: zipfile.ZipFile) -> tuple[int, list[str]]:
    """Verify `aether_wallpapers/` entries inside an open `.mtz` ZipFile."""
    count = 0
    total_bytes = 0
    warnings: list[str] = []

    for info in zf.infolist():
        if info.is_dir():
            continue
        norm = info.filename.replace("\\", "/").lstrip("/")
        if not norm.lower().startswith("aether_wallpapers/"):
            continue
        rel = norm[len("aether_wallpapers/"):].lstrip("/")
        if not rel or _is_junk_name(rel):
            continue
        ext = PurePosixPath(rel).suffix.lower()
        if ext not in LIVE_WALLPAPER_EXTS:
            raise AssertionError(
                f"Unsupported file in aether_wallpapers/: {rel} (allowed: {', '.join(sorted(LIVE_WALLPAPER_EXTS))})"
            )
        if info.file_size <= 0:
            raise AssertionError(f"Empty live wallpaper in aether_wallpapers/: {rel}")
        if info.file_size > MAX_SINGLE_LIVE_BYTES:
            raise AssertionError(
                f"Live wallpaper exceeds {MAX_SINGLE_LIVE_BYTES // (1024 * 1024)} MB limit: {rel}"
            )
        total_bytes += info.file_size
        if total_bytes > MAX_TOTAL_LIVE_BYTES:
            raise AssertionError(
                f"Total aether_wallpapers/ size exceeds {MAX_TOTAL_LIVE_BYTES // (1024 * 1024)} MB limit"
            )
        with zf.open(info, "r") as fh:
            header = fh.read(16)
        if not _has_valid_container_magic(header, ext):
            raise AssertionError(f"Invalid {ext} container header in aether_wallpapers/: {rel}")
        if info.file_size > WARN_SINGLE_LIVE_BYTES:
            mb = info.file_size / (1024 * 1024)
            warnings.append(f"{rel} is {mb:.2f} MB (> {WARN_SINGLE_LIVE_BYTES // (1024 * 1024)} MB recommended)")
        count += 1

    return count, warnings
