#!/usr/bin/env python3
"""Unit tests for Aether-Engine wallpaper anti-banding / anti-blocking / anti-jitter gate."""

from __future__ import annotations

import io
import random
import sys
import unittest

from PIL import Image, ImageDraw

SCRIPTS_DIR = __file__
from pathlib import Path

SCRIPTS_DIR_PATH = Path(__file__).resolve().parent
if str(SCRIPTS_DIR_PATH) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR_PATH))

from wallpaper_quality import (  # noqa: E402
    _compute_temporal_jitter_rms,
    check_static_wallpaper_quality,
    render_smooth_gradient_rgb,
)


def _make_undithered_gradient(w: int = 1220, h: int = 2712, top=(28, 31, 36), bot=(14, 16, 19)) -> Image.Image:
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    denom = max(1, h - 1)
    for y in range(h):
        t = y / denom
        r = int(top[0] + (bot[0] - top[0]) * t)
        g = int(top[1] + (bot[1] - top[1]) * t)
        b = int(top[2] + (bot[2] - top[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    return img


class WallpaperQualityGateTest(unittest.TestCase):
    def test_undithered_gradient_fails_banding_gate(self) -> None:
        bad = _make_undithered_gradient()
        rep = check_static_wallpaper_quality(bad, label="undithered")
        self.assertFalse(rep.passed, f"Expected banding failure, got: {rep}")
        self.assertTrue(any("banding" in e.lower() for e in rep.errors))

    def test_tpdf_dithered_gradient_passes_gate(self) -> None:
        good = render_smooth_gradient_rgb(1220, 2712, (28, 31, 36), (14, 16, 19), dither_strength=0.95)
        rep = check_static_wallpaper_quality(good, label="dithered_png")
        self.assertTrue(rep.passed, f"Expected dithered PNG to pass, got: {rep}")

        buf = io.BytesIO()
        good.save(buf, format="JPEG", quality=98, subsampling=0)
        rep_jpg = check_static_wallpaper_quality(buf.getvalue(), label="dithered_jpg")
        self.assertTrue(rep_jpg.passed, f"Expected dithered JPEG q=98 to pass, got: {rep_jpg}")

    def test_chroma_only_posterized_gradient_fails(self) -> None:
        # Constant-ish brightness, stepped blue/red chroma bands
        img = Image.new("RGB", (1080, 2400))
        draw = ImageDraw.Draw(img)
        bands = 10
        band_h = 2400 // bands
        for i in range(bands):
            r = 20 + i * 6
            g = 60
            b = 140 - i * 6
            draw.rectangle([0, i * band_h, 1079, (i + 1) * band_h - 1], fill=(r, g, b))
        rep = check_static_wallpaper_quality(img, label="chroma_band")
        self.assertFalse(rep.passed, f"Expected chroma banding failure, got: {rep}")

    def test_flat_solid_and_clean_geometric_shapes_pass(self) -> None:
        solid = Image.new("RGB", (1220, 2712), (14, 16, 19))
        self.assertTrue(check_static_wallpaper_quality(solid, label="solid").passed)

        geo = Image.new("RGB", (1220, 2712), (14, 14, 14))
        d = ImageDraw.Draw(geo)
        d.ellipse([-800, 1500, 1300, 3600], fill=(24, 24, 24))
        d.ellipse([-550, 1750, 1050, 3350], fill=(14, 14, 14))
        d.ellipse([-500, 1800, 1000, 3300], fill=(38, 38, 38))
        d.ellipse([-250, 2050, 750, 3050], fill=(14, 14, 14))
        d.ellipse([-200, 2100, 700, 3000], fill=(54, 54, 54))
        rep = check_static_wallpaper_quality(geo, label="m3_geo_mock")
        self.assertTrue(rep.passed, f"Crisp flat vector geometry should not false-positive: {rep}")

    def test_low_resolution_fails(self) -> None:
        tiny = Image.new("RGB", (480, 960), (20, 24, 28))
        rep = check_static_wallpaper_quality(tiny, label="tiny")
        self.assertFalse(rep.passed)
        self.assertTrue(any("resolution" in e.lower() for e in rep.errors))

    def test_heavy_spatial_jitter_fails(self) -> None:
        w, h = 1080, 1920
        raw = bytearray(w * h * 3)
        for y in range(h):
            base = 40 + (y // 200)
            row_off = y * w * 3
            for x in range(w):
                # Alternating +/- 3 around base -> Δ = 6 alternating spikes
                v = base + (3 if (x + y) % 2 == 0 else -3)
                idx = row_off + x * 3
                raw[idx] = v
                raw[idx + 1] = v
                raw[idx + 2] = v
        noisy = Image.frombytes("RGB", (w, h), bytes(raw))
        rep = check_static_wallpaper_quality(noisy, label="jittery")
        self.assertFalse(rep.passed, f"Expected jitter failure, got: {rep}")
        self.assertTrue(any("jitter" in e.lower() for e in rep.errors))

    def test_temporal_jitter_metric_distinguishes_calm_vs_flicker(self) -> None:
        base = render_smooth_gradient_rgb(360, 800, (32, 36, 44), (16, 18, 22))
        calm_rms = _compute_temporal_jitter_rms([base, base.copy()])
        self.assertEqual(calm_rms, 0.0)

        rng = random.Random(42)
        b0 = bytearray(base.convert("L").tobytes())
        b1 = bytearray(len(b0))
        for i, v in enumerate(b0):
            # Zero-mean +/-6 flicker keeping 8x8 block means calm
            delta = 6 if (i % 2 == 0) else -6
            if rng.random() < 0.0:
                delta = 0
            b1[i] = max(0, min(255, v + delta))
        f1 = Image.frombytes("L", base.size, bytes(b1)).convert("RGB")
        flicker_rms = _compute_temporal_jitter_rms([base, f1])
        self.assertGreater(flicker_rms, 5.0)


if __name__ == "__main__":
    unittest.main()
