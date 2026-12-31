#!/usr/bin/env python3
"""Pure-Python unit tests for MTZ-Engine Aether Widget Schema v2 validator & generator."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import generate_widgets as gw
import pack_widgets as pw


def _base_preset(**overrides) -> dict:
    preset = {
        "schemaVersion": 2,
        "id": "test-widget",
        "name": "Test Widget",
        "author": "Test",
        "canvas": {"width": 200, "height": 100, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            {"type": "shape", "shape": "rect", "x": 0, "y": 0, "width": 200, "height": 100, "cornerRadius": 28, "fillColor": "#FF1B1B1B"},
        ],
        "touchZones": [],
    }
    preset.update(overrides)
    return preset


def _validate(preset: dict) -> pw.ValidationResult:
    raw = json.dumps(preset, ensure_ascii=False).encode("utf-8")
    return pw.validate_preset_bytes(raw, label="test/preset.json", available_files=None)


class TestPackWidgetsGuardrails(unittest.TestCase):
    def test_all_material_mono_presets_clean(self) -> None:
        widgets_dir = REPO_ROOT / "themes" / "material-mono" / "widgets"
        items = pw.collect_and_pack_widgets(widgets_dir)
        self.assertEqual(len(items), 42)
        for item in items:
            self.assertEqual(item.warnings, [], f"Unexpected warning in {item.arcname}: {item.warnings}")
        for preset_path in sorted(widgets_dir.glob("*/preset.json")):
            raw = preset_path.read_text(encoding="utf-8")
            self.assertNotIn("si(darkmode)", raw, f"Adaptive si(darkmode) found in {preset_path}")
        # Material Mono has iconPreset='plate-light' (#FFFFFF plate + #000000 glyph), so outer card is static light #FFF3F3F3
        sample_card = json.loads((widgets_dir / "mm-2x1-time-pill" / "preset.json").read_text(encoding="utf-8"))
        self.assertEqual(sample_card["layers"][0]["fillColor"], "#FFF3F3F3")
        # Transparent floating clocks sit directly on dark #0E0E0E wallpaper, so digits stay crisp white #FFFFFFFF
        floating_clock = json.loads((widgets_dir / "mm-4x2-editorial-clock" / "preset.json").read_text(encoding="utf-8"))
        self.assertEqual(floating_clock["layers"][0]["name"], "Content")
        clock_digits = next(g for g in floating_clock["layers"][0]["children"] if g["name"] == "Clock Digits")
        self.assertEqual(clock_digits["children"][0]["fillColor"], "#FFFFFFFF")
        # Every preset ships active + contrast palette metadata for Widget Studio
        for preset_path in sorted(widgets_dir.glob("*/preset.json")):
            data = json.loads(preset_path.read_text(encoding="utf-8"))
            self.assertIn("palette", data, f"Missing palette metadata in {preset_path}")
            self.assertEqual(len(data["palette"]["active"]), 10)
            self.assertEqual(len(data["palette"]["contrast"]), 10)
            self.assertTrue(any(l.get("type") == "group" for l in data["layers"]), f"Expected group layers in {preset_path}")
        # Full-bleed card backdrop must remain at root[0] for HyperOS edge-to-edge card fill
        self.assertEqual(sample_card["layers"][0]["type"], "shape")
        self.assertEqual(sample_card["layers"][1]["name"], "Content")
        # Bauhaus clock groups cleanly into 3 semantic sub-groups
        bauhaus = json.loads((widgets_dir / "mm-4x2-bauhaus-clock" / "preset.json").read_text(encoding="utf-8"))
        self.assertEqual([g["name"] for g in bauhaus["layers"][0]["children"]], ["Clock Digits", "Accent & Dots", "Date & Labels"])

    def test_static_parity_constants(self) -> None:
        self.assertEqual(len(pw.VALID_ACTION_TYPES), 25)
        self.assertEqual(len(pw.VALID_AETHER_URI_HOSTS), 57)
        self.assertIn("files", pw.VALID_AETHER_URI_HOSTS)
        self.assertIn("calculator", pw.VALID_AETHER_URI_HOSTS)
        self.assertIn("music", pw.VALID_AETHER_URI_HOSTS)
        self.assertIn("volume", pw.VALID_AETHER_URI_HOSTS)
        self.assertIn("alarm/new", pw.VALID_AETHER_URI_HOSTS)
        self.assertIn("qr", pw.VALID_AETHER_URI_HOSTS)
        self.assertIn("youtube/search", pw.VALID_AETHER_URI_HOSTS)
        self.assertIn("shopee/search", pw.VALID_AETHER_URI_HOSTS)
        self.assertIn("lazada/search", pw.VALID_AETHER_URI_HOSTS)

    def test_generate_widgets_audit_passes(self) -> None:
        roles = gw.BUILT_IN_PALETTES["material-mono"]
        for mode in ("dark", "light"):
            presets = gw.build_all_42(gw.PaletteTheme(roles=roles, author="Test", id_prefix="mm", mode=mode))
            gw.audit_presets(presets)
            self.assertEqual(len(presets), 42)
            for p in presets:
                self.assertNotIn("si(darkmode)", json.dumps(p, ensure_ascii=False))

    def test_resolve_widget_mode_matches_icons_and_contrast_check(self) -> None:
        self.assertEqual(gw.resolve_widget_mode({"iconPreset": "plate-light", "wallpaperMode": "dark"}), "light")
        self.assertEqual(gw.resolve_widget_mode({"iconPreset": "plate-dark", "wallpaperMode": "light"}), "dark")
        self.assertEqual(gw.resolve_widget_mode({"iconPreset": "surface", "wallpaperMode": "dark"}), "dark")
        self.assertEqual(gw.resolve_widget_mode({"iconPreset": "surface", "iconMode": "light", "wallpaperMode": "dark"}), "light")
        self.assertEqual(gw.resolve_widget_mode({"iconPreset": "tonal", "wallpaperMode": "light"}), "light")
        self.assertEqual(gw.resolve_widget_mode({"iconPreset": "plate-light", "widgetMode": "dark"}), "dark")
        self.assertEqual(gw.resolve_widget_mode({"iconPreset": "plate-light"}, mode_override="dark"), "dark")

        roles = gw.BUILT_IN_PALETTES["material-mono"]
        self.assertEqual(gw.audit_wallpaper_widget_contrast(roles, "light", {"wallpaperMode": "dark"}), [])
        warns = gw.audit_wallpaper_widget_contrast(roles, "light", {"wallpaperMode": "light"})
        self.assertEqual(len(warns), 1)
        self.assertIn("Low wallpaper-vs-widget contrast", warns[0])

        # Hybrid floating clock rule: digits = wallpaper-contrasting ink, date/colon = wallpaper-contrasting primary
        sage_presets = {
            p["id"]: p
            for p in gw.build_all_42(
                gw.PaletteTheme(roles=gw.BUILT_IN_PALETTES["matte-sage"], author="Test", id_prefix="sg", mode="dark", wallpaper_mode="dark")
            )
        }
        def _subgroup(pid: str, name: str) -> list[dict]:
            return next(g["children"] for g in sage_presets[pid]["layers"][0]["children"] if g["name"] == name)

        self.assertEqual(_subgroup("sg-4x2-mosaic-clock", "Date & Labels")[0]["color"], "#FFB2D4C0")
        self.assertEqual(_subgroup("sg-4x2-mosaic-clock", "Clock Digits")[0]["fillColor"], "#FFEFF1F0")
        self.assertEqual(_subgroup("sg-4x2-bauhaus-clock", "Date & Labels")[0]["color"], "#FFB2D4C0")
        self.assertEqual(_subgroup("sg-4x2-editorial-clock", "Accent & Dots")[0]["fillColor"], "#FFB2D4C0")
        self.assertEqual(_subgroup("sg-2x2-day-strip-clock", "Date & Labels")[2]["color"], "#FFEFF1F0")
        self.assertEqual(_subgroup("sg-2x2-day-strip-clock", "Date & Labels")[3]["color"], "#FFB2D4C0")

    def test_clock_format_validation(self) -> None:
        for ok_val in ("12h", "24h", None):
            res = _validate(_base_preset(clockFormat=ok_val))
            self.assertTrue(res.ok, f"Expected valid clockFormat={ok_val!r}: {res.errors}")
        for bad_val in ("36h", "AMPM", 12):
            res = _validate(_base_preset(clockFormat=bad_val))
            self.assertFalse(res.ok, f"Expected error for clockFormat={bad_val!r}")
            self.assertTrue(any("clockFormat" in e for e in res.errors), res.errors)

    def test_default_tap_action_validation(self) -> None:
        res_ok = _validate(_base_preset(defaultTapAction={"type": "open_uri", "uri": "aether://clock"}))
        self.assertTrue(res_ok.ok, res_ok.errors)
        self.assertEqual(res_ok.warnings, [])

        res_bad = _validate(_base_preset(defaultTapAction={"type": "launch_bogus"}))
        self.assertFalse(res_bad.ok)
        self.assertTrue(any("defaultTapAction" in e for e in res_bad.errors), res_bad.errors)

    def test_cycle_state_count_validation(self) -> None:
        ok_p = _base_preset(touchZones=[
            {"id": "c1", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "cycle_state", "key": "tab", "count": 3}},
        ])
        self.assertTrue(_validate(ok_p).ok)

        for bad_count in (1, 0, -2, "3", True):
            bad_p = _base_preset(touchZones=[
                {"id": "c1", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "cycle_state", "key": "tab", "count": bad_count}},
            ])
            res = _validate(bad_p)
            self.assertFalse(res.ok, f"Expected error for cycle_state count={bad_count!r}")
            self.assertTrue(any("cycle_state count" in e for e in res.errors), res.errors)

    def test_formula_depth_enforcement(self) -> None:
        # Plain arithmetic grouping does NOT increase evalExpr depth
        cal_expr = (
            "$if((29-((((7%7)-(27-1))%7+7)%7))<="
            "if(12=2&&((2026%4=0&&2026%100!=0)||2026%400=0),29,12=2,28,12=4||12=6||12=9||12=11,30,31),1,0)$"
        )
        self.assertEqual(pw._formula_call_depth(cal_expr.strip("$")), 3)
        res_ok = _validate(_base_preset(layers=[
            {"type": "text", "x": 0, "y": 0, "width": 100, "height": 40, "fontSize": 14, "text": cal_expr, "color": "#FFFFFFFF"},
        ]))
        self.assertTrue(res_ok.ok, res_ok.errors)

        # Depth 4 (outer if -> inner if -> si) must pass
        d4 = "$if(1=1,if(si(darkmode)=1,#FFFFFFFF,#FF000000),#FF000000)$"
        self.assertEqual(pw._formula_call_depth(d4.strip("$")), 4)
        self.assertTrue(_validate(_base_preset(layers=[
            {"type": "shape", "shape": "rect", "x": 0, "y": 0, "width": 100, "height": 100, "fillColor": d4},
        ])).ok)

        # Depth 7 (6 nested function calls inside evalExpr depth 1) must FAIL
        d7 = "$if(if(if(if(if(if(1,1,0),1,0),1,0),1,0),1,0),1,0)$"
        self.assertEqual(pw._formula_call_depth(d7.strip("$")), 7)
        res_bad = _validate(_base_preset(layers=[
            {"type": "text", "x": 0, "y": 0, "width": 100, "height": 40, "fontSize": 14, "text": "x", "visibleWhen": d7, "color": "#FFFFFFFF"},
        ]))
        self.assertFalse(res_bad.ok)
        self.assertTrue(any("max depth 6" in e for e in res_bad.errors), res_bad.errors)

    def test_warnings_double_units_uri_and_legacy_gv(self) -> None:
        # Valid URIs produce zero warnings
        for valid_uri in ("aether://files", "aether://books", "aether://calculator", "aether://music"):
            res = _validate(_base_preset(touchZones=[
                {"id": "u", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "open_uri", "uri": valid_uri}},
            ]))
            self.assertTrue(res.ok, res.errors)
            self.assertEqual(res.warnings, [], f"False positive warning for {valid_uri}: {res.warnings}")

        # Unknown URI, double unit, and legacy gv() emit warnings (non-blocking)
        warn_p = _base_preset(
            layers=[
                {"type": "text", "x": 0, "y": 0, "width": 200, "height": 40, "fontSize": 14, "text": "{{ram_used}}%", "color": "#FFFFFFFF"},
                {"type": "text", "x": 0, "y": 40, "width": 200, "height": 40, "fontSize": 14, "text": "$gv(accent)$", "color": "#FFFFFFFF"},
            ],
            touchZones=[
                {"id": "bad_u", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "open_uri", "uri": "aether://nonexistent"}},
            ],
        )
        res = _validate(warn_p)
        self.assertTrue(res.ok, res.errors)
        joined = "\n".join(res.warnings)
        self.assertIn("double unit suffix '{{ram_used}}%'", joined)
        self.assertIn("gv()", joined)
        self.assertIn("unknown aether:// route 'nonexistent'", joined)

    def test_deep_link_routes_fallback_and_blocked_schemes(self) -> None:
        self.assertEqual(gw.uri_action("aether://volume"), {"type": "open_uri", "uri": "aether://volume"})
        self.assertEqual(
            gw.uri_action("fb://marketplace", "https://www.facebook.com/marketplace/"),
            {"type": "open_uri", "uri": "fb://marketplace", "fallbackUri": "https://www.facebook.com/marketplace/"},
        )

        valid_uris = (
            "aether://volume",
            "aether://alarm/new",
            "aether://camera/video",
            "aether://calendar/new",
            "aether://qr",
            "aether://youtube/watchlater",
            "aether://youtube/search?q=lofi",
            "aether://shopee/purchases",
            "aether://shopee/search?q=shoes",
            "aether://lazada/search?q=case",
            "aether://fb/marketplace",
            "aether://ig/dm",
            "aether://drive/scan",
            "tel:09171234567",
            "sms:09171234567",
            "mailto:hello@example.com",
            "geo:0,0?q=coffee",
            "google.navigation:q=Manila&mode=d",
            "whatsapp://send?phone=639171234567&text=hi",
            "tg://resolve?domain=telegram",
            "https://github.com/3n-krypted/Aether",
        )
        for u in valid_uris:
            res = _validate(_base_preset(touchZones=[
                {"id": "dl", "x": 0, "y": 0, "width": 100, "height": 100, "action": gw.uri_action(u, "https://example.com")},
            ]))
            self.assertTrue(res.ok, f"Expected valid deep link {u!r}: {res.errors}")
            self.assertEqual(res.warnings, [], f"Unexpected warning for {u!r}: {res.warnings}")

        for bad_scheme in ("file:///etc/hosts", "content://media/external", "javascript:alert(1)", "data:text/html,hi", "intent://scan", "blob:foo", "about:blank", "vbscript:msgbox(1)"):
            res_uri = _validate(_base_preset(touchZones=[
                {"id": "b1", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "open_uri", "uri": bad_scheme}},
            ]))
            self.assertFalse(res_uri.ok, f"Blocked URI should fail: {bad_scheme}")
            res_fb = _validate(_base_preset(touchZones=[
                {"id": "b2", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "open_uri", "uri": "aether://qr", "fallbackUri": bad_scheme}},
            ]))
            self.assertFalse(res_fb.ok, f"Blocked fallbackUri should fail: {bad_scheme}")

        for bad_uri in ("facebook.com", "https:", "   "):
            res = _validate(_base_preset(touchZones=[
                {"id": "b3", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "open_uri", "uri": bad_uri}},
            ]))
            self.assertFalse(res.ok, f"Invalid URI should fail: {bad_uri!r}")

        res_blank_fb = _validate(_base_preset(touchZones=[
            {"id": "b4", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "open_uri", "uri": "aether://qr", "fallbackUri": "  "}},
        ]))
        self.assertFalse(res_blank_fb.ok)


if __name__ == "__main__":
    unittest.main(verbosity=2)
