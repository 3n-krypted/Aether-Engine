#!/usr/bin/env python3
"""MTZ-Engine: Parameterized 42-widget Schema v2 generator & custom-theme basis.

Generates 42 curated, Material 3 Expressive Aether widgets across the 5 registered Android slots
(2x1: 7, 4x1 [460x100 POCO parity]: 7, 2x2: 10, 4x2: 11, 4x4: 7) matching a theme's palette.

Usage:
    # Generate from a theme folder (reads theme.json author/widgetPalette/widgetAccent)
    python scripts/generate_widgets.py themes/material-mono

    # Generate with a built-in palette or single accent hex into any widgets dir
    python scripts/generate_widgets.py --out themes/my-sage/widgets --palette matte-sage
    python scripts/generate_widgets.py --out themes/my-blue/widgets --accent "#7DA6D6" --id-prefix blue

    # Also render Dark/Light contact-sheet PNG previews (requires Pillow)
    python scripts/generate_widgets.py themes/material-mono --preview --preview-dir output
"""

from __future__ import annotations

import argparse
import colorsys
import json
import math
import re
import shutil
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

ALLOWED_SLOTS = {(200, 100), (460, 100), (200, 200), (400, 200), (400, 400)}
EXPECTED_SLOT_COUNTS = {
    (200, 100): 7,
    (460, 100): 7,
    (200, 200): 10,
    (400, 200): 11,
    (400, 400): 7,
}
PALETTE_ROLES = (
    "lowest",
    "low",
    "base",
    "high",
    "highest",
    "primary",
    "on_pri",
    "ink",
    "muted",
    "outline",
)
BAD_DOUBLE_UNITS = (
    "{{battery_full}}%",
    "{{weather_temp}}°",
    "{{weather_hi}}°",
    "{{weather_lo}}°",
    "{{weather_feels}}°",
    "{{battery_temp}}°",
    "{{volume_media}}%",
    "{{weather_humidity}}%",
    "{{weather_wind}} km/h",
    "{{ram_used}}%",
    "{{storage_used}}%",
    "{{cpu_used}}%",
    "{{bt_device_battery}}%",
    "{{ram_used_gb}} GB",
    "{{ram_total_gb}} GB",
    "{{storage_free}} GB",
    "{{storage_total}} GB",
    "{{refresh_rate}} Hz",
    "{{battery_voltage}} V",
)
BLOCKED_URI_SCHEMES = {
    "file",
    "content",
    "javascript",
    "data",
    "intent",
    "blob",
    "about",
    "vbscript",
}
URI_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*$")


def uri_action(uri: str, fallback_uri: str | None = None) -> dict[str, str]:
    """Build a Schema v2 `open_uri` Deep Link action dict (optional fallbackUri)."""
    action: dict[str, str] = {"type": "open_uri", "uri": uri.strip()}
    if fallback_uri is not None and fallback_uri.strip():
        action["fallbackUri"] = fallback_uri.strip()
    return action

# ---------------------------------------------------------------------------
# Built-In Adaptive Dark / Light Palettes (Strict M3 Tone Ladder + WCAG Gate)
# ---------------------------------------------------------------------------
# Surface Tones (CIE L*):
#   Dark : lowest=4, low=10, base=12, high=17, highest=22
#   Light: lowest=100, low=96, base=94, high=92, highest=90
# Foreground guarantees across ALL 5 surfaces:
#   ink / muted / on_pri >= 4.5:1 | outline >= 3.0:1
BUILT_IN_PALETTES: dict[str, dict[str, tuple[str, str]]] = {
    # Exact match for Material Mono icons (#FFFFFF plates + #000000 glyphs, strict R=G=B)
    "material-mono": {
        "lowest":  ("#FF0E0E0E", "#FFFFFFFF"),
        "low":     ("#FF1B1B1B", "#FFF3F3F3"),
        "base":    ("#FF1F1F1F", "#FFEEEEEE"),
        "high":    ("#FF2A2A2A", "#FFE8E8E8"),
        "highest": ("#FF353535", "#FFE2E2E2"),
        "primary": ("#FFFFFFFF", "#FF000000"),
        "on_pri":  ("#FF000000", "#FFFFFFFF"),
        "ink":     ("#FFFFFFFF", "#FF000000"),
        "muted":   ("#FFABABAB", "#FF555555"),
        "outline": ("#FF868686", "#FF727272"),
    },
    "matte-sage": {
        "lowest":  ("#FF0B0F0D", "#FFFFFFFF"),
        "low":     ("#FF151D19", "#FFF1F4F3"),
        "base":    ("#FF18221C", "#FFEBEFEC"),
        "high":    ("#FF202D25", "#FFE4E9E6"),
        "highest": ("#FF29382F", "#FFDDE4E0"),
        "primary": ("#FFB2D4C0", "#FF2F533E"),
        "on_pri":  ("#FF14231A", "#FFFFFFFF"),
        "ink":     ("#FFEFF1F0", "#FF181C1A"),
        "muted":   ("#FFA0AEA6", "#FF4B5850"),
        "outline": ("#FF778B7F", "#FF65766C"),
    },
    "ocean": {
        "lowest":  ("#FF0C0E12", "#FFFFFFFF"),
        "low":     ("#FF171C22", "#FFF2F4F5"),
        "base":    ("#FF1A2027", "#FFECEEF1"),
        "high":    ("#FF232B34", "#FFE5E8EC"),
        "highest": ("#FF2C3641", "#FFDFE3E7"),
        "primary": ("#FFB8CEE8", "#FF264D79"),
        "on_pri":  ("#FF14202F", "#FFFFFFFF"),
        "ink":     ("#FFEFF1F2", "#FF191C1F"),
        "muted":   ("#FFA4ACB5", "#FF4E565F"),
        "outline": ("#FF7C8794", "#FF68737F"),
    },
    "plum": {
        "lowest":  ("#FF100D13", "#FFFFFFFF"),
        "low":     ("#FF1F1924", "#FFF4F3F6"),
        "base":    ("#FF241D2A", "#FFEFEDF1"),
        "high":    ("#FF2F2637", "#FFEAE7EC"),
        "highest": ("#FF3C3045", "#FFE5E1E8"),
        "primary": ("#FFD8C5E8", "#FF63368A"),
        "on_pri":  ("#FF291838", "#FFFFFFFF"),
        "ink":     ("#FFF1F0F3", "#FF1D1A20"),
        "muted":   ("#FFB0A8B7", "#FF5A5162"),
        "outline": ("#FF8D8297", "#FF796E83"),
    },
    "amber": {
        "lowest":  ("#FF100E0B", "#FFFFFFFF"),
        "low":     ("#FF1F1B15", "#FFF5F3F2"),
        "base":    ("#FF231F18", "#FFEFEEEB"),
        "high":    ("#FF2F2921", "#FFEAE8E4"),
        "highest": ("#FF3B3429", "#FFE5E2DE"),
        "primary": ("#FFE3C8A0", "#FF62461C"),
        "on_pri":  ("#FF271E11", "#FFFFFFFF"),
        "ink":     ("#FFF2F0EF", "#FF1D1B18"),
        "muted":   ("#FFB1AAA1", "#FF5A544B"),
        "outline": ("#FF8E8578", "#FF797165"),
    },
}


# ---------------------------------------------------------------------------
# Color & Palette Helpers
# ---------------------------------------------------------------------------
def _to_argb(hex_color: str) -> str:
    cleaned = str(hex_color).strip().lstrip("#")
    if len(cleaned) == 6 and re.fullmatch(r"[0-9A-Fa-f]{6}", cleaned):
        return f"#FF{cleaned.upper()}"
    if len(cleaned) == 8 and re.fullmatch(r"[0-9A-Fa-f]{8}", cleaned):
        return f"#{cleaned.upper()}"
    raise ValueError(f"Invalid hex color '{hex_color}' (expected #RRGGBB or #AARRGGBB)")


def _hex_to_rgb01(hex_color: str) -> tuple[float, float, float]:
    argb = _to_argb(hex_color)
    return (
        int(argb[3:5], 16) / 255.0,
        int(argb[5:7], 16) / 255.0,
        int(argb[7:9], 16) / 255.0,
    )


def _hls_to_argb(h: float, l: float, s: float) -> str:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return f"#FF{int(round(r * 255)):02X}{int(round(g * 255)):02X}{int(round(b * 255)):02X}"


def _rel_luminance(rgb: tuple[float, float, float]) -> float:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast_ratio(rgb1: tuple[float, float, float], rgb2: tuple[float, float, float]) -> float:
    l1, l2 = _rel_luminance(rgb1), _rel_luminance(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _tone_to_y(tone: float) -> float:
    return ((tone + 16.0) / 116.0) ** 3 if tone > 8.0 else tone / 903.3


def _luminance_to_tone(y: float) -> float:
    return 116.0 * (y ** (1.0 / 3.0)) - 16.0 if y > 0.008856 else 903.3 * y


def _tone_hex(tone: float, h: float, s: float) -> str:
    """Solve HLS lightness via binary search to match exact CIE L* relative luminance."""
    target_y = _tone_to_y(max(0.0, min(100.0, tone)))
    if target_y <= 0.0:
        return "#FF000000"
    if target_y >= 1.0:
        return "#FFFFFFFF"
    sat = max(0.0, min(1.0, s))
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) * 0.5
        rgb = colorsys.hls_to_rgb(h % 1.0, mid, sat)
        if _rel_luminance(rgb) < target_y:
            lo = mid
        else:
            hi = mid
    r, g, b = colorsys.hls_to_rgb(h % 1.0, (lo + hi) * 0.5, sat)
    return f"#FF{int(round(r * 255)):02X}{int(round(g * 255)):02X}{int(round(b * 255)):02X}"


def _clamp_fg_tone(
    h: float,
    s: float,
    start_tone: float,
    surfaces: tuple[str, ...],
    min_ratio: float,
    direction: int,
) -> str:
    """Step tone brighter (+1) or darker (-1) until min_ratio passes against all surfaces."""
    surf_rgbs = [_hex_to_rgb01(c) for c in surfaces]
    tone = start_tone
    while 0.0 <= tone <= 100.0:
        cand = _tone_hex(tone, h, s)
        cand_rgb = _hex_to_rgb01(cand)
        if all(_contrast_ratio(cand_rgb, bg) >= min_ratio for bg in surf_rgbs):
            return cand
        tone += direction
    return "#FFFFFFFF" if direction > 0 else "#FF000000"


def _best_on_color(bg_argb: str, hue: float, dark_sat: float) -> str:
    bg_rgb = _hex_to_rgb01(bg_argb)
    dark_cand = _tone_hex(12.0, hue, min(dark_sat, 0.40))
    light_cand = "#FFFFFFFF"
    c_dark = _contrast_ratio(bg_rgb, _hex_to_rgb01(dark_cand))
    c_light = _contrast_ratio(bg_rgb, (1.0, 1.0, 1.0))
    best = dark_cand if c_dark >= c_light else light_cand
    if _contrast_ratio(bg_rgb, _hex_to_rgb01(best)) < 4.5:
        best = "#FF000000" if c_dark >= c_light else "#FFFFFFFF"
    return best


def audit_palette_contrast(roles: dict[str, tuple[str, str]], name: str = "palette") -> list[str]:
    """Return error strings if M3 surface ordering or WCAG contrast floors fail."""
    errors: list[str] = []
    surface_roles = ("lowest", "low", "base", "high", "highest")
    for idx, mode in enumerate(("dark", "light")):
        tones = [_luminance_to_tone(_rel_luminance(_hex_to_rgb01(roles[r][idx]))) for r in surface_roles]
        if mode == "dark":
            if not all(tones[i] < tones[i + 1] for i in range(len(tones) - 1)):
                errors.append(
                    f"{name} ({mode}): surface tones must strictly increase lowest<low<base<high<highest, got {[round(t, 1) for t in tones]}"
                )
        else:
            if not all(tones[i] > tones[i + 1] for i in range(len(tones) - 1)):
                errors.append(
                    f"{name} ({mode}): surface tones must strictly decrease lowest>low>base>high>highest, got {[round(t, 1) for t in tones]}"
                )

        for fg_role, min_cr in (("ink", 4.5), ("muted", 4.5), ("outline", 3.0)):
            fg_rgb = _hex_to_rgb01(roles[fg_role][idx])
            for bg_role in surface_roles:
                bg_rgb = _hex_to_rgb01(roles[bg_role][idx])
                ratio = _contrast_ratio(fg_rgb, bg_rgb)
                if ratio < min_cr:
                    errors.append(
                        f"{name} ({mode}): {fg_role}({roles[fg_role][idx]}) on {bg_role}({roles[bg_role][idx]}) contrast {ratio:.2f}:1 < {min_cr:.1f}:1"
                    )

        pr = _contrast_ratio(_hex_to_rgb01(roles["on_pri"][idx]), _hex_to_rgb01(roles["primary"][idx]))
        if pr < 4.5:
            errors.append(
                f"{name} ({mode}): on_pri({roles['on_pri'][idx]}) on primary({roles['primary'][idx]}) contrast {pr:.2f}:1 < 4.5:1"
            )
    return errors


def palette_from_accent(accent_hex: str) -> dict[str, tuple[str, str]]:
    """Derive a strict M3 10-role Dark/Light palette with guaranteed WCAG contrast."""
    r, g, b = _hex_to_rgb01(accent_hex)
    h, _l, s = colorsys.rgb_to_hls(r, g, b)
    if s <= 0.04:
        return dict(BUILT_IN_PALETTES["material-mono"])

    surf_s = min(s * 0.40, 0.20)
    light_surf_s = surf_s * 0.70
    text_s = surf_s * 0.50
    pri_s = max(0.32, min(s, 0.68))

    d_surfs = (
        _tone_hex(4.0, h, surf_s),
        _tone_hex(10.0, h, surf_s),
        _tone_hex(12.0, h, surf_s),
        _tone_hex(17.0, h, surf_s),
        _tone_hex(22.0, h, surf_s),
    )
    l_surfs = (
        "#FFFFFFFF",
        _tone_hex(96.0, h, light_surf_s),
        _tone_hex(94.0, h, light_surf_s),
        _tone_hex(92.0, h, light_surf_s),
        _tone_hex(90.0, h, light_surf_s),
    )

    pri_dark = _tone_hex(82.0, h, pri_s)
    pri_light = _tone_hex(32.0, h, pri_s)
    return {
        "lowest":  (d_surfs[0], l_surfs[0]),
        "low":     (d_surfs[1], l_surfs[1]),
        "base":    (d_surfs[2], l_surfs[2]),
        "high":    (d_surfs[3], l_surfs[3]),
        "highest": (d_surfs[4], l_surfs[4]),
        "primary": (pri_dark, pri_light),
        "on_pri":  (_best_on_color(pri_dark, h, pri_s), _best_on_color(pri_light, h, pri_s)),
        "ink": (
            _clamp_fg_tone(h, text_s, 95.0, d_surfs, 4.5, +1),
            _clamp_fg_tone(h, text_s, 10.0, l_surfs, 4.5, -1),
        ),
        "muted": (
            _clamp_fg_tone(h, text_s, 70.0, d_surfs, 4.5, +1),
            _clamp_fg_tone(h, text_s, 36.0, l_surfs, 4.5, -1),
        ),
        "outline": (
            _clamp_fg_tone(h, text_s, 56.0, d_surfs, 3.0, +1),
            _clamp_fg_tone(h, text_s, 48.0, l_surfs, 3.0, -1),
        ),
    }


def resolve_palette(
    palette_arg: str | None = None,
    accent_arg: str | None = None,
    theme_cfg: dict[str, Any] | None = None,
) -> dict[str, tuple[str, str]]:
    """Resolve final 10-role Dark/Light palette from CLI flags and optional theme.json."""
    cfg = theme_cfg or {}
    raw_wp = cfg.get("widgetPalette")
    raw_accent = accent_arg or cfg.get("widgetAccent")

    if palette_arg:
        key = palette_arg.strip().lower()
        if key not in BUILT_IN_PALETTES:
            raise ValueError(f"Unknown palette '{palette_arg}'. Available: {sorted(BUILT_IN_PALETTES)}")
        base = dict(BUILT_IN_PALETTES[key])
    elif accent_arg:
        base = palette_from_accent(accent_arg)
    elif isinstance(raw_wp, str):
        key = raw_wp.strip().lower()
        if key not in BUILT_IN_PALETTES:
            raise ValueError(f"Unknown widgetPalette '{raw_wp}'. Available: {sorted(BUILT_IN_PALETTES)}")
        base = dict(BUILT_IN_PALETTES[key])
    elif isinstance(raw_wp, dict):
        base_name = str(raw_wp.get("base", "")).strip().lower()
        if base_name:
            if base_name not in BUILT_IN_PALETTES:
                raise ValueError(f"Unknown widgetPalette.base '{base_name}'")
            base = dict(BUILT_IN_PALETTES[base_name])
        elif raw_accent:
            base = palette_from_accent(str(raw_accent))
        else:
            base = dict(BUILT_IN_PALETTES["material-mono"])
    elif raw_accent:
        base = palette_from_accent(str(raw_accent))
    else:
        base = dict(BUILT_IN_PALETTES["material-mono"])

    if isinstance(raw_wp, dict):
        for role in PALETTE_ROLES:
            if role not in raw_wp:
                continue
            val = raw_wp[role]
            if isinstance(val, (list, tuple)) and len(val) == 2:
                base[role] = (_to_argb(val[0]), _to_argb(val[1]))
            elif isinstance(val, str):
                col = _to_argb(val)
                base[role] = (col, col)
            else:
                raise ValueError(f"widgetPalette.{role} must be '#HEX' or [darkHex, lightHex]")

    contrast_errors = audit_palette_contrast(base, name=palette_arg or str(raw_wp or raw_accent or "palette"))
    if contrast_errors:
        raise ValueError("Palette failed M3 tone/WCAG audit:\n  - " + "\n  - ".join(contrast_errors))
    return base


def sanitize_id_prefix(raw: str | None) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", str(raw or "").strip().lower()).strip("-")
    return cleaned or "mm"


ICON_PRESET_STATIC_MODE: dict[str, str | None] = {
    "plate-light": "light",
    "plate-dark": "dark",
    "surface": None,
    "tonal": None,
    "accent": None,
}


def resolve_widget_mode(
    theme_cfg: dict[str, Any] | None = None,
    *,
    mode_override: str | None = None,
    palette_arg: str | None = None,
    accent_arg: str | None = None,
) -> str:
    """Resolve single static widget polarity ('dark' or 'light'), defaulting to match the theme's icons."""
    cfg = theme_cfg or {}
    explicit = mode_override or cfg.get("widgetMode")
    if explicit is not None and str(explicit).strip():
        clean = str(explicit).strip().lower()
        if clean not in ("dark", "light"):
            raise ValueError(f"Unsupported widgetMode '{explicit}' (expected 'dark' or 'light')")
        return clean

    eff_palette_name = (
        palette_arg
        or (cfg.get("widgetPalette") if isinstance(cfg.get("widgetPalette"), str) else None)
        or cfg.get("iconPalette")
    )
    eff_accent = accent_arg or cfg.get("widgetAccent")
    if not eff_palette_name and not eff_accent:
        eff_palette_name = "material-mono"

    raw_preset = cfg.get("iconPreset")
    if raw_preset is None or not str(raw_preset).strip():
        eff_preset = (
            "plate-light"
            if str(eff_palette_name or "").strip().lower() == "material-mono" and not eff_accent
            else "surface"
        )
    else:
        eff_preset = str(raw_preset).strip().lower()

    forced = ICON_PRESET_STATIC_MODE.get(eff_preset)
    if forced in ("dark", "light"):
        return forced

    fallback = str(cfg.get("iconMode") or cfg.get("wallpaperMode") or "dark").strip().lower()
    if fallback not in ("dark", "light"):
        raise ValueError(f"Unsupported iconMode/wallpaperMode '{fallback}' (expected 'dark' or 'light')")
    return fallback


def audit_wallpaper_widget_contrast(
    roles: dict[str, tuple[str, str]],
    widget_mode: str,
    theme_cfg: dict[str, Any] | None = None,
) -> list[str]:
    """Warn when wallpaper base tone sits too close to the static widget card surface."""
    cfg = theme_cfg or {}
    wp_mode = str(cfg.get("wallpaperMode") or "dark").strip().lower()
    if wp_mode not in ("dark", "light"):
        return []
    wp_idx = 0 if wp_mode == "dark" else 1
    wg_idx = 0 if widget_mode == "dark" else 1
    wp_hex = roles["lowest"][wp_idx]
    card_hex = roles["low"][wg_idx]
    ratio = _contrast_ratio(_hex_to_rgb01(wp_hex), _hex_to_rgb01(card_hex))
    if ratio < 1.30:
        alt_wp = "dark" if widget_mode == "light" else "light"
        return [
            f"Low wallpaper-vs-widget contrast ({ratio:.2f}:1): wallpaper '{wp_mode}' ({wp_hex}) "
            f"vs static '{widget_mode}' widgets ({card_hex}). Consider wallpaperMode='{alt_wp}' "
            f"or explicit widgetMode='{alt_wp}'."
        ]
    return []


@dataclass(frozen=True)
class PaletteTheme:
    roles: dict[str, tuple[str, str]]
    author: str = "MTZ-Engine"
    id_prefix: str = "mm"
    mode: str = "dark"
    wallpaper_mode: str = "dark"
    palette_name: str | None = None

    @property
    def _idx(self) -> int:
        if self.mode not in ("dark", "light"):
            raise ValueError(f"Unsupported widget mode '{self.mode}' (expected 'dark' or 'light')")
        return 0 if self.mode == "dark" else 1

    @property
    def _contrast_idx(self) -> int:
        return 1 - self._idx

    @property
    def _wp_idx(self) -> int:
        if self.wallpaper_mode not in ("dark", "light"):
            raise ValueError(f"Unsupported wallpaper mode '{self.wallpaper_mode}' (expected 'dark' or 'light')")
        return 0 if self.wallpaper_mode == "dark" else 1

    def export_palette_metadata(self) -> dict[str, Any]:
        """Return active + opposite-polarity 10-role M3 palette metadata for Widget Studio."""
        return {
            "name": self.palette_name or self.id_prefix,
            "active": {r: self.roles[r][self._idx] for r in PALETTE_ROLES},
            "contrast": {r: self.roles[r][self._contrast_idx] for r in PALETTE_ROLES},
        }

    def pick(self, role: str) -> str:
        return self.roles[role][self._idx]

    def wp_pick(self, role: str) -> str:
        return self.roles[role][self._wp_idx]

    def dm(self, role: str) -> str:
        return self.pick(role)

    def toggle_fill(self, nc_key: str) -> str:
        return f"$if(nc({nc_key})=1, {self.pick('primary')}, {self.pick('high')})$"

    def toggle_fg(self, nc_key: str, active_role: str = "on_pri", idle_role: str = "ink") -> str:
        return f"$if(nc({nc_key})=1, {self.pick(active_role)}, {self.pick(idle_role)})$"

    def bi_color(self, active_role: str, idle_role: str) -> str:
        return f"$if(bi(charging)=1, {self.pick(active_role)}, {self.pick(idle_role)})$"

    def bauhaus_dot(self) -> str:
        role = "primary" if self.wp_pick("primary") != self.wp_pick("ink") else "outline"
        return self.wp_pick(role)


# ---------------------------------------------------------------------------
# Smooth Cubic-Bezier Expressive Shapes (Normalized inside [1, 199])
# ---------------------------------------------------------------------------
def _polar_cubic_path(lobes: int, amp: float, phase: float = 0.0, samples_per_lobe: int = 4) -> str:
    n = lobes * samples_per_lobe
    base = 100.0 - amp
    pts: list[tuple[float, float]] = []
    derivs: list[tuple[float, float]] = []

    def r_of(t: float) -> float:
        return base + amp * math.cos(lobes * (t - phase))

    def dr_of(t: float) -> float:
        return -amp * lobes * math.sin(lobes * (t - phase))

    for i in range(n):
        t = 2.0 * math.pi * i / n
        r = r_of(t)
        dr = dr_of(t)
        pts.append((r * math.cos(t), r * math.sin(t)))
        derivs.append((dr * math.cos(t) - r * math.sin(t), dr * math.sin(t) + r * math.cos(t)))

    dense_x, dense_y = [], []
    for k in range(720):
        t = 2.0 * math.pi * k / 720
        r = r_of(t)
        dense_x.append(r * math.cos(t))
        dense_y.append(r * math.sin(t))
    min_x, max_x = min(dense_x), max(dense_x)
    min_y, max_y = min(dense_y), max(dense_y)
    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)
    scale = 198.0 / max(max_x - min_x, max_y - min_y)

    dt = 2.0 * math.pi / n
    s_pts = [(100.0 + (px - cx) * scale, 100.0 + (py - cy) * scale) for px, py in pts]
    s_der = [(dx * scale * dt / 3.0, dy * scale * dt / 3.0) for dx, dy in derivs]

    cmds = [f"M {s_pts[0][0]:.2f} {s_pts[0][1]:.2f}"]
    for i in range(n):
        j = (i + 1) % n
        p0, d0 = s_pts[i], s_der[i]
        p1, d1 = s_pts[j], s_der[j]
        cmds.append(
            f"C {p0[0] + d0[0]:.2f} {p0[1] + d0[1]:.2f} "
            f"{p1[0] - d1[0]:.2f} {p1[1] - d1[1]:.2f} {p1[0]:.2f} {p1[1]:.2f}"
        )
    cmds.append("Z")
    return " ".join(cmds)


def _scallop_cookie_path(lobes: int = 12, outer: float = 96.0, notch_depth: float = 6.5) -> str:
    cx, cy = 100.0, 100.0
    r_base = outer - notch_depth
    step = 2.0 * math.pi / lobes
    pts = [
        (cx + r_base * math.cos(i * step - math.pi / 2.0),
         cy + r_base * math.sin(i * step - math.pi / 2.0))
        for i in range(lobes)
    ]
    cmds = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"]
    for i in range(lobes):
        a0 = i * step - math.pi / 2.0
        a1 = (i + 1) * step - math.pi / 2.0
        am = 0.5 * (a0 + a1)
        r_ctrl = outer + notch_depth * 0.48
        da = step * 0.24
        c1x = cx + r_ctrl * math.cos(am - da)
        c1y = cy + r_ctrl * math.sin(am - da)
        c2x = cx + r_ctrl * math.cos(am + da)
        c2y = cy + r_ctrl * math.sin(am + da)
        ex, ey = pts[(i + 1) % lobes]
        cmds.append(f"C {c1x:.2f} {c1y:.2f} {c2x:.2f} {c2y:.2f} {ex:.2f} {ey:.2f}")
    cmds.append("Z")
    return " ".join(cmds)


SCALLOP_12_PATH = _scallop_cookie_path(lobes=12, outer=96.0, notch_depth=6.5)
CLOVER_4_PATH = _polar_cubic_path(lobes=4, amp=13.5, phase=math.pi / 4.0, samples_per_lobe=4)
WAVY_DIVIDER_PATH = (
    "M 2 7 C 12 1 22 1 32 7 C 42 13 52 13 62 7 "
    "C 72 1 82 1 92 7 C 102 13 112 13 122 7 "
    "C 132 1 142 1 158 7"
)
WAVY_V_DIVIDER_PATH = (
    "M 10 4 "
    "C 17 10 17 17 10 23 "
    "C 3 29 3 36 10 42 "
    "C 17 48 17 55 10 61 "
    "C 3 67 3 74 10 80 "
    "C 17 86 17 93 10 99 "
    "C 3 105 3 112 10 118 "
    "C 17 124 17 131 10 137 "
    "C 3 143 3 150 10 156"
)


# ---------------------------------------------------------------------------
# Pure Uppercase M/L/C/A/Z Expressive Vector Digits (0-9) & Live Calendar Helpers
# ---------------------------------------------------------------------------
def _circle_subpath(cx: float, cy: float, r: float) -> str:
    return (
        f"M {cx - r:g} {cy:g} "
        f"A {r:g} {r:g} 0 1 0 {cx + r:g} {cy:g} "
        f"A {r:g} {r:g} 0 1 0 {cx - r:g} {cy:g} Z"
    )


def _mosaic_tile_path(kind: str, x0: float, y0: float, x1: float, y1: float) -> str:
    if kind == "NONE":
        return ""
    rx = (x1 - x0) * 0.5
    ry = (y1 - y0) * 0.5
    if kind == "SQ":
        return f"M {x0:g} {y0:g} L {x1:g} {y0:g} L {x1:g} {y1:g} L {x0:g} {y1:g} Z"
    if kind == "CIR":
        cy = (y0 + y1) * 0.5
        return (
            f"M {x0:g} {cy:g} "
            f"A {rx:g} {ry:g} 0 1 0 {x1:g} {cy:g} "
            f"A {rx:g} {ry:g} 0 1 0 {x0:g} {cy:g} Z"
        )
    if kind == "Q_TL":
        return f"M {x0:g} {y1:g} A {x1 - x0:g} {y1 - y0:g} 0 0 1 {x1:g} {y0:g} L {x1:g} {y1:g} Z"
    if kind == "Q_TR":
        return f"M {x0:g} {y0:g} A {x1 - x0:g} {y1 - y0:g} 0 0 1 {x1:g} {y1:g} L {x0:g} {y1:g} Z"
    if kind == "Q_BL":
        return f"M {x1:g} {y1:g} A {x1 - x0:g} {y1 - y0:g} 0 0 1 {x0:g} {y0:g} L {x1:g} {y0:g} Z"
    if kind == "Q_BR":
        return f"M {x1:g} {y0:g} A {x1 - x0:g} {y1 - y0:g} 0 0 1 {x0:g} {y1:g} L {x0:g} {y0:g} Z"
    if kind == "BAR_C":
        return f"M {x0 + 16:g} {y0 + 12:g} L {x1:g} {y0 + 12:g} L {x1:g} {y1 - 12:g} L {x0 + 16:g} {y1 - 12:g} Z"
    if kind == "WAIST":
        return f"M {x0:g} {y0:g} L {x1:g} {y0:g} C {x1 - 14:g} {y0 + 16:g} {x1 - 14:g} {y1 - 16:g} {x1:g} {y1:g} L {x0:g} {y1:g} Z"
    raise ValueError(f"Unknown mosaic tile kind '{kind}'")


def _build_mosaic_digits() -> dict[int, str]:
    cols = ((0.0, 48.0), (52.0, 100.0))
    rows = ((0.0, 48.0), (51.0, 99.0), (102.0, 150.0))
    spec: dict[int, tuple[str, ...]] = {
        0: ("Q_TL", "Q_TR", "SQ", "SQ", "Q_BL", "Q_BR"),
        1: ("CIR", "SQ", "NONE", "SQ", "NONE", "SQ"),
        2: ("CIR", "Q_TR", "NONE", "Q_BR", "SQ", "SQ"),
        3: ("CIR", "Q_TR", "BAR_C", "WAIST", "CIR", "Q_BR"),
        4: ("SQ", "SQ", "Q_BL", "SQ", "NONE", "SQ"),
        5: ("SQ", "SQ", "Q_BL", "Q_TR", "CIR", "Q_BR"),
        6: ("Q_TL", "CIR", "SQ", "Q_TR", "Q_BL", "Q_BR"),
        7: ("SQ", "SQ", "NONE", "Q_BR", "NONE", "SQ"),
        8: ("Q_TL", "Q_TR", "CIR", "CIR", "Q_BL", "Q_BR"),
        9: ("Q_TL", "Q_TR", "Q_BL", "SQ", "CIR", "Q_BR"),
    }
    out: dict[int, str] = {}
    for d, tiles in spec.items():
        parts = []
        for idx, kind in enumerate(tiles):
            r, c = divmod(idx, 2)
            p_str = _mosaic_tile_path(kind, cols[c][0], rows[r][0], cols[c][1], rows[r][1])
            if p_str:
                parts.append(p_str)
        out[d] = " ".join(parts)
    return out


MOSAIC_DIGITS: dict[int, str] = _build_mosaic_digits()

BAUHAUS_DIGITS: dict[int, tuple[str, str]] = {
    0: (
        "M 50 0 A 50 50 0 0 1 100 50 L 100 100 A 50 50 0 0 1 0 100 L 0 50 A 50 50 0 0 1 50 0 Z",
        _circle_subpath(50, 75, 22),
    ),
    1: (
        "M 50 0 L 100 0 L 100 150 L 50 150 Z",
        _circle_subpath(25, 25, 25),
    ),
    2: (
        "M 50 0 A 50 50 0 0 1 50 100 L 100 100 L 100 150 L 0 150 L 0 100 A 50 50 0 0 1 50 50 Z",
        _circle_subpath(25, 25, 25),
    ),
    3: (
        "M 0 0 L 56 0 A 44 37.5 0 0 1 56 75 A 44 37.5 0 0 1 56 150 L 0 150 "
        "L 0 120 L 52 120 L 52 88 L 22 88 L 22 62 L 52 62 L 52 30 L 0 30 Z",
        f"{_circle_subpath(19, 46, 15)} {_circle_subpath(19, 104, 15)}",
    ),
    4: (
        "M 56 0 L 96 0 L 96 72 L 100 72 L 100 106 L 96 106 L 96 150 L 56 150 "
        "L 56 106 L 0 106 L 0 72 L 56 0 Z "
        "M 56 34 L 26 72 L 56 72 Z",
        _circle_subpath(25, 128, 22),
    ),
    5: (
        "M 0 0 L 100 0 L 100 50 L 50 50 A 50 50 0 0 1 50 150 L 50 100 L 0 100 Z",
        _circle_subpath(25, 125, 25),
    ),
    6: (
        "M 50 0 A 50 50 0 0 0 0 50 L 0 100 A 50 50 0 0 0 50 150 A 50 50 0 0 0 100 100 A 50 50 0 0 0 50 50 Z",
        _circle_subpath(75, 25, 25),
    ),
    7: (
        "M 0 0 L 100 0 L 100 150 L 50 150 L 50 50 L 0 50 Z",
        _circle_subpath(25, 75, 25),
    ),
    8: (
        "M 50 0 A 50 37.5 0 0 1 50 75 A 50 37.5 0 0 1 50 150 A 50 37.5 0 0 1 50 75 A 50 37.5 0 0 1 50 0 Z",
        f"{_circle_subpath(50, 37.5, 17)} {_circle_subpath(50, 112.5, 17)}",
    ),
    9: (
        "M 50 150 A 50 50 0 0 0 100 100 L 100 50 A 50 50 0 0 0 50 0 A 50 50 0 0 0 0 50 A 50 50 0 0 0 50 100 Z",
        _circle_subpath(25, 125, 25),
    ),
}

# Reverse-contrast editorial art-deco display digits (viewport 100x160, fillType="evenOdd").
# Heavy horizontal tops/bottoms/slabs (~34-40u) with crisp >= 7u vertical walls so stems stay sharp.
EDITORIAL_DIGITS: dict[int, str] = {
    0: (
        "M 50 0 C 86 0 100 32 100 80 C 100 128 86 160 50 160 "
        "C 14 160 0 128 0 80 C 0 32 14 0 50 0 Z "
        "M 50 38 C 78 38 93 52 93 80 C 93 108 78 122 50 122 "
        "C 22 122 7 108 7 80 C 7 52 22 38 50 38 Z"
    ),
    1: (
        "M 56 0 L 56 122 L 90 122 L 90 160 L 10 160 L 10 122 "
        "L 47 122 L 47 40 L 14 54 L 14 16 L 56 0 Z"
    ),
    2: (
        "M 6 60 C 6 24 24 0 54 0 C 82 0 96 20 96 48 "
        "C 96 76 80 96 48 118 L 42 122 L 98 122 L 98 160 "
        "L 4 160 L 4 128 C 46 104 88 78 88 52 "
        "C 88 40 76 36 52 36 C 28 36 14 44 14 60 L 6 60 Z"
    ),
    3: (
        "M 8 56 C 8 22 26 0 54 0 C 80 0 95 16 95 42 "
        "C 95 60 84 72 64 78 L 64 81 C 86 87 96 101 96 120 "
        "C 96 145 80 160 52 160 C 24 160 6 138 6 102 L 14 102 "
        "C 14 118 28 126 52 126 C 74 126 88 122 88 112 "
        "C 88 102 74 96 44 96 L 34 96 L 34 62 L 44 62 "
        "C 74 62 87 56 87 46 C 87 38 74 34 54 34 "
        "C 30 34 16 42 16 56 L 8 56 Z"
    ),
    4: (
        "M 68 0 L 76 0 L 76 92 L 96 92 L 96 128 L 76 128 "
        "L 76 160 L 68 160 L 68 128 L 4 128 L 4 92 L 68 0 Z "
        "M 68 20 L 20 92 L 68 92 L 68 20 Z"
    ),
    5: (
        "M 10 0 L 92 0 L 92 38 L 18 38 L 18 62 C 28 56 40 54 52 54 "
        "C 82 54 96 74 96 108 C 96 140 80 160 48 160 "
        "C 20 160 6 140 6 112 L 14 112 C 14 124 28 128 48 128 "
        "C 74 128 88 120 88 106 C 88 92 74 86 48 86 "
        "C 34 86 20 88 10 92 L 10 0 Z"
    ),
    6: (
        "M 88 38 C 78 36 68 34 56 34 C 28 34 10 52 8 82 "
        "C 18 66 34 58 54 58 C 82 58 98 78 98 110 "
        "C 98 140 82 160 50 160 C 18 160 2 138 2 90 "
        "C 2 34 20 0 58 0 C 70 0 80 2 88 6 L 88 38 Z "
        "M 50 92 C 76 92 90 98 90 110 C 90 122 76 128 50 128 "
        "C 24 128 10 122 10 110 C 10 98 24 92 50 92 Z"
    ),
    7: (
        "M 4 0 L 96 0 L 96 38 L 48 160 L 18 160 L 66 38 L 4 38 L 4 0 Z"
    ),
    8: (
        "M 50 0 C 80 0 96 18 96 44 C 96 62 86 74 70 79 C 86 84 98 97 98 116 "
        "C 98 142 82 160 50 160 C 18 160 2 142 2 116 "
        "C 2 97 14 84 30 79 C 14 74 4 62 4 44 C 4 18 20 0 50 0 Z "
        "M 50 32 C 74 32 88 38 88 49 C 88 60 74 66 50 66 "
        "C 26 66 12 60 12 49 C 12 38 26 32 50 32 Z "
        "M 50 92 C 76 92 90 98 90 110 C 90 122 76 128 50 128 "
        "C 24 128 10 122 10 110 C 10 98 24 92 50 92 Z"
    ),
    9: (
        "M 12 122 C 22 124 32 126 44 126 C 72 126 90 108 92 78 "
        "C 82 94 66 102 46 102 C 18 102 2 82 2 50 "
        "C 2 20 18 0 50 0 C 82 0 98 22 98 70 "
        "C 98 126 80 160 42 160 C 30 160 20 158 12 154 L 12 122 Z "
        "M 50 32 C 76 32 90 38 90 50 C 90 62 76 68 50 68 "
        "C 24 68 10 62 10 50 C 10 38 24 32 50 32 Z"
    ),
}

FIRST_DOW_EXPR = "(((({{date:u}}%7)-({{day_num}}-1))%7+7)%7)"
DIM_EXPR = (
    "if({{month_num}}=2&&(({{year}}%4=0&&{{year}}%100!=0)||{{year}}%400=0),29,"
    "{{month_num}}=2,28,"
    "{{month_num}}=4||{{month_num}}=6||{{month_num}}=9||{{month_num}}=11,30,31)"
)
PREV_DIM_EXPR = (
    "if({{month_num}}=3&&(({{year}}%4=0&&{{year}}%100!=0)||{{year}}%400=0),29,"
    "{{month_num}}=3,28,"
    "{{month_num}}=5||{{month_num}}=7||{{month_num}}=10||{{month_num}}=12,30,31)"
)


def build_month_grid_layers(
    p: PaletteTheme,
    gx: float,
    gy: float,
    gw: float,
    gh: float,
    font_size: float,
    pill_size: float,
    pill_r: float,
) -> list[dict[str, Any]]:
    """Build 100% live mathematical 6x7 Gregorian monthly calendar grid layers."""
    layers: list[dict[str, Any]] = []
    dm_ink = p.pick("ink")
    dm_mut = p.pick("muted")
    dm_onp = p.pick("on_pri")

    col_w = gw / 7.0
    hdr_fs = 9.5
    hdr_h = 16.0
    row_h = (gh - hdr_h - 4.0) / 6.0
    wd_labels = ("S", "M", "T", "W", "T", "F", "S")
    for col, lbl in enumerate(wd_labels):
        cx = round(gx + col * col_w, 2)
        wd_col = f"$if(({{{{date:u}}}}%7)={col},{dm_ink},{dm_mut})$"
        layers.append(
            text_layer(
                p, cx, round(gy, 2), round(col_w, 2), hdr_h, lbl,
                hdr_fs, "bold", wd_col, align="center", valign="center",
            )
        )

    day_y0 = gy + hdr_h + 4.0
    for i in range(42):
        row, col = divmod(i, 7)
        cell_x = gx + col * col_w
        cell_y = day_y0 + row * row_h
        cell_expr = f"({i + 1}-{FIRST_DOW_EXPR})"
        px = round(cell_x + (col_w - pill_size) * 0.5, 2)
        py = round(cell_y + (row_h - pill_size) * 0.5, 2)
        layers.append(
            shape_rect(
                px, py, pill_size, pill_size, pill_r, p.dm("primary"),
                visible_when=f"$if({cell_expr}={{{{day_num}}}},1,0)$",
            )
        )
        if i < 6:
            vis = f"$if({cell_expr}>=1,1,0)$"
        elif i < 28:
            vis = None
        else:
            vis = f"$if({cell_expr}<={DIM_EXPR},1,0)$"
        col_expr = (
            f"$if({cell_expr}={{{{day_num}}}},{dm_onp},"
            f"{cell_expr}<{{{{day_num}}}},{dm_ink},{dm_mut})$"
        )
        layers.append(
            text_layer(
                p, round(cell_x, 2), round(cell_y, 2), round(col_w, 2), round(row_h, 2),
                f"${cell_expr}$", font_size, "semibold", col_expr,
                align="center", valign="center", visible_when=vis,
            )
        )
    return layers


def build_digit_slot_layers(
    slots: list[tuple[float, str, range]],
    y: float,
    w: float,
    h: float,
    vp_w: float,
    vp_h: float,
    digit_paths: dict[int, Any],
    fill_color: str,
    dot_color: str | None = None,
    fill_type: str | None = None,
) -> list[dict[str, Any]]:
    """Emit visibleWhen-gated PathLayer stacks for live clock digits (hour_d1..min_d2)."""
    layers: list[dict[str, Any]] = []
    for x, tok, rng in slots:
        for d in rng:
            vis = f"$if({{{{{tok}}}}}={d},1,0)$"
            val = digit_paths[d]
            if dot_color is not None:
                body_d, dot_d = val
                body_entry: dict[str, Any] = {
                    "type": "path", "x": x, "y": y, "width": w, "height": h,
                    "viewportWidth": vp_w, "viewportHeight": vp_h,
                    "pathData": body_d, "fillColor": fill_color, "visibleWhen": vis,
                }
                if fill_type:
                    body_entry["fillType"] = fill_type
                layers.append(body_entry)
                layers.append({
                    "type": "path", "x": x, "y": y, "width": w, "height": h,
                    "viewportWidth": vp_w, "viewportHeight": vp_h,
                    "pathData": dot_d, "fillColor": dot_color, "visibleWhen": vis,
                })
            else:
                entry: dict[str, Any] = {
                    "type": "path", "x": x, "y": y, "width": w, "height": h,
                    "viewportWidth": vp_w, "viewportHeight": vp_h,
                    "pathData": val, "fillColor": fill_color, "visibleWhen": vis,
                }
                if fill_type:
                    entry["fillType"] = fill_type
                layers.append(entry)
    return layers

# ---------------------------------------------------------------------------
# Crisp Monochrome 24x24 Vector Icon Library
# ---------------------------------------------------------------------------
ICON_PATHS = {
    "clock": (
        "M 12 2 A 10 10 0 1 0 12 22 A 10 10 0 1 0 12 2 Z "
        "M 12 7 L 12 12 L 15.8 14.2"
    ),
    "alarm": (
        "M 12 5 A 8 8 0 1 0 12 21 A 8 8 0 1 0 12 5 Z "
        "M 12 9 L 12 13 L 14.8 14.8 M 4.2 5.8 L 7.4 3.2 M 19.8 5.8 L 16.6 3.2"
    ),
    "search": (
        "M 10.5 4 A 6.5 6.5 0 1 0 10.5 17 A 6.5 6.5 0 1 0 10.5 4 Z "
        "M 15.4 15.4 L 20.5 20.5"
    ),
    "sparkle": (
        "M 12 2 C 12.7 7.6 16.4 11.3 22 12 C 16.4 12.7 12.7 16.4 12 22 "
        "C 11.3 16.4 7.6 12.7 2 12 C 7.6 11.3 11.3 7.6 12 2 Z"
    ),
    "camera": (
        "M 4 8 C 4 6.9 4.9 6 6 6 L 8.2 6 L 9.5 4 L 14.5 4 L 15.8 6 L 18 6 "
        "C 19.1 6 20 6.9 20 8 L 20 18 C 20 19.1 19.1 20 18 20 L 6 20 "
        "C 4.9 20 4 19.1 4 18 Z "
        "M 12 9.5 A 3.5 3.5 0 1 0 12 16.5 A 3.5 3.5 0 1 0 12 9.5 Z"
    ),
    "wifi": (
        "M 2.8 9.2 C 8.0 4.5 16.0 4.5 21.2 9.2 "
        "M 6.0 12.8 C 9.4 9.7 14.6 9.7 18.0 12.8 "
        "M 9.3 16.3 C 10.8 14.9 13.2 14.9 14.7 16.3"
    ),
    "wifi_dot": "M 12 18.2 A 1.35 1.35 0 1 0 12 20.9 A 1.35 1.35 0 1 0 12 18.2 Z",
    "bluetooth": (
        "M 12 3 L 17.5 7.8 L 7.2 16.5 M 12 3 L 12 21 L 17.5 16.2 L 7.2 7.5"
    ),
    "data": (
        "M 8 19 L 8 6 M 4.8 9.2 L 8 6 L 11.2 9.2 "
        "M 16 5 L 16 18 M 12.8 14.8 L 16 18 L 19.2 14.8"
    ),
    "flashlight": (
        "M 7 3 L 17 3 L 17 6.5 L 14.5 10 L 14.5 20.5 C 14.5 21.1 14 21.5 13.5 21.5 "
        "L 10.5 21.5 C 10 21.5 9.5 21.1 9.5 20.5 L 9.5 10 L 7 6.5 Z "
        "M 7 6.5 L 17 6.5 M 12 12.8 L 12 14.8"
    ),
    "dnd": (
        "M 12 2 A 10 10 0 1 0 12 22 A 10 10 0 1 0 12 2 Z M 7.2 12 L 16.8 12"
    ),
    "dark_mode": (
        "M 19.6 14.8 A 8.4 8.4 0 0 1 9.2 4.4 A 8.6 8.6 0 1 0 19.6 14.8 Z"
    ),
    "bell": (
        "M 18 10 A 6 6 0 0 0 6 10 L 6 15.5 L 4 17.5 L 20 17.5 L 18 15.5 Z "
        "M 9.8 20.2 A 2.4 2.4 0 0 0 14.2 20.2"
    ),
    "minus": "M 5 12 L 19 12",
    "plus": "M 12 5 L 12 19 M 5 12 L 19 12",
    "refresh": (
        "M 19.2 12.6 A 7.2 7.2 0 1 1 16.9 6.6 M 16.9 3.6 L 16.9 6.8 L 13.7 6.8"
    ),
    "bolt": "M 13.5 2 L 4.5 13.5 L 11.2 13.5 L 10.2 22 L 19.5 10.5 L 12.8 10.5 Z",
    "battery_idle": (
        "M 9 5 L 15 5 C 16.1 5 17 5.9 17 7 L 17 19.5 C 17 20.6 16.1 21.5 15 21.5 "
        "L 9 21.5 C 7.9 21.5 7 20.6 7 19.5 L 7 7 C 7 5.9 7.9 5 9 5 Z "
        "M 10 2.5 L 14 2.5 M 9.5 14 L 14.5 14 M 9.5 17.5 L 14.5 17.5"
    ),
    "calendar": (
        "M 5 5.5 L 19 5.5 C 20.1 5.5 21 6.4 21 7.5 L 21 19 C 21 20.1 20.1 21 19 21 "
        "L 5 21 C 3.9 21 3 20.1 3 19 L 3 7.5 C 3 6.4 3.9 5.5 5 5.5 Z "
        "M 3 10.2 L 21 10.2 M 8 3 L 8 6.5 M 16 3 L 16 6.5"
    ),
    "sun": (
        "M 12 7.5 A 4.5 4.5 0 1 0 12 16.5 A 4.5 4.5 0 1 0 12 7.5 Z "
        "M 12 2.2 L 12 4.3 M 12 19.7 L 12 21.8 M 2.2 12 L 4.3 12 M 19.7 12 L 21.8 12 "
        "M 5.1 5.1 L 6.6 6.6 M 17.4 17.4 L 18.9 18.9 M 18.9 5.1 L 17.4 6.6 M 6.6 17.4 L 5.1 18.9"
    ),
    "partly_cloudy": (
        "M 12.6 8.3 A 3.4 3.4 0 0 1 18.3 10.8 "
        "M 15.8 2.4 L 15.8 3.9 M 20.6 7.4 L 22.0 7.4 M 19.2 3.9 L 20.2 2.9 "
        "M 6.0 19.2 L 15.6 19.2 C 17.6 19.2 19.2 17.6 19.2 15.6 C 19.2 13.7 17.8 12.2 15.9 12.0 "
        "C 15.3 9.3 12.8 7.6 10.0 7.9 C 7.3 8.2 5.2 10.3 4.9 12.9 "
        "C 3.3 13.4 2.2 14.8 2.2 16.4 C 2.2 18.0 4.0 19.2 6.0 19.2 Z"
    ),
    "cloud": (
        "M 6.8 18.2 L 17.5 18.2 C 19.7 18.2 21.4 16.5 21.4 14.4 C 21.4 12.4 19.9 10.8 17.9 10.6 "
        "C 17.2 7.4 14.3 5.2 11.0 5.5 C 8.0 5.8 5.7 8.1 5.4 11.0 "
        "C 3.8 11.5 2.6 13.0 2.6 14.8 C 2.6 16.7 4.5 18.2 6.8 18.2 Z"
    ),
    "rain": (
        "M 6.8 14.6 L 17.5 14.6 C 19.6 14.6 21.2 13.0 21.2 11.0 C 21.2 9.1 19.8 7.5 17.9 7.3 "
        "C 17.2 4.4 14.5 2.5 11.3 2.8 C 8.4 3.1 6.2 5.3 5.9 8.0 "
        "C 4.2 8.4 2.8 9.9 2.8 11.6 C 2.8 13.3 4.6 14.6 6.8 14.6 Z "
        "M 8.2 17.4 L 6.8 20.6 M 12.6 17.4 L 11.2 20.6 M 17.0 17.4 L 15.6 20.6"
    ),
    "snow": (
        "M 6.8 14.6 L 17.5 14.6 C 19.6 14.6 21.2 13.0 21.2 11.0 C 21.2 9.1 19.8 7.5 17.9 7.3 "
        "C 17.2 4.4 14.5 2.5 11.3 2.8 C 8.4 3.1 6.2 5.3 5.9 8.0 "
        "C 4.2 8.4 2.8 9.9 2.8 11.6 C 2.8 13.3 4.6 14.6 6.8 14.6 Z "
        "M 8.2 18.4 A 0.9 0.9 0 1 0 8.2 20.2 A 0.9 0.9 0 1 0 8.2 18.4 Z "
        "M 12.4 19.2 A 0.9 0.9 0 1 0 12.4 21.0 A 0.9 0.9 0 1 0 12.4 19.2 Z "
        "M 16.6 18.4 A 0.9 0.9 0 1 0 16.6 20.2 A 0.9 0.9 0 1 0 16.6 18.4 Z"
    ),
    "music": "M 10 17.5 L 10 6.2 L 19 4 L 19 15.3 M 10 10 L 19 7.8",
    "music_head1": "M 7.2 15.1 A 2.8 2.4 0 1 0 7.2 19.9 A 2.8 2.4 0 1 0 7.2 15.1 Z",
    "music_head2": "M 16.2 12.9 A 2.8 2.4 0 1 0 16.2 17.7 A 2.8 2.4 0 1 0 16.2 12.9 Z",
    "play": "M 7.5 4.8 L 19.5 12 L 7.5 19.2 Z",
    "pause": (
        "M 6.5 4.5 L 10 4.5 C 10.6 4.5 11 4.9 11 5.5 L 11 18.5 C 11 19.1 10.6 19.5 10 19.5 "
        "L 6.5 19.5 C 5.9 19.5 5.5 19.1 5.5 18.5 L 5.5 5.5 C 5.5 4.9 5.9 4.5 6.5 4.5 Z "
        "M 14 4.5 L 17.5 4.5 C 18.1 4.5 18.5 4.9 18.5 5.5 L 18.5 18.5 C 18.5 19.1 18.1 19.5 17.5 19.5 "
        "L 14 19.5 C 13.4 19.5 13 19.1 13 18.5 L 13 5.5 C 13 4.9 13.4 4.5 14 4.5 Z"
    ),
    "prev": "M 6 5.5 L 8.2 5.5 L 8.2 18.5 L 6 18.5 Z M 18.5 5.8 L 9.8 12 L 18.5 18.2 Z",
    "next": "M 15.8 5.5 L 18 5.5 L 18 18.5 L 15.8 18.5 Z M 5.5 5.8 L 14.2 12 L 5.5 18.2 Z",
    "vibrate": (
        "M 8 5 L 16 5 C 17.1 5 18 5.9 18 7 L 18 17 C 18 18.1 17.1 19 16 19 "
        "L 8 19 C 6.9 19 6 18.1 6 17 L 6 7 C 6 5.9 6.9 5 8 5 Z "
        "M 3 8 L 3 16 M 21 8 L 21 16"
    ),
    "bell_off": (
        "M 18 10 A 6 6 0 0 0 6 10 L 6 15.5 L 4 17.5 L 20 17.5 L 18 15.5 Z "
        "M 9.8 20.2 A 2.4 2.4 0 0 0 14.2 20.2 M 4 4 L 20 20"
    ),
    "chip": (
        "M 7 7 L 17 7 L 17 17 L 7 17 Z "
        "M 10 10 L 14 10 L 14 14 L 10 14 Z "
        "M 9.5 3 L 9.5 7 M 14.5 3 L 14.5 7 M 9.5 17 L 9.5 21 M 14.5 17 L 14.5 21 "
        "M 3 9.5 L 7 9.5 M 3 14.5 L 7 14.5 M 17 9.5 L 21 9.5 M 17 14.5 L 21 14.5"
    ),
    "storage": (
        "M 4 5.5 C 4 4.7 4.7 4 5.5 4 L 18.5 4 C 19.3 4 20 4.7 20 5.5 "
        "L 20 18.5 C 20 19.3 19.3 20 18.5 20 L 5.5 20 C 4.7 20 4 19.3 4 18.5 Z "
        "M 4 12 L 20 12 M 8 8 L 10 8 M 8 16 L 10 16"
    ),
    "earbuds": (
        "M 7.5 4 C 5.6 4 4 5.6 4 7.5 C 4 9.1 5.1 10.4 6.5 10.8 L 6.5 18.5 "
        "C 6.5 19.3 7.2 20 8 20 C 8.8 20 9.5 19.3 9.5 18.5 L 9.5 7.5 "
        "C 9.5 5.6 8.6 4 7.5 4 Z "
        "M 16.5 4 C 18.4 4 20 5.6 20 7.5 C 20 9.1 18.9 10.4 17.5 10.8 L 17.5 18.5 "
        "C 17.5 19.3 16.8 20 16 20 C 15.2 20 14.5 19.3 14.5 18.5 L 14.5 7.5 "
        "C 14.5 5.6 15.4 4 16.5 4 Z"
    ),
    "sunrise": (
        "M 3 18.5 L 21 18.5 M 7.5 18.5 A 4.5 4.5 0 0 1 16.5 18.5 "
        "M 12 3.5 L 12 10.5 M 8.5 7 L 12 3.5 L 15.5 7 "
        "M 4.2 12.2 L 5.6 13.6 M 19.8 12.2 L 18.4 13.6"
    ),
    "sunset": (
        "M 3 18.5 L 21 18.5 M 7.5 18.5 A 4.5 4.5 0 0 1 16.5 18.5 "
        "M 12 3.5 L 12 10.5 M 8.5 7 L 12 10.5 L 15.5 7 "
        "M 4.2 12.2 L 5.6 13.6 M 19.8 12.2 L 18.4 13.6"
    ),
    "wind": (
        "M 3 8.5 L 14.5 8.5 C 16.4 8.5 17.8 7.2 17.8 5.6 C 17.8 4.1 16.6 3 15.1 3 "
        "C 13.8 3 12.8 3.9 12.6 5.1 "
        "M 3 12.5 L 18 12.5 C 19.7 12.5 21 13.8 21 15.5 C 21 17.1 19.7 18.5 18 18.5 "
        "C 16.5 18.5 15.3 17.4 15.1 16 M 3 16.5 L 11 16.5"
    ),
    "droplet": (
        "M 12 3 C 12 3 5.5 10.2 5.5 14.5 C 5.5 18.1 8.4 21 12 21 "
        "C 15.6 21 18.5 18.1 18.5 14.5 C 18.5 10.2 12 3 12 3 Z"
    ),
    "note": (
        "M 6 3.5 L 15 3.5 L 19 7.5 L 19 19 C 19 19.8 18.3 20.5 17.5 20.5 "
        "L 6 20.5 C 5.2 20.5 4.5 19.8 4.5 19 L 4.5 5 C 4.5 4.2 5.2 3.5 6 3.5 Z "
        "M 8 11 L 16 11 M 8 15 L 13.5 15"
    ),
    "translate": (
        "M 4 6.5 L 13 6.5 M 8.5 4 L 8.5 6.5 "
        "M 11.2 6.5 C 10.6 10.5 8.1 13.2 4.5 15 "
        "M 6.5 9.8 C 7.9 11.9 9.8 13.5 12 14.4 "
        "M 13 20 L 16.5 10 L 20 20 M 14.2 17 L 18.8 17"
    ),
    "power_save": (
        "M 19.5 4.5 C 12.5 4.5 6.5 7.5 5 14.5 C 4.5 16.8 6 19 8.2 19.2 "
        "C 15 19.8 19.5 13 19.5 4.5 Z M 5 19.5 L 12.5 12"
    ),
    "rotate": (
        "M 6.5 12 A 5.5 5.5 0 0 1 16.5 8.8 M 17.5 12 A 5.5 5.5 0 0 1 7.5 15.2 "
        "M 16.8 5.2 L 16.8 9 L 13 9 M 7.2 18.8 L 7.2 15 L 11 15"
    ),
    "nfc": (
        "M 7.5 5.5 L 16.5 5.5 C 17.6 5.5 18.5 6.4 18.5 7.5 L 18.5 16.5 "
        "C 18.5 17.6 17.6 18.5 16.5 18.5 L 7.5 18.5 C 6.4 18.5 5.5 17.6 5.5 16.5 "
        "L 5.5 7.5 C 5.5 6.4 6.4 5.5 7.5 5.5 Z "
        "M 9.2 15.2 L 9.2 8.8 L 14.8 15.2 L 14.8 8.8"
    ),
    "location": (
        "M 12 21 C 12 21 6 15.2 6 10 A 6 6 0 1 1 18 10 C 18 15.2 12 21 12 21 Z "
        "M 12 7.5 A 2.5 2.5 0 1 0 12 12.5 A 2.5 2.5 0 1 0 12 7.5 Z"
    ),
    "airplane": (
        "M 21 16 L 21 14 L 13.5 9.5 L 13.5 4.2 C 13.5 3.3 12.8 2.6 12 2.6 "
        "C 11.2 2.6 10.5 3.3 10.5 4.2 L 10.5 9.5 L 3 14 L 3 16 "
        "L 10.5 13.6 L 10.5 18.5 L 8.2 20 L 8.2 21.4 L 12 20.2 "
        "L 15.8 21.4 L 15.8 20 L 13.5 18.5 L 13.5 13.6 Z"
    ),
}


def _mk_weather_group(
    x: float, y: float, size: float, color: str, sw: float, conds: tuple[str, str, str, str, str]
) -> list[dict[str, Any]]:
    names = ("sun", "partly_cloudy", "cloud", "rain", "snow")
    return [
        {
            "type": "path",
            "x": x,
            "y": y,
            "width": size,
            "height": size,
            "viewportWidth": 24,
            "viewportHeight": 24,
            "pathData": ICON_PATHS[n],
            "strokeColor": color,
            "strokeWidth": sw,
            "strokeCap": "round",
            "visibleWhen": vis,
        }
        for n, vis in zip(names, conds)
    ]


def weather_icon_layers(x: float, y: float, size: float, color: str, stroke_w: float = 2.0) -> list[dict[str, Any]]:
    return _mk_weather_group(
        x, y, size, color, stroke_w, (
            '$if(wi(cond)="Clear" || wi(cond)="Mostly Clear", 1, 0)$',
            '$if(wi(cond)="Partly Cloudy", 1, 0)$',
            '$if(wi(cond)="Overcast" || wi(cond)="Foggy" || wi(cond)="—" || wi(cond)="", 1, 0)$',
            '$if(wi(cond)="Drizzle" || wi(cond)="Rain" || wi(cond)="Showers" || wi(cond)="Thunderstorm", 1, 0)$',
            '$if(wi(cond)="Snow" || wi(cond)="Snow Showers", 1, 0)$',
        )
    )


def hourly_icon_layers(idx1: int, x: float, y: float, size: float, color: str, stroke_w: float = 1.9) -> list[dict[str, Any]]:
    tok = f'"{{{{weather_hr{idx1}_icon}}}}"'
    return _mk_weather_group(
        x, y, size, color, stroke_w, (
            f'$if({tok}="☀" || {tok}="🌤", 1, 0)$',
            f'$if({tok}="⛅", 1, 0)$',
            f'$if({tok}="☁" || {tok}="🌫" || {tok}="—" || {tok}="", 1, 0)$',
            f'$if({tok}="🌦" || {tok}="🌧" || {tok}="⛈", 1, 0)$',
            f'$if({tok}="❄" || {tok}="🌨", 1, 0)$',
        )
    )


def daily_icon_layers(idx0: int, x: float, y: float, size: float, color: str, stroke_w: float = 1.9) -> list[dict[str, Any]]:
    fn = f"wf(cond, {idx0})"
    return _mk_weather_group(
        x, y, size, color, stroke_w, (
            f'$if({fn}="Clear" || {fn}="Mostly Clear", 1, 0)$',
            f'$if({fn}="Partly Cloudy", 1, 0)$',
            f'$if({fn}="Overcast" || {fn}="Foggy" || {fn}="—" || {fn}="", 1, 0)$',
            f'$if({fn}="Drizzle" || {fn}="Rain" || {fn}="Showers" || {fn}="Thunderstorm", 1, 0)$',
            f'$if({fn}="Snow" || {fn}="Snow Showers", 1, 0)$',
        )
    )


# ---------------------------------------------------------------------------
# Layer Builders
# ---------------------------------------------------------------------------
def shape_rect(x: float, y: float, w: float, h: float, r: float, fill: str, visible_when: str | None = None) -> dict[str, Any]:
    d: dict[str, Any] = {
        "type": "shape", "shape": "rect", "x": x, "y": y, "width": w, "height": h,
        "cornerRadius": r, "fillColor": fill,
    }
    if visible_when:
        d["visibleWhen"] = visible_when
    return d


def shape_circle(
    x: float, y: float, diam: float, fill: str, visible_when: str | None = None, mask_mode: str | None = None
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "type": "shape", "shape": "circle", "x": x, "y": y, "width": diam, "height": diam,
    }
    if mask_mode:
        d["maskMode"] = mask_mode
    else:
        d["fillColor"] = fill
    if visible_when:
        d["visibleWhen"] = visible_when
    return d


def shape_bar(x: float, y: float, w: float, h: float, r: float, fill: str, track: str, token: str) -> dict[str, Any]:
    return {
        "type": "shape", "shape": "bar", "x": x, "y": y, "width": w, "height": h,
        "cornerRadius": r, "fillColor": fill, "trackColor": track, "progressToken": token,
    }


def shape_arc(x: float, y: float, d: float, sw: float, stroke: str, track: str, token: str) -> dict[str, Any]:
    return {
        "type": "shape", "shape": "arc", "x": x, "y": y, "width": d, "height": d,
        "strokeColor": stroke, "trackColor": track, "strokeWidth": sw, "strokeCap": "round",
        "startAngle": -90, "sweepAngle": 360, "progressToken": token,
    }


def text_layer(
    palette: PaletteTheme,
    x: float, y: float, w: float, h: float, text: str, size: float,
    weight: str = "normal", color: str | None = None, align: str = "left", valign: str = "center",
    max_lines: int = 1, letter_spacing: float = 0.0, uppercase: bool = False,
    stroke_color: str | None = None, stroke_width: float = 0.0, visible_when: str | None = None,
) -> dict[str, Any]:
    min_h = round(size * 1.38 * max_lines + 0.6, 1)
    d: dict[str, Any] = {
        "type": "text", "x": x, "y": y, "width": w, "height": max(h, min_h),
        "text": text, "fontSize": size, "fontWeight": weight,
        "color": color if color is not None else palette.dm("ink"),
        "align": align, "verticalAlign": valign, "maxLines": max_lines,
    }
    if letter_spacing:
        d["letterSpacing"] = letter_spacing
    if uppercase:
        d["uppercase"] = True
    if stroke_color is not None and stroke_width > 0:
        d["strokeColor"] = stroke_color
        d["strokeWidth"] = stroke_width
    if visible_when:
        d["visibleWhen"] = visible_when
    return d


def icon_stroke(
    name: str, x: float, y: float, size: float, color: str, sw: float = 2.0, visible_when: str | None = None
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "type": "path", "x": x, "y": y, "width": size, "height": size,
        "viewportWidth": 24, "viewportHeight": 24, "pathData": ICON_PATHS[name],
        "strokeColor": color, "strokeWidth": sw, "strokeCap": "round",
    }
    if visible_when:
        d["visibleWhen"] = visible_when
    return d


def icon_fill(name: str, x: float, y: float, size: float, color: str, visible_when: str | None = None) -> dict[str, Any]:
    d: dict[str, Any] = {
        "type": "path", "x": x, "y": y, "width": size, "height": size,
        "viewportWidth": 24, "viewportHeight": 24, "pathData": ICON_PATHS[name],
        "fillColor": color,
    }
    if visible_when:
        d["visibleWhen"] = visible_when
    return d


def ringer_icon_layers(x: float, y: float, size: float, color: str, stroke_w: float = 2.0) -> list[dict[str, Any]]:
    return [
        icon_stroke("bell", x, y, size, color, sw=stroke_w, visible_when='$if(si(ringer)="Vibrate" || si(ringer)="Silent", 0, 1)$'),
        icon_stroke("vibrate", x, y, size, color, sw=stroke_w, visible_when='$if(si(ringer)="Vibrate", 1, 0)$'),
        icon_stroke("bell_off", x, y, size, color, sw=stroke_w, visible_when='$if(si(ringer)="Silent", 1, 0)$'),
    ]


def toggle_tile(
    p: PaletteTheme,
    x: float, y: float, w: float, h: float, r: float, nc_key: str, icon_name: str, title: str,
    state_tok: str, icon_size: float | None = None, has_dot: bool = False,
) -> list[dict[str, Any]]:
    fg = p.toggle_fg(nc_key)
    fg_ic = p.toggle_fg(nc_key, "on_pri", "muted")
    if icon_size is None:
        icon_size = 22.0 if h <= 88 else 24.0
    iy = y + (11.0 if h <= 88 else 13.0)
    ix = x + (w - icon_size) * 0.5
    out: list[dict[str, Any]] = [
        shape_rect(x, y, w, h, r, p.toggle_fill(nc_key)),
        icon_stroke(icon_name, ix, iy, icon_size, fg_ic, sw=2.1),
    ]
    if has_dot:
        out.append(icon_fill("wifi_dot", ix, iy, icon_size, fg_ic))
    out.extend([
        text_layer(p, x + 8, y + h - 42, w - 16, 20, title, 12.5, "bold", fg, align="center", valign="center"),
        text_layer(p, x + 8, y + h - 24, w - 16, 18, state_tok, 11, "medium", fg_ic, align="center", valign="center"),
    ])
    return out


# ---------------------------------------------------------------------------
# All 35 Material 3 Expressive Widgets (7 per real registered Aether slot)
# ---------------------------------------------------------------------------
def build_all_42(p: PaletteTheme) -> list[dict[str, Any]]:
    dm = p.dm
    tf = p.toggle_fill
    fg = p.toggle_fg
    bic = p.bi_color

    def wid(suffix: str) -> str:
        return f"{p.id_prefix}-{suffix}"

    def txt(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return text_layer(p, *args, **kwargs)

    presets: list[dict[str, Any]] = []

    # ================= SLOT 1: 2x1 (200x100) =================
    presets.append({
        "schemaVersion": 2, "id": wid("2x1-time-pill"), "name": "Time Capsule", "author": p.author,
        "canvas": {"width": 200, "height": 100, "cornerRadius": 50, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 100, 50, dm("low")),
            shape_circle(12, 12, 76, dm("high")),
            icon_stroke("clock", 32, 32, 36, dm("ink"), sw=2.2),
            txt(98, 22, 86, 38, "{{time:HH:mm}}", 26, "bold", dm("ink"), align="left", valign="center"),
            txt(98, 56, 86, 20, "{{date:EEE, MMM d}}", 11.5, "medium", dm("muted"), align="left", valign="center", letter_spacing=0.02),
        ],
        "touchZones": [
            {"id": "clock_open", "x": 0, "y": 0, "width": 200, "height": 100, "action": {"type": "open_uri", "uri": "aether://clock"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("2x1-weather-pill"), "name": "Weather Capsule", "author": p.author,
        "canvas": {"width": 200, "height": 100, "cornerRadius": 50, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 100, 50, dm("low")),
            shape_circle(12, 12, 76, dm("high")),
            *weather_icon_layers(32, 32, 36, dm("ink"), stroke_w=2.1),
            txt(97, 15, 86, 40, "{{weather_temp}}", 28, "black", dm("ink"), align="left", valign="center"),
            txt(97, 49, 86, 18, "{{weather_cond}}", 11.5, "semibold", dm("ink"), align="left", valign="center"),
            txt(97, 66, 88, 17, "H {{weather_hi}} · L {{weather_lo}}", 11, "medium", dm("muted"), align="left", valign="center"),
        ],
        "touchZones": [
            {"id": "weather_open", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "open_uri", "uri": "aether://weather"}},
            {"id": "weather_refresh", "x": 100, "y": 0, "width": 100, "height": 100, "action": {"type": "refresh_weather"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("2x1-battery-pill"), "name": "Battery Ring", "author": p.author,
        "canvas": {"width": 200, "height": 100, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 100, 28, dm("low")),
            shape_arc(16, 16, 68, 7.5, dm("primary"), dm("highest"), "{{battery_pct}}"),
            icon_fill("bolt", 38, 38, 24, dm("ink"), visible_when="$if(bi(charging)=1, 1, 0)$"),
            icon_stroke("battery_idle", 38, 38, 24, dm("muted"), sw=2.0, visible_when="$if(bi(charging)=1, 0, 1)$"),
            txt(96, 20, 88, 40, "{{battery}}%", 28, "black", dm("ink"), align="left", valign="center"),
            txt(96, 56, 88, 20, "{{battery_state}}", 11.5, "medium", dm("muted"), align="left", valign="center"),
        ],
        "touchZones": [
            {"id": "battery_open", "x": 0, "y": 0, "width": 200, "height": 100, "action": {"type": "open_uri", "uri": "aether://battery"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("2x1-quick-duo"), "name": "Wi-Fi & Torch", "author": p.author,
        "canvas": {"width": 200, "height": 100, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 100, 28, dm("low")),
            shape_rect(10, 10, 86, 80, 18, tf("wifi")),
            icon_stroke("wifi", 39, 24, 28, fg("wifi", "on_pri", "muted"), sw=2.2),
            icon_fill("wifi_dot", 39, 24, 28, fg("wifi", "on_pri", "muted")),
            txt(14, 57, 78, 20, "Wi-Fi", 12, "bold", fg("wifi"), align="center", valign="center"),
            shape_rect(104, 10, 86, 80, 18, tf("flashlight")),
            icon_stroke("flashlight", 133, 24, 28, fg("flashlight", "on_pri", "muted"), sw=2.1),
            txt(108, 57, 78, 20, "Torch", 12, "bold", fg("flashlight"), align="center", valign="center"),
        ],
        "touchZones": [
            {"id": "wifi_toggle", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "toggle_wifi"}},
            {"id": "torch_toggle", "x": 100, "y": 0, "width": 100, "height": 100, "action": {"type": "toggle_flashlight"}},
        ],
    })

    # ================= SLOT 2: 4x1 (460x100 POCO Parity) =================
    presets.append({
        "schemaVersion": 2, "id": wid("4x1-search-bar"), "name": "Pixel Search & AI", "author": p.author,
        "canvas": {"width": 460, "height": 100, "cornerRadius": 50, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 460, 100, 50, dm("low")),
            shape_rect(12, 12, 268, 76, 38, dm("lowest")),
            icon_stroke("search", 32, 35, 30, dm("muted"), sw=2.3),
            txt(74, 34, 180, 32, "Search", 20, "medium", dm("muted"), align="left", valign="center"),
            shape_circle(288, 12, 76, dm("primary")),
            icon_fill("sparkle", 310, 34, 32, dm("on_pri")),
            shape_circle(372, 12, 76, dm("high")),
            icon_stroke("camera", 394, 34, 32, dm("ink"), sw=2.0),
        ],
        "touchZones": [
            {"id": "search_open", "x": 0, "y": 0, "width": 307, "height": 100, "action": {"type": "open_uri", "uri": "aether://search"}},
            {"id": "gemini_open", "x": 307, "y": 0, "width": 76, "height": 100, "action": {"type": "open_uri", "uri": "aether://gemini"}},
            {"id": "camera_open", "x": 383, "y": 0, "width": 77, "height": 100, "action": {"type": "open_uri", "uri": "aether://camera"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("4x1-toggles-trio"), "name": "Connectivity Trio", "author": p.author,
        "canvas": {"width": 460, "height": 100, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 460, 100, 28, dm("low")),
            shape_rect(10, 10, 141, 80, 18, tf("wifi")),
            icon_stroke("wifi", 45, 37, 26, fg("wifi", "on_pri", "muted"), sw=2.2),
            icon_fill("wifi_dot", 45, 37, 26, fg("wifi", "on_pri", "muted")),
            txt(80, 27, 56, 22, "Wi-Fi", 14, "bold", fg("wifi"), align="left", valign="center"),
            txt(80, 50, 56, 20, "{{wifi_toggle_state}}", 12, "medium", fg("wifi", "on_pri", "muted"), align="left", valign="center"),
            shape_rect(159, 10, 142, 80, 18, tf("bt")),
            icon_stroke("bluetooth", 178, 37, 26, fg("bt", "on_pri", "muted"), sw=2.1),
            txt(210, 27, 78, 22, "Bluetooth", 13.5, "bold", fg("bt"), align="left", valign="center"),
            txt(210, 50, 78, 20, "{{bluetooth_state}}", 12, "medium", fg("bt", "on_pri", "muted"), align="left", valign="center"),
            shape_rect(309, 10, 141, 80, 18, tf("data")),
            icon_stroke("data", 347, 37, 26, fg("data", "on_pri", "muted"), sw=2.1),
            txt(381, 27, 56, 22, "Data", 14, "bold", fg("data"), align="left", valign="center"),
            txt(381, 50, 56, 20, "{{data_state}}", 12, "medium", fg("data", "on_pri", "muted"), align="left", valign="center"),
        ],
        "touchZones": [
            {"id": "wifi_toggle", "x": 0, "y": 0, "width": 153, "height": 100, "action": {"type": "toggle_wifi"}},
            {"id": "bt_toggle", "x": 153, "y": 0, "width": 154, "height": 100, "action": {"type": "toggle_bluetooth"}},
            {"id": "data_toggle", "x": 307, "y": 0, "width": 153, "height": 100, "action": {"type": "toggle_data"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("4x1-at-a-glance"), "name": "At a Glance", "author": p.author,
        "canvas": {"width": 460, "height": 100, "cornerRadius": 50, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 460, 100, 50, dm("low")),
            shape_circle(14, 14, 72, dm("high")),
            icon_stroke("calendar", 34, 34, 32, dm("ink"), sw=2.0),
            txt(98, 22, 182, 28, "{{date:EEE, MMM d}}", 18, "bold", dm("ink"), align="left", valign="center"),
            txt(98, 52, 182, 22, "{{cal_title}}", 13, "medium", dm("muted"), align="left", valign="center"),
            shape_rect(288, 14, 158, 72, 36, dm("high")),
            *weather_icon_layers(306, 34, 32, dm("ink"), stroke_w=2.0),
            txt(346, 20, 86, 32, "{{weather_temp}}", 22, "black", dm("ink"), align="left", valign="center"),
            txt(346, 51, 86, 18, "{{weather_cond}}", 11.5, "semibold", dm("muted"), align="left", valign="center"),
        ],
        "touchZones": [
            {"id": "glance_cal", "x": 0, "y": 0, "width": 307, "height": 100, "action": {"type": "open_uri", "uri": "aether://calendar"}},
            {"id": "glance_weather", "x": 307, "y": 0, "width": 153, "height": 100, "action": {"type": "open_uri", "uri": "aether://weather"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("4x1-media-strip"), "name": "Slim Media", "author": p.author,
        "canvas": {"width": 460, "height": 100, "cornerRadius": 50, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 460, 100, 50, dm("low")),
            shape_circle(12, 12, 76, dm("high")),
            icon_stroke("music", 34, 34, 32, dm("muted"), sw=2.1),
            icon_fill("music_head1", 34, 34, 32, dm("muted")),
            icon_fill("music_head2", 34, 34, 32, dm("muted")),
            shape_circle(12, 12, 76, "#00000000", mask_mode="clip_next"),
            {"type": "image", "x": 12, "y": 12, "width": 76, "height": 76, "src": "{{media_art}}", "scaleType": "crop"},
            txt(100, 24, 144, 26, "{{media_title}}", 16.5, "bold", dm("ink"), align="left", valign="center"),
            txt(100, 52, 144, 20, "{{media_artist}}", 12.5, "medium", dm("muted"), align="left", valign="center"),
            shape_circle(250, 22, 56, dm("high")),
            icon_fill("prev", 267, 39, 22, dm("ink")),
            shape_rect(314, 22, 62, 56, 28, dm("primary")),
            icon_fill("pause", 333, 38, 24, dm("on_pri"), visible_when="$if(mi(state)=PLAYING, 1, 0)$"),
            icon_fill("play", 334, 38, 24, dm("on_pri"), visible_when="$if(mi(state)=PLAYING, 0, 1)$"),
            shape_circle(384, 22, 56, dm("high")),
            icon_fill("next", 401, 39, 22, dm("ink")),
        ],
        "touchZones": [
            {"id": "slim_media_open", "x": 0, "y": 0, "width": 230, "height": 100, "action": {"type": "open_media_app"}},
            {"id": "slim_prev", "x": 230, "y": 0, "width": 77, "height": 100, "action": {"type": "media_prev"}},
            {"id": "slim_pp", "x": 307, "y": 0, "width": 76, "height": 100, "action": {"type": "media_play_pause"}},
            {"id": "slim_next", "x": 383, "y": 0, "width": 77, "height": 100, "action": {"type": "media_next"}},
        ],
    })

    # ================= SLOT 3: 2x2 (200x200) =================
    clock_layers: list[dict[str, Any]] = [
        {
            "type": "path", "x": 0, "y": 0, "width": 200, "height": 200,
            "viewportWidth": 200, "viewportHeight": 200,
            "pathData": SCALLOP_12_PATH, "fillColor": dm("base"),
        },
        shape_circle(24, 24, 152, dm("low")),
    ]
    for idx in range(12):
        ang = math.radians(idx * 30.0 - 90.0)
        is_card = idx % 3 == 0
        d = 6.2 if is_card else 3.8
        rad = 68.0
        clock_layers.append(
            shape_circle(
                round(100.0 + rad * math.cos(ang) - d * 0.5, 1),
                round(100.0 + rad * math.sin(ang) - d * 0.5, 1),
                d,
                dm("ink") if is_card else dm("outline"),
            )
        )
    clock_layers.extend([
        shape_rect(81, 130, 38, 22, 11, dm("highest")),
        txt(81, 130, 38, 22, "{{day_num}}", 11.5, "bold", dm("ink"), align="center", valign="center"),
        {"type": "shape", "shape": "pill", "x": 94, "y": 58, "width": 12, "height": 50, "fillColor": dm("ink"), "rotation": "{{hour_angle}}", "pivotX": 0.5, "pivotY": 0.84},
        {"type": "shape", "shape": "pill", "x": 96, "y": 43, "width": 8, "height": 65, "fillColor": dm("muted"), "rotation": "{{minute_angle}}", "pivotX": 0.5, "pivotY": 0.8769},
        shape_circle(92, 92, 16, dm("ink")),
        shape_circle(96.5, 96.5, 7, dm("low")),
    ])
    presets.append({
        "schemaVersion": 2, "id": wid("2x2-scallop-clock"), "name": "Scallop Analog", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": clock_layers,
        "touchZones": [
            {"id": "clock_open", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://clock"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("2x2-clover-weather"), "name": "Clover Weather", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            {
                "type": "path", "x": 0, "y": 0, "width": 200, "height": 200,
                "viewportWidth": 200, "viewportHeight": 200,
                "pathData": CLOVER_4_PATH, "fillColor": dm("base"),
            },
            txt(30, 26, 140, 18, "{{weather_city}}", 11, "bold", dm("muted"), align="center", valign="center", letter_spacing=0.08, uppercase=True),
            *weather_icon_layers(84, 46, 32, dm("ink"), stroke_w=2.0),
            txt(28, 76, 144, 62, "{{weather_temp}}", 44, "black", dm("ink"), align="center", valign="center"),
            shape_rect(54, 134, 92, 24, 12, dm("high")),
            txt(54, 134, 92, 24, "{{weather_cond}}", 11.5, "bold", dm("ink"), align="center", valign="center"),
            txt(30, 160, 140, 18, "H {{weather_hi}} · L {{weather_lo}}", 11, "semibold", dm("muted"), align="center", valign="center"),
        ],
        "touchZones": [
            {"id": "clover_open", "x": 0, "y": 0, "width": 200, "height": 100, "action": {"type": "open_uri", "uri": "aether://weather"}},
            {"id": "clover_refresh", "x": 0, "y": 100, "width": 200, "height": 100, "action": {"type": "refresh_weather"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("2x2-battery-card"), "name": "Battery Meter", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 200, 28, dm("low")),
            txt(18, 24, 110, 18, "Battery", 11.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.08, uppercase=True),
            shape_circle(142, 16, 40, bic("primary", "high")),
            icon_fill("bolt", 151, 25, 22, bic("on_pri", "ink")),
            txt(16, 51, 168, 66, "{{battery}}%", 46, "black", dm("ink"), align="left", valign="center"),
            txt(18, 116, 164, 22, "{{battery_state}} · {{battery_temp}}", 12.5, "medium", dm("muted"), align="left", valign="center"),
            shape_bar(16, 154, 168, 26, 13, dm("primary"), dm("highest"), "{{battery_pct}}"),
        ],
        "touchZones": [
            {"id": "battery_open", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://battery"}},
        ],
    })

    def quad_tile(x: float, y: float, nc_key: str, icon_name: str, label: str, has_dot: bool = False) -> list[dict[str, Any]]:
        f_col = fg(nc_key)
        f_ic = fg(nc_key, "on_pri", "muted")
        out: list[dict[str, Any]] = [
            shape_rect(x, y, 84, 84, 16, tf(nc_key)),
            icon_stroke(icon_name, x + 28, y + 18, 28, f_ic, sw=2.1),
        ]
        if has_dot:
            out.append(icon_fill("wifi_dot", x + 28, y + 18, 28, f_ic))
        out.append(txt(x + 6, y + 52, 72, 20, label, 11.5, "bold", f_col, align="center", valign="center"))
        return out

    presets.append({
        "schemaVersion": 2, "id": wid("2x2-toggles-quad"), "name": "Quick Controls 2×2", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 200, 28, dm("low")),
            *quad_tile(12, 12, "wifi", "wifi", "Wi-Fi", has_dot=True),
            *quad_tile(104, 12, "bt", "bluetooth", "Bluetooth"),
            *quad_tile(12, 104, "dnd", "dnd", "DND"),
            *quad_tile(104, 104, "flashlight", "flashlight", "Torch"),
        ],
        "touchZones": [
            {"id": "quad_wifi", "x": 0, "y": 0, "width": 100, "height": 100, "action": {"type": "toggle_wifi"}},
            {"id": "quad_bt", "x": 100, "y": 0, "width": 100, "height": 100, "action": {"type": "toggle_bluetooth"}},
            {"id": "quad_dnd", "x": 0, "y": 100, "width": 100, "height": 100, "action": {"type": "toggle_dnd"}},
            {"id": "quad_torch", "x": 100, "y": 100, "width": 100, "height": 100, "action": {"type": "toggle_flashlight"}},
        ],
    })

    # ================= SLOT 4: 4x2 (400x200 POCO Parity) =================
    presets.append({
        "schemaVersion": 2, "id": wid("4x2-editorial-glance"), "name": "Editorial Day Deck", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 200, 28, dm("low")),
            txt(18, 16, 102, 88, "{{day_num}}", 62, "black", dm("ink"), align="left", valign="center"),
            txt(118, 36, 140, 22, "{{day_of_week}}", 13, "bold", dm("ink"), align="left", valign="center", letter_spacing=0.08, uppercase=True),
            txt(118, 59, 140, 22, "{{month_full}}", 13, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.08, uppercase=True),
            *weather_icon_layers(266, 26, 36, dm("ink"), stroke_w=1.9),
            txt(308, 20, 74, 48, "{{weather_temp}}", 34, "black", dm("ink"), align="right", valign="center"),
            txt(260, 67, 122, 20, "{{weather_cond}}", 12, "medium", dm("muted"), align="right", valign="center"),
            shape_rect(16, 114, 368, 50, 25, dm("high")),
            shape_circle(23, 121, 36, dm("highest")),
            icon_stroke("calendar", 31, 129, 20, dm("ink"), sw=2.0),
            txt(69, 127, 180, 24, "{{cal_title}}", 14.5, "semibold", dm("ink"), align="left", valign="center"),
            txt(251, 128, 116, 22, "{{cal_time}} · {{cal_countdown}}", 12, "medium", dm("muted"), align="right", valign="center"),
            shape_bar(28, 176, 344, 4, 2, dm("primary"), dm("highest"), "{{day_pct}}"),
        ],
        "touchZones": [
            {"id": "calendar_top", "x": 0, "y": 0, "width": 267, "height": 100, "action": {"type": "open_uri", "uri": "aether://calendar"}},
            {"id": "weather_open", "x": 267, "y": 0, "width": 133, "height": 100, "action": {"type": "open_uri", "uri": "aether://weather"}},
            {"id": "calendar_bot", "x": 0, "y": 100, "width": 400, "height": 100, "action": {"type": "open_uri", "uri": "aether://calendar"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("4x2-media-player"), "name": "Scallop Media Deck", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 200, 28, dm("low")),
            {"type": "path", "x": 18, "y": 24, "width": 152, "height": 152, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("high")},
            icon_stroke("music", 66, 72, 56, dm("muted"), sw=2.1),
            icon_fill("music_head1", 66, 72, 56, dm("muted")),
            icon_fill("music_head2", 66, 72, 56, dm("muted")),
            {"type": "path", "x": 18, "y": 24, "width": 152, "height": 152, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "maskMode": "clip_next"},
            {"type": "image", "x": 18, "y": 24, "width": 152, "height": 152, "src": "{{media_art}}", "scaleType": "crop"},
            shape_rect(190, 24, 118, 24, 12, dm("high")),
            txt(190, 24, 118, 24, "{{media_state}}", 11, "bold", dm("muted"), align="center", valign="center", letter_spacing=0.05, uppercase=True),
            txt(190, 56, 192, 28, "{{media_title}}", 20, "bold", dm("ink"), align="left", valign="center"),
            txt(190, 84, 192, 22, "{{media_artist}}", 13.5, "medium", dm("muted"), align="left", valign="center"),
            shape_circle(190, 126, 48, dm("high")),
            icon_fill("prev", 203, 139, 22, dm("ink")),
            shape_rect(246, 126, 80, 48, 24, dm("primary")),
            icon_fill("pause", 274, 138, 24, dm("on_pri"), visible_when="$if(mi(state)=PLAYING, 1, 0)$"),
            icon_fill("play", 275, 138, 24, dm("on_pri"), visible_when="$if(mi(state)=PLAYING, 0, 1)$"),
            shape_circle(334, 126, 48, dm("high")),
            icon_fill("next", 347, 139, 22, dm("ink")),
        ],
        "touchZones": [
            {"id": "media_open_left", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "open_media_app"}},
            {"id": "media_open_top", "x": 200, "y": 0, "width": 200, "height": 100, "action": {"type": "open_media_app"}},
            {"id": "media_prev", "x": 200, "y": 100, "width": 66, "height": 100, "action": {"type": "media_prev"}},
            {"id": "media_pp", "x": 266, "y": 100, "width": 67, "height": 100, "action": {"type": "media_play_pause"}},
            {"id": "media_next", "x": 333, "y": 100, "width": 67, "height": 100, "action": {"type": "media_next"}},
        ],
    })

    wh_layers: list[dict[str, Any]] = [
        shape_rect(0, 0, 400, 200, 28, dm("low")),
        {"type": "path", "x": 12, "y": 14, "width": 172, "height": 172, "viewportWidth": 200, "viewportHeight": 200, "pathData": CLOVER_4_PATH, "fillColor": dm("base")},
        txt(34, 34, 128, 18, "{{weather_city}}", 11, "bold", dm("muted"), align="center", valign="center", letter_spacing=0.08, uppercase=True),
        *weather_icon_layers(83, 52, 30, dm("ink"), stroke_w=2.0),
        txt(34, 79, 128, 54, "{{weather_temp}}", 38, "black", dm("ink"), align="center", valign="center"),
        shape_rect(54, 134, 88, 22, 11, dm("high")),
        txt(54, 134, 88, 22, "{{weather_cond}}", 11, "bold", dm("ink"), align="center", valign="center"),
    ]
    for i, cx_col in enumerate((196, 262, 328), start=1):
        wh_layers.extend([
            shape_rect(cx_col, 14, 58, 172, 29, dm("base")),
            txt(cx_col + 2, 32, 54, 22, f"{{{{weather_hr{i}_time}}}}", 11.5, "semibold", dm("muted"), align="center", valign="center"),
            *hourly_icon_layers(i, cx_col + 15, 76, 28, dm("ink"), stroke_w=1.9),
            txt(cx_col + 2, 128, 54, 28, f"{{{{weather_hr{i}_temp}}}}", 18, "black", dm("ink"), align="center", valign="center"),
        ])
    presets.append({
        "schemaVersion": 2, "id": wid("4x2-weather-hourly"), "name": "Clover 3-Hour", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": wh_layers,
        "touchZones": [
            {"id": "wh_open", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://weather"}},
            {"id": "wh_refresh", "x": 200, "y": 0, "width": 200, "height": 200, "action": {"type": "refresh_weather"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("4x2-control-deck"), "name": "Control & Volume", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 200, 28, dm("low")),
            *toggle_tile(p, 12, 12, 120, 84, 16, "wifi", "wifi", "Wi-Fi", "{{wifi_toggle_state}}", has_dot=True),
            *toggle_tile(p, 140, 12, 120, 84, 16, "bt", "bluetooth", "Bluetooth", "{{bluetooth_state}}"),
            *toggle_tile(p, 268, 12, 120, 84, 16, "data", "data", "Data", "{{data_state}}"),
            *toggle_tile(p, 12, 104, 120, 84, 16, "flashlight", "flashlight", "Torch", "{{flashlight_state}}"),
            shape_rect(140, 104, 248, 84, 16, dm("base")),
            txt(156, 114, 146, 20, "Media volume", 11.5, "semibold", dm("muted"), align="left", valign="center"),
            txt(304, 114, 68, 20, "{{volume_media}}", 12.5, "bold", dm("ink"), align="right", valign="center"),
            shape_circle(154, 140, 36, dm("high")),
            icon_stroke("minus", 163, 149, 18, dm("ink"), sw=2.3),
            shape_bar(198, 152, 132, 12, 6, dm("primary"), dm("highest"), "{{volume_media_pct}}"),
            shape_circle(338, 140, 36, dm("high")),
            icon_stroke("plus", 347, 149, 18, dm("ink"), sw=2.3),
        ],
        "touchZones": [
            {"id": "cd_wifi", "x": 0, "y": 0, "width": 133, "height": 100, "action": {"type": "toggle_wifi"}},
            {"id": "cd_bt", "x": 133, "y": 0, "width": 134, "height": 100, "action": {"type": "toggle_bluetooth"}},
            {"id": "cd_data", "x": 267, "y": 0, "width": 133, "height": 100, "action": {"type": "toggle_data"}},
            {"id": "cd_torch", "x": 0, "y": 100, "width": 133, "height": 100, "action": {"type": "toggle_flashlight"}},
            {"id": "cd_voldown", "x": 133, "y": 100, "width": 134, "height": 100, "action": {"type": "volume_down"}},
            {"id": "cd_volup", "x": 267, "y": 100, "width": 133, "height": 100, "action": {"type": "volume_up"}},
        ],
    })

    # ================= SLOT 5: 4x4 (400x400) =================
    presets.append({
        "schemaVersion": 2, "id": wid("4x4-pixel-bento"), "name": "Pixel Morning Bento", "author": p.author,
        "canvas": {"width": 400, "height": 400, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 400, 28, dm("low")),
            shape_rect(12, 12, 183, 202, 16, dm("base")),
            txt(12, 20, 183, 86, "{{time:HH}}", 62, "black", dm("ink"), align="center", valign="center"),
            txt(12, 85, 183, 86, "{{time:mm}}", 62, "black", "#00000000", align="center", valign="center", stroke_color=dm("ink"), stroke_width=2.2),
            shape_rect(38, 174, 131, 26, 13, dm("high")),
            txt(38, 174, 131, 26, "{{date:EEE, MMM d}}", 11.5, "semibold", dm("muted"), align="center", valign="center"),
            {"type": "path", "x": 205, "y": 21, "width": 183, "height": 183, "viewportWidth": 200, "viewportHeight": 200, "pathData": CLOVER_4_PATH, "fillColor": dm("base")},
            *weather_icon_layers(281, 44, 30, dm("ink"), stroke_w=2.0),
            txt(226, 72, 141, 56, "{{weather_temp}}", 40, "black", dm("ink"), align="center", valign="center"),
            txt(226, 122, 141, 22, "{{weather_cond}}", 13, "semibold", dm("ink"), align="center", valign="center"),
            shape_rect(240, 148, 113, 22, 11, dm("high")),
            txt(240, 148, 113, 22, "H {{weather_hi}} · L {{weather_lo}}", 11, "semibold", dm("muted"), align="center", valign="center"),
            shape_rect(12, 224, 183, 164, 16, dm("base")),
            shape_arc(54, 240, 99, 10, dm("primary"), dm("highest"), "{{battery_pct}}"),
            txt(54, 270, 99, 40, "{{battery}}%", 24, "black", dm("ink"), align="center", valign="center"),
            txt(22, 349, 163, 22, "{{battery_state}}", 12.5, "semibold", dm("muted"), align="center", valign="center"),
            shape_rect(205, 224, 183, 164, 16, dm("base")),
            shape_circle(221, 240, 34, dm("high")),
            icon_stroke("calendar", 229, 248, 18, dm("ink"), sw=2.0),
            shape_rect(306, 244, 66, 26, 13, dm("highest")),
            txt(306, 244, 66, 26, "{{cal_time}}", 11.5, "bold", dm("ink"), align="center", valign="center"),
            txt(221, 290, 151, 56, "{{cal_title}}", 19.5, "bold", dm("ink"), align="left", valign="bottom", max_lines=2),
            txt(221, 348, 151, 22, "{{cal_countdown}} · {{cal_date}}", 11.5, "semibold", dm("muted"), align="left", valign="center"),
        ],
        "touchZones": [
            {"id": "bento_clock", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://clock"}},
            {"id": "bento_weather", "x": 200, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://weather"}},
            {"id": "bento_battery", "x": 0, "y": 200, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://battery"}},
            {"id": "bento_calendar", "x": 200, "y": 200, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://calendar"}},
        ],
    })

    wf_layers: list[dict[str, Any]] = [
        shape_rect(0, 0, 400, 400, 28, dm("low")),
        txt(20, 16, 200, 18, "{{weather_city}}", 11.5, "bold", dm("muted"), align="left", valign="center", letter_spacing=0.08, uppercase=True),
        txt(18, 30, 130, 66, "{{weather_temp}}", 48, "black", dm("ink"), align="left", valign="center"),
        *weather_icon_layers(150, 40, 38, dm("ink"), stroke_w=2.0),
        txt(198, 40, 130, 24, "{{weather_cond}}", 15.5, "bold", dm("ink"), align="left", valign="center"),
        txt(198, 63, 150, 20, "Feels {{weather_feels}} · H {{weather_hi}} · L {{weather_lo}}", 11, "medium", dm("muted"), align="left", valign="center"),
        shape_circle(344, 24, 40, dm("high")),
        icon_stroke("refresh", 354, 34, 20, dm("ink"), sw=1.8),
    ]
    for i, hx in enumerate((16, 141.5, 267), start=1):
        wf_layers.extend([
            shape_rect(hx, 106, 117, 84, 16, dm("base")),
            txt(hx + 8, 114, 101, 18, f"{{{{weather_hr{i}_time}}}}", 11, "semibold", dm("muted"), align="center", valign="center"),
            *hourly_icon_layers(i, hx + 46, 133, 25, dm("ink"), stroke_w=1.9),
            txt(hx + 8, 160, 101, 24, f"{{{{weather_hr{i}_temp}}}}", 16.5, "black", dm("ink"), align="center", valign="center"),
        ])
    wf_layers.append(shape_rect(16, 202, 368, 132, 16, dm("base")))
    for idx0, ry in enumerate((212, 254, 296)):
        dnum = idx0 + 1
        wf_layers.extend([
            txt(32, ry, 56, 28, f"{{{{weather_d{dnum}_day}}}}", 13.5, "bold", dm("ink"), align="left", valign="center"),
            *daily_icon_layers(idx0, 92, ry + 2, 24, dm("ink"), stroke_w=1.9),
            txt(128, ry, 142, 28, f"$wf(cond, {idx0})$", 12.5, "medium", dm("muted"), align="left", valign="center"),
            txt(274, ry, 94, 28, f"{{{{weather_d{dnum}_lo}}}} – {{{{weather_d{dnum}_hi}}}}", 13, "bold", dm("ink"), align="right", valign="center"),
        ])
    wf_layers.extend([
        shape_rect(32, 246, 336, 1, 0, dm("high")),
        shape_rect(32, 288, 336, 1, 0, dm("high")),
        shape_rect(16, 346, 368, 38, 19, dm("high")),
        txt(26, 346, 114, 38, "Humidity {{weather_humidity}}", 11.2, "semibold", dm("ink"), align="center", valign="center"),
        txt(144, 346, 120, 38, "Wind {{weather_wind}}", 11.2, "semibold", dm("ink"), align="center", valign="center"),
        txt(268, 346, 106, 38, "AQI {{weather_aqi}}", 11.2, "semibold", dm("ink"), align="center", valign="center"),
    ])
    presets.append({
        "schemaVersion": 2, "id": wid("4x4-weather-forecast"), "name": "Weather Forecast Hub", "author": p.author,
        "canvas": {"width": 400, "height": 400, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": wf_layers,
        "touchZones": [
            {"id": "wf_refresh", "x": 267, "y": 0, "width": 133, "height": 100, "action": {"type": "refresh_weather"}},
            {"id": "wf_open_tl", "x": 0, "y": 0, "width": 267, "height": 100, "action": {"type": "open_uri", "uri": "aether://weather"}},
            {"id": "wf_open_bot", "x": 0, "y": 100, "width": 400, "height": 300, "action": {"type": "open_uri", "uri": "aether://weather"}},
        ],
    })

    cc_x = [14, 141, 268]
    presets.append({
        "schemaVersion": 2, "id": wid("4x4-control-center"), "name": "Monochrome Control Center", "author": p.author,
        "canvas": {"width": 400, "height": 400, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 400, 28, dm("low")),
            txt(18, 24, 210, 24, "Control Center", 16.5, "bold", dm("ink"), align="left", valign="center"),
            txt(18, 48, 210, 18, "{{device_name}}", 11.5, "medium", dm("muted"), align="left", valign="center"),
            shape_rect(252, 28, 134, 36, 18, dm("high")),
            txt(252, 28, 134, 36, "{{battery}}% · {{network_type}}", 12, "bold", dm("ink"), align="center", valign="center"),
            *toggle_tile(p, cc_x[0], 100, 118, 92, 14, "wifi", "wifi", "Wi-Fi", "{{wifi_toggle_state}}", has_dot=True),
            *toggle_tile(p, cc_x[1], 100, 118, 92, 14, "bt", "bluetooth", "Bluetooth", "{{bluetooth_state}}"),
            *toggle_tile(p, cc_x[2], 100, 118, 92, 14, "data", "data", "Data", "{{data_state}}"),
            *toggle_tile(p, cc_x[0], 200, 118, 92, 14, "flashlight", "flashlight", "Torch", "{{flashlight_state}}"),
            *toggle_tile(p, cc_x[1], 200, 118, 92, 14, "dnd", "dnd", "DND", "{{dnd_state}}"),
            *toggle_tile(p, cc_x[2], 200, 118, 92, 14, "dark", "dark_mode", "Dark mode", "{{theme_mode}}"),
            shape_rect(14, 300, 118, 86, 14, dm("base")),
            shape_circle(57, 310, 32, dm("high")),
            icon_stroke("bell", 65, 318, 16, dm("ink"), sw=1.9),
            txt(22, 346, 102, 16, "Ringer", 11, "semibold", dm("muted"), align="center", valign="center"),
            txt(22, 362, 102, 18, "{{ringer_mode}}", 12, "bold", dm("ink"), align="center", valign="center"),
            shape_rect(141, 300, 245, 86, 14, dm("base")),
            txt(157, 310, 140, 18, "Media volume", 11.5, "semibold", dm("muted"), align="left", valign="center"),
            txt(301, 310, 68, 18, "{{volume_media}}", 13, "bold", dm("ink"), align="right", valign="center"),
            shape_circle(155, 338, 36, dm("high")),
            icon_stroke("minus", 164, 347, 18, dm("ink"), sw=2.3),
            shape_bar(199, 350, 127, 12, 6, dm("primary"), dm("highest"), "{{volume_media_pct}}"),
            shape_circle(334, 338, 36, dm("high")),
            icon_stroke("plus", 343, 347, 18, dm("ink"), sw=2.3),
        ],
        "touchZones": [
            {"id": "cc_aether", "x": 0, "y": 0, "width": 267, "height": 100, "action": {"type": "open_uri", "uri": "aether://aether"}},
            {"id": "cc_refresh", "x": 267, "y": 0, "width": 133, "height": 100, "action": {"type": "refresh"}},
            {"id": "cc_wifi", "x": 0, "y": 100, "width": 133, "height": 100, "action": {"type": "toggle_wifi"}},
            {"id": "cc_bt", "x": 133, "y": 100, "width": 134, "height": 100, "action": {"type": "toggle_bluetooth"}},
            {"id": "cc_data", "x": 267, "y": 100, "width": 133, "height": 100, "action": {"type": "toggle_data"}},
            {"id": "cc_torch", "x": 0, "y": 200, "width": 133, "height": 100, "action": {"type": "toggle_flashlight"}},
            {"id": "cc_dnd", "x": 133, "y": 200, "width": 134, "height": 100, "action": {"type": "toggle_dnd"}},
            {"id": "cc_dark", "x": 267, "y": 200, "width": 133, "height": 100, "action": {"type": "toggle_dark_mode"}},
            {"id": "cc_ringer", "x": 0, "y": 300, "width": 133, "height": 100, "action": {"type": "toggle_ringer"}},
            {"id": "cc_voldown", "x": 133, "y": 300, "width": 134, "height": 100, "action": {"type": "volume_down"}},
            {"id": "cc_volup", "x": 267, "y": 300, "width": 133, "height": 100, "action": {"type": "volume_up"}},
        ],
    })

    ag_layers: list[dict[str, Any]] = [
        shape_rect(0, 0, 400, 400, 28, dm("low")),
        txt(16, 14, 92, 78, "{{day_num}}", 54, "black", dm("ink"), align="left", valign="center"),
        txt(106, 28, 160, 22, "{{day_of_week}}", 13, "bold", dm("ink"), align="left", valign="center", letter_spacing=0.08, uppercase=True),
        txt(106, 51, 160, 22, "{{month_full}} {{year}}", 12, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
        txt(272, 20, 112, 34, "{{time:HH:mm}}", 24, "black", dm("ink"), align="right", valign="center"),
        shape_rect(298, 56, 86, 24, 12, dm("high")),
        icon_stroke("alarm", 312, 60, 16, dm("ink"), sw=2.0),
        txt(332, 56, 40, 24, "{{next_alarm_time}}", 11.5, "bold", dm("ink"), align="left", valign="center"),
        shape_bar(16, 98, 368, 4, 2, dm("primary"), dm("highest"), "{{day_pct}}"),
    ]
    event_defs = [
        (114, "", None),
        (186, "2", '$if(ci(title, 1)!="", 1, 0)$'),
        (258, "3", '$if(ci(title, 2)!="", 1, 0)$'),
    ]
    for ry, idx_s, vis in event_defs:
        ag_layers.extend([
            shape_rect(16, ry, 368, 62, 16, dm("base"), visible_when=vis),
            shape_rect(28, ry + 16, 5, 30, 2.5, dm("primary" if not idx_s else "outline"), visible_when=vis),
            txt(44, ry + 10, 232, 24, f"{{{{cal{idx_s}_title}}}}", 15, "bold", dm("ink"), align="left", valign="center", visible_when=vis),
            txt(44, ry + 34, 232, 18, f"{{{{cal{idx_s}_countdown}}}} · {{{{cal{idx_s}_date}}}}", 11.5, "medium", dm("muted"), align="left", valign="center", visible_when=vis),
            shape_rect(294, ry + 18, 76, 26, 13, dm("high"), visible_when=vis),
            txt(294, ry + 18, 76, 26, f"{{{{cal{idx_s}_time}}}}", 12, "bold", dm("ink"), align="center", valign="center", visible_when=vis),
        ])
    ag_layers.extend([
        shape_rect(16, 334, 368, 50, 25, dm("high")),
        shape_circle(25, 342, 34, dm("primary")),
        txt(25, 342, 34, 34, "{{notif_count}}", 13, "black", dm("on_pri"), align="center", valign="center"),
        txt(70, 344, 272, 30, "{{notif_title}}", 13.5, "semibold", dm("ink"), align="left", valign="center"),
        icon_stroke("bell", 350, 349, 20, dm("muted"), sw=2.0),
    ])
    presets.append({
        "schemaVersion": 2, "id": wid("4x4-agenda-clock"), "name": "Editorial Agenda", "author": p.author,
        "canvas": {"width": 400, "height": 400, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": ag_layers,
        "touchZones": [
            {"id": "ag_cal_top", "x": 0, "y": 0, "width": 267, "height": 100, "action": {"type": "open_uri", "uri": "aether://calendar"}},
            {"id": "ag_clock_top", "x": 267, "y": 0, "width": 133, "height": 100, "action": {"type": "open_uri", "uri": "aether://clock"}},
            {"id": "ag_events", "x": 0, "y": 100, "width": 400, "height": 200, "action": {"type": "open_uri", "uri": "aether://calendar"}},
            {"id": "ag_refresh", "x": 0, "y": 300, "width": 400, "height": 100, "action": {"type": "refresh"}},
        ],
    })

    # =====================================================================
    # EXPANSION (+15 Expressive Widgets — +3 per slot → 35 total)
    # =====================================================================
    def ringer_dm(active_role: str, silent_role: str) -> str:
        return f'$if(si(ringer)="Silent", {p.pick(silent_role)}, {p.pick(active_role)})$'

    # ================= EXPANSION SLOT 1: 2x1 (200x100) =================
    presets.append({
        "schemaVersion": 2, "id": wid("2x1-sound-mode"), "name": "Ringer Pill", "author": p.author,
        "canvas": {"width": 200, "height": 100, "cornerRadius": 50, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 100, 50, dm("low")),
            shape_circle(28, 33, 8, dm("outline")),
            shape_circle(164, 33, 8, dm("outline")),
            {"type": "path", "x": 71, "y": 8, "width": 58, "height": 58, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": ringer_dm("primary", "high")},
            *ringer_icon_layers(88, 25, 24, ringer_dm("on_pri", "ink"), stroke_w=2.1),
            txt(50, 71, 100, 20, "{{ringer_mode}}", 11.5, "bold", dm("ink"), align="center", valign="center"),
        ],
        "touchZones": [
            {"id": "ringer_toggle", "x": 0, "y": 0, "width": 200, "height": 100, "action": {"type": "toggle_ringer"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("2x1-mini-media"), "name": "Mini Media Pill", "author": p.author,
        "canvas": {"width": 200, "height": 100, "cornerRadius": 50, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 100, 50, dm("low")),
            icon_fill("prev", 20, 37, 26, dm("ink")),
            {"type": "path", "x": 66, "y": 16, "width": 68, "height": 68, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("primary")},
            icon_fill("pause", 87, 37, 26, dm("on_pri"), visible_when='$if(mi(state)=PLAYING, 1, 0)$'),
            icon_fill("play", 88, 37, 26, dm("on_pri"), visible_when='$if(mi(state)=PLAYING, 0, 1)$'),
            icon_fill("next", 154, 37, 26, dm("ink")),
        ],
        "touchZones": [
            {"id": "mm_prev", "x": 0, "y": 0, "width": 66, "height": 100, "action": {"type": "media_prev"}},
            {"id": "mm_play", "x": 66, "y": 0, "width": 68, "height": 100, "action": {"type": "media_play_pause"}},
            {"id": "mm_next", "x": 134, "y": 0, "width": 66, "height": 100, "action": {"type": "media_next"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("2x1-ram-storage"), "name": "RAM Meter", "author": p.author,
        "canvas": {"width": 200, "height": 100, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 100, 28, dm("low")),
            txt(16, 15, 128, 16, "Ram · {{ram_used}}", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(16, 33, 130, 22, "{{ram_used_gb}} / {{ram_total_gb}}", 12.5, "bold", dm("ink"), align="left", valign="center"),
            shape_circle(148, 13, 36, dm("high")),
            icon_stroke("chip", 156, 21, 20, dm("ink"), sw=1.7),
            shape_bar(16, 68, 168, 16, 8, dm("primary"), dm("highest"), "{{ram_pct}}"),
        ],
        "touchZones": [
            {"id": "ram_refresh", "x": 0, "y": 0, "width": 200, "height": 100, "action": {"type": "refresh"}},
        ],
    })

    # ================= EXPANSION SLOT 2: 4x1 (460x100) =================
    presets.append({
        "schemaVersion": 2, "id": wid("4x1-productivity-dock"), "name": "Quick Tools Bar", "author": p.author,
        "canvas": {"width": 460, "height": 100, "cornerRadius": 50, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 460, 100, 50, dm("low")),
            shape_rect(12, 16, 168, 68, 34, dm("high")),
            icon_stroke("search", 28, 38, 24, dm("ink"), sw=2.2),
            txt(60, 34, 108, 32, "Search", 15, "medium", dm("muted"), align="left", valign="center"),
            shape_circle(192, 21, 58, dm("primary")),
            icon_fill("sparkle", 209, 38, 24, dm("on_pri")),
            shape_circle(258, 21, 58, dm("high")),
            icon_stroke("camera", 275, 38, 24, dm("ink"), sw=2.1),
            shape_circle(324, 21, 58, dm("high")),
            icon_stroke("note", 341, 38, 24, dm("ink"), sw=2.1),
            shape_circle(390, 21, 58, dm("high")),
            icon_stroke("translate", 407, 38, 24, dm("ink"), sw=2.1),
        ],
        "touchZones": [
            {"id": "pt_search", "x": 0, "y": 0, "width": 188, "height": 100, "action": {"type": "open_uri", "uri": "aether://search"}},
            {"id": "pt_gemini", "x": 188, "y": 0, "width": 66, "height": 100, "action": {"type": "open_uri", "uri": "aether://gemini"}},
            {"id": "pt_camera", "x": 254, "y": 0, "width": 66, "height": 100, "action": {"type": "open_uri", "uri": "aether://camera"}},
            {"id": "pt_notes", "x": 320, "y": 0, "width": 66, "height": 100, "action": {"type": "open_uri", "uri": "aether://notes"}},
            {"id": "pt_translate", "x": 386, "y": 0, "width": 74, "height": 100, "action": {"type": "open_uri", "uri": "aether://translate"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("4x1-sound-volume"), "name": "Audio & Volume Strip", "author": p.author,
        "canvas": {"width": 460, "height": 100, "cornerRadius": 50, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 460, 100, 50, dm("low")),
            shape_rect(12, 14, 136, 72, 36, dm("high")),
            shape_circle(22, 26, 48, ringer_dm("primary", "lowest")),
            *ringer_icon_layers(35, 39, 22, ringer_dm("on_pri", "ink"), stroke_w=2.0),
            txt(76, 28, 64, 22, "{{ringer_mode}}", 13.5, "bold", dm("ink"), align="left", valign="center"),
            txt(76, 49, 64, 18, "Sound", 10.5, "medium", dm("muted"), align="left", valign="center"),
            txt(162, 26, 74, 18, "Volume", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(242, 26, 64, 18, "{{volume_media}}", 12, "bold", dm("ink"), align="right", valign="center"),
            shape_bar(162, 54, 144, 18, 9, dm("primary"), dm("highest"), "{{volume_media_pct}}"),
            shape_circle(320, 21, 58, dm("high")),
            icon_stroke("minus", 337, 38, 24, dm("ink"), sw=2.4),
            {"type": "path", "x": 386, "y": 19, "width": 62, "height": 62, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("primary")},
            icon_stroke("plus", 405, 38, 24, dm("on_pri"), sw=2.5),
        ],
        "touchZones": [
            {"id": "sv_ringer", "x": 0, "y": 0, "width": 156, "height": 100, "action": {"type": "toggle_ringer"}},
            {"id": "sv_sound", "x": 156, "y": 0, "width": 158, "height": 100, "action": uri_action("aether://volume")},
            {"id": "sv_voldown", "x": 314, "y": 0, "width": 68, "height": 100, "action": {"type": "volume_down"}},
            {"id": "sv_volup", "x": 382, "y": 0, "width": 78, "height": 100, "action": {"type": "volume_up"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("4x1-next-event"), "name": "Agenda & Alarm Strip", "author": p.author,
        "canvas": {"width": 460, "height": 100, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 460, 100, 28, dm("low")),
            shape_rect(12, 12, 76, 76, 20, dm("primary")),
            txt(12, 20, 76, 18, "{{day_short}}", 10.5, "bold", dm("on_pri"), align="center", valign="center", letter_spacing=0.06, uppercase=True),
            txt(12, 37, 76, 40, "{{day_num}}", 28, "black", dm("on_pri"), align="center", valign="center"),
            txt(102, 24, 236, 26, "{{cal_title}}", 15.5, "bold", dm("ink"), align="left", valign="center"),
            txt(102, 52, 236, 20, "{{cal_time}} · {{cal_countdown}}", 11.5, "medium", dm("muted"), align="left", valign="center"),
            shape_rect(348, 16, 100, 68, 18, dm("high")),
            icon_stroke("alarm", 387, 25, 22, dm("ink"), sw=2.1),
            txt(354, 52, 88, 22, "{{next_alarm_time}}", 12.5, "bold", dm("ink"), align="center", valign="center"),
        ],
        "touchZones": [
            {"id": "ne_calendar", "x": 0, "y": 0, "width": 344, "height": 100, "action": {"type": "open_uri", "uri": "aether://calendar"}},
            {"id": "ne_alarm", "x": 344, "y": 0, "width": 116, "height": 100, "action": {"type": "open_uri", "uri": "aether://clock"}},
        ],
    })

    # ================= EXPANSION SLOT 3: 2x2 (200x200) =================
    presets.append({
        "schemaVersion": 2, "id": wid("2x2-scallop-media"), "name": "Scallop Media Art", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            {"type": "path", "x": 0, "y": 0, "width": 200, "height": 200, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("base")},
            icon_stroke("music", 72, 72, 54, dm("muted"), sw=2.3),
            icon_fill("music_head1", 72, 72, 54, dm("muted")),
            icon_fill("music_head2", 72, 72, 54, dm("muted")),
            {"type": "path", "x": 0, "y": 0, "width": 200, "height": 200, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "maskMode": "clip_next"},
            {"type": "image", "x": 0, "y": 0, "width": 200, "height": 200, "src": "{{media_art}}", "scaleType": "crop"},
            shape_rect(96, 14, 92, 42, 21, dm("highest")),
            icon_fill("prev", 109, 24, 22, dm("ink")),
            icon_fill("next", 155, 24, 22, dm("ink")),
            shape_circle(12, 132, 56, dm("primary")),
            icon_fill("pause", 29, 149, 22, dm("on_pri"), visible_when='$if(mi(state)=PLAYING, 1, 0)$'),
            icon_fill("play", 30, 149, 22, dm("on_pri"), visible_when='$if(mi(state)=PLAYING, 0, 1)$'),
        ],
        "touchZones": [
            {"id": "sm_open", "x": 0, "y": 0, "width": 88, "height": 120, "action": {"type": "open_media_app"}},
            {"id": "sm_prev", "x": 88, "y": 0, "width": 56, "height": 80, "action": {"type": "media_prev"}},
            {"id": "sm_next", "x": 144, "y": 0, "width": 56, "height": 80, "action": {"type": "media_next"}},
            {"id": "sm_play", "x": 0, "y": 120, "width": 88, "height": 80, "action": {"type": "media_play_pause"}},
            {"id": "sm_open2", "x": 88, "y": 80, "width": 112, "height": 120, "action": {"type": "open_media_app"}},
        ],
    })

    dv_layers: list[dict[str, Any]] = [shape_rect(0, 0, 200, 200, 28, dm("low"))]
    dv_rows = [
        (16, "Battery", "{{battery}}%", "{{battery_pct}}"),
        (60, "Ram", "{{ram_used}}", "{{ram_pct}}"),
        (104, "Storage", "{{storage_used}}", "{{storage_pct}}"),
        (148, "Cpu", "{{cpu_used}}", "{{cpu_pct}}"),
    ]
    for ry, lbl, val, tok in dv_rows:
        dv_layers.extend([
            txt(16, ry, 108, 16, lbl, 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(124, ry, 60, 16, val, 11.5, "bold", dm("ink"), align="right", valign="center"),
            shape_bar(16, ry + 20, 168, 11, 5.5, dm("primary"), dm("highest"), tok),
        ])
    presets.append({
        "schemaVersion": 2, "id": wid("2x2-device-vitals"), "name": "Device Vitals 2×2", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": dv_layers,
        "touchZones": [
            {"id": "dv_refresh", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "refresh"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("2x2-volume-ringer"), "name": "Audio & Volume 2×2", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 200, 28, dm("low")),
            {"type": "path", "x": 14, "y": 14, "width": 82, "height": 82, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("primary")},
            icon_stroke("plus", 41, 41, 28, dm("on_pri"), sw=2.6),
            shape_circle(106, 16, 78, dm("high")),
            icon_stroke("minus", 131, 41, 28, dm("ink"), sw=2.5),
            shape_rect(14, 110, 172, 76, 38, dm("high")),
            shape_circle(24, 122, 52, ringer_dm("primary", "lowest")),
            *ringer_icon_layers(37, 135, 26, ringer_dm("on_pri", "ink"), stroke_w=2.1),
            txt(86, 124, 88, 22, "{{ringer_mode}}", 14.5, "bold", dm("ink"), align="left", valign="center"),
            txt(86, 148, 88, 18, "Vol {{volume_media}}", 11.5, "medium", dm("muted"), align="left", valign="center"),
        ],
        "touchZones": [
            {"id": "vr_volup", "x": 0, "y": 0, "width": 100, "height": 104, "action": {"type": "volume_up"}},
            {"id": "vr_voldown", "x": 100, "y": 0, "width": 100, "height": 104, "action": {"type": "volume_down"}},
            {"id": "vr_ringer", "x": 0, "y": 104, "width": 200, "height": 96, "action": {"type": "toggle_ringer"}},
        ],
    })

    # ================= EXPANSION SLOT 4: 4x2 (400x200) =================
    presets.append({
        "schemaVersion": 2, "id": wid("4x2-system-telemetry"), "name": "Device Telemetry Deck", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 200, 28, dm("low")),
            shape_rect(14, 14, 168, 172, 20, dm("base")),
            txt(26, 26, 90, 16, "{{device_model}}", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.04, uppercase=True),
            txt(122, 26, 48, 16, "{{refresh_rate}}", 11, "bold", dm("ink"), align="right", valign="center"),
            txt(26, 54, 144, 48, "{{battery}}%", 34, "black", dm("ink"), align="left", valign="center"),
            txt(26, 105, 144, 19, "{{battery_state}} · {{battery_temp}}", 11.5, "medium", dm("muted"), align="left", valign="center"),
            txt(26, 126, 144, 18, "{{battery_voltage}} · {{battery_health}}", 11, "medium", dm("muted"), align="left", valign="center"),
            shape_bar(26, 158, 144, 14, 7, dm("primary"), dm("highest"), "{{battery_pct}}"),
            txt(198, 22, 52, 16, "Ram", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(258, 22, 126, 18, "{{ram_used_gb}} / {{ram_total_gb}}", 11.5, "bold", dm("ink"), align="right", valign="center"),
            shape_bar(198, 46, 186, 14, 7, dm("primary"), dm("highest"), "{{ram_pct}}"),
            txt(198, 78, 66, 16, "Storage", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(272, 78, 112, 18, "{{storage_free}} free", 11.5, "bold", dm("ink"), align="right", valign="center"),
            shape_bar(198, 102, 186, 14, 7, dm("primary"), dm("highest"), "{{storage_pct}}"),
            txt(198, 134, 48, 16, "Cpu", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(254, 134, 130, 18, "{{cpu_used}} · Up {{uptime}}", 11.5, "bold", dm("ink"), align="right", valign="center"),
            shape_bar(198, 158, 186, 14, 7, dm("primary"), dm("highest"), "{{cpu_pct}}"),
        ],
        "touchZones": [
            {"id": "st_battery", "x": 0, "y": 0, "width": 188, "height": 200, "action": {"type": "open_uri", "uri": "aether://battery"}},
            {"id": "st_refresh", "x": 188, "y": 0, "width": 212, "height": 200, "action": {"type": "refresh"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("4x2-audio-buds"), "name": "Bluetooth & Audio Deck", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 200, 28, dm("low")),
            shape_rect(14, 14, 176, 172, 20, tf("bt")),
            icon_stroke("earbuds", 28, 28, 28, fg("bt", "on_pri", "muted"), sw=2.0),
            txt(64, 33, 114, 18, "Bluetooth", 10.5, "semibold", fg("bt", "on_pri", "muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(28, 70, 148, 22, "{{bt_device_name}}", 13.5, "bold", fg("bt"), align="left", valign="center"),
            txt(28, 96, 148, 48, "{{bt_device_battery}}", 34, "black", fg("bt"), align="left", valign="center"),
            txt(28, 150, 148, 20, "{{bluetooth_state}}", 11.5, "medium", fg("bt", "on_pri", "muted"), align="left", valign="center"),
            {"type": "path", "x": 204, "y": 14, "width": 82, "height": 82, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("primary")},
            icon_stroke("plus", 231, 41, 28, dm("on_pri"), sw=2.6),
            shape_circle(306, 15, 80, dm("high")),
            icon_stroke("minus", 332, 41, 28, dm("ink"), sw=2.5),
            shape_rect(204, 110, 182, 76, 22, dm("high")),
            *ringer_icon_layers(220, 127, 24, dm("ink"), stroke_w=2.0),
            txt(252, 127, 62, 22, "{{ringer_mode}}", 13, "bold", dm("ink"), align="left", valign="center"),
            txt(320, 127, 52, 22, "{{volume_media}}", 12, "bold", dm("muted"), align="right", valign="center"),
            shape_bar(220, 161, 150, 10, 5, dm("primary"), dm("lowest"), "{{volume_media_pct}}"),
        ],
        "touchZones": [
            {"id": "ab_bt", "x": 0, "y": 0, "width": 196, "height": 200, "action": {"type": "toggle_bluetooth"}},
            {"id": "ab_volup", "x": 196, "y": 0, "width": 102, "height": 104, "action": {"type": "volume_up"}},
            {"id": "ab_voldown", "x": 298, "y": 0, "width": 102, "height": 104, "action": {"type": "volume_down"}},
            {"id": "ab_ringer", "x": 196, "y": 104, "width": 204, "height": 96, "action": {"type": "toggle_ringer"}},
        ],
    })

    presets.append({
        "schemaVersion": 2, "id": wid("4x2-atmosphere-sun"), "name": "Sun & Atmosphere", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 200, 28, dm("low")),
            shape_rect(14, 14, 174, 172, 20, dm("base")),
            shape_circle(28, 34, 40, dm("primary")),
            icon_stroke("sunrise", 37, 43, 22, dm("on_pri"), sw=2.1),
            txt(78, 30, 96, 16, "Sunrise", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(78, 48, 96, 26, "{{weather_sunrise}}", 17, "bold", dm("ink"), align="left", valign="center"),
            {"type": "path", "x": 28, "y": 93, "width": 146, "height": 14, "viewportWidth": 160, "viewportHeight": 14, "pathData": WAVY_DIVIDER_PATH, "strokeColor": dm("outline"), "strokeWidth": 2.0, "strokeCap": "round"},
            txt(28, 126, 98, 16, "Sunset", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(28, 144, 98, 26, "{{weather_sunset}}", 17, "bold", dm("ink"), align="left", valign="center"),
            {"type": "path", "x": 134, "y": 126, "width": 40, "height": 40, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("high")},
            icon_stroke("sunset", 143, 135, 22, dm("ink"), sw=2.1),
            shape_rect(200, 14, 186, 80, 20, dm("high")),
            txt(216, 26, 82, 16, "Air Quality", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(304, 26, 68, 16, "{{weather_city}}", 11, "medium", dm("muted"), align="right", valign="center"),
            txt(216, 46, 80, 38, "{{weather_aqi}}", 28, "black", dm("ink"), align="left", valign="center"),
            shape_rect(200, 104, 88, 82, 20, dm("high")),
            icon_stroke("droplet", 212, 118, 18, dm("ink"), sw=2.0),
            txt(212, 140, 64, 24, "{{weather_humidity}}", 15.5, "bold", dm("ink"), align="left", valign="center"),
            txt(212, 163, 64, 16, "Humidity", 10, "medium", dm("muted"), align="left", valign="center"),
            shape_rect(298, 104, 88, 82, 20, dm("high")),
            icon_stroke("wind", 310, 118, 18, dm("ink"), sw=2.0),
            txt(310, 140, 68, 24, "{{weather_wind}}", 13, "bold", dm("ink"), align="left", valign="center"),
            txt(310, 163, 64, 16, "Wind", 10, "medium", dm("muted"), align="left", valign="center"),
        ],
        "touchZones": [
            {"id": "as_open", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://weather"}},
            {"id": "as_refresh", "x": 200, "y": 0, "width": 200, "height": 200, "action": {"type": "refresh_weather"}},
        ],
    })

    # ================= EXPANSION SLOT 5: 4x4 (400x400) =================
    presets.append({
        "schemaVersion": 2, "id": wid("4x4-media-audio-hub"), "name": "Expressive Media Hub", "author": p.author,
        "canvas": {"width": 400, "height": 400, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 400, 28, dm("low")),
            {"type": "path", "x": 18, "y": 18, "width": 168, "height": 168, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("high")},
            icon_stroke("music", 78, 78, 48, dm("muted"), sw=2.3),
            icon_fill("music_head1", 78, 78, 48, dm("muted")),
            icon_fill("music_head2", 78, 78, 48, dm("muted")),
            {"type": "path", "x": 18, "y": 18, "width": 168, "height": 168, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "maskMode": "clip_next"},
            {"type": "image", "x": 18, "y": 18, "width": 168, "height": 168, "src": "{{media_art}}", "scaleType": "crop"},
            txt(202, 22, 180, 16, "{{media_state}}", 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(202, 42, 180, 50, "{{media_title}}", 17.5, "bold", dm("ink"), align="left", valign="top", max_lines=2),
            txt(202, 96, 180, 20, "{{media_artist}}", 12, "medium", dm("muted"), align="left", valign="center"),
            shape_circle(202, 130, 50, dm("high")),
            icon_fill("prev", 216, 144, 22, dm("ink")),
            {"type": "path", "x": 262, "y": 125, "width": 60, "height": 60, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("primary")},
            icon_fill("pause", 280, 143, 24, dm("on_pri"), visible_when='$if(mi(state)=PLAYING, 1, 0)$'),
            icon_fill("play", 281, 143, 24, dm("on_pri"), visible_when='$if(mi(state)=PLAYING, 0, 1)$'),
            shape_circle(332, 130, 50, dm("high")),
            icon_fill("next", 346, 144, 22, dm("ink")),
            shape_rect(18, 204, 174, 178, 22, tf("bt")),
            icon_stroke("earbuds", 32, 220, 28, fg("bt", "on_pri", "muted"), sw=2.0),
            txt(68, 225, 112, 18, "Bluetooth", 10.5, "semibold", fg("bt", "on_pri", "muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(32, 266, 148, 22, "{{bt_device_name}}", 14, "bold", fg("bt"), align="left", valign="center"),
            txt(32, 294, 148, 48, "{{bt_device_battery}}", 34, "black", fg("bt"), align="left", valign="center"),
            txt(32, 348, 148, 18, "{{bluetooth_state}}", 11.5, "medium", fg("bt", "on_pri", "muted"), align="left", valign="center"),
            {"type": "path", "x": 206, "y": 204, "width": 82, "height": 82, "viewportWidth": 200, "viewportHeight": 200, "pathData": SCALLOP_12_PATH, "fillColor": dm("primary")},
            icon_stroke("plus", 233, 231, 28, dm("on_pri"), sw=2.6),
            shape_circle(302, 205, 80, dm("high")),
            icon_stroke("minus", 328, 231, 28, dm("ink"), sw=2.5),
            shape_rect(206, 300, 176, 82, 22, dm("high")),
            *ringer_icon_layers(222, 319, 24, dm("ink"), stroke_w=2.0),
            txt(254, 319, 60, 22, "{{ringer_mode}}", 13, "bold", dm("ink"), align="left", valign="center"),
            txt(320, 319, 48, 22, "{{volume_media}}", 12, "bold", dm("muted"), align="right", valign="center"),
            shape_bar(222, 355, 144, 10, 5, dm("primary"), dm("lowest"), "{{volume_media_pct}}"),
        ],
        "touchZones": [
            {"id": "mh_open", "x": 0, "y": 0, "width": 198, "height": 196, "action": {"type": "open_media_app"}},
            {"id": "mh_open_info", "x": 198, "y": 0, "width": 202, "height": 120, "action": {"type": "open_media_app"}},
            {"id": "mh_prev", "x": 198, "y": 120, "width": 60, "height": 76, "action": {"type": "media_prev"}},
            {"id": "mh_play", "x": 258, "y": 120, "width": 68, "height": 76, "action": {"type": "media_play_pause"}},
            {"id": "mh_next", "x": 326, "y": 120, "width": 74, "height": 76, "action": {"type": "media_next"}},
            {"id": "mh_bt", "x": 0, "y": 196, "width": 198, "height": 204, "action": {"type": "toggle_bluetooth"}},
            {"id": "mh_volup", "x": 198, "y": 196, "width": 100, "height": 98, "action": {"type": "volume_up"}},
            {"id": "mh_voldown", "x": 298, "y": 196, "width": 102, "height": 98, "action": {"type": "volume_down"}},
            {"id": "mh_ringer", "x": 198, "y": 294, "width": 202, "height": 106, "action": {"type": "toggle_ringer"}},
        ],
    })

    sh_layers: list[dict[str, Any]] = [
        shape_rect(0, 0, 400, 400, 28, dm("low")),
        txt(18, 16, 300, 26, "{{device_model}}", 18, "black", dm("ink"), align="left", valign="center"),
        txt(18, 42, 310, 18, "{{android_version}} · {{battery_state}} · {{battery_health}}", 11.5, "medium", dm("muted"), align="left", valign="center"),
        shape_circle(342, 18, 40, dm("high")),
        icon_stroke("refresh", 352, 28, 20, dm("ink"), sw=2.1),
        shape_rect(18, 72, 364, 180, 22, dm("base")),
        shape_rect(200, 90, 1, 144, 0.5, dm("highest")),
        shape_rect(34, 162, 332, 1, 0.5, dm("highest")),
    ]
    vitals_quads = [
        (34, 88, "Battery", "{{battery}}%", "{{battery_temp}} · {{battery_voltage}}", "{{battery_pct}}"),
        (216, 88, "Ram", "{{ram_used}}", "{{ram_used_gb}} / {{ram_total_gb}}", "{{ram_pct}}"),
        (34, 178, "Storage", "{{storage_used}}", "{{storage_free}} free", "{{storage_pct}}"),
        (216, 178, "Cpu", "{{cpu_used}}", "Up {{uptime}} · {{refresh_rate}}", "{{cpu_pct}}"),
    ]
    for qx, qy, qlbl, qval, qsub, qtok in vitals_quads:
        sh_layers.extend([
            txt(qx, qy, 88, 16, qlbl, 10.5, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.06, uppercase=True),
            txt(qx + 88, qy - 2, 62, 22, qval, 15, "black", dm("ink"), align="right", valign="center"),
            txt(qx, qy + 20, 150, 17, qsub, 10.5, "medium", dm("muted"), align="left", valign="center"),
            shape_bar(qx, qy + 44, 150, 12, 6, dm("primary"), dm("highest"), qtok),
        ])
    sh_tiles = [
        (18, "powersave", "power_save", "Saver", "{{power_save}}"),
        (111, "autorotate", "rotate", "Rotate", "{{autorotate_state}}"),
        (204, "nfc", "nfc", "NFC", "{{nfc_state}}"),
        (297, "location", "location", "Location", "{{location_state}}"),
    ]
    for tx, nck, ic, ttl, st in sh_tiles:
        sh_layers.extend(toggle_tile(p, tx, 266, 85, 116, 22, nck, ic, ttl, st, icon_size=24))
    presets.append({
        "schemaVersion": 2, "id": wid("4x4-system-hub"), "name": "System & Utility Hub", "author": p.author,
        "canvas": {"width": 400, "height": 400, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": sh_layers,
        "touchZones": [
            {"id": "sh_battery", "x": 0, "y": 0, "width": 200, "height": 162, "action": {"type": "open_uri", "uri": "aether://battery"}},
            {"id": "sh_refresh", "x": 200, "y": 0, "width": 200, "height": 258, "action": {"type": "refresh"}},
            {"id": "sh_refresh2", "x": 0, "y": 162, "width": 200, "height": 96, "action": {"type": "refresh"}},
            {"id": "sh_powersave", "x": 0, "y": 258, "width": 100, "height": 142, "action": {"type": "toggle_power_save"}},
            {"id": "sh_rotate", "x": 100, "y": 258, "width": 100, "height": 142, "action": {"type": "toggle_auto_rotate"}},
            {"id": "sh_nfc", "x": 200, "y": 258, "width": 100, "height": 142, "action": {"type": "toggle_nfc"}},
            {"id": "sh_location", "x": 300, "y": 258, "width": 100, "height": 142, "action": {"type": "toggle_location"}},
        ],
    })

    st_layers: list[dict[str, Any]] = [
        shape_rect(0, 0, 400, 400, 28, dm("low")),
        shape_rect(18, 18, 92, 84, 22, dm("primary")),
        txt(18, 28, 92, 18, "{{day_short}}", 11.5, "bold", dm("on_pri"), align="center", valign="center", letter_spacing=0.06, uppercase=True),
        txt(18, 46, 92, 46, "{{day_num}}", 32, "black", dm("on_pri"), align="center", valign="center"),
        txt(124, 22, 146, 18, "{{month_full}} {{year}}", 11, "semibold", dm("muted"), align="left", valign="center", letter_spacing=0.05, uppercase=True),
        txt(124, 42, 146, 36, "{{time:HH:mm}}", 26, "black", dm("ink"), align="left", valign="center"),
        shape_bar(124, 86, 142, 6, 3, dm("primary"), dm("highest"), "{{day_pct}}"),
        shape_rect(280, 18, 102, 84, 22, dm("high")),
        icon_stroke("alarm", 320, 31, 22, dm("ink"), sw=2.1),
        txt(286, 58, 90, 22, "{{next_alarm_time}}", 13, "bold", dm("ink"), align="center", valign="center"),
    ]
    st_events = [
        (120, "", None),
        (178, "2", '$if(ci(title, 1)!="", 1, 0)$'),
        (236, "3", '$if(ci(title, 2)!="", 1, 0)$'),
    ]
    for ry, idx_s, vis in st_events:
        st_layers.extend([
            shape_rect(18, ry, 364, 50, 16, dm("high"), visible_when=vis),
            shape_rect(30, ry + 12, 4, 26, 2, dm("primary" if not idx_s else "outline"), visible_when=vis),
            txt(44, ry + 7, 238, 20, f"{{{{cal{idx_s}_title}}}}", 13.5, "bold", dm("ink"), align="left", valign="center", visible_when=vis),
            txt(44, ry + 27, 238, 16, f"{{{{cal{idx_s}_countdown}}}} · {{{{cal{idx_s}_date}}}}", 10.5, "medium", dm("muted"), align="left", valign="center", visible_when=vis),
            txt(290, ry + 14, 78, 22, f"{{{{cal{idx_s}_time}}}}", 12, "bold", dm("ink"), align="right", valign="center", visible_when=vis),
        ])
    st_tools = [
        (18, "high", "ink", "search", "Search"),
        (111, "primary", "on_pri", "sparkle", "Gemini"),
        (204, "high", "ink", "note", "Notes"),
        (297, "high", "ink", "camera", "Camera"),
    ]
    for tx, bg_r, fg_r, ic, lbl in st_tools:
        st_layers.append(shape_rect(tx, 306, 85, 76, 20, dm(bg_r)))
        if ic == "sparkle":
            st_layers.append(icon_fill(ic, tx + 30.5, 319, 24, dm(fg_r)))
        else:
            st_layers.append(icon_stroke(ic, tx + 30.5, 319, 24, dm(fg_r), sw=2.1))
        st_layers.append(txt(tx + 6, 350, 73, 18, lbl, 11.5, "bold", dm(fg_r), align="center", valign="center"))
    presets.append({
        "schemaVersion": 2, "id": wid("4x4-schedule-tools-hub"), "name": "Daily Schedule & Tools", "author": p.author,
        "canvas": {"width": 400, "height": 400, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": st_layers,
        "touchZones": [
            {"id": "dt_calendar_top", "x": 0, "y": 0, "width": 116, "height": 108, "action": {"type": "open_uri", "uri": "aether://calendar"}},
            {"id": "dt_clock_top", "x": 116, "y": 0, "width": 284, "height": 108, "action": {"type": "open_uri", "uri": "aether://clock"}},
            {"id": "dt_events", "x": 0, "y": 108, "width": 400, "height": 190, "action": {"type": "open_uri", "uri": "aether://calendar"}},
            {"id": "dt_search", "x": 0, "y": 298, "width": 100, "height": 102, "action": {"type": "open_uri", "uri": "aether://search"}},
            {"id": "dt_gemini", "x": 100, "y": 298, "width": 100, "height": 102, "action": {"type": "open_uri", "uri": "aether://gemini"}},
            {"id": "dt_notes", "x": 200, "y": 298, "width": 100, "height": 102, "action": {"type": "open_uri", "uri": "aether://notes"}},
            {"id": "dt_camera", "x": 300, "y": 298, "width": 100, "height": 102, "action": {"type": "open_uri", "uri": "aether://camera"}},
        ],
    })

    # =====================================================================
    # EXPANSION 2 (+7 Live Clock & Calendar Widgets → 42 total)
    # =====================================================================
    # 1. Floating Circle Analog Clock (2x2)
    presets.append({
        "schemaVersion": 2, "id": wid("2x2-circle-clock"), "name": "Minimal Circle Clock", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 100, "backgroundColor": "#00000000"},
        "layers": [
            shape_circle(0, 0, 200, dm("low")),
            {"type": "shape", "shape": "pill", "x": 93, "y": 28, "width": 14, "height": 82, "fillColor": dm("muted"), "rotation": "{{minute_angle}}", "pivotX": 0.5, "pivotY": 0.878},
            {"type": "shape", "shape": "pill", "x": 92, "y": 46, "width": 16, "height": 64, "fillColor": dm("ink"), "rotation": "{{hour_angle}}", "pivotX": 0.5, "pivotY": 0.84375},
            shape_circle(85, 85, 30, dm("ink")),
            shape_circle(94, 94, 12, dm("low")),
        ],
        "touchZones": [
            {"id": "cc2_open", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://clock"}},
        ],
    })

    # 2. Live 6x7 Monthly Calendar (2x2)
    presets.append({
        "schemaVersion": 2, "id": wid("2x2-month-calendar"), "name": "Monthly Calendar", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 200, 200, 28, dm("low")),
            txt(16, 10, 82, 24, "{{month_short}}", 15.5, "bold", dm("ink"), align="right", valign="center"),
            txt(104, 10, 80, 24, "{{year}}", 15.5, "medium", dm("muted"), align="left", valign="center"),
            *build_month_grid_layers(p, gx=12, gy=38, gw=176, gh=150, font_size=11.0, pill_size=20, pill_r=6),
        ],
        "touchZones": [
            {"id": "mc_open", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://calendar"}},
        ],
    })

    # 3. Transparent Floating Editorial Day Strip & Clock (2x2)
    presets.append({
        "schemaVersion": 2, "id": wid("2x2-day-strip-clock"), "name": "Editorial Day Strip", "author": p.author,
        "canvas": {"width": 200, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            txt(10, 6, 180, 20, "{{greeting}}", 13.5, "semibold", p.wp_pick("muted"), align="left", valign="center"),
            txt(10, 27, 180, 25, "{{time:HH:mm}}", 17.5, "bold", p.wp_pick("muted"), align="left", valign="center"),
            txt(8, 49, 184, 72, "{{date:EEE}}.", 50, "black", p.wp_pick("ink"), align="left", valign="center"),
            txt(10, 121, 180, 22, "{{date:MMMM, yyyy}}", 14.5, "semibold", p.wp_pick("primary"), align="left", valign="center"),
            shape_circle(8, 151, 42, dm("high")),
            txt(8, 160, 42, 24, f"$if({{{{day_num}}}}>1,{{{{day_num}}}}-1,{PREV_DIM_EXPR})$", 15.5, "bold", dm("ink"), align="center", valign="center"),
            shape_circle(55, 151, 42, dm("primary")),
            txt(55, 160, 42, 24, "{{date:d}}", 15.5, "bold", dm("on_pri"), align="center", valign="center"),
            shape_circle(102, 151, 42, dm("high")),
            txt(102, 160, 42, 24, f"$if({{{{day_num}}}}+1<={DIM_EXPR},{{{{day_num}}}}+1,1)$", 15.5, "bold", dm("ink"), align="center", valign="center"),
            shape_circle(149, 151, 42, dm("high")),
            txt(149, 160, 42, 24, f"$if({{{{day_num}}}}+2<={DIM_EXPR},{{{{day_num}}}}+2,{{{{day_num}}}}+2-{DIM_EXPR})$", 15.5, "bold", dm("ink"), align="center", valign="center"),
        ],
        "touchZones": [
            {"id": "ds_clock", "x": 0, "y": 0, "width": 200, "height": 120, "action": {"type": "open_uri", "uri": "aether://clock"}},
            {"id": "ds_calendar", "x": 0, "y": 120, "width": 200, "height": 80, "action": {"type": "open_uri", "uri": "aether://calendar"}},
        ],
    })

    # 4. Split Analog Clock & Live Monthly Calendar (4x2)
    presets.append({
        "schemaVersion": 2, "id": wid("4x2-clock-calendar"), "name": "Clock & Calendar", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            shape_rect(0, 0, 400, 200, 28, dm("low")),
            txt(66, 12, 60, 36, "12", 26, "black", dm("muted"), align="center", valign="center"),
            txt(66, 152, 60, 36, "6", 26, "black", dm("muted"), align="center", valign="center"),
            txt(16, 82, 34, 36, "9", 26, "black", dm("muted"), align="center", valign="center"),
            txt(142, 82, 34, 36, "3", 26, "black", dm("muted"), align="center", valign="center"),
            {"type": "shape", "shape": "pill", "x": 92.5, "y": 50, "width": 7, "height": 58, "fillColor": dm("muted"), "rotation": "{{minute_angle}}", "pivotX": 0.5, "pivotY": 0.8621},
            {"type": "shape", "shape": "pill", "x": 90.5, "y": 60, "width": 11, "height": 48, "fillColor": dm("ink"), "rotation": "{{hour_angle}}", "pivotX": 0.5, "pivotY": 0.8333},
            shape_circle(89, 93, 14, dm("ink")),
            shape_circle(93, 97, 6, dm("low")),
            {
                "type": "path", "x": 192, "y": 20, "width": 12, "height": 160,
                "viewportWidth": 20, "viewportHeight": 160,
                "pathData": WAVY_V_DIVIDER_PATH, "strokeColor": dm("outline"), "strokeWidth": 2.4, "strokeCap": "round",
            },
            txt(214, 12, 74, 22, "{{month_short}}", 14.5, "bold", dm("ink"), align="left", valign="center"),
            txt(330, 12, 58, 22, "{{year}}", 14.5, "semibold", dm("muted"), align="right", valign="center"),
            *build_month_grid_layers(p, gx=210, gy=38, gw=178, gh=150, font_size=10.8, pill_size=20, pill_r=6),
        ],
        "touchZones": [
            {"id": "cc4_clock", "x": 0, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://clock"}},
            {"id": "cc4_calendar", "x": 200, "y": 0, "width": 200, "height": 200, "action": {"type": "open_uri", "uri": "aether://calendar"}},
        ],
    })

    # 5. Bauhaus Modular Vector Digital Clock (4x2, transparent floating)
    clock_slots_4 = [
        (18, "hour_d1", range(3)),
        (106, "hour_d2", range(10)),
        (214, "min_d1", range(6)),
        (302, "min_d2", range(10)),
    ]
    presets.append({
        "schemaVersion": 2, "id": wid("4x2-bauhaus-clock"), "name": "Bauhaus Digital Clock", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            txt(40, 10, 320, 28, "{{date:EEE, d MMM}}", 19, "semibold", p.wp_pick("primary"), align="center", valign="center"),
            *build_digit_slot_layers(
                clock_slots_4, y=54, w=80, h=120, vp_w=100, vp_h=150,
                digit_paths=BAUHAUS_DIGITS, fill_color=p.wp_pick("ink"), dot_color=p.bauhaus_dot(), fill_type="evenOdd",
            ),
        ],
        "touchZones": [
            {"id": "bh_open", "x": 0, "y": 0, "width": 400, "height": 200, "action": {"type": "open_uri", "uri": "aether://clock"}},
        ],
    })

    # 6. Mosaic Block Vector Digital Clock (4x2, transparent floating)
    presets.append({
        "schemaVersion": 2, "id": wid("4x2-mosaic-clock"), "name": "Mosaic Block Clock", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            txt(40, 10, 320, 28, "{{date:EEE, d MMM}}", 19, "semibold", p.wp_pick("primary"), align="center", valign="center"),
            *build_digit_slot_layers(
                clock_slots_4, y=54, w=80, h=120, vp_w=100, vp_h=150,
                digit_paths=MOSAIC_DIGITS, fill_color=p.wp_pick("ink"),
            ),
        ],
        "touchZones": [
            {"id": "mb_open", "x": 0, "y": 0, "width": 400, "height": 200, "action": {"type": "open_uri", "uri": "aether://clock"}},
        ],
    })

    # 7. Reverse-Contrast Editorial Display Clock (4x2, transparent floating)
    ed_slots = [
        (16, "hour_d1", range(3)),
        (102, "hour_d2", range(10)),
        (218, "min_d1", range(6)),
        (304, "min_d2", range(10)),
    ]
    presets.append({
        "schemaVersion": 2, "id": wid("4x2-editorial-clock"), "name": "Editorial Display Clock", "author": p.author,
        "canvas": {"width": 400, "height": 200, "cornerRadius": 28, "backgroundColor": "#00000000"},
        "layers": [
            *build_digit_slot_layers(
                ed_slots, y=28, w=80, h=144, vp_w=100, vp_h=160,
                digit_paths=EDITORIAL_DIGITS, fill_color=p.wp_pick("ink"), fill_type="evenOdd",
            ),
            shape_rect(198.5, 62, 3, 28, 1.5, p.wp_pick("primary")),
            shape_rect(198.5, 110, 3, 28, 1.5, p.wp_pick("primary")),
        ],
        "touchZones": [
            {"id": "ed_open", "x": 0, "y": 0, "width": 400, "height": 200, "action": {"type": "open_uri", "uri": "aether://clock"}},
        ],
    })

    palette_meta = p.export_palette_metadata()
    for preset in presets:
        preset["palette"] = {
            "name": palette_meta["name"],
            "active": dict(palette_meta["active"]),
            "contrast": dict(palette_meta["contrast"]),
        }
        preset["layers"] = organize_layers_into_groups(preset)

    return presets


def _is_full_bleed_rect_backdrop(layer: dict[str, Any], cw: float, ch: float) -> bool:
    if layer.get("type") != "shape" or layer.get("shape") != "rect":
        return False
    if layer.get("maskMode", "none") != "none":
        return False
    if float(layer.get("strokeWidth", 0) or 0) > 0:
        return False
    return (
        float(layer.get("x", 0) or 0) <= 4.0
        and float(layer.get("y", 0) or 0) <= 4.0
        and float(layer.get("width", 0) or 0) >= cw - 8.0
        and float(layer.get("height", 0) or 0) >= ch - 8.0
    )


def _split_atomic_layer_units(layers: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Keep clip_next mask layers paired with their immediately following target layer."""
    units: list[list[dict[str, Any]]] = []
    i = 0
    while i < len(layers):
        cur = layers[i]
        if cur.get("maskMode") == "clip_next" and i + 1 < len(layers):
            units.append([cur, layers[i + 1]])
            i += 2
        else:
            units.append([cur])
            i += 1
    return units


def _classify_atomic_unit(unit: list[dict[str, Any]], preset_id: str) -> str:
    raw = json.dumps(unit, ensure_ascii=False)
    if any(l.get("type") == "image" for l in unit):
        return "Media Art"
    if any(k in raw for k in ("nc(", "si(ringer)", "bi(charging)")):
        return "Controls & Toggles"
    if any(l.get("type") == "shape" and l.get("shape") in ("bar", "arc") for l in unit):
        return "Meters & Bars"
    if "4x2-bauhaus-clock" in preset_id and len(unit) == 1 and unit[0].get("type") == "path":
        # Bauhaus dots use a dedicated accent color distinct from digit bodies
        if unit[0].get("fillType") != "evenOdd":
            return "Accent & Dots"
        return "Clock Digits"
    if any(
        l.get("type") == "path"
        and any(tok in str(l.get("visibleWhen", "")) for tok in ("hour_d", "min_d"))
        for l in unit
    ):
        return "Clock Digits"
    if "4x2-editorial-clock" in preset_id and len(unit) == 1 and unit[0].get("type") == "shape":
        return "Accent & Dots"
    if any(l.get("type") == "path" for l in unit):
        return "Icons"
    if any(l.get("type") == "text" for l in unit):
        return "Date & Labels"
    return "Tiles & Shapes"


def _make_group(name: str, cw: float, ch: float, children: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "group",
        "name": name,
        "x": 0,
        "y": 0,
        "width": cw,
        "height": ch,
        "layoutMode": "free",
        "children": children,
    }


def _unit_bbox(unit: list[dict[str, Any]]) -> tuple[float, float, float, float]:
    xs1 = [float(l.get("x", 0) or 0) for l in unit]
    ys1 = [float(l.get("y", 0) or 0) for l in unit]
    xs2 = [float(l.get("x", 0) or 0) + float(l.get("width", 0) or 0) for l in unit]
    ys2 = [float(l.get("y", 0) or 0) + float(l.get("height", 0) or 0) for l in unit]
    return (min(xs1), min(ys1), max(xs2), max(ys2))


def _boxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] < b[2] - 0.5 and a[2] > b[0] + 0.5 and a[1] < b[3] - 0.5 and a[3] > b[1] + 0.5


_CAT_Z_ORDER: dict[str, int] = {
    "Tiles & Shapes": 0,
    "Media Art": 1,
    "Meters & Bars": 2,
    "Clock Digits": 3,
    "Accent & Dots": 4,
    "Controls & Toggles": 5,
    "Icons": 6,
    "Date & Labels": 7,
}


def _exclusive_vis_pair(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> bool:
    """Return True if two single-layer units are gated by different values of the same token."""
    if len(a) != 1 or len(b) != 1:
        return False
    va = str(a[0].get("visibleWhen") or "")
    vb = str(b[0].get("visibleWhen") or "")
    if not va or not vb:
        return False
    ma = re.fullmatch(r"\$if\(\{\{([a-z0-9_]+)\}\}=(-?\d+),1,0\)\$", va.replace(" ", ""))
    mb = re.fullmatch(r"\$if\(\{\{([a-z0-9_]+)\}\}=(-?\d+),1,0\)\$", vb.replace(" ", ""))
    return bool(ma and mb and ma.group(1) == mb.group(1) and ma.group(2) != mb.group(2))


def _check_order_safe(
    indexed: list[tuple[int, str, list[dict[str, Any]], tuple[float, float, float, float]]],
    ordered: list[tuple[int, str, list[dict[str, Any]], tuple[float, float, float, float]]],
) -> bool:
    for pos_i in range(len(ordered)):
        oi, _, ui, bi = ordered[pos_i]
        for pos_j in range(pos_i + 1, len(ordered)):
            oj, _, uj, bj = ordered[pos_j]
            if oi > oj and _boxes_overlap(bi, bj) and not _exclusive_vis_pair(ui, uj):
                return False
    return True


def _merge_safe_category_order(
    classified: list[tuple[str, list[dict[str, Any]]]]
) -> list[tuple[str, list[dict[str, Any]]]] | None:
    """Try clean semantic category buckets using natural z-order or first-seen order."""
    indexed = [(idx, cat, unit, _unit_bbox(unit)) for idx, (cat, unit) in enumerate(classified)]
    # 1) Try natural visual stack order (Tiles/Shapes behind Icons & Labels, Digits behind Accent & Dots)
    z_cats = sorted({cat for _, cat, _, _ in indexed}, key=lambda c: _CAT_Z_ORDER.get(c, 50))
    z_ordered = [item for cat in z_cats for item in indexed if item[1] == cat]
    if _check_order_safe(indexed, z_ordered):
        return [(cat, unit) for _, cat, unit, _ in z_ordered]
    # 2) Try first-seen category order
    seen_cats: list[str] = []
    for _, cat, _, _ in indexed:
        if cat not in seen_cats:
            seen_cats.append(cat)
    seen_ordered = [item for cat in seen_cats for item in indexed if item[1] == cat]
    if _check_order_safe(indexed, seen_ordered):
        return [(cat, unit) for _, cat, unit, _ in seen_ordered]
    return None


def organize_layers_into_groups(preset: dict[str, Any]) -> list[dict[str, Any]]:
    """Wrap widget layers in a z-order-safe hierarchy while keeping full-bleed rect backdrop at root[0]."""
    layers = preset.get("layers", [])
    if not layers or any(l.get("type") == "group" for l in layers):
        return layers
    cw = preset["canvas"]["width"]
    ch = preset["canvas"]["height"]
    pid = str(preset.get("id", ""))

    backdrop: list[dict[str, Any]] = []
    body = layers
    if _is_full_bleed_rect_backdrop(layers[0], float(cw), float(ch)):
        backdrop = [layers[0]]
        body = layers[1:]

    if not body:
        return layers

    units = _split_atomic_layer_units(body)
    classified = [(_classify_atomic_unit(u, pid), u) for u in units]

    subgroups: list[dict[str, Any]] = []
    merged = _merge_safe_category_order(classified)
    if merged is not None:
        buckets: dict[str, list[dict[str, Any]]] = {}
        for cat, unit in merged:
            buckets.setdefault(cat, []).extend(unit)
        for cat, items in buckets.items():
            subgroups.append(_make_group(cat, cw, ch, items))
    else:
        # Preserve strict z-order by grouping contiguous runs of identical semantic roles
        cur_cat: str | None = None
        cur_items: list[dict[str, Any]] = []
        run_counts: Counter[str] = Counter()
        for cat, unit in classified:
            if cat != cur_cat:
                if cur_cat is not None and cur_items:
                    run_counts[cur_cat] += 1
                    label = cur_cat if run_counts[cur_cat] == 1 else f"{cur_cat} {run_counts[cur_cat]}"
                    subgroups.append(_make_group(label, cw, ch, cur_items))
                cur_cat = cat
                cur_items = list(unit)
            else:
                cur_items.extend(unit)
        if cur_cat is not None and cur_items:
            run_counts[cur_cat] += 1
            label = cur_cat if run_counts[cur_cat] == 1 else f"{cur_cat} {run_counts[cur_cat]}"
            subgroups.append(_make_group(label, cw, ch, cur_items))

    if len(subgroups) == 1:
        return backdrop + subgroups
    return backdrop + [_make_group("Content", cw, ch, subgroups)]


build_all_20 = build_all_42
build_all_35 = build_all_42


# ---------------------------------------------------------------------------
# Strict Built-In Static Audit
# ---------------------------------------------------------------------------
def audit_presets(presets: list[dict[str, Any]]) -> None:
    """Validate strict parity, anti-fringe, unit formatting, and M3 invariants."""
    errors: list[str] = []
    slots: Counter[tuple[int, int]] = Counter()
    if len(presets) != 42:
        errors.append(f"Expected 42 presets, got {len(presets)}")

    for data in presets:
        pid = str(data["id"])
        cw, ch = int(data["canvas"]["width"]), int(data["canvas"]["height"])
        if (cw, ch) not in ALLOWED_SLOTS:
            errors.append(f"{pid}: unexpected canvas {cw}x{ch}")
        slots[(cw, ch)] += 1

        if data["canvas"].get("backgroundColor") != "#00000000":
            errors.append(f"{pid}: canvas.backgroundColor must be '#00000000'")
        if "globals" in data:
            errors.append(f"{pid}: contains legacy 'globals'")

        raw = json.dumps(data, ensure_ascii=False)
        if "si(darkmode)" in raw:
            errors.append(f"{pid}: contains forbidden adaptive 'si(darkmode)' expression (use static theme palette)")
        if "lerpColor" in raw or "anim(" in raw or "animX" in raw or "animY" in raw:
            errors.append(f"{pid}: contains lerpColor/anim (use state-only crossfade)")
        for bad in BAD_DOUBLE_UNITS:
            if bad in raw:
                errors.append(f"{pid}: double unit suffix '{bad}'")

        def _audit_uri_value(raw_uri: Any, ctx: str) -> None:
            if not isinstance(raw_uri, str) or not raw_uri.strip():
                errors.append(f"{pid}: {ctx} must be a non-empty URI")
                return
            u = raw_uri.strip()
            if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in u) or ":" not in u:
                errors.append(f"{pid}: {ctx} invalid URI '{u}'")
                return
            scheme, rest = u.split(":", 1)
            sl = scheme.lower()
            if not URI_SCHEME_RE.match(sl) or sl in BLOCKED_URI_SCHEMES or not rest.strip():
                errors.append(f"{pid}: {ctx} blocked or invalid scheme '{sl}:'")

        def _audit_action(action: Any, ctx: str) -> None:
            if isinstance(action, dict) and action.get("type") == "open_uri":
                _audit_uri_value(action.get("uri"), f"{ctx}.uri")
                if "fallbackUri" in action and action["fallbackUri"] is not None:
                    _audit_uri_value(action["fallbackUri"], f"{ctx}.fallbackUri")

        _audit_action(data.get("defaultTapAction"), "defaultTapAction")

        seen_tz: set[str] = set()
        for tz in data.get("touchZones", []):
            if tz["id"] in seen_tz:
                errors.append(f"{pid}: duplicate touchZone id {tz['id']}")
            seen_tz.add(tz["id"])
            if tz["width"] < 56 or tz["height"] < 56:
                errors.append(f"{pid}: touchZone {tz['id']} too small ({tz['width']}x{tz['height']})")
            _audit_action(tz.get("action"), f"touchZone[{tz['id']}].action")

        def _audit_layers(layer_list: list[dict[str, Any]], prefix: str) -> None:
            for i, layer in enumerate(layer_list):
                ctx = f"{prefix}[{i}]"
                _audit_action(layer.get("onTap"), f"{ctx}.onTap")
                lt = layer.get("type")
                if lt == "group":
                    _audit_layers(layer.get("children", []), f"{ctx}.children")
                    continue
                if lt == "shape" and layer.get("shape") == "rect":
                    if layer.get("strokeWidth", 0) > 0 and layer.get("width", 0) >= cw - 4 and layer.get("height", 0) >= ch - 4:
                        errors.append(f"{pid}: outer stroked border rect at {ctx}")
                if lt == "path":
                    pd = str(layer.get("pathData", ""))
                    bad_cmds = sorted({ch for ch in re.findall(r"[A-Za-z]", pd) if ch not in {"M", "L", "C", "A", "Z"}})
                    if bad_cmds:
                        errors.append(f"{pid}: path {ctx} uses unsupported SVG commands {bad_cmds} (strictly M/L/C/A/Z)")
                if lt == "text":
                    txt_val = str(layer.get("text", ""))
                    if re.search(r"\{\{weather[^}]*_icon\}\}", txt_val):
                        errors.append(f"{pid}: raw weather icon emoji text '{txt_val}' at {ctx}")

        _audit_layers(data.get("layers", []), "layers")

    if dict(slots) != EXPECTED_SLOT_COUNTS:
        errors.append(f"Expected slot distribution {dict(sorted(EXPECTED_SLOT_COUNTS.items()))}, got {dict(sorted(slots.items()))}")

    if errors:
        raise AssertionError("Widget static audit failed:\n  - " + "\n  - ".join(errors))


def write_widgets_in_place(presets: list[dict[str, Any]], out_dir: Path, clean: bool = False) -> Path:
    if clean and out_dir.is_dir():
        for child in out_dir.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            elif child.suffix.lower() in {".json", ".aether", ".zip"}:
                child.unlink()
    out_dir.mkdir(parents=True, exist_ok=True)
    for preset in presets:
        folder = out_dir / str(preset["id"])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "preset.json").write_text(
            json.dumps(preset, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return out_dir


def generate_for_theme(
    theme_dir: Path,
    cfg: dict[str, Any] | None = None,
    *,
    palette_override: str | None = None,
    accent_override: str | None = None,
    author_override: str | None = None,
    id_prefix_override: str | None = None,
    mode_override: str | None = None,
    out_override: Path | None = None,
    clean: bool = False,
) -> Path:
    """Resolve theme configuration, generate 42 static audited widgets, and write preset.json files."""
    if cfg is None:
        cfg_path = theme_dir / "theme.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.is_file() else {}

    roles = resolve_palette(palette_arg=palette_override, accent_arg=accent_override, theme_cfg=cfg)
    widget_mode = resolve_widget_mode(
        cfg,
        mode_override=mode_override,
        palette_arg=palette_override,
        accent_arg=accent_override,
    )
    for warn in audit_wallpaper_widget_contrast(roles, widget_mode, cfg):
        print(f"WARN: {warn}", file=sys.stderr)
    author = str(author_override or cfg.get("widgetAuthor") or cfg.get("author") or "MTZ-Engine")

    if id_prefix_override is not None:
        prefix = sanitize_id_prefix(id_prefix_override)
    elif cfg.get("widgetIdPrefix"):
        prefix = sanitize_id_prefix(str(cfg["widgetIdPrefix"]))
    elif theme_dir.name == "material-mono" or (
        not accent_override and not palette_override and not cfg.get("widgetPalette") and not cfg.get("widgetAccent")
    ):
        prefix = "mm"
    else:
        prefix = sanitize_id_prefix(theme_dir.name[:16])

    wp_mode_raw = str(cfg.get("wallpaperMode") or "dark").strip().lower()
    wp_mode = wp_mode_raw if wp_mode_raw in ("dark", "light") else "dark"
    pal_label = str(
        palette_override
        or (cfg.get("widgetPalette") if isinstance(cfg.get("widgetPalette"), str) else None)
        or (cfg.get("widgetAccent") if cfg.get("widgetAccent") else None)
        or accent_override
        or "material-mono"
    )
    presets = build_all_42(
        PaletteTheme(
            roles=roles,
            author=author,
            id_prefix=prefix,
            mode=widget_mode,
            wallpaper_mode=wp_mode,
            palette_name=pal_label,
        )
    )
    audit_presets(presets)

    raw_widgets_dir = cfg.get("widgetsDir")
    if out_override is not None:
        out_dir = out_override
    elif raw_widgets_dir:
        p_w = Path(str(raw_widgets_dir))
        out_dir = p_w if p_w.is_absolute() else (theme_dir / p_w).resolve()
    else:
        out_dir = theme_dir / "widgets"

    return write_widgets_in_place(presets, out_dir, clean=clean)


# ---------------------------------------------------------------------------
# Optional Cross-Platform Contact-Sheet Preview Renderer (--preview)
# ---------------------------------------------------------------------------
_FONT_CANDIDATES: dict[str, tuple[str, ...]] = {
    "bold": (
        "C:/Windows/Fonts/segoeuib.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ),
    "normal": (
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ),
    "light": (
        "C:/Windows/Fonts/segoeuil.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-ExtraLight.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ),
}


def _render_formula_eval(expr: str, ctx: dict[str, Any]) -> str:
    """Recursive-descent evaluator mirroring FormulaEvaluator.kt for preview rendering & tests."""
    s = expr.strip()
    if not s:
        return ""
    pos = 0
    n = len(s)

    def skip_ws() -> None:
        nonlocal pos
        while pos < n and s[pos].isspace():
            pos += 1

    def to_bool(v: str) -> bool:
        c = v.strip().upper()
        if c in ("", "0", "0.0", "FALSE", "NEVER", "REMOVE", "OFF", "NO"):
            return False
        try:
            return float(c) != 0.0
        except ValueError:
            return True

    def fmt_num(val: float) -> str:
        if math.isnan(val) or math.isinf(val):
            return "0"
        r = int(round(val))
        if abs(val - r) < 1e-4:
            return str(r)
        return f"{val:.3f}".rstrip("0").rstrip(".")

    def compare(left: str, right: str, op: str) -> bool:
        try:
            ln, rn = float(left.strip()), float(right.strip())
            if op == "=":
                return abs(ln - rn) < 1e-6
            if op == "!=":
                return abs(ln - rn) >= 1e-6
            if op == "<":
                return ln < rn
            if op == "<=":
                return ln <= rn
            if op == ">":
                return ln > rn
            if op == ">=":
                return ln >= rn
        except ValueError:
            l, r = left.strip().lower(), right.strip().lower()
            if op == "=":
                return l == r
            if op == "!=":
                return l != r
            if op == "<":
                return l < r
            if op == "<=":
                return l <= r
            if op == ">":
                return l > r
            if op == ">=":
                return l >= r
        return False

    def read_balanced_args() -> list[str]:
        nonlocal pos
        pos += 1  # skip '('
        args: list[str] = []
        buf: list[str] = []
        depth_p = 0
        in_q = False
        qch = '"'
        while pos < n:
            c = s[pos]
            pos += 1
            if in_q:
                buf.append(c)
                if c == qch:
                    in_q = False
            elif c in ('"', "'"):
                in_q = True
                qch = c
                buf.append(c)
            elif c == "(":
                depth_p += 1
                buf.append(c)
            elif c == ")":
                if depth_p == 0:
                    last = "".join(buf).strip()
                    if last or args:
                        args.append(last)
                    return args
                depth_p -= 1
                buf.append(c)
            elif c == "," and depth_p == 0:
                args.append("".join(buf).strip())
                buf = []
            else:
                buf.append(c)
        tail = "".join(buf).strip()
        if tail:
            args.append(tail)
        return args

    def call_fn(name: str, raw_args: list[str]) -> str:
        if name == "if":
            i = 0
            while i + 1 < len(raw_args):
                if to_bool(_render_formula_eval(raw_args[i], ctx)):
                    return _render_formula_eval(raw_args[i + 1], ctx)
                i += 2
            return _render_formula_eval(raw_args[i], ctx) if i < len(raw_args) else ""
        ev_args = [_render_formula_eval(a, ctx) for a in raw_args]
        if name in ("wf", "ci") and len(ev_args) >= 2:
            return str(ctx["fn"].get(name, {}).get((ev_args[0], ev_args[1]), ""))
        return str(ctx["fn"].get(name, {}).get(ev_args[0] if ev_args else "", ""))

    def parse_primary() -> str:
        nonlocal pos
        skip_ws()
        if pos >= n:
            return ""
        c = s[pos]
        if c == "(":
            pos += 1
            v = parse_or()
            skip_ws()
            if pos < n and s[pos] == ")":
                pos += 1
            return v
        if c in ('"', "'"):
            q = c
            pos += 1
            out: list[str] = []
            while pos < n:
                ch = s[pos]
                pos += 1
                if ch == "\\" and pos < n:
                    out.append(s[pos])
                    pos += 1
                elif ch == q:
                    break
                else:
                    out.append(ch)
            return "".join(out)
        if c == "#":
            start = pos
            pos += 1
            while pos < n and s[pos] in "0123456789abcdefABCDEF":
                pos += 1
            return s[start:pos]
        if c.isdigit() or (c == "." and pos + 1 < n and s[pos + 1].isdigit()):
            start = pos
            while pos < n and (s[pos].isdigit() or s[pos] == "."):
                pos += 1
            return s[start:pos]
        if c.isalpha() or c == "_":
            start = pos
            while pos < n and (s[pos].isalnum() or s[pos] in "_-:"):
                pos += 1
            ident = s[start:pos]
            skip_ws()
            if pos < n and s[pos] == "(":
                return call_fn(ident.lower(), read_balanced_args())
            return ident
        pos += 1
        return c

    def parse_unary() -> str:
        nonlocal pos
        skip_ws()
        if pos < n and s[pos] == "-":
            pos += 1
            v = parse_unary()
            try:
                return fmt_num(-float(v))
            except ValueError:
                return f"-{v}"
        if pos < n and s[pos] == "+":
            pos += 1
            return parse_unary()
        if pos < n and s[pos] == "!":
            pos += 1
            return "0" if to_bool(parse_unary()) else "1"
        return parse_primary()

    def parse_mul() -> str:
        nonlocal pos
        left = parse_unary()
        while True:
            skip_ws()
            if pos < n and s[pos] in "*/%":
                op = s[pos]
                pos += 1
                right = parse_unary()
                try:
                    ln, rn = float(left), float(right)
                except ValueError:
                    return left
                if op == "*":
                    left = fmt_num(ln * rn)
                elif op == "/":
                    left = "0" if rn == 0 else fmt_num(ln / rn)
                else:
                    left = "0" if rn == 0 else fmt_num(math.fmod(ln, rn))
            else:
                break
        return left

    def parse_add() -> str:
        nonlocal pos
        left = parse_mul()
        while True:
            skip_ws()
            if pos < n and s[pos] in "+-":
                op = s[pos]
                pos += 1
                right = parse_mul()
                try:
                    ln, rn = float(left), float(right)
                    is_nums = not left.startswith("#") and not right.startswith("#")
                except ValueError:
                    is_nums = False
                if op == "+":
                    left = fmt_num(ln + rn) if is_nums else (left + right)
                else:
                    left = fmt_num(ln - rn) if is_nums else left
            else:
                break
        return left

    def parse_cmp() -> str:
        nonlocal pos
        left = parse_add()
        while True:
            skip_ws()
            op = None
            for cand in ("!=", "<>", "==", "<=", ">=", "=", "<", ">"):
                if s.startswith(cand, pos):
                    op = "=" if cand == "==" else ("!=" if cand == "<>" else cand)
                    pos += len(cand)
                    break
            if op is None:
                break
            right = parse_add()
            left = "1" if compare(left, right, op) else "0"
        return left

    def parse_and() -> str:
        nonlocal pos
        left = parse_cmp()
        while True:
            skip_ws()
            if pos < n and s[pos] == "&":
                pos += 1
                if pos < n and s[pos] == "&":
                    pos += 1
                right = parse_cmp()
                left = "1" if (to_bool(left) and to_bool(right)) else "0"
            else:
                break
        return left

    def parse_or() -> str:
        nonlocal pos
        left = parse_and()
        while True:
            skip_ws()
            if pos < n and s[pos] == "|":
                pos += 1
                if pos < n and s[pos] == "|":
                    pos += 1
                right = parse_and()
                left = "1" if (to_bool(left) or to_bool(right)) else "0"
            else:
                break
        return left

    return parse_or()


def _resolve_template_preview(raw: str | None, ctx: dict[str, Any]) -> str:
    if not raw:
        return ""
    after_tok = re.sub(r"\{\{([^}]+)\}\}", lambda m: str(ctx["tok"].get(m.group(1), "")), raw)
    if "$" not in after_tok:
        return after_tok
    return re.sub(r"\$([^$]+)\$", lambda m: _render_formula_eval(m.group(1), ctx), after_tok)


def render_preset_image(
    preset: dict[str, Any],
    dark: bool,
    tok_override: dict[str, str] | None = None,
) -> Any:
    """Render one Schema v2 preset at 2x scale using Pillow (supports evenOdd PathLayers)."""
    from PIL import Image, ImageChops, ImageDraw, ImageFont

    font_cache: dict[tuple[str, int], Any] = {}

    def get_font(weight: str, px: float) -> Any:
        bucket = "bold" if weight in {"black", "bold", "semibold"} else ("light" if weight in {"light", "thin"} else "normal")
        sz = max(6, int(round(px)))
        key = (bucket, sz)
        if key not in font_cache:
            loaded = None
            for cand in _FONT_CANDIDATES[bucket]:
                if Path(cand).is_file():
                    try:
                        loaded = ImageFont.truetype(cand, sz)
                        break
                    except OSError:
                        pass
            font_cache[key] = loaded or ImageFont.load_default()
        return font_cache[key]

    def parse_argb(s: str | None) -> tuple[int, int, int, int]:
        if not s or not s.strip().startswith("#"):
            return (0, 0, 0, 0)
        h = s.strip()[1:]
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
        if len(h) == 8:
            return (int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16), int(h[0:2], 16))
        return (0, 0, 0, 0)

    def arc_to_pts(x0: float, y0: float, rx: float, ry: float, phi_deg: float, fa: int, fs: int, x1: float, y1: float) -> list[tuple[float, float]]:
        if rx == 0 or ry == 0:
            return [(x1, y1)]
        rx, ry = abs(rx), abs(ry)
        phi = math.radians(phi_deg)
        cp, sp = math.cos(phi), math.sin(phi)
        dx2, dy2 = (x0 - x1) * 0.5, (y0 - y1) * 0.5
        x1p, y1p = cp * dx2 + sp * dy2, -sp * dx2 + cp * dy2
        lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
        if lam > 1.0:
            s = math.sqrt(lam)
            rx *= s
            ry *= s
        num = max(0.0, rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p)
        den = max(1e-9, rx * rx * y1p * y1p + ry * ry * x1p * x1p)
        coef = math.sqrt(num / den) * (-1.0 if fa == fs else 1.0)
        cxp, cyp = coef * (rx * y1p / ry), coef * (-ry * x1p / rx)
        cx, cy = cp * cxp - sp * cyp + (x0 + x1) * 0.5, sp * cxp + cp * cyp + (y0 + y1) * 0.5

        def ang(ux: float, uy: float, vx: float, vy: float) -> float:
            c = max(-1.0, min(1.0, (ux * vx + uy * vy) / max(1e-9, math.hypot(ux, uy) * math.hypot(vx, vy))))
            a = math.acos(c)
            return -a if (ux * vy - uy * vx) < 0 else a

        t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
        dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
        if fs == 0 and dt > 0:
            dt -= 2 * math.pi
        elif fs == 1 and dt < 0:
            dt += 2 * math.pi
        return [
            (cp * rx * math.cos(t1 + dt * k / 24) - sp * ry * math.sin(t1 + dt * k / 24) + cx,
             sp * rx * math.cos(t1 + dt * k / 24) + cp * ry * math.sin(t1 + dt * k / 24) + cy)
            for k in range(1, 25)
        ]

    def parse_subpaths(d: str) -> list[tuple[list[tuple[float, float]], bool]]:
        tokens = re.findall(r"[MLCZAmlcza]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
        subpaths, cur = [], []
        cx = cy = sx = sy = 0.0
        cmd, i = "", 0
        while i < len(tokens):
            tk = tokens[i]
            if tk.isalpha():
                cmd = tk
                i += 1
                if cmd in ("Z", "z"):
                    if cur:
                        subpaths.append((cur, True))
                        cur = []
                    cx, cy = sx, sy
                continue
            if cmd == "M":
                if cur:
                    subpaths.append((cur, False))
                x, y = float(tokens[i]), float(tokens[i + 1])
                i += 2
                cur, cx, cy, sx, sy, cmd = [(x, y)], x, y, x, y, "L"
            elif cmd == "L":
                x, y = float(tokens[i]), float(tokens[i + 1])
                i += 2
                cur.append((x, y))
                cx, cy = x, y
            elif cmd == "C":
                x1, y1, x2, y2, x3, y3 = (float(tokens[i + k]) for k in range(6))
                i += 6
                for k in range(1, 21):
                    t, mt = k / 20.0, 1.0 - k / 20.0
                    cur.append((
                        mt**3 * cx + 3 * mt**2 * t * x1 + 3 * mt * t**2 * x2 + t**3 * x3,
                        mt**3 * cy + 3 * mt**2 * t * y1 + 3 * mt * t**2 * y2 + t**3 * y3,
                    ))
                cx, cy = x3, y3
            elif cmd == "A":
                rx, ry, phi = float(tokens[i]), float(tokens[i + 1]), float(tokens[i + 2])
                fa, fs = int(float(tokens[i + 3])), int(float(tokens[i + 4]))
                x1, y1 = float(tokens[i + 5]), float(tokens[i + 6])
                i += 7
                cur.extend(arc_to_pts(cx, cy, rx, ry, phi, fa, fs, x1, y1))
                cx, cy = x1, y1
            else:
                i += 1
        if cur:
            subpaths.append((cur, False))
        return subpaths

    ss = 4
    cw, ch = int(round(preset["canvas"]["width"] * ss)), int(round(preset["canvas"]["height"] * ss))
    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    tok_map: dict[str, Any] = {
        "time:HH:mm": "10:10", "time:HH": "10", "time:mm": "10", "date:EEE, MMM d": "Sun, Dec 27",
        "date:u": "7", "date:d": "27", "date:EEE, d MMM": "Sun, 27 Dec", "date:EEE": "Sun",
        "date:MMMM, yyyy": "December, 2026", "month_short": "DEC", "month_num": "12",
        "greeting": "Good Morning", "hour_d1": "0", "hour_d2": "2", "min_d1": "3", "min_d2": "0",
        "day_num": "27", "day_short": "SUN", "day_of_week": "SUNDAY", "month_full": "DECEMBER", "year": "2026",
        "hour_angle": "305.0", "minute_angle": "60.0", "next_alarm_time": "07:00",
        "battery": "84", "battery_pct": "0.84", "battery_state": "Charging", "battery_temp": "34°C",
        "battery_voltage": "4.21V", "battery_health": "Good",
        "device_model": "POCO F6", "android_version": "Android 15", "refresh_rate": "120Hz", "uptime": "3d 4h",
        "ram_used": "54%", "ram_pct": "0.54", "ram_used_gb": "6.5 GB", "ram_total_gb": "12.0 GB",
        "storage_used": "62%", "storage_pct": "0.62", "storage_free": "194 GB", "storage_total": "512 GB",
        "cpu_used": "28%", "cpu_pct": "0.28",
        "bt_device_name": "Pixel Buds Pro", "bt_device_battery": "88%",
        "power_save": "Off", "autorotate_state": "On", "nfc_state": "Off", "location_state": "On",
        "weather_temp": "31°", "weather_feels": "33°", "weather_cond": "Clear",
        "weather_hi": "33°", "weather_lo": "25°", "weather_city": "Manila",
        "weather_humidity": "68%", "weather_wind": "14 km/h", "weather_aqi": "42",
        "weather_sunrise": "06:18", "weather_sunset": "17:42",
        "weather_hr1_time": "12:00", "weather_hr1_temp": "32°", "weather_hr1_icon": "☀",
        "weather_hr2_time": "15:00", "weather_hr2_temp": "30°", "weather_hr2_icon": "⛅",
        "weather_hr3_time": "18:00", "weather_hr3_temp": "28°", "weather_hr3_icon": "🌧",
        "weather_d1_day": "Mon", "weather_d1_lo": "25°", "weather_d1_hi": "33°",
        "weather_d2_day": "Tue", "weather_d2_lo": "24°", "weather_d2_hi": "31°",
        "weather_d3_day": "Wed", "weather_d3_lo": "24°", "weather_d3_hi": "29°",
        "cal_title": "Design review", "cal_time": "14:00", "cal_countdown": "in 25m", "cal_date": "Sun, Dec 27",
        "cal2_title": "Lunch with Maya", "cal2_time": "15:30", "cal2_countdown": "in 2h", "cal2_date": "Sun, Dec 27",
        "cal3_title": "Sprint retro", "cal3_time": "17:00", "cal3_countdown": "in 3h", "cal3_date": "Sun, Dec 27",
        "day_pct": "0.62", "media_state": "NOW PLAYING", "media_title": "Midnight City",
        "media_artist": "M83 · 2011", "wifi_toggle_state": "On", "bluetooth_state": "On",
        "data_state": "Off", "flashlight_state": "Off", "dnd_state": "Off",
        "theme_mode": "Dark" if dark else "Light", "device_name": "POCO F6",
        "network_type": "5G", "ringer_mode": "Normal", "volume_media": "65%",
        "volume_media_pct": "0.65", "notif_count": "3", "notif_title": "New message from Alex",
    }
    if tok_override:
        tok_map.update(tok_override)
    ctx = {
        "fn": {
            "si": {"darkmode": "1" if dark else "0", "ringer": "Normal"},
            "nc": {
                "wifi": "1", "bt": "1", "data": "0", "flashlight": "0", "dnd": "0",
                "dark": "1" if dark else "0", "powersave": "0", "autorotate": "1",
                "location": "1", "nfc": "0", "airplane": "0",
            },
            "bi": {"charging": "1"},
            "wi": {"cond": "Clear"},
            "mi": {"state": "PLAYING"},
            "wf": {("cond", "0"): "Clear", ("cond", "1"): "Partly Cloudy", ("cond", "2"): "Rain"},
            "ci": {("title", "0"): "Design review", ("title", "1"): "Lunch with Maya", ("title", "2"): "Sprint retro"},
        },
        "tok": tok_map,
    }
    def _flatten_layers(layer_list: list[dict[str, Any]], ox: float = 0.0, oy: float = 0.0) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for lyr in layer_list:
            vis = lyr.get("visibleWhen")
            if vis and _resolve_template_preview(vis, ctx).strip() in ("", "0", "false", "False"):
                continue
            if lyr.get("type") == "group":
                gx = ox + float(lyr.get("x", 0) or 0)
                gy = oy + float(lyr.get("y", 0) or 0)
                out.extend(_flatten_layers(lyr.get("children", []), gx, gy))
            else:
                if ox != 0.0 or oy != 0.0:
                    copied = dict(lyr)
                    copied["x"] = float(lyr.get("x", 0) or 0) + ox
                    copied["y"] = float(lyr.get("y", 0) or 0) + oy
                    out.append(copied)
                else:
                    out.append(lyr)
        return out

    pending_mask = None
    for layer in _flatten_layers(preset["layers"]):
        if layer.get("maskMode") == "clip_next":
            mask = Image.new("L", (cw, ch), 0)
            md = ImageDraw.Draw(mask)
            lx, ly = float(layer["x"]) * ss, float(layer["y"]) * ss
            lw, lh = float(layer["width"]) * ss, float(layer["height"]) * ss
            if layer["type"] == "shape":
                md.ellipse([lx, ly, lx + lw, ly + lh], fill=255)
            elif layer["type"] == "path":
                sx, sy = lw / float(layer.get("viewportWidth", 100)), lh / float(layer.get("viewportHeight", 100))
                for pts, closed in parse_subpaths(layer["pathData"]):
                    if closed and len(pts) >= 3:
                        md.polygon([(lx + px * sx, ly + py * sy) for px, py in pts], fill=255)
            pending_mask = mask
            continue
        x, y = float(layer["x"]) * ss, float(layer["y"]) * ss
        w, h = float(layer["width"]) * ss, float(layer["height"]) * ss
        lt = layer["type"]
        if lt == "shape":
            st = layer.get("shape", "rect")
            fill = parse_argb(_resolve_template_preview(layer.get("fillColor"), ctx))
            if st in ("rect", "pill"):
                rad = min(w, h) * 0.5 if st == "pill" else float(layer.get("cornerRadius", 0)) * ss
                if layer.get("rotation") is not None:
                    ang = float(_resolve_template_preview(str(layer["rotation"]), ctx) or 0.0)
                    px, py = x + w * float(layer.get("pivotX", 0.5)), y + h * float(layer.get("pivotY", 0.5))
                    tmp = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
                    ImageDraw.Draw(tmp).rounded_rectangle([x, y, x + w, y + h], radius=rad, fill=fill)
                    canvas.alpha_composite(tmp.rotate(-ang, resample=Image.Resampling.BICUBIC, center=(px, py)))
                    draw = ImageDraw.Draw(canvas)
                else:
                    draw.rounded_rectangle([x, y, x + w, y + h], radius=rad, fill=fill)
            elif st == "circle":
                draw.ellipse([x, y, x + w, y + h], fill=fill)
            elif st == "bar":
                tr = parse_argb(_resolve_template_preview(layer.get("trackColor"), ctx))
                rad = float(layer.get("cornerRadius", 0)) * ss
                pct = max(0.0, min(1.0, float(_resolve_template_preview(layer.get("progressToken"), ctx) or 0.0)))
                draw.rounded_rectangle([x, y, x + w, y + h], radius=rad, fill=tr)
                draw.rounded_rectangle([x, y, x + min(w, max(rad * 2, w * pct)), y + h], radius=rad, fill=fill)
            elif st == "arc":
                tr = parse_argb(_resolve_template_preview(layer.get("trackColor"), ctx))
                sc = parse_argb(_resolve_template_preview(layer.get("strokeColor"), ctx))
                sw_i = int(round(float(layer.get("strokeWidth", 8)) * ss))
                pct = max(0.0, min(1.0, float(_resolve_template_preview(layer.get("progressToken"), ctx) or 0.0)))
                start, sweep = float(layer.get("startAngle", -90)), float(layer.get("sweepAngle", 360))
                draw.ellipse([x, y, x + w, y + h], outline=tr, width=sw_i)
                draw.arc([x, y, x + w, y + h], start=start, end=start + sweep * pct, fill=sc, width=sw_i)
        elif lt == "path":
            sx, sy = w / float(layer.get("viewportWidth", 100)), h / float(layer.get("viewportHeight", 100))
            subs = parse_subpaths(layer["pathData"])
            if layer.get("fillColor"):
                fc = parse_argb(_resolve_template_preview(layer.get("fillColor"), ctx))
                if fc[3] > 0:
                    if layer.get("fillType") == "evenOdd":
                        eo_mask = Image.new("L", (cw, ch), 0)
                        for pts, closed in subs:
                            if closed and len(pts) >= 3:
                                sub_m = Image.new("L", (cw, ch), 0)
                                ImageDraw.Draw(sub_m).polygon([(x + px * sx, y + py * sy) for px, py in pts], fill=255)
                                eo_mask = ImageChops.difference(eo_mask, sub_m)
                        solid = Image.new("RGBA", (cw, ch), fc)
                        canvas.paste(solid, (0, 0), eo_mask)
                        draw = ImageDraw.Draw(canvas)
                    else:
                        for pts, closed in subs:
                            if closed and len(pts) >= 3:
                                draw.polygon([(x + px * sx, y + py * sy) for px, py in pts], fill=fc)
            if layer.get("strokeColor") and float(layer.get("strokeWidth", 0)) > 0:
                sc = parse_argb(_resolve_template_preview(layer.get("strokeColor"), ctx))
                sw_px = max(1, int(round(float(layer["strokeWidth"]) * ss)))
                if sc[3] > 0:
                    for pts, closed in subs:
                        tpts = [(x + px * sx, y + py * sy) for px, py in pts]
                        if len(tpts) >= 2:
                            draw.line(tpts + [tpts[0]] if closed else tpts, fill=sc, width=sw_px, joint="curve")
        elif lt == "image":
            sz = int(round(max(w, h)))
            art = Image.new("RGBA", (sz, sz), (28, 28, 28, 255))
            ad = ImageDraw.Draw(art)
            for yy in range(sz):
                v = int(24 + 42 * (1.0 - yy / max(1, sz - 1)))
                ad.line([(0, yy), (sz, yy)], fill=(v, v, v, 255))
            ad.ellipse([sz * 0.30, sz * 0.20, sz * 0.70, sz * 0.60], fill=(244, 244, 244, 255))
            ad.rectangle([0, int(sz * 0.62), sz, sz], fill=(16, 16, 16, 255))
            art = art.resize((int(round(w)), int(round(h))), Image.Resampling.LANCZOS)
            limg = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            limg.paste(art, (int(round(x)), int(round(y))))
            if pending_mask is not None:
                masked = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
                masked.paste(limg, (0, 0), pending_mask)
                canvas.alpha_composite(masked)
            else:
                canvas.alpha_composite(limg)
            draw = ImageDraw.Draw(canvas)
        elif lt == "text":
            txt_val = _resolve_template_preview(layer.get("text"), ctx)
            if layer.get("uppercase"):
                txt_val = txt_val.upper()
            fsize = float(layer.get("fontSize", 16)) * ss
            fnt = get_font(layer.get("fontWeight", "normal"), fsize)
            fc = parse_argb(_resolve_template_preview(layer.get("color"), ctx))
            sw_val = float(layer.get("strokeWidth", 0)) * ss
            sc = parse_argb(_resolve_template_preview(layer.get("strokeColor"), ctx)) if layer.get("strokeColor") else (0, 0, 0, 0)
            align, valign = layer.get("align", "left"), layer.get("verticalAlign", "top")
            max_lines = int(layer.get("maxLines", 1))
            lines = [txt_val] if max_lines <= 1 else txt_val.split("\n")[:max_lines]
            line_h = fsize * 1.18
            ty = y + (h - line_h * len(lines)) * 0.5 if valign == "center" else (y + h - line_h * len(lines) if valign == "bottom" else y)
            for line in lines:
                bb = draw.textbbox((0, 0), line, font=fnt, stroke_width=int(round(sw_val)) if sw_val > 0 else 0)
                tw, th = bb[2] - bb[0], bb[3] - bb[1]
                tx = (x + (w - tw) * 0.5 - bb[0]) if align == "center" else ((x + w - tw - bb[0]) if align == "right" else x - bb[0])
                ly = ty + (line_h - th) * 0.5 - bb[1]
                if sw_val > 0 and sc[3] > 0:
                    draw.text((tx, ly), line, font=fnt, fill=fc, stroke_width=max(1, int(round(sw_val))), stroke_fill=sc)
                else:
                    draw.text((tx, ly), line, font=fnt, fill=fc)
                ty += line_h
        pending_mask = None
    return canvas.resize((int(preset["canvas"]["width"] * 2), int(preset["canvas"]["height"] * 2)), Image.Resampling.LANCZOS)


def render_contact_sheets(presets: list[dict[str, Any]], out_dir: Path, slug: str, mode: str = "dark") -> Path:
    """Render a single 2x contact sheet directly from the generated static presets (requires Pillow)."""
    from PIL import Image, ImageDraw, ImageFont

    font_cache: dict[tuple[str, int], Any] = {}

    def get_font(weight: str, px: float) -> Any:
        bucket = "bold" if weight in {"black", "bold", "semibold"} else ("light" if weight in {"light", "thin"} else "normal")
        sz = max(6, int(round(px)))
        key = (bucket, sz)
        if key not in font_cache:
            loaded = None
            for cand in _FONT_CANDIDATES[bucket]:
                if Path(cand).is_file():
                    try:
                        loaded = ImageFont.truetype(cand, sz)
                        break
                    except OSError:
                        pass
            font_cache[key] = loaded or ImageFont.load_default()
        return font_cache[key]

    out_dir.mkdir(parents=True, exist_ok=True)
    by_suffix = {p["id"].split("-", 1)[1]: p for p in presets}
    full_sections = [
        ("2×1 · 200×100", [
            ("2x1-time-pill", "Time Capsule"), ("2x1-weather-pill", "Weather Capsule"),
            ("2x1-battery-pill", "Battery Ring"), ("2x1-quick-duo", "Wi-Fi & Torch"),
            ("2x1-sound-mode", "Ringer Pill"), ("2x1-mini-media", "Mini Media Pill"),
            ("2x1-ram-storage", "RAM Meter"),
        ]),
        ("4×1 · 460×100 (POCO Parity)", [
            ("4x1-search-bar", "Pixel Search & AI"), ("4x1-toggles-trio", "Connectivity Trio"),
            ("4x1-at-a-glance", "At a Glance"), ("4x1-media-strip", "Slim Media"),
            ("4x1-productivity-dock", "Quick Tools Bar"), ("4x1-sound-volume", "Audio & Volume Strip"),
            ("4x1-next-event", "Agenda & Alarm Strip"),
        ]),
        ("2×2 · 200×200", [
            ("2x2-scallop-clock", "Scallop Analog"), ("2x2-clover-weather", "Clover Weather"),
            ("2x2-battery-card", "Battery Meter"), ("2x2-toggles-quad", "Quick Controls 2×2"),
            ("2x2-scallop-media", "Scallop Media Art"), ("2x2-device-vitals", "Device Vitals 2×2"),
            ("2x2-volume-ringer", "Audio & Volume 2×2"), ("2x2-circle-clock", "Minimal Circle Clock"),
            ("2x2-month-calendar", "Monthly Calendar"), ("2x2-day-strip-clock", "Editorial Day Strip"),
        ]),
        ("4×2 · 400×200", [
            ("4x2-editorial-glance", "Editorial Day Deck"), ("4x2-media-player", "Scallop Media Deck"),
            ("4x2-weather-hourly", "Clover 3-Hour"), ("4x2-control-deck", "Control & Volume"),
            ("4x2-system-telemetry", "Device Telemetry Deck"), ("4x2-audio-buds", "Bluetooth & Audio Deck"),
            ("4x2-atmosphere-sun", "Sun & Atmosphere"), ("4x2-clock-calendar", "Clock & Calendar"),
            ("4x2-bauhaus-clock", "Bauhaus Digital Clock"), ("4x2-mosaic-clock", "Mosaic Block Clock"),
            ("4x2-editorial-clock", "Editorial Display Clock"),
        ]),
        ("4×4 · 400×400", [
            ("4x4-pixel-bento", "Pixel Morning Bento"), ("4x4-weather-forecast", "Weather Forecast Hub"),
            ("4x4-control-center", "Control Center"), ("4x4-agenda-clock", "Editorial Agenda"),
            ("4x4-media-audio-hub", "Expressive Media Hub"), ("4x4-system-hub", "System & Utility Hub"),
            ("4x4-schedule-tools-hub", "Daily Schedule & Tools"),
        ]),
    ]
    sections = [
        (title, [it for it in items if it[0] in by_suffix])
        for title, items in full_sections
    ]
    sections = [(t, items) for t, items in sections if items]
    is_light_widgets = mode == "light"
    # Stage light widgets on dark slate (and dark widgets on dark charcoal) for crisp preview contrast.
    sheet_title = f"{slug.upper()} · {len(presets)} STATIC {mode.upper()} WIDGETS"
    sheet_w, pad_x, col_gap = 2160, 80, 64
    col_w = (sheet_w - 2 * pad_x - col_gap) // 2
    total_h = 156 + 30 + 68
    for _, items in sections:
        total_h += 56
        for i in range(0, len(items), 2):
            rh = max(int(by_suffix[s]["canvas"]["height"] * 2) for s, _ in items[i:i + 2])
            total_h += 34 + rh + 36
        total_h += 24
    bg_rgba = (16, 16, 18, 255) if is_light_widgets else (8, 8, 8, 255)
    sheet = Image.new("RGBA", (sheet_w, total_h), bg_rgba)
    draw = ImageDraw.Draw(sheet)
    ink = (255, 255, 255, 255)
    muted = (176, 176, 182, 255)
    draw.text((pad_x, 42), sheet_title, font=get_font("bold", 40), fill=ink)
    y_cur = 186
    for title, items in sections:
        draw.text((pad_x, y_cur), title, font=get_font("bold", 22), fill=ink)
        y_cur += 56
        for i in range(0, len(items), 2):
            pair = items[i:i + 2]
            imgs = [render_preset_image(by_suffix[s], not is_light_widgets) for s, _ in pair]
            rh = max(im.height for im in imgs)
            for c_idx, ((s, lbl), im) in enumerate(zip(pair, imgs)):
                wx = pad_x + c_idx * (col_w + col_gap) + (col_w - im.width) * 0.5
                draw.text((wx, y_cur), f"{lbl} · {by_suffix[s]['id']}", font=get_font("normal", 17), fill=muted)
                sheet.alpha_composite(im, (int(round(wx)), int(round(y_cur + 30))))
            y_cur += 34 + rh + 36
        y_cur += 24
    out_file = out_dir / f"{slug}_widgets.png"
    sheet.convert("RGB").save(out_file, format="PNG", optimize=True)
    return out_file


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="Generate 42 static Aether Schema v2 widgets matched to the theme's icons.")
    parser.add_argument("theme_dir", nargs="?", help="Theme folder containing theme.json (e.g. themes/material-mono)")
    parser.add_argument("--out", help="Output widgets directory (overrides <theme_dir>/widgets)")
    parser.add_argument("--palette", help=f"Built-in palette preset ({', '.join(sorted(BUILT_IN_PALETTES))})")
    parser.add_argument("--accent", help="Accent hex color (#RRGGBB) to derive M3 tonal palette automatically")
    parser.add_argument("--mode", choices=("dark", "light"), help="Override static widget polarity (default: match theme iconPreset/iconMode/wallpaperMode)")
    parser.add_argument("--author", help="Author string written into every preset.json")
    parser.add_argument("--id-prefix", help="Widget ID prefix (defaults to 'mm' for material-mono or theme folder slug)")
    parser.add_argument("--clean", action="store_true", help="Remove existing items in output dir before writing")
    parser.add_argument("--preview", action="store_true", help="Render static contact-sheet PNG preview (requires Pillow)")
    parser.add_argument("--preview-dir", help="Directory for --preview PNG (defaults to output/)")
    args = parser.parse_args()

    if not args.theme_dir and not args.out:
        parser.error("Provide <theme_dir> (e.g. themes/material-mono) or --out <widgets_dir>")

    theme_dir = Path(args.theme_dir).resolve() if args.theme_dir else Path(args.out).resolve().parent
    out_override = Path(args.out).resolve() if args.out else None

    cfg_path = theme_dir / "theme.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.is_file() else {}
    resolved_mode = resolve_widget_mode(
        cfg,
        mode_override=args.mode,
        palette_arg=args.palette,
        accent_arg=args.accent,
    )

    out_dir = generate_for_theme(
        theme_dir,
        cfg=cfg,
        palette_override=args.palette,
        accent_override=args.accent,
        author_override=args.author,
        id_prefix_override=args.id_prefix,
        mode_override=args.mode,
        out_override=out_override,
        clean=args.clean,
    )
    print(f"OK: Generated & audited 42 static {resolved_mode} Schema v2 widgets -> {out_dir}")

    if args.preview:
        presets = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(out_dir.glob("*/preset.json"))]
        prev_dir = Path(args.preview_dir).resolve() if args.preview_dir else (REPO_ROOT / "output")
        slug = sanitize_id_prefix(theme_dir.name)
        preview_p = render_contact_sheets(presets, prev_dir, slug, mode=resolved_mode)
        print(f"OK: Rendered preview sheet -> {preview_p}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
