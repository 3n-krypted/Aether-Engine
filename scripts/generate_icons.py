#!/usr/bin/env python3
"""Aether-Engine: Vector SVG icon generator & AI style-transfer grid exporter.

Track 1 — Vector / Material Palette themes:
    Composites flush 512x512 base plate SVGs (samples/icons_svg/bases/) with
    monochrome glyph SVGs (samples/icons_svg/glyphs/), synced directly to the
    Google M3 10-role CIE L* palette engine in scripts/generate_widgets.py.
    Always renders `icon_pattern.png` (and optional `icon_mask.png`) from the
    EXACT same base SVG + plate color used on themed icons.

Track 2 — Stylized / AI-restyled themes (e.g. water, glass, clay, chrome):
    Exports crisp transparent 3072x3072 RGBA 6x6 glyph grids matched to
    grid_manifest.json, plus `icon_base_reference.png` from the same base SVG
    so AI restyling produces matching glyphs AND an identical base plate for
    both themed and unthemed icons (sliced back with scripts/slice_grid.py).

Usage:
    # Render icons + preview from theme.json
    python scripts/generate_icons.py themes/material-mono --out output/mm_icons --preview output/mm_preview.png

    # Render custom M3 palette / base shape preview directly
    python scripts/generate_icons.py --palette matte-sage --preset tonal --base circle --out output/sage_icons --preview output/sage_preview.png

    # Regenerate crisp transparent 6x6 RGBA grids + base reference from SVGs
    python scripts/generate_icons.py --export-grids samples/grids_6x6
"""

from __future__ import annotations

import argparse
import io
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
DEFAULT_SVG_DIR = REPO_ROOT / "samples" / "icons_svg"
DEFAULT_GLYPH_DIR = DEFAULT_SVG_DIR / "glyphs"
DEFAULT_BASE_DIR = DEFAULT_SVG_DIR / "bases"
DEFAULT_MANIFEST = REPO_ROOT / "samples" / "grids_6x6" / "grid_manifest.json"
CANVAS_SIZE = 512

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from generate_widgets import (  # noqa: E402
    _contrast_ratio,
    _hex_to_rgb01,
    _luminance_to_tone,
    _rel_luminance,
    _to_argb,
    resolve_palette,
)

# (plate_role, glyph_role, forced_mode_idx_or_None)
# forced_mode_idx: 0 = dark slot, 1 = light slot, None = follow theme mode
ICON_PRESETS: dict[str, tuple[str, str, int | None]] = {
    "plate-light": ("lowest", "ink", 1),     # Material Mono canonical: white plate + dark glyph
    "plate-dark": ("lowest", "ink", 0),      # Dark matte plate + bright glyph
    "surface": ("base", "ink", None),        # Mode-matched M3 surface card
    "tonal": ("high", "primary", None),      # Soft tonal container + accent glyph
    "accent": ("primary", "on_pri", None),   # Bold primary-colored plate
}

NON_RECOLOR_VALUES = {"none", "transparent", "inherit"}
STYLE_PROP_RE = re.compile(r"([a-zA-Z-]+)\s*:\s*([^;]+)")


@dataclass(frozen=True)
class GeneratedIconSet:
    icons: list[tuple[str, bytes]]
    icon_pattern: bytes
    icon_mask: bytes | None
    fallback_filter: str
    base_name: str
    plate_hex: str
    glyph_hex: str
    contrast_ratio: float
    glyph_scale: float


def _require_resvg():
    try:
        import resvg_py  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency 'resvg-py' required for SVG icon rendering. "
            "Run: pip install -r requirements.txt"
        ) from exc
    return resvg_py


def _argb_to_css_hex(color: str) -> str:
    norm = _to_argb(color)
    return f"#{norm[3:9].upper()}"


def _resolve_repo_path(raw: str | None, base_dir: Path | None = None) -> Path | None:
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        return p
    if base_dir is not None:
        rel_to_theme = (base_dir / p).resolve()
        if rel_to_theme.exists():
            return rel_to_theme
    return (REPO_ROOT / p).resolve()


def resolve_base_svg_path(icon_base: str | None, theme_dir: Path | None = None) -> Path:
    """Resolve a built-in base name ('squircle', 'circle', 'rounded-rect', 'scallop') or custom SVG path."""
    raw = (icon_base or "squircle").strip()
    stem = raw[:-4] if raw.lower().endswith(".svg") else raw
    builtin = DEFAULT_BASE_DIR / f"{stem}.svg"
    if Path(raw).name == raw and builtin.is_file():
        return builtin
    resolved = _resolve_repo_path(raw, theme_dir)
    if resolved is not None and resolved.is_file():
        return resolved
    if builtin.is_file():
        return builtin
    available = sorted(p.stem for p in DEFAULT_BASE_DIR.glob("*.svg"))
    raise FileNotFoundError(
        f"Icon base SVG not found: '{raw}'. Built-in choices: {available}"
    )


def resolve_icon_colors(
    *,
    palette_name: str | None = None,
    accent_hex: str | None = None,
    mode: str = "dark",
    preset: str | None = None,
    base_color: str | None = None,
    glyph_color: str | None = None,
    allow_low_contrast: bool = False,
) -> tuple[str, str, float]:
    """Resolve (plate_hex, glyph_hex, contrast_ratio) synced to M3 10-role palettes."""
    clean_mode = mode.strip().lower()
    if clean_mode not in ("dark", "light"):
        raise ValueError(f"Unsupported iconMode '{mode}' (expected 'dark' or 'light')")
    mode_idx = 0 if clean_mode == "dark" else 1

    eff_palette_name = palette_name or ("material-mono" if not accent_hex else None)
    palette = resolve_palette(eff_palette_name, accent_hex)

    eff_preset = (preset or ("plate-light" if eff_palette_name == "material-mono" and not accent_hex else "surface")).strip().lower()
    if eff_preset not in ICON_PRESETS:
        raise ValueError(f"Unknown iconPreset '{eff_preset}'. Valid presets: {sorted(ICON_PRESETS)}")

    plate_role, glyph_role, forced_idx = ICON_PRESETS[eff_preset]
    idx = mode_idx if forced_idx is None else forced_idx

    plate_argb = _to_argb(base_color) if base_color else palette[plate_role][idx]
    glyph_argb = _to_argb(glyph_color) if glyph_color else palette[glyph_role][idx]

    plate_hex = _argb_to_css_hex(plate_argb)
    glyph_hex = _argb_to_css_hex(glyph_argb)
    cr = _contrast_ratio(_hex_to_rgb01(plate_hex), _hex_to_rgb01(glyph_hex))

    if cr < 3.0 and not allow_low_contrast:
        raise ValueError(
            f"Icon contrast too low: glyph {glyph_hex} on plate {plate_hex} is {cr:.2f}:1 (< 3.0:1 minimum)"
        )
    return plate_hex, glyph_hex, cr


def infer_fallback_filter(plate_hex: str) -> str:
    """Return 'light' if plate CIE L* >= 50 else 'dark' for HyperOS transform_config selection."""
    tone = _luminance_to_tone(_rel_luminance(_hex_to_rgb01(plate_hex)))
    return "light" if tone >= 50.0 else "dark"


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _should_recolor(val: str) -> bool:
    cleaned = val.strip().lower()
    if not cleaned or cleaned in NON_RECOLOR_VALUES:
        return False
    if cleaned.startswith("url("):
        return False
    return True


def _recolor_style_attr(style: str, target_hex: str) -> str:
    parts: list[str] = []
    for raw_decl in style.split(";"):
        decl = raw_decl.strip()
        if not decl:
            continue
        m = STYLE_PROP_RE.fullmatch(decl)
        if m:
            prop, val = m.group(1).lower(), m.group(2).strip()
            if prop in ("fill", "stroke") and _should_recolor(val):
                parts.append(f"{prop}:{target_hex}")
                continue
        parts.append(decl)
    return ";".join(parts)


def _extract_viewbox(root: ET.Element) -> str:
    vb = root.attrib.get("viewBox")
    if vb and len(vb.strip().split()) == 4:
        return vb.strip()

    def _num(raw: str | None) -> float | None:
        if not raw:
            return None
        m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)", raw)
        return float(m.group(1)) if m else None

    w = _num(root.attrib.get("width"))
    h = _num(root.attrib.get("height"))
    if w and h:
        return f"0 0 {w:g} {h:g}"
    return f"0 0 {CANVAS_SIZE} {CANVAS_SIZE}"


def recolor_svg_to_nested(
    svg_text: str,
    target_hex: str,
    *,
    x: float = 0.0,
    y: float = 0.0,
    width: float = CANVAS_SIZE,
    height: float = CANVAS_SIZE,
    preserve_aspect_ratio: str = "xMidYMid meet",
) -> ET.Element:
    """Parse a monochrome SVG, recolor paint attrs to target_hex, and wrap in a nested <svg>."""
    css_hex = _argb_to_css_hex(target_hex)
    root = ET.fromstring(svg_text.strip())
    if _local_tag(root.tag) != "svg":
        raise ValueError(f"Expected root <svg> element, got <{_local_tag(root.tag)}>")

    viewbox = _extract_viewbox(root)
    nested = ET.Element(
        f"{{{SVG_NS}}}svg",
        {
            "x": f"{x:g}",
            "y": f"{y:g}",
            "width": f"{width:g}",
            "height": f"{height:g}",
            "viewBox": viewbox,
            "preserveAspectRatio": preserve_aspect_ratio,
        },
    )
    wrapper_g = ET.SubElement(nested, f"{{{SVG_NS}}}g", {"fill": css_hex})

    for elem in root.iter():
        if elem is root:
            continue
        if "fill" in elem.attrib and _should_recolor(elem.attrib["fill"]):
            elem.attrib["fill"] = css_hex
        if "stroke" in elem.attrib and _should_recolor(elem.attrib["stroke"]):
            elem.attrib["stroke"] = css_hex
        if "style" in elem.attrib:
            elem.attrib["style"] = _recolor_style_attr(elem.attrib["style"], css_hex)

    # Inherit root-level fill/stroke if present
    for attr in ("fill-rule", "clip-rule", "stroke-width", "stroke-linecap", "stroke-linejoin", "opacity"):
        if attr in root.attrib:
            wrapper_g.attrib[attr] = root.attrib[attr]
    if "stroke" in root.attrib and _should_recolor(root.attrib["stroke"]):
        wrapper_g.attrib["stroke"] = css_hex

    for child in list(root):
        wrapper_g.append(child)

    return nested


def _new_root_svg(size: int = CANVAS_SIZE) -> ET.Element:
    return ET.Element(
        f"{{{SVG_NS}}}svg",
        {
            "viewBox": f"0 0 {size} {size}",
            "width": str(size),
            "height": str(size),
        },
    )


def compose_icon_svg(
    base_svg_text: str,
    glyph_svg_text: str,
    plate_hex: str,
    glyph_hex: str,
    *,
    glyph_scale: float = 1.0,
    size: int = CANVAS_SIZE,
) -> str:
    """Compose a base plate SVG + centered monochrome glyph SVG into a single SVG string."""
    if not (0.1 <= glyph_scale <= 1.5):
        raise ValueError(f"glyphScale must be in [0.1, 1.5], got {glyph_scale}")
    root = _new_root_svg(size)
    root.append(
        recolor_svg_to_nested(
            base_svg_text,
            plate_hex,
            x=0,
            y=0,
            width=size,
            height=size,
            preserve_aspect_ratio="none",
        )
    )
    inner = size * glyph_scale
    offset = (size - inner) * 0.5
    root.append(
        recolor_svg_to_nested(
            glyph_svg_text,
            glyph_hex,
            x=offset,
            y=offset,
            width=inner,
            height=inner,
            preserve_aspect_ratio="xMidYMid meet",
        )
    )
    return ET.tostring(root, encoding="unicode")


def render_svg_png_bytes(svg_string: str, size: int = CANVAS_SIZE) -> bytes:
    """Rasterize an SVG string to exact size x size RGBA PNG bytes via resvg-py."""
    resvg_py = _require_resvg()
    png_bytes = resvg_py.svg_to_bytes(
        svg_string=svg_string,
        width=size,
        height=size,
        skip_system_fonts=True,
    )
    return bytes(png_bytes)


def validate_flush_base(png_bytes: bytes, size: int = CANVAS_SIZE, label: str = "base") -> None:
    """Assert base plate / pattern PNG is exact size x size RGBA touching all 4 edges."""
    with Image.open(io.BytesIO(png_bytes)) as im:
        if im.size != (size, size):
            raise AssertionError(f"Base '{label}' expected {size}x{size}, got {im.size}")
        rgba = im if im.mode == "RGBA" else im.convert("RGBA")
        bbox = rgba.getchannel("A").getbbox()
        if bbox != (0, 0, size, size):
            raise AssertionError(
                f"Base '{label}' must be flush edge-to-edge (0, 0, {size}, {size}), got alpha bbox {bbox}"
            )


def render_base_png_bytes(base_svg_text: str, color_hex: str, size: int = CANVAS_SIZE, label: str = "base") -> bytes:
    """Render a standalone base plate (used for both icon_pattern.png and icon_mask.png)."""
    root = _new_root_svg(size)
    root.append(
        recolor_svg_to_nested(
            base_svg_text,
            color_hex,
            x=0,
            y=0,
            width=size,
            height=size,
            preserve_aspect_ratio="none",
        )
    )
    png_bytes = render_svg_png_bytes(ET.tostring(root, encoding="unicode"), size=size)
    validate_flush_base(png_bytes, size=size, label=label)
    return png_bytes


def render_glyph_only_png_bytes(
    glyph_svg_text: str,
    glyph_hex: str = "#000000",
    *,
    glyph_scale: float = 1.0,
    size: int = CANVAS_SIZE,
) -> bytes:
    """Render a single transparent glyph SVG to size x size RGBA PNG bytes."""
    root = _new_root_svg(size)
    inner = size * glyph_scale
    offset = (size - inner) * 0.5
    root.append(
        recolor_svg_to_nested(
            glyph_svg_text,
            glyph_hex,
            x=offset,
            y=offset,
            width=inner,
            height=inner,
            preserve_aspect_ratio="xMidYMid meet",
        )
    )
    return render_svg_png_bytes(ET.tostring(root, encoding="unicode"), size=size)


def generate_icons_in_memory(
    cfg: dict[str, Any] | None = None,
    theme_dir: Path | None = None,
    *,
    glyph_dir: Path | None = None,
    base: str | None = None,
    palette_name: str | None = None,
    accent_hex: str | None = None,
    mode: str | None = None,
    preset: str | None = None,
    base_color: str | None = None,
    glyph_color: str | None = None,
    glyph_scale: float | None = None,
    include_mask: bool | None = None,
    allow_low_contrast: bool = False,
    size: int = CANVAS_SIZE,
) -> GeneratedIconSet:
    """Render all glyph SVGs onto the shared base SVG in memory (plus matched icon_pattern.png)."""
    c = cfg or {}
    eff_glyph_dir = glyph_dir or _resolve_repo_path(c.get("iconGlyphDir"), theme_dir) or DEFAULT_GLYPH_DIR
    if not eff_glyph_dir.is_dir():
        raise FileNotFoundError(f"SVG glyph directory not found: {eff_glyph_dir}")

    svg_paths = sorted(p for p in eff_glyph_dir.glob("*.svg") if p.is_file())
    if not svg_paths:
        raise ValueError(f"No .svg glyphs found in {eff_glyph_dir}")

    base_path = resolve_base_svg_path(base or c.get("iconBase") or "squircle", theme_dir)
    base_svg_text = base_path.read_text(encoding="utf-8")

    eff_palette = palette_name if palette_name is not None else c.get("iconPalette", c.get("widgetPalette"))
    eff_accent = accent_hex if accent_hex is not None else c.get("iconAccent", c.get("widgetAccent"))
    eff_mode = mode or str(c.get("iconMode", c.get("wallpaperMode", "dark")))
    eff_preset = preset if preset is not None else c.get("iconPreset")
    eff_base_color = base_color if base_color is not None else c.get("iconBaseColor")
    eff_glyph_color = glyph_color if glyph_color is not None else c.get("iconGlyphColor")
    eff_scale = float(glyph_scale if glyph_scale is not None else c.get("iconGlyphScale", 1.0))
    eff_mask = bool(include_mask if include_mask is not None else c.get("iconIncludeMask", False))

    plate_hex, glyph_hex, cr = resolve_icon_colors(
        palette_name=eff_palette,
        accent_hex=eff_accent,
        mode=eff_mode,
        preset=eff_preset,
        base_color=eff_base_color,
        glyph_color=eff_glyph_color,
        allow_low_contrast=allow_low_contrast,
    )

    # Same base SVG + plate color guarantees themed & unthemed fallback parity
    icon_pattern = render_base_png_bytes(base_svg_text, plate_hex, size=size, label=base_path.name)
    icon_mask = render_base_png_bytes(base_svg_text, "#000000", size=size, label=f"{base_path.name} (mask)") if eff_mask else None

    explicit_filter = c.get("fallbackFilter")
    fallback_filter = str(explicit_filter).lower() if explicit_filter else infer_fallback_filter(plate_hex)

    icons: list[tuple[str, bytes]] = []
    for sp in svg_paths:
        glyph_txt = sp.read_text(encoding="utf-8")
        composed_svg = compose_icon_svg(
            base_svg_text,
            glyph_txt,
            plate_hex,
            glyph_hex,
            glyph_scale=eff_scale,
            size=size,
        )
        png_bytes = render_svg_png_bytes(composed_svg, size=size)
        icons.append((f"{sp.stem}.png", png_bytes))

    return GeneratedIconSet(
        icons=icons,
        icon_pattern=icon_pattern,
        icon_mask=icon_mask,
        fallback_filter=fallback_filter,
        base_name=base_path.stem,
        plate_hex=plate_hex,
        glyph_hex=glyph_hex,
        contrast_ratio=cr,
        glyph_scale=eff_scale,
    )


def export_svg_grids(
    out_dir: Path,
    *,
    glyph_dir: Path = DEFAULT_GLYPH_DIR,
    base: str = "squircle",
    manifest_path: Path = DEFAULT_MANIFEST,
    glyph_hex: str = "#000000",
    glyph_scale: float = 1.0,
    cell_size: int | None = None,
    base_ref_name: str = "icon_base_reference.png",
) -> list[Path]:
    """Export crisp transparent 6x6 RGBA glyph grids + base reference PNG from SVGs."""
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Grid manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    grid_n = int(manifest.get("grid", 6))
    target_cell = int(cell_size or manifest.get("cell_size", CANVAS_SIZE))
    grid_px = grid_n * target_cell

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    missing: list[str] = []

    for entry in manifest["grids"]:
        canvas = Image.new("RGBA", (grid_px, grid_px), (0, 0, 0, 0))
        for cell in entry["cells"]:
            row = int(cell["row"])
            col = int(cell["col"])
            stem = Path(str(cell["filename"])).stem
            svg_path = glyph_dir / f"{stem}.svg"
            if not svg_path.is_file():
                missing.append(svg_path.name)
                continue
            png_bytes = render_glyph_only_png_bytes(
                svg_path.read_text(encoding="utf-8"),
                glyph_hex=glyph_hex,
                glyph_scale=glyph_scale,
                size=target_cell,
            )
            with Image.open(io.BytesIO(png_bytes)) as tile:
                canvas.alpha_composite(tile.convert("RGBA"), (col * target_cell, row * target_cell))

        dest = out_dir / str(entry["grid_file"])
        canvas.save(dest, format="PNG")
        written.append(dest)
        print(f"Grid OK: {dest} ({grid_px}x{grid_px} RGBA | {len(entry['cells'])} cells)")

    if missing:
        raise FileNotFoundError(f"Missing {len(missing)} glyph SVG(s) referenced in manifest: {missing[:10]}")

    # Emit matching base plate reference so AI style transfer generates themed+unthemed base together
    base_path = resolve_base_svg_path(base)
    base_png = render_base_png_bytes(base_path.read_text(encoding="utf-8"), "#FFFFFF", size=CANVAS_SIZE, label=base_path.name)
    base_dest = out_dir / base_ref_name
    base_dest.write_bytes(base_png)
    written.append(base_dest)
    print(f"Base Ref OK: {base_dest} ({CANVAS_SIZE}x{CANVAS_SIZE} RGBA, from {base_path.name})")
    return written


def make_icon_contact_sheet(
    icons: list[tuple[str, bytes]],
    out_path: Path,
    *,
    pattern_bytes: bytes | None = None,
    thumb_size: int = 128,
    cols: int = 8,
    limit: int | None = None,
    bg_rgb: tuple[int, int, int] = (28, 30, 34),
    cell_rgb: tuple[int, int, int] = (44, 47, 54),
) -> Path:
    """Render a contact-sheet PNG preview of generated icons (optionally starting with icon_pattern)."""
    items = list(icons[:limit] if limit is not None else icons)
    if pattern_bytes is not None:
        items = [("icon_pattern.png", pattern_bytes)] + items
    if not items:
        raise ValueError("No icons provided for contact sheet")

    pad = 12
    rows = math.ceil(len(items) / cols)
    sheet_w = cols * thumb_size + (cols + 1) * pad
    sheet_h = rows * thumb_size + (rows + 1) * pad
    sheet = Image.new("RGBA", (sheet_w, sheet_h), (*bg_rgb, 255))
    draw = ImageDraw.Draw(sheet)

    for idx, (_name, raw) in enumerate(items):
        r = idx // cols
        c = idx % cols
        x = pad + c * (thumb_size + pad)
        y = pad + r * (thumb_size + pad)
        draw.rectangle([x, y, x + thumb_size - 1, y + thumb_size - 1], fill=(*cell_rgb, 255))
        with Image.open(io.BytesIO(raw)) as im:
            tile = im.convert("RGBA").resize((thumb_size, thumb_size), Image.Resampling.LANCZOS)
            sheet.alpha_composite(tile, (x, y))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.convert("RGB").save(out_path, format="PNG")
    print(f"Preview OK: {out_path} ({len(items)} tile(s))")
    return out_path


def _load_theme_cfg(theme_dir: Path | None) -> dict[str, Any]:
    if theme_dir is None:
        return {}
    cfg_path = theme_dir / "theme.json"
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Missing theme.json in {theme_dir}")
    return json.loads(cfg_path.read_text(encoding="utf-8-sig"))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate crisp PNG icons from SVG bases + glyphs, or export 6x6 RGBA AI grids."
    )
    parser.add_argument("theme_dir", nargs="?", help="Optional theme folder containing theme.json")
    parser.add_argument("--out", help="Output directory for generated 512x512 RGBA PNGs")
    parser.add_argument("--glyph-dir", help="SVG glyphs directory (default: samples/icons_svg/glyphs)")
    parser.add_argument("--base", help="Base shape name (squircle|circle|rounded-rect|scallop) or path to .svg")
    parser.add_argument("--palette", help="M3 palette name (material-mono|matte-sage|ocean|plum|amber)")
    parser.add_argument("--accent", help="Custom accent hex (e.g. #7DA6D6) to derive M3 10-role palette")
    parser.add_argument("--mode", choices=("dark", "light"), help="Icon palette mode (default: wallpaperMode or dark)")
    parser.add_argument("--preset", choices=sorted(ICON_PRESETS), help="M3 icon role preset")
    parser.add_argument("--base-color", help="Explicit base plate hex override (#RRGGBB)")
    parser.add_argument("--glyph-color", help="Explicit glyph hex override (#RRGGBB)")
    parser.add_argument("--glyph-scale", type=float, default=None, help="Glyph scale factor (default: 1.0)")
    parser.add_argument("--include-mask", action="store_true", help="Also emit icon_mask.png from the same base SVG")
    parser.add_argument("--allow-low-contrast", action="store_true", help="Bypass >= 3.0:1 WCAG contrast check")
    parser.add_argument("--preview", help="Optional contact-sheet preview PNG output path")
    parser.add_argument("--preview-limit", type=int, default=None, help="Limit icons in preview sheet")
    parser.add_argument("--export-grids", help="Export crisp transparent 6x6 RGBA grids + base ref to this folder")
    parser.add_argument("--manifest", help="Optional grid_manifest.json path for --export-grids")
    args = parser.parse_args()

    theme_dir = Path(args.theme_dir) if args.theme_dir else None
    cfg = _load_theme_cfg(theme_dir)

    if args.export_grids:
        gdir = Path(args.glyph_dir) if args.glyph_dir else DEFAULT_GLYPH_DIR
        mpath = Path(args.manifest) if args.manifest else DEFAULT_MANIFEST
        export_svg_grids(
            Path(args.export_grids),
            glyph_dir=gdir,
            base=args.base or str(cfg.get("iconBase", "squircle")),
            manifest_path=mpath,
            glyph_hex=args.glyph_color or "#000000",
            glyph_scale=args.glyph_scale if args.glyph_scale is not None else 1.0,
        )
        return 0

    icon_set = generate_icons_in_memory(
        cfg,
        theme_dir,
        glyph_dir=Path(args.glyph_dir) if args.glyph_dir else None,
        base=args.base,
        palette_name=args.palette,
        accent_hex=args.accent,
        mode=args.mode,
        preset=args.preset,
        base_color=args.base_color,
        glyph_color=args.glyph_color,
        glyph_scale=args.glyph_scale,
        include_mask=True if args.include_mask else None,
        allow_low_contrast=args.allow_low_contrast,
    )

    cr_note = "PASS >=4.5" if icon_set.contrast_ratio >= 4.5 else "PASS >=3.0"
    print(
        f"Icons OK: {len(icon_set.icons)} icon(s) | base={icon_set.base_name} | "
        f"{icon_set.plate_hex}/{icon_set.glyph_hex} | CR {icon_set.contrast_ratio:.2f}:1 ({cr_note}) | "
        f"filter={icon_set.fallback_filter}"
    )

    if args.out:
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "icon_pattern.png").write_bytes(icon_set.icon_pattern)
        if icon_set.icon_mask is not None:
            (out_dir / "icon_mask.png").write_bytes(icon_set.icon_mask)
        for fname, raw in icon_set.icons:
            (out_dir / fname).write_bytes(raw)
        print(f"Wrote PNGs to {out_dir}")

    if args.preview:
        make_icon_contact_sheet(
            icon_set.icons,
            Path(args.preview),
            pattern_bytes=icon_set.icon_pattern,
            limit=args.preview_limit,
        )

    if not args.out and not args.preview:
        parser.error("Provide --out <dir>, --preview <file.png>, or --export-grids <dir>.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
