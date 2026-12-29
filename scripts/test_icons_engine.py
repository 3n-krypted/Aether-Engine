#!/usr/bin/env python3
"""Unit tests for Aether-Engine SVG icon generator & pack_mtz SVG integration."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import generate_icons as gi
import generate_widgets as gw
import pack_mtz as pm


class TestSvgIconEngine(unittest.TestCase):
    def test_all_builtin_bases_are_flush_512(self) -> None:
        bases = sorted(gi.DEFAULT_BASE_DIR.glob("*.svg"))
        names = {p.stem for p in bases}
        self.assertTrue({"squircle", "circle", "rounded-rect", "scallop"}.issubset(names))
        for bp in bases:
            raw = gi.render_base_png_bytes(bp.read_text(encoding="utf-8"), "#FFFFFF", label=bp.name)
            gi.validate_flush_base(raw, size=512, label=bp.name)
            with Image.open(io.BytesIO(raw)) as im:
                self.assertEqual(im.size, (512, 512))
                self.assertEqual(im.mode, "RGBA")

    def test_all_palettes_and_presets_pass_contrast(self) -> None:
        for palette_name in gw.BUILT_IN_PALETTES:
            for mode in ("dark", "light"):
                for preset in gi.ICON_PRESETS:
                    plate, glyph, cr = gi.resolve_icon_colors(
                        palette_name=palette_name,
                        mode=mode,
                        preset=preset,
                    )
                    self.assertTrue(plate.startswith("#") and len(plate) == 7)
                    self.assertTrue(glyph.startswith("#") and len(glyph) == 7)
                    self.assertGreaterEqual(
                        cr, 3.0, f"{palette_name}/{mode}/{preset}: {glyph} on {plate} CR={cr:.2f}"
                    )

    def test_low_contrast_rejected(self) -> None:
        with self.assertRaises(ValueError):
            gi.resolve_icon_colors(base_color="#808080", glyph_color="#888888")

    def test_infer_fallback_filter(self) -> None:
        self.assertEqual(gi.infer_fallback_filter("#FFFFFF"), "light")
        self.assertEqual(gi.infer_fallback_filter("#B2D4C0"), "light")
        self.assertEqual(gi.infer_fallback_filter("#18221C"), "dark")
        self.assertEqual(gi.infer_fallback_filter("#0E0E0E"), "dark")

    def test_recolor_preserves_none_and_recolors_stroke_and_style(self) -> None:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
            '<circle cx="256" cy="256" r="140" fill="none" stroke="#000" stroke-width="20"/>'
            '<rect x="200" y="200" width="50" height="50"/>'
            '<path d="M10 10 L50 50" style="fill:#fff;stroke:none"/>'
            "</svg>"
        )
        nested = gi.recolor_svg_to_nested(svg, "#123456")
        xml_out = ET.tostring(nested, encoding="unicode")
        self.assertIn('fill="#123456"', xml_out)
        self.assertIn('stroke="#123456"', xml_out)
        self.assertIn('fill="none"', xml_out)
        self.assertIn("fill:#123456", xml_out)
        self.assertIn("stroke:none", xml_out)
        self.assertNotIn('stroke="#000"', xml_out)
        self.assertNotIn("fill:#fff", xml_out)

    def test_deskclock_stroke_ring_renders_hollow(self) -> None:
        glyph_path = gi.DEFAULT_GLYPH_DIR / "com.android.deskclock.svg"
        self.assertTrue(glyph_path.is_file(), "Expected unpacked com.android.deskclock.svg")
        base_txt = (gi.DEFAULT_BASE_DIR / "squircle.svg").read_text(encoding="utf-8")
        composed = gi.compose_icon_svg(base_txt, glyph_path.read_text(encoding="utf-8"), "#FFFFFF", "#000000")
        png = gi.render_svg_png_bytes(composed, size=512)
        with Image.open(io.BytesIO(png)) as im:
            rgba = im.convert("RGBA")
            # Outside corner of squircle must stay transparent
            self.assertEqual(rgba.getpixel((0, 0))[3], 0)
            # Inside clock ring should contain white plate (fill="none" preserved)
            self.assertEqual(rgba.getpixel((200, 180))[:3], (255, 255, 255))

    def test_glyph_scale_shrinks_rendered_bbox(self) -> None:
        glyph_txt = (gi.DEFAULT_GLYPH_DIR / "com.android.camera.svg").read_text(encoding="utf-8")
        full_png = gi.render_glyph_only_png_bytes(glyph_txt, "#000000", glyph_scale=1.0)
        small_png = gi.render_glyph_only_png_bytes(glyph_txt, "#000000", glyph_scale=0.6)
        with Image.open(io.BytesIO(full_png)) as im_full, Image.open(io.BytesIO(small_png)) as im_small:
            b1 = im_full.getchannel("A").getbbox()
            b2 = im_small.getchannel("A").getbbox()
            assert b1 is not None and b2 is not None
            self.assertLess(b2[2] - b2[0], b1[2] - b1[0])

    def test_all_material_mono_glyphs_match_raw_and_manifest(self) -> None:
        svg_stems = {p.stem for p in gi.DEFAULT_GLYPH_DIR.glob("*.svg")}
        raw_stems = {p.stem for p in (REPO_ROOT / "samples" / "icons_raw_bw").glob("*.png")}
        manifest = json.loads(gi.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
        manifest_stems = {Path(c["filename"]).stem for g in manifest["grids"] for c in g["cells"]}
        self.assertEqual(len(svg_stems), 196)
        self.assertEqual(svg_stems, raw_stems)
        self.assertEqual(svg_stems, manifest_stems)

    def test_pack_mtz_svg_mode_in_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "test-sage"
            gdir = tdir / "glyphs"
            gdir.mkdir(parents=True)
            (gdir / "com.android.camera.svg").write_text(
                (gi.DEFAULT_GLYPH_DIR / "com.android.camera.svg").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (gdir / "com.android.deskclock.svg").write_text(
                (gi.DEFAULT_GLYPH_DIR / "com.android.deskclock.svg").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            cfg = {
                "title": "Test Sage",
                "outputName": "TEST_SAGE.mtz",
                "iconSvg": True,
                "iconGlyphDir": str(gdir),
                "iconBase": "circle",
                "iconPalette": "matte-sage",
                "iconMode": "dark",
                "iconPreset": "surface",
                "iconIncludeMask": True,
            }
            (tdir / "theme.json").write_text(json.dumps(cfg), encoding="utf-8")
            out_mtz = Path(tmp) / "TEST_SAGE.mtz"
            built = pm.build_mtz(tdir, out_path=out_mtz)
            pm.verify_mtz(built)

            # No intermediate PNGs written inside theme directory
            self.assertEqual(list(tdir.rglob("*.png")), [])

            with zipfile.ZipFile(built) as z:
                with zipfile.ZipFile(io.BytesIO(z.read("icons"))) as iz:
                    inames = set(iz.namelist())
                    self.assertIn("res/drawable-xxhdpi/icon_pattern.png", inames)
                    self.assertIn("res/drawable-xxhdpi/icon_mask.png", inames)
                    self.assertIn("res/drawable-xxhdpi/com.android.camera.png", inames)
                    self.assertIn("res/drawable-xxhdpi/com.android.deskclock.png", inames)
                    tx = iz.read("transform_config.xml").decode("utf-8")
                    # Dark matte-sage surface plate -> auto-selected dark fallback filter
                    self.assertIn('value="#00ffffff"', tx)
                    # Same base plate geometry (circle -> transparent corner)
                    pat = iz.read("res/drawable-xxhdpi/icon_pattern.png")
                    gi.validate_flush_base(pat, size=512, label="icon_pattern")
                    with Image.open(io.BytesIO(pat)) as pim:
                        self.assertEqual(pim.getpixel((0, 0))[3], 0)

    def test_pack_mtz_legacy_icons_dir_still_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "legacy"
            tdir.mkdir()
            cfg = {
                "title": "Legacy Raster",
                "outputName": "LEGACY.mtz",
                "iconsDir": str(REPO_ROOT / "samples" / "icons_raw_bw"),
                "iconPattern": str(REPO_ROOT / "samples" / "squircle_base_plate.png"),
                "fallbackFilter": "light",
            }
            (tdir / "theme.json").write_text(json.dumps(cfg), encoding="utf-8")
            out_mtz = Path(tmp) / "LEGACY.mtz"
            built = pm.build_mtz(tdir, out_path=out_mtz)
            pm.verify_mtz(built)


if __name__ == "__main__":
    unittest.main()
