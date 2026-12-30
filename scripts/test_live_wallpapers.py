#!/usr/bin/env python3
"""Unit tests for Aether-Engine bundled wallpapers packaging (`aether_wallpapers/`)."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from pack_live_wallpapers import (  # noqa: E402
    MAX_SINGLE_IMAGE_BYTES,
    MAX_SINGLE_LIVE_BYTES,
    MAX_TOTAL_WALLPAPER_BYTES,
    WARN_SINGLE_IMAGE_BYTES,
    WARN_SINGLE_LIVE_BYTES,
    collect_live_wallpapers,
    verify_bundled_live_wallpapers_in_mtz,
)
from wallpaper_quality import render_smooth_gradient_rgb  # noqa: E402

FAKE_MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2avc1mp41" + b"\x00" * 128
FAKE_WEBM = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01" + b"\x00" * 128


def _make_clean_png_bytes(w: int = 1080, h: int = 2400, top=(32, 36, 44), bot=(14, 16, 20)) -> bytes:
    img = render_smooth_gradient_rgb(w, h, top, bot)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_clean_jpg_bytes(w: int = 1080, h: int = 2400) -> bytes:
    img = render_smooth_gradient_rgb(w, h, (40, 48, 60), (14, 16, 20))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=98, subsampling=0)
    return buf.getvalue()


def _make_clean_webp_bytes(w: int = 1080, h: int = 2400) -> bytes:
    img = render_smooth_gradient_rgb(w, h, (24, 32, 42), (10, 12, 16))
    buf = io.BytesIO()
    img.save(buf, format="WEBP", lossless=True)
    return buf.getvalue()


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
                check_quality=False,
            )
            self.assertEqual([i.arcname for i in items], ["wallpaper_live.mp4", "wallpaper_lock_live.webm"])
            self.assertEqual([i.role for i in items], ["home", "lock"])
            self.assertEqual([i.kind for i in items], ["video", "video"])

    def test_auto_detect_root_and_subdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "wallpaper_live.mp4").write_bytes(FAKE_MP4)
            (tdir / "wallpaper_lock_live.mp4").write_bytes(FAKE_MP4)
            items = collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=False)
            self.assertEqual([i.arcname for i in items], ["wallpaper_live.mp4", "wallpaper_lock_live.mp4"])

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            sub = tdir / "live_wallpapers"
            sub.mkdir()
            (sub / "cave_home.mp4").write_bytes(FAKE_MP4)
            (sub / "cave_lock.mp4").write_bytes(FAKE_MP4)
            (sub / "ignore.txt").write_text("hi", encoding="utf-8")
            items = collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=False)
            self.assertEqual([i.arcname for i in items], ["cave_home.mp4", "cave_lock.mp4"])
            self.assertEqual([i.role for i in items], ["home", "lock"])

    def test_mixed_pack_flattens_subfolders_and_validates_images(self) -> None:
        png_bytes = _make_clean_png_bytes()
        jpg_bytes = _make_clean_jpg_bytes()
        webp_bytes = _make_clean_webp_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pack = tdir / "bundled_wallpapers"
            (pack / "dark").mkdir(parents=True)
            (pack / "live").mkdir(parents=True)
            (pack / "dark" / "01_horizon.png").write_bytes(png_bytes)
            (pack / "dark" / "02_ridge.jpeg").write_bytes(jpg_bytes)
            (pack / "03_mist.webp").write_bytes(webp_bytes)
            (pack / "live" / "loop_home.mp4").write_bytes(FAKE_MP4)
            (pack / ".DS_Store").write_bytes(b"junk")

            items = collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=True)
            self.assertEqual(
                [i.arcname for i in items],
                ["03_mist.webp", "dark_01_horizon.png", "dark_02_ridge.jpg", "live_loop_home.mp4"],
            )
            self.assertEqual([i.kind for i in items], ["image", "image", "image", "video"])

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            alt = tdir / "custom_pack"
            alt.mkdir()
            (alt / "clean.png").write_bytes(png_bytes)
            items = collect_live_wallpapers(
                tdir,
                {"bundledWallpapersDir": "custom_pack"},
                _resolve,
                run_ffprobe=False,
                check_quality=True,
            )
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0].arcname, "clean.png")

    def test_invalid_header_and_extension_fail_fast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            bad = tdir / "wallpaper_live.mp4"
            bad.write_bytes(b"not an mp4 file at all!!")
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=False)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pack = tdir / "bundled_wallpapers"
            pack.mkdir()
            (pack / "fake.png").write_bytes(b"\xff\xd8\xff\xe0not_a_png")
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=True)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "clip.avi").write_bytes(FAKE_MP4)
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {"liveWallpaper": "clip.avi"}, _resolve, run_ffprobe=False)

    def test_size_limits_and_warning_thresholds(self) -> None:
        # Video warning + hard cap
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            big_warn = tdir / "wallpaper_live.mp4"
            with big_warn.open("wb") as f:
                f.write(FAKE_MP4)
                f.truncate(WARN_SINGLE_LIVE_BYTES + 1024)
            items = collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=False)
            self.assertEqual(len(items), 1)
            self.assertTrue(any("recommended budget" in w for w in items[0].warnings))

            with big_warn.open("wb") as f:
                f.write(FAKE_MP4)
                f.truncate(MAX_SINGLE_LIVE_BYTES + 1024)
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=False)

        # Static image warning + hard cap
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            pack = tdir / "bundled_wallpapers"
            pack.mkdir()
            img_file = pack / "big.png"
            png_bytes = _make_clean_png_bytes(1080, 1920)
            with img_file.open("wb") as f:
                f.write(png_bytes)
                f.truncate(WARN_SINGLE_IMAGE_BYTES + 1024)
            items = collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=False)
            self.assertTrue(any("recommended budget" in w for w in items[0].warnings))

            with img_file.open("wb") as f:
                f.write(png_bytes)
                f.truncate(MAX_SINGLE_IMAGE_BYTES + 1024)
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=False)

        # Total 150 MB cap across mixed files
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            d = tdir / "live_wallpapers"
            d.mkdir()
            for idx in range(4):
                p = d / f"clip_{idx}.mp4"
                with p.open("wb") as f:
                    f.write(FAKE_MP4)
                    f.truncate(40 * 1024 * 1024)
            self.assertGreater(4 * 40 * 1024 * 1024, MAX_TOTAL_WALLPAPER_BYTES)
            with self.assertRaises(ValueError):
                collect_live_wallpapers(tdir, {}, _resolve, run_ffprobe=False, check_quality=False)

    def test_verify_bundled_wallpapers_in_mtz(self) -> None:
        clean_png = _make_clean_png_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            mtz = Path(tmp) / "test.mtz"
            with zipfile.ZipFile(mtz, "w", compression=zipfile.ZIP_STORED) as z:
                z.writestr("aether_wallpapers/wallpaper_live.mp4", FAKE_MP4)
                z.writestr("aether_wallpapers/wallpaper_lock_live.webm", FAKE_WEBM)
                z.writestr("aether_wallpapers/static_01.png", clean_png)
                z.writestr("aether_wallpapers/.DS_Store", b"junk")
            with zipfile.ZipFile(mtz, "r") as z:
                count, warnings = verify_bundled_live_wallpapers_in_mtz(z, run_ffprobe=False, check_quality=True)
                self.assertEqual(count, 3)
                self.assertEqual(warnings, [])

            bad_mtz = Path(tmp) / "bad.mtz"
            with zipfile.ZipFile(bad_mtz, "w", compression=zipfile.ZIP_STORED) as z:
                z.writestr("aether_wallpapers/wallpaper_live.mp4", b"corrupt")
            with zipfile.ZipFile(bad_mtz, "r") as z:
                with self.assertRaises(AssertionError):
                    verify_bundled_live_wallpapers_in_mtz(z, run_ffprobe=False)

            # Banded PNG must fail verify_mtz quality gate!
            banded = Image.new("RGB", (1080, 2400))
            px = banded.load()
            for y in range(2400):
                val = 14 + int((y / 2399) * 14)
                for x in range(1080):
                    px[x, y] = (val, val + 2, val + 5)
            buf = io.BytesIO()
            banded.save(buf, format="PNG")
            banded_mtz = Path(tmp) / "banded.mtz"
            with zipfile.ZipFile(banded_mtz, "w", compression=zipfile.ZIP_STORED) as z:
                z.writestr("aether_wallpapers/bad_grad.png", buf.getvalue())
            with zipfile.ZipFile(banded_mtz, "r") as z:
                with self.assertRaises(AssertionError):
                    verify_bundled_live_wallpapers_in_mtz(z, run_ffprobe=False, check_quality=True)


if __name__ == "__main__":
    unittest.main()
