#!/usr/bin/env python3
"""Unit tests for Aether-Engine HyperOS MAML multi-keyframe fancy_icons generator."""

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

import generate_icon_animations as gia
import generate_icons as gi
import pack_mtz as pm


class TestIconAnimations(unittest.TestCase):
    def test_all_12_builtin_presets_clean_names_and_valid_maml_xml(self) -> None:
        self.assertEqual(gia.DEFAULT_ANIM_PRESET_ID, "horizon-rise")
        expected_ids = {
            "horizon-rise",
            "buoyant-float",
            "flip-up",
            "deep-bloom",
            "slide-swipe",
            "clockwork-step",
            "camera-zoom",
            "spin-360",
            "swing-drop",
            "corner-sweep",
            "toss-spin",
            "unfold-3d",
        }
        self.assertEqual(set(gia.BUILTIN_ANIM_PRESETS.keys()), expected_ids)

        for pid, preset in gia.BUILTIN_ANIM_PRESETS.items():
            self.assertNotIn("filldark", pid.lower())
            self.assertFalse(preset.name.upper().startswith("FD "))
            self.assertFalse(preset.base_recoil, f"{pid} must lock icon base by default")
            self.assertEqual(preset.duration_ms, 650, f"{pid} must default to 650ms")
            end_ms = gia.estimated_end_ms(preset)
            self.assertLessEqual(end_ms, gia.SAFE_FIT_END_MS, f"{pid} motion end {end_ms}ms > {gia.SAFE_FIT_END_MS}ms")
            self.assertLessEqual(
                end_ms + gia.SETTLE_BUFFER_MS,
                gia.HYPEROS_CLOSE_WINDOW_MS,
                f"{pid} settle end > {gia.HYPEROS_CLOSE_WINDOW_MS}ms",
            )
            preset.validate()
            for layered in (True, False):
                raw = gia.render_maml_manifest(preset, layered=layered, canvas_size=512)
                root = ET.fromstring(raw)
                self.assertEqual(root.tag, "Icon")
                self.assertEqual(root.attrib["width"], "512")
                self.assertEqual(root.attrib["height"], "512")
                self.assertEqual(root.attrib["frameRate"], "120")
                self.assertEqual(root.attrib["scaleByDensity"], "false")

                txt = raw.decode("utf-8")
                self.assertNotIn("BackEaseOut(", txt)
                self.assertNotIn("amBase", txt)
                self.assertIn('extra="icon_am_style2"', txt)
                self.assertIn('visibility="#icon_am_style{2"', txt)
                self.assertIn('visibility="#icon_am_style==2"', txt)
                self.assertIn('action="back_home_start"', txt)
                self.assertIn('action="back_home_finish"', txt)
                self.assertIn('action="pause"', txt)
                self.assertIn('src="quietImage.png"', txt)
                if layered:
                    self.assertIn('xfermode="dst_in"', txt)
                    self.assertIn('src="2.png"', txt)
                else:
                    self.assertNotIn('src="2.png"', txt)

    def test_multi_keyframe_tracks_smooth_easing_and_settle_buffer(self) -> None:
        bf_raw = gia.render_maml_manifest(gia.BUILTIN_ANIM_PRESETS["buoyant-float"], layered=True, canvas_size=512)
        bf_root = ET.fromstring(bf_raw)
        y_var = bf_root.find("./Var[@name='amY']/VariableAnimation")
        self.assertIsNotNone(y_var)
        y_frames = y_var.findall("AniFrame")
        self.assertEqual([f.attrib["value"] for f in y_frames], ["320", "-36", "0"])
        self.assertEqual(y_frames[1].attrib["easeType"], "CubicEaseInOut")
        self.assertIsNone(bf_root.find("./Var[@name='amBaseY']"))

        icon_ani_frames = bf_root.findall("./Var[@name='iconAni']/VariableAnimation/AniFrame")
        self.assertEqual(icon_ani_frames[-1].attrib["time"], "690")  # 650 + 40
        fc_points = bf_root.findall("./FramerateController/ControlPoint")
        self.assertEqual(fc_points[2].attrib["time"], "730")  # 650 + 80

        cw_raw = gia.render_maml_manifest(
            gia.resolve_anim_preset({"basePreset": "clockwork-step", "durationMs": 700}),
            layered=True,
            canvas_size=512,
        )
        cw_root = ET.fromstring(cw_raw)
        rot_var = cw_root.find("./Var[@name='amRotZ']/VariableAnimation")
        self.assertIsNotNone(rot_var)
        self.assertEqual(
            [f.attrib["value"] for f in rot_var.findall("AniFrame")],
            ["-180", "-180", "-45", "-45", "0"],
        )
        self.assertEqual(rot_var.findall("AniFrame")[3].attrib["easeType"], "BackEaseOut")
        self.assertIsNone(cw_root.find("./Var[@name='amBaseScale']"))

    def test_official_back_ease_out_and_opt_in_recoil(self) -> None:
        bloom_default = gia.BUILTIN_ANIM_PRESETS["deep-bloom"]
        raw = gia.render_maml_manifest(bloom_default, layered=True, canvas_size=512)
        txt = raw.decode("utf-8")
        self.assertIn('easeType="BackEaseOut"', txt)
        self.assertNotIn("BackEaseOut(", txt)
        self.assertNotIn("amBaseScale", txt)

        # Flat hold frame (0ms -> 15ms) omits redundant easeType
        self.assertIn('<AniFrame value="0.35" time="0" />', txt)
        self.assertIn('<AniFrame value="0.35" time="15" easeType="BackEaseOut" />', txt)

        # Legacy parameterized BackEaseOut(1.35) normalizes cleanly on emit
        legacy = gia.IconAnimPreset.from_dict(
            {
                "id": "legacy-bloom",
                "name": "Legacy Bloom",
                "motion": "gentle_pulse",
                "durationMs": 960,
                "easing": "BackEaseOut(1.35)",
                "scaleFactor": 0.4,
                "baseRecoil": True,
            }
        )
        legacy_txt = gia.render_maml_manifest(legacy, layered=True, canvas_size=512).decode("utf-8")
        self.assertIn('easeType="BackEaseOut"', legacy_txt)
        self.assertNotIn("BackEaseOut(", legacy_txt)
        self.assertIn('scale="#amBaseScale"', legacy_txt)

    def test_resolve_custom_preset_and_inline_override(self) -> None:
        custom = {
            "snappy-spin": gia.IconAnimPreset.from_dict(
                {
                    "id": "snappy-spin",
                    "name": "Snappy Spin",
                    "motion": "spin_settle",
                    "durationMs": 920,
                    "easing": "QuartEaseOut",
                    "rotationDeg": 90,
                }
            )
        }
        resolved = gia.resolve_anim_preset("snappy-spin", custom)
        self.assertEqual(resolved.duration_ms, 920)
        self.assertEqual(resolved.rotation_deg, 90.0)

        inline = gia.resolve_anim_preset(
            {"basePreset": "buoyant-float", "durationMs": 800}
        )
        self.assertEqual(inline.duration_ms, 800)
        self.assertTrue(len(inline.tracks[0].frames) == 3)

    def test_start_delay_shifts_tracks_preserving_stagger_and_flat_holds(self) -> None:
        rise = gia.resolve_anim_preset({"basePreset": "horizon-rise", "durationMs": 700, "delayMs": 200})
        rise_txt = gia.render_maml_manifest(rise, layered=True, canvas_size=512).decode("utf-8")
        self.assertIn('<AniFrame value="380" time="0" />', rise_txt)
        self.assertIn('<AniFrame value="380" time="200" easeType="QuartEaseOut" />', rise_txt)
        self.assertIn('<AniFrame value="0" time="885" />', rise_txt)
        self.assertIn('<AniFrame value="0" time="200" easeType="QuartEaseOut" />', rise_txt)
        self.assertIn('<AniFrame value="1" time="925" />', rise_txt)
        self.assertIn('<ControlPoint time="965" frameRate="120" />', rise_txt)

        rise_zero = gia.resolve_anim_preset({"basePreset": "horizon-rise", "durationMs": 700, "delayMs": 0})
        rise_zero_txt = gia.render_maml_manifest(rise_zero, layered=True, canvas_size=512).decode("utf-8")
        self.assertIn('<AniFrame value="380" time="0" easeType="QuartEaseOut" />', rise_zero_txt)
        self.assertIn('<AniFrame value="0" time="685" />', rise_zero_txt)
        self.assertIn('<AniFrame value="1" time="725" />', rise_zero_txt)

        cw = gia.resolve_anim_preset({"basePreset": "clockwork-step", "durationMs": 700, "delayMs": 100})
        cw_txt = gia.render_maml_manifest(cw, layered=True, canvas_size=512).decode("utf-8")
        self.assertIn('<AniFrame value="-180" time="0" />', cw_txt)
        self.assertIn('<AniFrame value="-180" time="100" easeType="QuartEaseOut" />', cw_txt)
        self.assertIn('<AniFrame value="-45" time="383" />', cw_txt)
        self.assertIn('<AniFrame value="-45" time="450" easeType="BackEaseOut" />', cw_txt)
        self.assertIn('<AniFrame value="0" time="787" />', cw_txt)
        self.assertIn('<AniFrame value="1" time="827" />', cw_txt)

        bf = gia.resolve_anim_preset({"basePreset": "buoyant-float", "durationMs": 700, "delayMs": 120})
        bf_txt = gia.render_maml_manifest(bf, layered=True, canvas_size=512).decode("utf-8")
        self.assertIn('<AniFrame value="320" time="0" />', bf_txt)
        self.assertIn('<AniFrame value="320" time="120" easeType="QuartEaseOut" />', bf_txt)
        self.assertIn('<AniFrame value="-36" time="490" easeType="CubicEaseInOut" />', bf_txt)
        self.assertIn('<AniFrame value="0" time="820" />', bf_txt)

        toss = gia.resolve_anim_preset({"basePreset": "toss-spin", "durationMs": 700, "delayMs": 200})
        tracks = {t.prop: t for t in gia._preset_to_tracks(toss, 1.0)}
        self.assertEqual(tracks["y"].delay_ms, 200)
        self.assertEqual(tracks["x"].delay_ms, 410)
        self.assertEqual(tracks["rotationZ"].delay_ms, 461)

    def test_invalid_preset_params_rejected(self) -> None:
        with self.assertRaises(ValueError):
            gia.IconAnimPreset(id="bad", name="Bad", easing="BounceMagic").validate()
        with self.assertRaises(ValueError):
            gia.IconAnimPreset(id="bad_back", name="Bad", easing="BackEaseOut(9.9)").validate()
        with self.assertRaises(ValueError):
            gia.IconAnimPreset(id="bad2", name="Bad", duration_ms=50).validate()
        with self.assertRaises(ValueError):
            gia.IconAnimPreset(id="bad3", name="Bad", direction="diagonal").validate()
        with self.assertRaises(ValueError):
            gia.IconAnimTrack(
                "y",
                frames=(
                    gia.IconAnimKeyframe(100, 10.0, "Linear"),
                    gia.IconAnimKeyframe(100, 0.0, ""),
                ),
            ).validate()

    def test_pack_mtz_generates_and_verifies_512_fancy_icons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "anim-test"
            gdir = tdir / "glyphs"
            gdir.mkdir(parents=True)
            for name in ("com.android.camera.svg", "com.android.settings.svg", "com.android.deskclock.svg"):
                (gdir / name).write_text(
                    (gi.DEFAULT_GLYPH_DIR / name).read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
            cfg = {
                "title": "Anim Test",
                "outputName": "ANIM_TEST.mtz",
                "iconSvg": True,
                "iconGlyphDir": str(gdir),
                "iconBase": "squircle",
                "iconPalette": "material-mono",
                "iconPreset": "plate-light",
                "iconAnimation": {
                    "enabled": True,
                    "size": 512,
                    "defaultPreset": "horizon-rise",
                    "overrides": {"com.android.settings": "spin-360"},
                    "exclude": ["com.android.deskclock"],
                },
            }
            (tdir / "theme.json").write_text(json.dumps(cfg), encoding="utf-8")
            out_mtz = Path(tmp) / "ANIM_TEST.mtz"
            built = pm.build_mtz(tdir, out_path=out_mtz)
            pm.verify_mtz(built)

            with zipfile.ZipFile(built) as z:
                with zipfile.ZipFile(io.BytesIO(z.read("icons"))) as iz:
                    inames = set(iz.namelist())
                    self.assertIn("fancy_icons/com.android.camera/manifest.xml", inames)
                    self.assertIn("fancy_icons/com.android.settings/manifest.xml", inames)
                    self.assertNotIn("fancy_icons/com.android.deskclock/manifest.xml", inames)

                    settings_xml = iz.read("fancy_icons/com.android.settings/manifest.xml").decode("utf-8")
                    self.assertIn('rotationZ="#amRotZ"', settings_xml)
                    self.assertNotIn("BackEaseOut(", settings_xml)
                    self.assertNotIn("amBase", settings_xml)

                    cam_xml = iz.read("fancy_icons/com.android.camera/manifest.xml").decode("utf-8")
                    self.assertIn('easeType="QuartEaseOut"', cam_xml)
                    self.assertNotIn("amBase", cam_xml)
                    self.assertIn('value="380"', cam_xml)
                    self.assertIn('time="691"', cam_xml)  # 651 + 40 settle buffer
                    self.assertIn('time="731"', cam_xml)  # 651 + 80 fc tail

                    cam_base = iz.read("fancy_icons/com.android.camera/1.png")
                    gi.validate_flush_base(cam_base, size=512, label="cam_base")
                    with Image.open(io.BytesIO(iz.read("fancy_icons/com.android.camera/2.png"))) as gim:
                        self.assertEqual(gim.size, (512, 512))
                        self.assertEqual(gim.convert("RGBA").getpixel((0, 0))[3], 0)
                    with Image.open(io.BytesIO(iz.read("fancy_icons/com.android.camera/quietImage.png"))) as qim:
                        self.assertEqual(qim.size, (512, 512))

    def test_pack_mtz_omitted_icon_animation_defaults_to_horizon_rise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "default-anim-test"
            gdir = tdir / "glyphs"
            gdir.mkdir(parents=True)
            (gdir / "com.android.camera.svg").write_text(
                (gi.DEFAULT_GLYPH_DIR / "com.android.camera.svg").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            cfg = {
                "title": "Default Anim Test",
                "outputName": "DEFAULT_ANIM_TEST.mtz",
                "iconSvg": True,
                "iconGlyphDir": str(gdir),
                "iconBase": "squircle",
                "iconPalette": "material-mono",
                "iconPreset": "plate-light",
            }
            (tdir / "theme.json").write_text(json.dumps(cfg), encoding="utf-8")
            built = pm.build_mtz(tdir, out_path=Path(tmp) / "DEFAULT_ANIM_TEST.mtz")
            pm.verify_mtz(built)
            with zipfile.ZipFile(built) as z:
                with zipfile.ZipFile(io.BytesIO(z.read("icons"))) as iz:
                    cam_xml = iz.read("fancy_icons/com.android.camera/manifest.xml").decode("utf-8")
                    self.assertIn('easeType="QuartEaseOut"', cam_xml)
                    self.assertNotIn("amBase", cam_xml)
                    self.assertIn('value="380"', cam_xml)

    def test_pack_mtz_explicit_opt_out_and_no_animate_flag_have_no_fancy_icons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "static-test"
            gdir = tdir / "glyphs"
            gdir.mkdir(parents=True)
            (gdir / "com.android.camera.svg").write_text(
                (gi.DEFAULT_GLYPH_DIR / "com.android.camera.svg").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            cfg = {
                "title": "Static Test",
                "outputName": "STATIC_TEST.mtz",
                "iconSvg": True,
                "iconGlyphDir": str(gdir),
                "iconBase": "squircle",
                "iconPalette": "material-mono",
                "iconPreset": "plate-light",
                "iconAnimation": False,
            }
            (tdir / "theme.json").write_text(json.dumps(cfg), encoding="utf-8")
            built = pm.build_mtz(tdir, out_path=Path(tmp) / "STATIC_TEST.mtz")
            with zipfile.ZipFile(built) as z:
                with zipfile.ZipFile(io.BytesIO(z.read("icons"))) as iz:
                    self.assertFalse(any(n.startswith("fancy_icons/") for n in iz.namelist()))

            cfg["iconAnimation"] = {"enabled": True, "defaultPreset": "spin-360"}
            (tdir / "theme.json").write_text(json.dumps(cfg), encoding="utf-8")
            built_flag = pm.build_mtz(tdir, out_path=Path(tmp) / "STATIC_FLAG.mtz", no_animate=True)
            with zipfile.ZipFile(built_flag) as z:
                with zipfile.ZipFile(io.BytesIO(z.read("icons"))) as iz:
                    self.assertFalse(any(n.startswith("fancy_icons/") for n in iz.namelist()))


if __name__ == "__main__":
    unittest.main()
