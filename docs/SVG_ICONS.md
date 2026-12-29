# SVG Icon Asset Contract (`samples/icons_svg/`)

`Aether-Engine` uses monochrome SVG glyphs and flush `512×512` base plate SVGs as the **single vector master source** for both:
1. **Track 1 — Vector / Material Palette themes** (`scripts/generate_icons.py` + `scripts/pack_mtz.py`): recolors `base.svg` + `glyphs/*.svg` straight from the Google M3 10-role CIE `L*` palette engine into crisp `512×512` RGBA PNGs inside `.mtz`.
2. **Track 2 — Stylized / AI-Restyled themes** (e.g. water, glass, clay, chrome): exports crisp transparent `3072×3072` RGBA `6×6` glyph grids plus `icon_base_reference.png` for style transfer, then slices results back with `scripts/slice_grid.py`.

## Directory Layout
```text
samples/icons_svg/
├── bases/
│   ├── squircle.svg      # Canonical HyperOS squircle (exact icon_base.svg)
│   ├── circle.svg        # Flush inscribed circle
│   ├── rounded-rect.svg  # Flush rounded square (rx=112)
│   └── scallop.svg       # Flush M3 Expressive 8-lobe soft scallop
└── glyphs/
    └── <android.package.name>.svg   # 196 monochrome app glyphs (matches grid_manifest.json)
```

## Glyph SVG Requirements (For Converter Scripts)
When generating or converting new raw icons into pure black-and-white Material Mono SVGs:
- **Filename:** `<android.package.name>.svg` matching `samples/icons_raw_bw/` and `samples/grids_6x6/grid_manifest.json`.
- **Canvas:** `viewBox="0 0 512 512" width="512" height="512"` (recommended; any square `viewBox` is auto-fitted inside `512×512` via `preserveAspectRatio="xMidYMid meet"`).
- **Transparent background:** Never include an opaque background `<rect>` or squircle base plate inside a glyph SVG.
- **Monochrome paint:** Use pure `#000` / `#000000` or `currentColor` for filled shapes (`fill`) and line accents (`stroke`). Preserve `fill="none"` on stroke-only shapes (e.g., `com.android.deskclock.svg`, `com.miui.compass.svg`). `generate_icons.py` recolors both `fill` and `stroke` (including inline `style="..."`) while leaving `none`, `transparent`, `inherit`, and `url(...)` intact.
- **Pure vector only:** Avoid `<image>` raster embeds, external `<style>` references, or `<defs>` gradients inside monochrome glyph masters.

## Base Plate SVG Requirements
- Must use `viewBox="0 0 512 512" width="512" height="512"` and `fill="currentColor"`.
- Must be **flush edge-to-edge**: rasterized alpha bounding box must equal `(0, 0, 512, 512)` (enforced automatically by `validate_flush_base()`).
- **Themed vs. Unthemed Parity:** The exact same base SVG + plate color renders:
  - Every themed icon (`base.svg` + `glyph.svg`)
  - `res/drawable-xxhdpi/icon_pattern.png` (always generated for unthemed fallback icons)
  - `res/drawable-xxhdpi/icon_mask.png` (opt-in via `"iconIncludeMask": true`)

## `theme.json` Fields (SVG Mode)
```json
{
  "iconSvg": true,
  "iconGlyphDir": "samples/icons_svg/glyphs",
  "iconBase": "squircle",
  "iconPalette": "material-mono",
  "iconMode": "dark",
  "iconPreset": "plate-light",
  "iconGlyphScale": 1.0,
  "iconIncludeMask": false,
  "fallbackFilter": "light"
}
```
- Built-in `iconBase` names: `"squircle"`, `"circle"`, `"rounded-rect"`, `"scallop"` (or any relative/absolute `.svg` path).
- Built-in `iconPreset` values:
  - `"plate-light"` — light-mode `lowest` plate + `ink` glyph (Material Mono `#FFFFFF` / `#000000`)
  - `"plate-dark"` — dark-mode `lowest` plate + `ink` glyph
  - `"surface"` — mode-matched `base` plate + `ink` glyph
  - `"tonal"` — mode-matched `high` plate + `primary` glyph
  - `"accent"` — mode-matched `primary` plate + `on_pri` glyph
- Optional explicit hex overrides: `"iconBaseColor": "#HEX"`, `"iconGlyphColor": "#HEX"`.
- `fallbackFilter` (`"light"` / `"dark"`) is auto-selected from the plate's CIE `L*` luminance (`L* >= 50` → `"light"`, else `"dark"`) when omitted.
- Themes using legacy `"iconsDir"` remain 100% supported with zero changes.

## CLI Quick Reference
```bash
# Render icons + contact sheet preview from theme.json
python scripts/generate_icons.py themes/material-mono --out output/mm_icons --preview output/mm_preview.png

# Test another M3 palette + base shape
python scripts/generate_icons.py --palette matte-sage --preset tonal --base scallop --out output/sage_icons --preview output/sage_preview.png

# Export crisp transparent 6x6 RGBA grids + base reference for AI style transfer
python scripts/generate_icons.py --export-grids samples/grids_6x6
```
