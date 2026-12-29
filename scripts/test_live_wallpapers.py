#!/usr/bin/env python3
"""Unit tests for Aether-Engine bundled live wallpaper packaging (`aether_wallpapers/`)."""

from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from pack_live_wallpapers import (  # noqa: E402
    MAX_SINGLE_LIVE_BYTES,
    MAX_TOTAL_LIVE_BYTES,
    WARN_SINGLE_LIVE_BYTES,
    collect_live_wallpapers,
    verify_bundled_live_wallpapers_in_mtz,
)

FAKE_MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2avc1mp41" + b"\x00" * 128
FAKE_WEBM = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01" + b"\x00" * 128


def _resolve(raw: str | None, base_dir: Path) -> Path | None:
    if not raw:
        return None
    p = Path(raw)
    return p if p.is_absolute() else (base_dir / p).resolve()


class LiveWallpapersPackTest(unittest.TestCase):
    def test_explicit_theme_json_keys_pack_canonical_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "home_anim.mp4").write_bytes(FAKE_MP4)
            (tdir / "lock_anim.webm").write_bytes(FAKE_WEBM)
            items = collect_live_wallpapers(
                tdir,
                {"liveWallpaper": "home_anim.mp4", "lockLiveWallpaper": "lock_anim.webm"},
                _resolve,
                run_ffprobe=False,
            )
            self.assertEqual([i.arcname for i in items], ["wallpaper_live.mp4", "wallpaper_lock_live.webm"])
            self.assertEqual([i.role for i in items], ["home", "lock"])

    def test_auto_detect_root_and_subdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "wallpaper_live.mp4").write_bytes(FAKE_MP4)
            (tdir / "wallpaper_lock_live.mp4").write_bytes(FAKE_MP4)
            items = collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False)
            self.assertEqual([i.arcname for i in items], ["wallpaper_live.mp4", "wallpaper_lock_live.mp4"])

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            sub = tdir / "live_wallpapers"
            sub.mkdir()
            (sub / "cave_home.mp4").write_bytes(FAKE_MP4)
            (sub / "cave_lock.mp4").write_bytes(FAKE_MP4)
            (sub / "ignore.txt").write_text("hi", encoding="utf-8")
            items = collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False)
            self.assertEqual([i.arcname for i in items], ["cave_home.mp4", "cave_lock.mp4"])
            self.assertEqual([i.role for i in items], ["home", "lock"])

    def test_invalid_header_and_extension_fail_fast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            bad = tdir / "wallpaper_live.mp4"
            bad.write_bytes(b"not an mp4 file at all!!")
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "clip.avi").write_bytes(FAKE_MP4)
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {"liveWallpaper": "clip.avi"}, _resolve, run_ffprobe=False)

    def test_size_limits_and_warning_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            big_warn = tdir / "wallpaper_live.mp4"
            with big_warn.open("wb") as f:
                f.write(FAKE_MP4)
                f.truncate(WARN_SINGLE_LIVE_BYTES + 1024)
            items = collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False)
            self.assertEqual(len(items), 1)
            self.assertTrue(any("recommended budget" in w for w in items[0].warnings))

            with big_warn.open("wb") as f:
                f.write(FAKE_MP4)
                f.truncate(MAX_SINGLE_LIVE_BYTES + 1024)
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            d = tdir / "live_wallpapers"
            d.mkdir()
            for idx in range(3):
                p = d / f"clip_{idx}.mp4"
                with p.open("wb") as f:
                    f.write(FAKE_MP4)
                    f.truncate(35 * 1024 * 1024)
            self.assertGreater(3 * 35 * 1024 * 1024, MAX_TOTAL_LIVE_BYTES)
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False)

    def test_verify_bundled_live_wallpapers_in_mtz(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mtz = Path(tmp) / "test.mtz"
            with zipfile.ZipFile(mtz, "w", compression=zipfile.ZIP_STORED) as z:
                z.writestr("aether_wallpapers/wallpaper_live.mp4", FAKE_MP4)
                z.writestr("aether_wallpapers/wallpaper_lock_live.webm", FAKE_WEBM)
                z.writestr("aether_wallpapers/.DS_Store", b"junk")
            with zipfile.ZipFile(mtz, "r") as z:
                count, warnings = verify_bundled_live_wallpapers_in_mtz(z)
                self.assertEqual(count, 2)
                self.assertEqual(warnings, [])

            bad_mtz = Path(tmp) / "bad.mtz"
            with zipfile.ZipFile(bad_mtz, "w", compression=zipfile.ZIP_STORED) as z:
                z.writestr("aether_wallpapers/wallpaper_live.mp4", b"corrupt")
            with zipfile.ZipFile(bad_mtz, "r") as z:
                with self.assertRaises(AssertionError):
                    verify_bundled_live_wallpapers_in_mtz(z)


if __name__ == "__main__":
    unittest.main()
