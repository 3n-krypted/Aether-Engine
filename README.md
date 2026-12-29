# MTZ-Engine

Shareable starter kit for **vibe-coding Xiaomi / HyperOS `.mtz` themes from scratch** — works on **Antigravity Remote** (phone/web, no PC needed), **Antigravity Desktop**, and **GitHub Actions**.

## What's Inside
- **`scripts/pack_mtz.py`** — Pure-Python `.mtz` packager & verifier (no Windows tools needed). Validates XML in `description.xml`, `transform_config.xml`, and `fancy_icons/*/manifest.xml`, rasterizes SVG icons directly in memory when `iconSvg: true` is declared (generating matched `icon_pattern.png` + `L*`-selected fallback filter), defaults to uniform `512×512` `Horizon Rise` app-close animations (opt-out with `"iconAnimation": false` or `--no-animate`), auto-generates widgets when `widgetPalette`/`widgetAccent` is declared in `theme.json`, auto-bundles `themes/<slug>/widgets/` into `aether_widgets/`, and auto-bundles live video wallpapers into `aether_wallpapers/`.
- **`scripts/pack_live_wallpapers.py`** — Pure-Python live wallpaper validator & `aether_wallpapers/` bundler (`.mp4`/`.webm`/`.mov`/`.mkv`, container magic checks, max `50 MB` each / `100 MB` total, warn `> 20 MB`, optional `ffprobe` H.264 `yuv420p` check) synced with Aether `v1.0.36+`.
- **`scripts/test_live_wallpapers.py`** — Unit test suite verifying explicit/auto-detected live wallpapers, container magic validation, size limits/warnings, and `verify_mtz` checks (runs automatically in CI).
- **`scripts/generate_icon_animations.py`** — HyperOS / MIUI MAML `fancy_icons/` animated icon engine (`512×512` @ `120Hz`, multi-keyframe decoupled tracks + official unparameterized Xiaomi MAML easings, `650 ms` default fitting HyperOS 4.0's `720 ms` close window). Ships 12 clean presets synced 1:1 with Aether `v1.0.35+` MTZ Studio (`horizon-rise` default, `buoyant-float`, `flip-up`, `deep-bloom`, `slide-swipe`, `clockwork-step`, `camera-zoom`, `spin-360`, `swing-drop`, `corner-sweep`, `toss-spin`, `unfold-3d`).
- **`scripts/generate_icons.py`** — SVG icon engine & AI grid exporter (`resvg-py` + `Pillow`). Track 1: recolors flush `512×512` base SVGs (`squircle`, `circle`, `rounded-rect`, `scallop`) + monochrome glyphs synced to the M3 10-role palette engine (`plate-light`, `plate-dark`, `surface`, `tonal`, `accent` + WCAG contrast check). Track 2: exports crisp transparent `3072×3072` RGBA 6×6 glyph grids + `icon_base_reference.png` for AI style transfer (e.g. water, glass, clay).
- **`scripts/generate_widgets.py`** — Parameterized 42-widget Schema v2 generator (`material-mono`, `matte-sage`, `ocean`, `plum`, `amber`, or custom `--accent "#HEX"` / `"widgetPalette"` overrides in `theme.json`). Serves as the reusable widget basis for all custom themes (`2×1`: 7, `4×1`: 7, `2×2`: 10, `4×2`: 11, `4×4`: 7, including live 6×7 Gregorian calendars and dynamic per-digit vector clocks).
- **`scripts/generate_wallpaper.py`** — Pure-Python 2D flat vector wallpaper generator (`m3-geo`) synced directly to `generate_widgets.py`'s M3 10-role palette (`1220x2712` Home/Lock JPEGs + lossless `.svg` sources).
- **`scripts/pack_widgets.py`** — Pure-Python Aether Schema v2 widget validator, `.aether` bundler, and standalone `*_widgets.zip` exporter (matches Aether `v1.0.30+`, including formula-depth `<= 6`, all 57 `aether://` Deep Link routes, optional `fallbackUri`, and blocked-scheme linting).
- **`scripts/test_widgets_engine.py`** — Pure-Python unit test suite verifying `pack_widgets.py` guardrails and all 42 bundled presets (runs automatically in CI).
- **`scripts/test_icons_engine.py`** — Unit test suite verifying flush `512×512` SVG bases, M3 palette×preset WCAG contrast, stroke/style recoloring, glyph scaling, and in-memory `pack_mtz.py` SVG + legacy modes (runs automatically in CI).
- **`scripts/test_icon_animations.py`** — Unit test suite verifying all 12 MAML presets, multi-keyframe tracks, official unparameterized MAML easings, `650 ms` HyperOS fit + start delay shifting, uniform `Horizon Rise` default, and `"iconAnimation": false` / `--no-animate` opt-out (runs automatically in CI).
- **`scripts/slice_grid.py`** — Proportional 6×6 grid slicer that cuts restyled AI grids back into named `512x512` RGBA PNGs using `grid_manifest.json` (supports `--trim`, `--glyph-scale`, `--plate`, and `--preview`).
- **`docs/SVG_ICONS.md`** — Canonical SVG glyph/base contract for custom themes, AI style transfer, and raw-icon-to-SVG converter scripts.
- **`docs/AETHER_WIDGETS.md`** — Compact Schema v2 reference, live tokens, and MTZ pairing rules for Remote/Desktop agents.
- **`samples/icons_svg/`** — Vector master source: 196 pure monochrome app glyphs (`glyphs/*.svg`) + 4 flush `512×512` base shapes (`bases/squircle.svg`, `circle.svg`, `rounded-rect.svg`, `scallop.svg`).
- **`samples/icons_raw_bw/`** — 196 legacy starter `512x512` monochrome raster app icons (kept for backward compatibility).
- **`samples/grids_6x6/`** — Crisp transparent `3072×3072` RGBA 6×6 glyph grids (`grid_001.png`–`grid_006.png`, regenerated from SVGs), `icon_base_reference.png`, `grid_manifest.json`, and `Prompt.md` for AI style transfer.
- **`samples/folders_transparent/`** — Default translucent glass squircle `900x900` folder slots (`alpha=0..18`).
- **`templates/`** — `description.xml.tpl`, light & dark `transform_config.xml` templates.
- **`themes/material-mono/`** — Canonical ready-to-build Material Mono theme (SVG-driven `squircle` + `plate-light` icons with uniform `512×512` `Horizon Rise` animations, synced `m3-geo` wallpapers, 42 Pixel-inspired monochrome Aether widgets in `aether_widgets/*.aether`, standalone `MATERIAL_MONO_widgets.zip`).
- **`.github/workflows/build-mtz.yml`** — Auto-builds changed themes on `push` (or all themes if `scripts/`/`templates/`/`samples/icons_svg/` changed) and uploads `.mtz` (and `*_widgets.zip`) Artifacts.

## Quick Start (Local or Cloud Sandbox)
```bash
pip install -r requirements.txt
python scripts/pack_mtz.py themes/material-mono
```
Output is saved to `output/MATERIAL_MONO.mtz` (with all 42 paired Aether widgets in `aether_widgets/` + standalone `output/MATERIAL_MONO_widgets.zip`) and automatically verified.

To generate 42 palette-matched widgets for any custom theme (or inspect/validate/test widgets):
```bash
python scripts/generate_widgets.py themes/my-sage --palette matte-sage
python scripts/generate_widgets.py themes/my-custom --accent "#7DA6D6" --preview
python scripts/pack_widgets.py themes/material-mono/widgets
python scripts/test_widgets_engine.py
```

## Vibe-Coding on Antigravity Remote (No PC)
1. Open `https://antigravity.google.com/remote` and connect this GitHub repo.
2. Prompt the agent, for example:
   > Create a new theme in `themes/matte-sage/` using the starter icons in `samples/icons_raw_bw/`, tint them into a matte dark sage style with a matching `1220x2712` gradient wallpaper, and build `output/MATTE_SAGE.mtz`.
3. Download the generated `.mtz` from your remote session, **GitHub → Actions → Artifacts**, or save it to your connected Google Drive.

## Sharing With Others
- **Private repo:** Go to **Settings → Collaborators** and invite your sibling's GitHub username.
- **Public template (later):** Flip the repo to **Public**, enable **Template repository** in Settings, and share the link so anyone can click **Use this template**.
