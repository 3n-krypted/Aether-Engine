#!/usr/bin/env python3
"""MTZ-Engine: Parameterized pure-Python 2D flat vector wallpaper generator (m3-geo).

Generates paired Home + Lock 1220x2712 (20:9) flat geometric wallpapers plus lossless
editable SVG sources, directly synced to the exact Google M3 10-role CIE L* palette
in scripts/generate_widgets.py.

Zero external dependencies beyond Pillow>=10.0.0 (already in requirements.txt).

Usage:
    # Generate from a theme folder (reads theme.json widgetPalette/widgetAccent/wallpaper*)
    python scripts/generate_wallpaper.py themes/material-mono --preview --preview-dir output

    # Generate using a built-in palette or custom accent hex
    python scripts/generate_wallpaper.py --out themes/my-sage --palette matte-sage --mode dark
    python scripts/generate_wallpaper.py --out themes/my-blue --accent "#7DA6D6" --seed 2 --preview
"""

from __future__ import annotations

import argparse
import html
import json
import math
import random
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
SAMPLES_DIR = REPO_ROOT / "samples"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from generate_widgets import _to_argb, resolve_palette  # noqa: E402

CANVAS_W = 1220
CANVAS_H = 2712
SUPPORTED_STYLES = ("m3-geo",)
SUPPORTED_MODES = ("dark", "light")


# ---------------------------------------------------------------------------
# Color helpers
# ---------------------------------------------------------------------------
def _argb_to_rgb(argb: str) -> tuple[int, int, int]:
    norm = _to_argb(argb)
    return (int(norm[3:5], 16), int(norm[5:7], 16), int(norm[7:9], 16))


def _argb_to_css_hex(argb: str) -> str:
    norm = _to_argb(argb)
    return f"#{norm[3:9].upper()}"


def _is_grayscale_rgb(img: Image.Image) -> bool:
    if img.mode == "L":
        return True
    rgb = img if img.mode == "RGB" else img.convert("RGB")
    r, g, b = rgb.split()
    return (
        ImageChops.difference(r, g).getbbox() is None
        and ImageChops.difference(r, b).getbbox() is None
    )


def save_wallpaper_jpeg(img: Image.Image, out_path: Path, quality: int = 98) -> None:
    """Save 1220x2712 wallpaper JPEG; uses pure 'L' when achromatic to guarantee R=G=B."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rgb = img if img.mode == "RGB" else img.convert("RGB")
    if rgb.size != (CANVAS_W, CANVAS_H):
        rgb = ImageOps.fit(rgb, (CANVAS_W, CANVAS_H), method=Image.Resampling.LANCZOS)
    if _is_grayscale_rgb(rgb):
        rgb.convert("L").save(out_path, format="JPEG", quality=quality, subsampling=0)
    else:
        rgb.save(out_path, format="JPEG", quality=quality, subsampling=0)


def encode_wallpaper_jpeg_bytes(img: Image.Image, quality: int = 98) -> bytes:
    import io

    rgb = img if img.mode == "RGB" else img.convert("RGB")
    if rgb.size != (CANVAS_W, CANVAS_H):
        rgb = ImageOps.fit(rgb, (CANVAS_W, CANVAS_H), method=Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    if _is_grayscale_rgb(rgb):
        rgb.convert("L").save(buf, format="JPEG", quality=quality, subsampling=0)
    else:
        rgb.save(buf, format="JPEG", quality=quality, subsampling=0)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Immutable 2D Vector Primitives (1:1 SVG + Pillow Parity)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float
    rx: float = 0.0
    fill: str | None = None
    stroke: str | None = None
    stroke_width: float = 0.0
    rotation: float = 0.0  # Degrees clockwise around center


@dataclass(frozen=True)
class Circle:
    cx: float
    cy: float
    r: float
    fill: str | None = None
    stroke: str | None = None
    stroke_width: float = 0.0


@dataclass(frozen=True)
class Sector:
    cx: float
    cy: float
    r: float
    start_deg: float  # SVG/Pillow degrees: 0=right (+x), 90=down (+y), clockwise
    end_deg: float
    fill: str


@dataclass(frozen=True)
class Arc:
    cx: float
    cy: float
    r: float
    start_deg: float
    end_deg: float
    stroke: str
    stroke_width: float
    rounded_caps: bool = True


Primitive = Rect | Circle | Sector | Arc


def _extract_mode_palette(
    palette_roles: dict[str, tuple[str, str]],
    mode: str,
) -> dict[str, str]:
    idx = 0 if mode == "dark" else 1
    return {role: _to_argb(vals[idx]) for role, vals in palette_roles.items()}


# ---------------------------------------------------------------------------
# Minimalist M3 Geometric Scene Builders (`m3-geo`)
# ---------------------------------------------------------------------------
def build_m3_geo_scene(
    palette_roles: dict[str, tuple[str, str]],
    variant: str = "home",
    mode: str = "dark",
    seed: int = 0,
) -> list[Primitive]:
    """Build canonical pure-M3 geometric vector scene for Home or Lock."""
    p = _extract_mode_palette(palette_roles, mode)
    rng = random.Random(seed)

    # Seed 0 is the curated canonical composition. Non-zero seeds gently shift
    # proportions within safe readability bounds for custom themes.
    shift_x = rng.uniform(-38.0, 38.0) if seed != 0 else 0.0
    shift_y = rng.uniform(-44.0, 44.0) if seed != 0 else 0.0
    angle_j = rng.uniform(-6.0, 6.0) if seed != 0 else 0.0
    mirror = (seed % 2 == 1) if seed != 0 else False

    def mx(x: float) -> float:
        return CANVAS_W - x if mirror else x

    def mx_rect(x: float, w: float) -> float:
        return CANVAS_W - (x + w) if mirror else x

    def m_ang(a0: float, a1: float) -> tuple[float, float]:
        if not mirror:
            return (a0, a1)
        # Mirror across vertical Y axis: theta -> 180 - theta (reversing order)
        na0 = 180.0 - a1
        na1 = 180.0 - a0
        return (na0, na1)

    prims: list[Primitive] = []
    # Full-bleed lowest background
    prims.append(Rect(0, 0, CANVAS_W, CANVAS_H, fill=p["lowest"]))

    if variant == "home":
        # Upper-right whisper edge curve tucked cleanly away from 4x2 widget corner
        tr_cx, tr_cy = mx(1540 + shift_x * 0.3), -100 + shift_y * 0.25
        prims.append(Circle(cx=tr_cx, cy=tr_cy, r=430, fill=p["low"]))
        a0, a1 = m_ang(92 + angle_j * 0.4, 184 + angle_j * 0.4)
        prims.append(
            Arc(
                cx=tr_cx,
                cy=tr_cy,
                r=472,
                start_deg=a0,
                end_deg=a1,
                stroke=p["highest"],
                stroke_width=3.0,
            )
        )

        # Lower sculptural carved-channel concentric ribbons (strict monotonic M3 elevation:
        # lowest -> low -> high -> highest; shifted to x=80 so all 3 page dots sit cleanly
        # inside the uniform r=710..976 band with >=39px clearance from any seam).
        sw_cx = mx(80 + shift_x * 0.5)
        sw_cy = 2760 + shift_y * 0.35
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=1290, fill=p["low"]))
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=1010, fill=p["lowest"]))
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=976, fill=p["high"]))
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=710, fill=p["lowest"]))
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=676, fill=p["highest"]))

        # Whisper outer concentric hairline arc (highest tone, never pierces folder UI harshly)
        oa0, oa1 = m_ang(262 + angle_j * 0.4, 342 + angle_j * 0.4)
        prims.append(
            Arc(
                cx=sw_cx,
                cy=sw_cy,
                r=1348,
                start_deg=oa0,
                end_deg=oa1,
                stroke=p["highest"],
                stroke_width=3.0,
            )
        )

        # Lower-right quarter-circle counterweight mirroring Lock's design language
        # (cutout r=514 enters y=2712 at x=708, 46px inside r=676 with zero bottom sliver;
        # top reaches y=2246, cleanly below page dots at y=2190).
        cw_cx = mx(1220 + shift_x * 0.4)
        cw_cy = 2760 + shift_y * 0.35
        cw_r = 480
        cut = 34
        prims.append(Circle(cx=cw_cx, cy=cw_cy, r=cw_r + cut, fill=p["lowest"]))
        prims.append(Circle(cx=cw_cx, cy=cw_cy, r=cw_r, fill=p["high"]))
        return prims

    if variant == "lock":
        # Upper-left whisper curve tucked high for >=180px clearance beside lockscreen clock
        tl_cx, tl_cy = mx(-280 + shift_x * 0.4), 60 + shift_y * 0.35
        prims.append(Circle(cx=tl_cx, cy=tl_cy, r=440, fill=p["low"]))
        a0, a1 = m_ang(-12 + angle_j * 0.4, 86 + angle_j * 0.4)
        prims.append(
            Arc(
                cx=tl_cx,
                cy=tl_cy,
                r=490,
                start_deg=a0,
                end_deg=a1,
                stroke=p["highest"],
                stroke_width=3.0,
            )
        )

        # Upper lockscreen clock & notification window (y = 180..1240) stays pure clean `lowest`.
        # Sweeping right-edge carved-channel concentric ribbons (same strict monotonic elevation
        # as Home; sw_cx=1340 keeps every arc soaring continuously off the right frame edge).
        sw_cx = mx(1340 + shift_x * 0.4)
        sw_cy = 2760 + shift_y * 0.35
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=1460, fill=p["low"]))
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=1160, fill=p["lowest"]))
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=1124, fill=p["high"]))
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=836, fill=p["lowest"]))
        prims.append(Circle(cx=sw_cx, cy=sw_cy, r=800, fill=p["highest"]))

        # Continuous whisper outer arc entering from left edge and exiting cleanly off right edge
        oa0, oa1 = m_ang(194 + angle_j * 0.4, 272 + angle_j * 0.4)
        prims.append(
            Arc(
                cx=sw_cx,
                cy=sw_cy,
                r=1518,
                start_deg=oa0,
                end_deg=oa1,
                stroke=p["highest"],
                stroke_width=3.0,
            )
        )

        # Lower-left quarter-circle counterweight mirroring Home
        # (cutout r=554 enters y=2712 at x=612, 70px inside r=800; top sits 65px inside r=1460).
        cw_cx = mx(60 + shift_x * 0.4)
        cw_cy = 2760 + shift_y * 0.35
        cw_r = 520
        cut = 34
        prims.append(Circle(cx=cw_cx, cy=cw_cy, r=cw_r + cut, fill=p["lowest"]))
        prims.append(Circle(cx=cw_cx, cy=cw_cy, r=cw_r, fill=p["high"]))
        return prims

    raise ValueError(f"Unsupported variant '{variant}' (expected 'home' or 'lock')")


def build_scene(
    style: str,
    palette_roles: dict[str, tuple[str, str]],
    variant: str = "home",
    mode: str = "dark",
    seed: int = 0,
) -> list[Primitive]:
    style_key = style.strip().lower()
    if style_key == "m3-geo":
        return build_m3_geo_scene(palette_roles, variant=variant, mode=mode, seed=seed)
    raise ValueError(f"Unsupported wallpaper style '{style}'. Available: {SUPPORTED_STYLES}")


# ---------------------------------------------------------------------------
# SVG Renderer (Lossless Editable Source)
# ---------------------------------------------------------------------------
def _fmt_num(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _arc_path_d(cx: float, cy: float, r: float, start_deg: float, end_deg: float, close_center: bool = False) -> str:
    sweep = end_deg - start_deg
    if sweep <= 0:
        sweep += 360.0
    if sweep >= 360.0:
        sweep = 359.99
    s_rad = math.radians(start_deg)
    e_rad = math.radians(start_deg + sweep)
    x0 = cx + r * math.cos(s_rad)
    y0 = cy + r * math.sin(s_rad)
    x1 = cx + r * math.cos(e_rad)
    y1 = cy + r * math.sin(e_rad)
    large_arc = 1 if sweep > 180.0 else 0
    if close_center:
        return (
            f"M {_fmt_num(cx)} {_fmt_num(cy)} "
            f"L {_fmt_num(x0)} {_fmt_num(y0)} "
            f"A {_fmt_num(r)} {_fmt_num(r)} 0 {large_arc} 1 {_fmt_num(x1)} {_fmt_num(y1)} Z"
        )
    return (
        f"M {_fmt_num(x0)} {_fmt_num(y0)} "
        f"A {_fmt_num(r)} {_fmt_num(r)} 0 {large_arc} 1 {_fmt_num(x1)} {_fmt_num(y1)}"
    )


def render_svg(
    primitives: list[Primitive],
    width: int = CANVAS_W,
    height: int = CANVAS_H,
    title: str = "Aether M3 Geometric Wallpaper",
) -> str:
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f"  <title>{html.escape(title)}</title>",
    ]
    for prim in primitives:
        if isinstance(prim, Rect):
            attrs = [
                f'x="{_fmt_num(prim.x)}"',
                f'y="{_fmt_num(prim.y)}"',
                f'width="{_fmt_num(prim.w)}"',
                f'height="{_fmt_num(prim.h)}"',
            ]
            if prim.rx > 0:
                attrs.append(f'rx="{_fmt_num(prim.rx)}"')
                attrs.append(f'ry="{_fmt_num(prim.rx)}"')
            attrs.append(f'fill="{_argb_to_css_hex(prim.fill) if prim.fill else "none"}"')
            if prim.stroke and prim.stroke_width > 0:
                attrs.append(f'stroke="{_argb_to_css_hex(prim.stroke)}"')
                attrs.append(f'stroke-width="{_fmt_num(prim.stroke_width)}"')
            if abs(prim.rotation) > 1e-4:
                cx = prim.x + prim.w * 0.5
                cy = prim.y + prim.h * 0.5
                attrs.append(f'transform="rotate({_fmt_num(prim.rotation)} {_fmt_num(cx)} {_fmt_num(cy)})"')
            lines.append(f'  <rect {" ".join(attrs)} />')
        elif isinstance(prim, Circle):
            attrs = [
                f'cx="{_fmt_num(prim.cx)}"',
                f'cy="{_fmt_num(prim.cy)}"',
                f'r="{_fmt_num(prim.r)}"',
                f'fill="{_argb_to_css_hex(prim.fill) if prim.fill else "none"}"',
            ]
            if prim.stroke and prim.stroke_width > 0:
                attrs.append(f'stroke="{_argb_to_css_hex(prim.stroke)}"')
                attrs.append(f'stroke-width="{_fmt_num(prim.stroke_width)}"')
            lines.append(f'  <circle {" ".join(attrs)} />')
        elif isinstance(prim, Sector):
            d = _arc_path_d(prim.cx, prim.cy, prim.r, prim.start_deg, prim.end_deg, close_center=True)
            lines.append(f'  <path d="{d}" fill="{_argb_to_css_hex(prim.fill)}" />')
        elif isinstance(prim, Arc):
            d = _arc_path_d(prim.cx, prim.cy, prim.r, prim.start_deg, prim.end_deg, close_center=False)
            cap = "round" if prim.rounded_caps else "butt"
            lines.append(
                f'  <path d="{d}" fill="none" stroke="{_argb_to_css_hex(prim.stroke)}" '
                f'stroke-width="{_fmt_num(prim.stroke_width)}" stroke-linecap="{cap}" />'
            )
    lines.append("</svg>")
    svg_text = "\n".join(lines) + "\n"
    # Fail fast if generated SVG is not well-formed XML
    ET.fromstring(svg_text.encode("utf-8"))
    return svg_text


# ---------------------------------------------------------------------------
# Pure-Pillow Supersampled Renderer (Exact Geometry Parity)
# ---------------------------------------------------------------------------
def _draw_rotated_rect(canvas: Image.Image, prim: Rect, scale: int) -> None:
    sw = prim.w * scale
    sh = prim.h * scale
    rx = prim.rx * scale
    stroke_w = max(1, int(round(prim.stroke_width * scale))) if (prim.stroke and prim.stroke_width > 0) else 0
    pad = stroke_w + 4
    layer_w = int(math.ceil(sw)) + pad * 2
    layer_h = int(math.ceil(sh)) + pad * 2
    layer = Image.new("RGBA", (layer_w, layer_h), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)
    fill_rgba = (*_argb_to_rgb(prim.fill), 255) if prim.fill else None
    stroke_rgba = (*_argb_to_rgb(prim.stroke), 255) if (prim.stroke and stroke_w > 0) else None
    box = [pad, pad, pad + sw, pad + sh]
    if rx > 0:
        ldraw.rounded_rectangle(box, radius=rx, fill=fill_rgba, outline=stroke_rgba, width=stroke_w)
    else:
        ldraw.rectangle(box, fill=fill_rgba, outline=stroke_rgba, width=stroke_w)
    # PIL rotates CCW for positive angles; SVG rotates CW -> negate angle
    rotated = layer.rotate(-prim.rotation, resample=Image.Resampling.BICUBIC, expand=True)
    cx = (prim.x + prim.w * 0.5) * scale
    cy = (prim.y + prim.h * 0.5) * scale
    dest_x = int(round(cx - rotated.width * 0.5))
    dest_y = int(round(cy - rotated.height * 0.5))
    canvas.alpha_composite(rotated, (dest_x, dest_y))


def render_pillow(
    primitives: list[Primitive],
    width: int = CANVAS_W,
    height: int = CANVAS_H,
    supersample: int = 3,
) -> Image.Image:
    s = max(1, int(supersample))
    bg_fill = (14, 14, 14)
    if primitives and isinstance(primitives[0], Rect) and primitives[0].fill:
        bg_fill = _argb_to_rgb(primitives[0].fill)
    needs_rgba = any(isinstance(p, Rect) and abs(p.rotation) > 1e-4 for p in primitives)
    if needs_rgba:
        canvas = Image.new("RGBA", (width * s, height * s), (*bg_fill, 255))
    else:
        canvas = Image.new("RGB", (width * s, height * s), bg_fill)
    draw = ImageDraw.Draw(canvas)

    def _color(hex_c: str):
        rgb = _argb_to_rgb(hex_c)
        return (*rgb, 255) if needs_rgba else rgb

    for prim in primitives:
        if isinstance(prim, Rect):
            if abs(prim.rotation) > 1e-4:
                _draw_rotated_rect(canvas, prim, s)
                draw = ImageDraw.Draw(canvas)
                continue
            box = [prim.x * s, prim.y * s, (prim.x + prim.w) * s, (prim.y + prim.h) * s]
            fill_c = _color(prim.fill) if prim.fill else None
            stroke_w = max(1, int(round(prim.stroke_width * s))) if (prim.stroke and prim.stroke_width > 0) else 0
            stroke_c = _color(prim.stroke) if (prim.stroke and stroke_w > 0) else None
            if prim.rx > 0:
                draw.rounded_rectangle(box, radius=prim.rx * s, fill=fill_c, outline=stroke_c, width=stroke_w)
            else:
                draw.rectangle(box, fill=fill_c, outline=stroke_c, width=stroke_w)
        elif isinstance(prim, Circle):
            cx, cy, r = prim.cx * s, prim.cy * s, prim.r * s
            box = [cx - r, cy - r, cx + r, cy + r]
            fill_c = _color(prim.fill) if prim.fill else None
            stroke_w = max(1, int(round(prim.stroke_width * s))) if (prim.stroke and prim.stroke_width > 0) else 0
            stroke_c = _color(prim.stroke) if (prim.stroke and stroke_w > 0) else None
            draw.ellipse(box, fill=fill_c, outline=stroke_c, width=stroke_w)
        elif isinstance(prim, Sector):
            cx, cy, r = prim.cx * s, prim.cy * s, prim.r * s
            box = [cx - r, cy - r, cx + r, cy + r]
            draw.pieslice(
                box,
                start=prim.start_deg,
                end=prim.end_deg,
                fill=_color(prim.fill),
            )
        elif isinstance(prim, Arc):
            stroke_w = max(1, int(round(prim.stroke_width * s)))
            half_w = stroke_w * 0.5
            # Outer bbox of stroke so arc centerline sits at exact radius r (matching SVG!)
            cx, cy, r_out = prim.cx * s, prim.cy * s, prim.r * s + half_w
            box = [cx - r_out, cy - r_out, cx + r_out, cy + r_out]
            color_c = _color(prim.stroke)
            draw.arc(box, start=prim.start_deg, end=prim.end_deg, fill=color_c, width=stroke_w)
            if prim.rounded_caps:
                rc = prim.r * s
                for deg in (prim.start_deg, prim.end_deg):
                    rad = math.radians(deg)
                    ex = cx + rc * math.cos(rad)
                    ey = cy + rc * math.sin(rad)
                    draw.ellipse(
                        [ex - half_w, ey - half_w, ex + half_w, ey + half_w],
                        fill=color_c,
                    )

    rgb_out = canvas if canvas.mode == "RGB" else canvas.convert("RGB")
    if s > 1:
        return rgb_out.resize((width, height), resample=Image.Resampling.LANCZOS)
    return rgb_out


# ---------------------------------------------------------------------------
# Preview Contact Sheet (Home Raw | Home Mockup | Lock Raw | Lock Mockup)
# ---------------------------------------------------------------------------
def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"]
        if bold
        else ["arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"]
    )
    win_fonts = Path("C:/Windows/Fonts")
    for name in candidates:
        for base in (Path("/usr/share/fonts/truetype/dejavu"), win_fonts):
            fp = base / name
            if fp.is_file():
                try:
                    return ImageFont.truetype(str(fp), size=size)
                except OSError:
                    pass
    return ImageFont.load_default()


def _make_home_mockup(
    home_img: Image.Image,
    palette_roles: dict[str, tuple[str, str]],
    mode: str,
    icons_dir: Path | None = None,
) -> Image.Image:
    p = _extract_mode_palette(palette_roles, mode)
    card_bg = (*_argb_to_rgb(p["low"]), 255)
    card_hi = (*_argb_to_rgb(p["high"]), 255)
    ink = (*_argb_to_rgb(p["ink"]), 255)
    muted = (*_argb_to_rgb(p["muted"]), 255)
    pri = (*_argb_to_rgb(p["primary"]), 255)
    on_pri = (*_argb_to_rgb(p["on_pri"]), 255)

    canvas = home_img.convert("RGBA").copy()
    d = ImageDraw.Draw(canvas)

    # Simulated status bar
    f_stat = _load_font(34, bold=True)
    d.text((88, 42), "03:33", fill=ink, font=f_stat)
    d.rounded_rectangle([1060, 50, 1132, 82], radius=8, outline=ink, width=4)
    d.rounded_rectangle([1068, 58, 1118, 74], radius=3, fill=ink)

    # Simulated 4x2 Battery/Clock widget card (M3 tonal surface, zero outline)
    d.rounded_rectangle([72, 168, 1148, 636], radius=72, fill=card_bg)
    f_big = _load_font(124, bold=True)
    f_sub = _load_font(42, bold=False)
    d.text((138, 224), "100%", fill=ink, font=f_big)
    d.text((142, 388), "CHARGING", fill=muted, font=f_sub)
    d.rounded_rectangle([142, 488, 1078, 548], radius=30, fill=card_hi)
    d.rounded_rectangle([142, 488, 996, 548], radius=30, fill=pri)

    # Simulated 4x1 Search bar widget (recessed lowest well inside low card)
    d.rounded_rectangle([72, 686, 1148, 900], radius=107, fill=card_bg)
    d.rounded_rectangle([106, 720, 742, 866], radius=73, fill=(*_argb_to_rgb(p["lowest"]), 255))
    d.text((168, 768), "Search", fill=muted, font=_load_font(46, bold=False))
    for cx in (836, 948, 1060):
        d.ellipse([cx - 46, 793 - 46, cx + 46, 793 + 46], fill=card_hi)

    # Simulated 4x1 Toggle pill widget
    d.rounded_rectangle([72, 954, 1148, 1194], radius=72, fill=card_bg)
    tw = 330
    tx_list = [104, 445, 786]
    labels = [("WI-FI", "On", True), ("BT", "Off", False), ("DATA", "Off", False)]
    f_tl = _load_font(30, bold=True)
    f_ts = _load_font(28, bold=False)
    for tx, (lbl, st, active) in zip(tx_list, labels):
        bg = pri if active else card_hi
        fg = on_pri if active else ink
        fg_s = on_pri if active else muted
        d.rounded_rectangle([tx, 986, tx + tw, 1162], radius=50, fill=bg)
        d.text((tx + 54, 1034), lbl, fill=fg, font=f_tl)
        d.text((tx + 54, 1078), st, fill=fg_s, font=f_ts)

    # Resolve real icons + translucent folder plate if available
    icon_root = icons_dir if (icons_dir and icons_dir.is_dir()) else (SAMPLES_DIR / "icons_raw_bw")
    folder_plate_path = SAMPLES_DIR / "folders_transparent" / "icon_folder.png"
    preferred = [
        "com.android.camera.png",
        "com.android.gallery3d.png",
        "com.android.settings.png",
        "com.android.chrome.png",
        "com.google.android.apps.docs.png",
        "com.facebook.katana.png",
        "com.google.android.youtube.png",
        "com.android.mms.png",
        "com.android.contacts.png",
        "com.android.deskclock.png",
        "com.android.music.png",
        "android.png",
    ]
    icon_files = [icon_root / n for n in preferred if (icon_root / n).is_file()]
    if len(icon_files) < 8 and icon_root.is_dir():
        for pf in sorted(icon_root.glob("*.png")):
            if pf not in icon_files:
                icon_files.append(pf)
            if len(icon_files) >= 12:
                break

    def paste_icon(path: Path, x: int, y: int, sz: int) -> None:
        with Image.open(path) as im:
            tile = im.convert("RGBA").resize((sz, sz), Image.Resampling.LANCZOS)
            canvas.alpha_composite(tile, (x, y))

    # Row of 2 translucent 2x2 folders (real Xiaomi geometry check)
    folder_size = 496
    folder_positions = [(88, 1298), (636, 1298)]
    if folder_plate_path.is_file():
        with Image.open(folder_plate_path) as fp:
            f_tile = fp.convert("RGBA").resize((folder_size, folder_size), Image.Resampling.LANCZOS)
            for fx, fy in folder_positions:
                canvas.alpha_composite(f_tile, (fx, fy))
    for fidx, (fx, fy) in enumerate(folder_positions):
        margin = int(round(folder_size * 0.085))
        mini = int(round(folder_size * 0.380))
        gap = int(round(folder_size * 0.070))
        for r in range(2):
            for c in range(2):
                ii = (fidx * 4 + r * 2 + c) % max(1, len(icon_files))
                if icon_files:
                    paste_icon(icon_files[ii], fx + margin + c * (mini + gap), fy + margin + r * (mini + gap), mini)

    # One row of 4 loose icons
    cols_x = [96, 376, 656, 936]
    for i, ix in enumerate(cols_x):
        if icon_files:
            paste_icon(icon_files[(i + 2) % len(icon_files)], ix, 1900, 188)

    # Page indicator dots
    for idx, dx in enumerate((566, 610, 654)):
        col = ink if idx == 1 else (*_argb_to_rgb(p["outline"]), 255)
        d.ellipse([dx - 11, 2190 - 11, dx + 11, 2190 + 11], fill=col)

    # Bottom dock (4 icons)
    for i, ix in enumerate(cols_x):
        if icon_files:
            paste_icon(icon_files[i % len(icon_files)], ix, 2324, 188)

    # Gesture pill
    d.rounded_rectangle([416, 2652, 804, 2668], radius=8, fill=muted)
    return canvas.convert("RGB")


def _make_lock_mockup(
    lock_img: Image.Image,
    palette_roles: dict[str, tuple[str, str]],
    mode: str,
) -> Image.Image:
    p = _extract_mode_palette(palette_roles, mode)
    ink = (*_argb_to_rgb(p["ink"]), 255)
    muted = (*_argb_to_rgb(p["muted"]), 255)

    canvas = lock_img.convert("RGBA").copy()
    d = ImageDraw.Draw(canvas)

    # Simulated status bar
    f_stat = _load_font(34, bold=True)
    d.text((88, 42), "Carrier", fill=muted, font=_load_font(30, bold=False))
    d.rounded_rectangle([1060, 50, 1132, 82], radius=8, outline=ink, width=4)
    d.rounded_rectangle([1068, 58, 1118, 74], radius=3, fill=ink)

    # Simulated HyperOS lockscreen clock centered in calm upper window
    f_date = _load_font(44, bold=True)
    f_time = _load_font(236, bold=True)
    date_txt = "MON, DEC 28"
    time_txt = "03:33"
    db = d.textbbox((0, 0), date_txt, font=f_date)
    tb = d.textbbox((0, 0), time_txt, font=f_time)
    d.text(((CANVAS_W - (db[2] - db[0])) / 2, 312), date_txt, fill=muted, font=f_date)
    d.text(((CANVAS_W - (tb[2] - tb[0])) / 2, 376), time_txt, fill=ink, font=f_time)

    # Gesture pill
    d.rounded_rectangle([416, 2652, 804, 2668], radius=8, fill=muted)
    return canvas.convert("RGB")


def render_preview_sheet(
    home_img: Image.Image,
    lock_img: Image.Image,
    palette_roles: dict[str, tuple[str, str]],
    mode: str,
    title: str,
    icons_dir: Path | None = None,
) -> Image.Image:
    pw, ph = 420, 934
    pad = 36
    header_h = 84
    label_h = 46
    panels = [
        ("Home Raw", home_img),
        ("Home Mockup", _make_home_mockup(home_img, palette_roles, mode, icons_dir)),
        ("Lock Raw", lock_img),
        ("Lock Mockup", _make_lock_mockup(lock_img, palette_roles, mode)),
    ]
    sheet_w = pad + len(panels) * (pw + pad)
    sheet_h = header_h + ph + label_h + pad
    # Neutral backing outside the wallpaper frames so edges read clearly
    bg = (22, 22, 22) if mode == "dark" else (228, 228, 228)
    fg = (242, 242, 242) if mode == "dark" else (24, 24, 24)
    sub = (168, 168, 168) if mode == "dark" else (88, 88, 88)
    border = (58, 58, 58) if mode == "dark" else (196, 196, 196)

    sheet = Image.new("RGB", (sheet_w, sheet_h), bg)
    d = ImageDraw.Draw(sheet)
    d.text((pad, 24), title, fill=fg, font=_load_font(30, bold=True))

    for i, (label, img) in enumerate(panels):
        x = pad + i * (pw + pad)
        y = header_h
        thumb = img.resize((pw, ph), resample=Image.Resampling.LANCZOS)
        sheet.paste(thumb, (x, y))
        d.rectangle([x - 1, y - 1, x + pw, y + ph], outline=border, width=1)
        d.text((x, y + ph + 12), label, fill=sub, font=_load_font(22, bold=False))

    return sheet


# ---------------------------------------------------------------------------
# Public Generation Entrypoint (used by CLI & pack_mtz.py)
# ---------------------------------------------------------------------------
def generate_wallpapers_for_theme(
    theme_dir: Path,
    cfg: dict[str, Any] | None = None,
    style: str | None = None,
    mode: str | None = None,
    seed: int | None = None,
    palette_arg: str | None = None,
    accent_arg: str | None = None,
    write_svg: bool = True,
    supersample: int = 3,
    preview_dir: Path | None = None,
) -> tuple[Path, Path]:
    if cfg is None:
        cfg_path = theme_dir / "theme.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig")) if cfg_path.is_file() else {}

    wp_style = str(style or cfg.get("wallpaperStyle", "m3-geo")).strip().lower()
    wp_mode = str(mode or cfg.get("wallpaperMode", "dark")).strip().lower()
    if wp_mode not in SUPPORTED_MODES:
        raise ValueError(f"Unsupported wallpaperMode '{wp_mode}' (expected 'dark' or 'light')")
    wp_seed = int(seed if seed is not None else cfg.get("wallpaperSeed", 0))

    palette_roles = resolve_palette(palette_arg=palette_arg, accent_arg=accent_arg, theme_cfg=cfg)
    theme_title = str(cfg.get("title", theme_dir.name))

    home_name = str(cfg.get("wallpaper", "wallpaper.jpg"))
    lock_name = str(cfg.get("lockWallpaper", "wallpaper_lock.jpg"))
    home_jpg = theme_dir / home_name
    lock_jpg = theme_dir / lock_name

    home_scene = build_scene(wp_style, palette_roles, variant="home", mode=wp_mode, seed=wp_seed)
    lock_scene = build_scene(wp_style, palette_roles, variant="lock", mode=wp_mode, seed=wp_seed)

    home_img = render_pillow(home_scene, supersample=supersample)
    lock_img = render_pillow(lock_scene, supersample=supersample)

    save_wallpaper_jpeg(home_img, home_jpg, quality=98)
    save_wallpaper_jpeg(lock_img, lock_jpg, quality=98)

    if write_svg:
        home_svg = home_jpg.with_suffix(".svg")
        lock_svg = lock_jpg.with_suffix(".svg")
        home_svg.write_text(render_svg(home_scene, title=f"{theme_title} - Home ({wp_style})"), encoding="utf-8")
        lock_svg.write_text(render_svg(lock_scene, title=f"{theme_title} - Lock ({wp_style})"), encoding="utf-8")

    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)
        raw_icons = cfg.get("iconsDir")
        icons_dir: Path | None = None
        if raw_icons:
            cand = (theme_dir / str(raw_icons)).resolve()
            icons_dir = cand if cand.is_dir() else (REPO_ROOT / str(raw_icons)).resolve()
        sheet = render_preview_sheet(
            home_img=home_img,
            lock_img=lock_img,
            palette_roles=palette_roles,
            mode=wp_mode,
            title=f"{theme_title}  |  {wp_style}  |  {wp_mode}  |  seed={wp_seed}",
            icons_dir=icons_dir,
        )
        slug = theme_dir.name.lower().replace(" ", "-")
        prev_out = preview_dir / f"{slug}_wallpaper_preview.png"
        sheet.save(prev_out, format="PNG", optimize=True)
        print(f"OK: Saved preview {prev_out}")

    return home_jpg, lock_jpg


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate synced 2D flat vector wallpapers (m3-geo).")
    parser.add_argument("theme_dir", nargs="?", help="Theme folder containing theme.json (e.g. themes/material-mono)")
    parser.add_argument("--out", help="Output directory when not using a theme folder")
    parser.add_argument("--style", choices=SUPPORTED_STYLES, help="Vector art style (default: m3-geo)")
    parser.add_argument("--mode", choices=SUPPORTED_MODES, help="Palette polarity (default: dark)")
    parser.add_argument("--seed", type=int, help="Composition variation seed (default: 0 canonical)")
    parser.add_argument("--palette", help="Built-in palette name from generate_widgets.py")
    parser.add_argument("--accent", help="Derive M3 10-role palette from one accent hex (e.g. #7DA6D6)")
    parser.add_argument("--no-svg", action="store_true", help="Skip writing editable .svg source files")
    parser.add_argument("--supersample", type=int, default=3, help="Supersample factor for AA rendering (default: 3)")
    parser.add_argument("--preview", action="store_true", help="Render 4-panel Home/Lock mockup contact sheet")
    parser.add_argument("--preview-dir", help="Directory for preview PNG (default: output)")
    args = parser.parse_args()

    if not args.theme_dir and not args.out:
        parser.error("Provide a theme_dir (e.g. themes/material-mono) or --out <dir>")

    target_dir = Path(args.theme_dir) if args.theme_dir else Path(args.out)
    target_dir.mkdir(parents=True, exist_ok=True)
    preview_dir = Path(args.preview_dir) if args.preview_dir else (REPO_ROOT / "output" if args.preview else None)

    home_jpg, lock_jpg = generate_wallpapers_for_theme(
        theme_dir=target_dir,
        style=args.style,
        mode=args.mode,
        seed=args.seed,
        palette_arg=args.palette,
        accent_arg=args.accent,
        write_svg=not args.no_svg,
        supersample=args.supersample,
        preview_dir=preview_dir,
    )
    svg_note = " + .svg sources" if not args.no_svg else ""
    print(f"OK: Generated {home_jpg} & {lock_jpg}{svg_note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
