#!/usr/bin/env python3
"""MTZ-Engine: Aether bundled wallpapers validator & packer (`aether_wallpapers/`).

Parallel to `pack_widgets.py` (`aether_widgets/`). Keeps Aether-bundled wallpapers
(live videos `.mp4`/`.webm`/`.mov`/`.mkv`, static image packs `.png`/`.jpg`/`.jpeg`/`.webp`,
or any mixed combination, flattening nested subfolders) strictly inside the outer `.mtz`
(`ZIP_STORED`) `aether_wallpapers/` folder so Xiaomi / HyperOS Theme Manager never
touches or rejects them, while running mandatory anti-banding / anti-blocking / anti-jitter
quality checks before bundling.
"""

from __future__ import annotations

import io
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

from wallpaper_quality import check_live_wallpaper_quality, check_static_wallpaper_quality

LIVE_WALLPAPER_EXTS = {".mp4", ".webm", ".mov", ".mkv"}
IMAGE_WALLPAPER_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
SUPPORTED_WALLPAPER_EXTS = LIVE_WALLPAPER_EXTS | IMAGE_WALLPAPER_EXTS

MAX_SINGLE_LIVE_BYTES = 50 * 1024 * 1024    # 50 MB per video
MAX_SINGLE_IMAGE_BYTES = 20 * 1024 * 1024   # 20 MB per static image
MAX_TOTAL_LIVE_BYTES = 150 * 1024 * 1024    # 150 MB total aether_wallpapers/ (legacy alias)
MAX_TOTAL_WALLPAPER_BYTES = MAX_TOTAL_LIVE_BYTES

WARN_SINGLE_LIVE_BYTES = 20 * 1024 * 1024   # 20 MB video warn
WARN_SINGLE_IMAGE_BYTES = 8 * 1024 * 1024   # 8 MB image warn

AUTO_HOME_STEMS = ("wallpaper_live", "live_wallpaper", "home_live")
AUTO_LOCK_STEMS = ("wallpaper_lock_live", "lock_live_wallpaper", "lock_live")
AUTO_EXT_ORDER = (".mp4", ".webm", ".mov", ".mkv")

SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")
JUNK_NAMES = {".ds_store", "__macosx", "thumbs.db", "desktop.ini"}


@dataclass
class PackagedLiveWallpaper:
    arcname: str          # flattened filename inside aether_wallpapers/
    data: bytes           # raw video or image bytes
    source_path: Path
    role: str             # "home", "lock", or "extra"
    kind: str = "video"   # "video" or "image"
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
    if ext == ".png":
        return len(header) >= 8 and header[:8] == b"\x89PNG\r\n\x1a\n"
    if ext in {".jpg", ".jpeg"}:
        return len(header) >= 3 and header[:3] == b"\xff\xd8\xff"
    if ext == ".webp":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    return False


def _max_single_bytes(ext: str) -> int:
    return MAX_SINGLE_LIVE_BYTES if ext.lower() in LIVE_WALLPAPER_EXTS else MAX_SINGLE_IMAGE_BYTES


def _warn_single_bytes(ext: str) -> int:
    return WARN_SINGLE_LIVE_BYTES if ext.lower() in LIVE_WALLPAPER_EXTS else WARN_SINGLE_IMAGE_BYTES


def validate_wallpaper_file(
    path: Path,
    run_ffprobe: bool = True,
    check_quality: bool = True,
) -> list[str]:
    """Validate one bundled wallpaper file (video or static image).

    Raises ValueError on hard errors (unsupported ext, empty, oversize, bad header,
    or banding/blocking/jitter quality failure). Returns non-blocking warnings.
    """
    if not path.is_file():
        raise FileNotFoundError(f"Bundled wallpaper not found: {path}")
    ext = path.suffix.lower()
    if ext not in SUPPORTED_WALLPAPER_EXTS:
        raise ValueError(
            f"Unsupported bundled wallpaper extension '{ext}' for {path.name} "
            f"(allowed: {', '.join(sorted(SUPPORTED_WALLPAPER_EXTS))})"
        )
    size = path.stat().st_size
    if size <= 0:
        raise ValueError(f"Bundled wallpaper is empty: {path.name}")
    max_single = _max_single_bytes(ext)
    if size > max_single:
        mb = size / (1024 * 1024)
        raise ValueError(
            f"Bundled wallpaper {path.name} is {mb:.2f} MB (exceeds {max_single // (1024 * 1024)} MB limit)"
        )
    with path.open("rb") as f:
        header = f.read(16)
    if not _has_valid_container_magic(header, ext):
        raise ValueError(f"Invalid {ext} header in bundled wallpaper: {path.name}")

    warnings: list[str] = []
    warn_single = _warn_single_bytes(ext)
    if size > warn_single:
        mb = size / (1024 * 1024)
        warnings.append(
            f"{path.name} is {mb:.2f} MB (> {warn_single // (1024 * 1024)} MB recommended budget)"
        )

    is_video = ext in LIVE_WALLPAPER_EXTS
    if is_video and (run_ffprobe or check_quality):
        report = check_live_wallpaper_quality(path, label=path.name, run_ffprobe=run_ffprobe)
        if not report.passed and check_quality:
            raise ValueError("; ".join(report.errors))
        warnings.extend(report.warnings)
    elif not is_video and check_quality:
        try:
            report = check_static_wallpaper_quality(path, label=path.name)
        except OSError as exc:
            raise ValueError(f"Unreadable image wallpaper {path.name}: {exc}") from exc
        if not report.passed:
            raise ValueError("; ".join(report.errors))
        warnings.extend(report.warnings)
    return warnings


def validate_live_wallpaper_file(
    path: Path,
    run_ffprobe: bool = True,
    check_quality: bool = True,
) -> list[str]:
    """Backward-compatible wrapper around validate_wallpaper_file()."""
    return validate_wallpaper_file(path, run_ffprobe=run_ffprobe, check_quality=check_quality)


def _find_auto_candidate(theme_dir: Path, stems: tuple[str, ...]) -> Path | None:
    for stem in stems:
        for ext in AUTO_EXT_ORDER:
            candidate = theme_dir / f"{stem}{ext}"
            if candidate.is_file():
                return candidate
    return None


def _unique_arcname(desired: str, used_lower: set[str]) -> str:
    p = PurePosixPath(desired)
    stem = _sanitize_filename(p.stem, "wallpaper")
    suffix = p.suffix.lower() or ".mp4"
    if suffix == ".jpeg":
        suffix = ".jpg"
    candidate = f"{stem}{suffix}"
    idx = 2
    while candidate.lower() in used_lower:
        candidate = f"{stem}_{idx}{suffix}"
        idx += 1
    used_lower.add(candidate.lower())
    return candidate


def _infer_role(stem: str) -> str:
    low = stem.lower()
    if "lock" in low:
        return "lock"
    if "home" in low or low in AUTO_HOME_STEMS:
        return "home"
    return "extra"


def collect_live_wallpapers(
    theme_dir: Path,
    cfg: dict,
    resolve_path_fn: Callable[[str | None, Path], Path | None],
    run_ffprobe: bool = True,
    check_quality: bool = True,
) -> list[PackagedLiveWallpaper]:
    """Resolve, validate, quality-gate, and load optional bundled wallpapers for `aether_wallpapers/`.

    Supports legacy keys (`liveWallpaper`, `lockLiveWallpaper`, `liveWallpapersDir`) as well
    as generalized directory keys (`bundledWallpapersDir`, `wallpapersDir`) and recursive
    subfolder flattening into `aether_wallpapers/`.
    """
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
    raw_dir = cfg.get("bundledWallpapersDir") or cfg.get("wallpapersDir") or cfg.get("liveWallpapersDir")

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

    dir_paths: list[Path] = []
    if raw_dir:
        resolved_dir = resolve_path_fn(str(raw_dir), theme_dir)
        if resolved_dir is None or not resolved_dir.is_dir():
            raise FileNotFoundError(f"Bundled wallpapers directory not found: {raw_dir}")
        dir_paths.append(resolved_dir)
    else:
        for default_name in ("bundled_wallpapers", "live_wallpapers"):
            cand = theme_dir / default_name
            if cand.is_dir():
                dir_paths.append(cand)

    for dir_path in dir_paths:
        files = sorted(
            (
                p for p in dir_path.rglob("*")
                if p.is_file()
                and not _is_junk_name(str(p.relative_to(dir_path).as_posix()))
                and p.suffix.lower() in SUPPORTED_WALLPAPER_EXTS
            ),
            key=lambda item: str(item.relative_to(dir_path).as_posix()).lower(),
        )
        for p in files:
            rel_parts = p.relative_to(dir_path).parts
            if len(rel_parts) > 1:
                flat_stem = "_".join(list(rel_parts[:-1]) + [p.stem])
                desired = _sanitize_filename(f"{flat_stem}{p.suffix.lower()}")
            else:
                desired = _sanitize_filename(p.name)
            _add(p, desired, _infer_role(p.stem))

    if not discovered:
        return []

    packaged: list[PackagedLiveWallpaper] = []
    used_lower: set[str] = set()
    total_bytes = 0
    for path, desired_arcname, role in discovered:
        warnings = validate_wallpaper_file(path, run_ffprobe=run_ffprobe, check_quality=check_quality)
        file_size = path.stat().st_size
        total_bytes += file_size
        if total_bytes > MAX_TOTAL_WALLPAPER_BYTES:
            mb = total_bytes / (1024 * 1024)
            raise ValueError(
                f"Total bundled wallpapers size {mb:.2f} MB exceeds "
                f"{MAX_TOTAL_WALLPAPER_BYTES // (1024 * 1024)} MB limit"
            )
        data = path.read_bytes()
        arcname = _unique_arcname(desired_arcname, used_lower)
        kind = "video" if path.suffix.lower() in LIVE_WALLPAPER_EXTS else "image"
        packaged.append(
            PackagedLiveWallpaper(
                arcname=arcname,
                data=data,
                source_path=path,
                role=role,
                kind=kind,
                warnings=warnings,
            )
        )
    return packaged


def verify_bundled_live_wallpapers_in_mtz(
    zf: zipfile.ZipFile,
    *,
    check_quality: bool = True,
    run_ffprobe: bool = True,
) -> tuple[int, list[str]]:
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
        if ext not in SUPPORTED_WALLPAPER_EXTS:
            raise AssertionError(
                f"Unsupported file in aether_wallpapers/: {rel} "
                f"(allowed: {', '.join(sorted(SUPPORTED_WALLPAPER_EXTS))})"
            )
        if info.file_size <= 0:
            raise AssertionError(f"Empty wallpaper in aether_wallpapers/: {rel}")
        max_single = _max_single_bytes(ext)
        if info.file_size > max_single:
            raise AssertionError(
                f"Wallpaper exceeds {max_single // (1024 * 1024)} MB limit: {rel}"
            )
        total_bytes += info.file_size
        if total_bytes > MAX_TOTAL_WALLPAPER_BYTES:
            raise AssertionError(
                f"Total aether_wallpapers/ size exceeds {MAX_TOTAL_WALLPAPER_BYTES // (1024 * 1024)} MB limit"
            )
        payload = zf.read(info)
        if not _has_valid_container_magic(payload[:16], ext):
            raise AssertionError(f"Invalid {ext} header in aether_wallpapers/: {rel}")
        warn_single = _warn_single_bytes(ext)
        if info.file_size > warn_single:
            mb = info.file_size / (1024 * 1024)
            warnings.append(f"{rel} is {mb:.2f} MB (> {warn_single // (1024 * 1024)} MB recommended)")

        if check_quality:
            if ext in IMAGE_WALLPAPER_EXTS:
                try:
                    report = check_static_wallpaper_quality(io.BytesIO(payload).getvalue(), label=f"aether_wallpapers/{rel}")
                except OSError as exc:
                    raise AssertionError(f"Unreadable image in aether_wallpapers/{rel}: {exc}") from exc
                if not report.passed:
                    raise AssertionError("; ".join(report.errors))
                warnings.extend(report.warnings)
            elif run_ffprobe:
                with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
                    tf.write(payload)
                    tmp_path = Path(tf.name)
                try:
                    report = check_live_wallpaper_quality(tmp_path, label=f"aether_wallpapers/{rel}", run_ffprobe=True)
                    if not report.passed:
                        raise AssertionError("; ".join(report.errors))
                    warnings.extend(report.warnings)
                finally:
                    tmp_path.unlink(missing_ok=True)
        count += 1

    return count, warnings
