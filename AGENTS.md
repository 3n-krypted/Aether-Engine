# Aether-Engine Rules (AGENTS.md)

Create complete **Xiaomi / HyperOS `.mtz` themes paired with Aether home screen widgets (`aether_widgets/`)** from scratch using pure Python (works on Linux cloud sandboxes, Antigravity Remote, macOS, and Windows). Every theme package built in this repo defaults to **icons + wallpaper + translucent folder + matched `.aether` widgets**.

## Core Packaging Standards
- **Icons:** `512x512` RGBA PNG, **flush edge-to-edge `(0, 0)` to `(511, 511)`** with zero outer transparent padding around the squircle/circle. Always include `icon_pattern.png` (`512x512` blank base plate) for unthemed fallback icons when possible.
- **Fallback Filter (`transform_config.xml`):**
  - Use `templates/transform_config_light.xml` for light base plates (`BlackColor="#ffffffff"`, `WhiteColor="#ff000000"`).
  - Use `templates/transform_config_dark.xml` for dark base plates (`BlackColor="#00ffffff"`, `WhiteColor="#ffffffff"`).
- **Folder Icons (Default = Translucent Glass Squircle):** Unless the user explicitly asks for custom or 100% invisible folder icons, all 4 folder slots default to the `900x900` RGBA translucent squircle (`alpha=0..18`) in `samples/folders_transparent/`: `icon_folder.png`, `icon_folder_light.png`, `folder_bg_grid_four_reserved.png`, `folder_bg_grid_four_light_reserved.png`. `scripts/pack_mtz.py` picks these up automatically when `folderDir` is omitted (falling back to blank `alpha=0` PNGs if missing).
- **Custom Folder Audit (Xiaomi 2x2 Launcher):** If designing a visible folder icon, account for HyperOS 2x2 mini-icons placed at `~8.5%` outer margin, `~38.0%` icon size, and `~7.0%` center gap (concentric squircle radius `~16.4%` of width, superellipse `p=2.25`).
- **Wallpapers:** `1220x2712` (`20:9`), JPEG (`quality=98`, `subsampling=0`; pure `'L'` grayscale for achromatic themes to guarantee `R=G=B`), proportionally center-cropped via `ImageOps.fit` (no stretching). Use a high-contrast tone that makes the icons, translucent glass folder, and widgets pop. Prefer `scripts/generate_wallpaper.py` (`wallpaperStyle: "m3-geo"`) + paired `wallpaper.jpg`/`wallpaper_lock.jpg` (+ lossless `.svg` sources) synced directly to the theme's M3 10-role palette.
- **Clean MTZ Scope (No System Overrides):** Outer `.mtz` must be `ZIP_STORED` and include **only** `description.xml`, `icons` (inner `ZIP_DEFLATED`), `wallpaper/`, `preview/preview_launcher_0.jpg`, and optional `aether_widgets/` (for Aether v1.0.13+ widget auto-import/restore). Never add `com.android.systemui`, `miui.systemui.plugin`, `framework-res`, `framework-miui-res`, `com.miui.home`, or `com.miui.fliphome` unless explicitly requested.
- **Aether Widgets (`aether_widgets/`):** Keep editable widget sources under `themes/<slug>/widgets/<widget-slug>/preset.json` (plus optional `fonts/` and `assets/`). `scripts/pack_mtz.py` validates every widget against Schema v2 (strict errors, non-blocking layout warnings) and auto-packs each folder into `<widget-slug>.aether` inside `aether_widgets/`. See `docs/AETHER_WIDGETS.md` for full Schema v2 rules and live tokens.
- **Widget Palette & WCAG Gate:** Keep all custom widget palettes on the strict Google M3 10-role CIE `L*` ladder (`lowest..highest`: Dark `4/10/12/17/22`, Light `100/96/94/92/90`) with `>= 4.5:1` text (`ink`/`muted`/`on_pri`) and `>= 3.0:1` non-text (`outline`) across all 5 surfaces; enforced automatically by `scripts/generate_widgets.py` and `scripts/pack_widgets.py`.
- **Widget Anti-Fringe & Motion:** For full-bleed solid/dark pills whose Layer 0 is already an opaque shape/backdrop (e.g., `wifi`, `bluetooth`, `data`), set `canvas.backgroundColor: "#00000000"` so edge anti-aliasing does not produce a white halo when resized on homescreens. For **multi-toggle cards**, use **pure state formulas** (e.g., `"fillColor": "$if(nc(wifi)=1, #FFF2F2F2, #FF242428)$"`) so Aether's zero-dim per-pixel crossfade glides only the tapped tile without flashing untouched siblings. Reserve `anim()` / `lerp()` / `lerpColor(...)` / `animX` / `animY` strictly for single-key spatial motion (e.g., sliding switch thumb). Confirm both `python scripts/pack_widgets.py themes/<slug>/widgets` and `python scripts/pack_mtz.py themes/<slug> --export-widget-pack` pass with `0 warning(s)`.
- **Widget Slot Parity & Adaptive Card Fill (`v1.0.19`):** Aether Android only registers **5** `AppWidgetProvider` slots (`2×1`, `4×1`, `2×2`, `4×2`, `4×4`). Never author `1×1`, `4×3`, `4×5`, or `4×6` widget canvases — they letterbox into cramped `2:3` portrait cards inside `4×4` and drift touch zones on HyperOS/POCO Launcher. Under Aether `v1.0.19` **Adaptive Edge-to-Edge Card Fill**, full-bleed `shape: "rect"` Layer 0 cards auto-expand to fill launcher bounds (`0 px` height parity between stacked `2×1`×2 and `2×2`), while `shape: "circle"`, `PathLayer` expressive silhouettes (e.g., scallop/clover), and transparent floating widgets remain `1:1` unstretched. Pin **1 test widget per slot** on device before building any multi-widget batch; never assume HTML previews match launcher aspect ratios.

## Repo Layout
- `scripts/pack_mtz.py` — Cross-platform `.mtz` builder + verifier (`python scripts/pack_mtz.py themes/<slug>`, supports optional `--export-widget-pack`).
- `scripts/pack_widgets.py` — Pure-Python Aether Schema v2 validator, `.aether` bundler, and standalone `*_widgets.zip` packager (`python scripts/pack_widgets.py themes/<slug>/widgets` or `--verify <path>`).
- `scripts/test_widgets_engine.py` — Pure-Python `unittest` suite guarding `pack_widgets.py` (`clockFormat`, `defaultTapAction`, `cycle_state.count`, formula depth `<= 6`, double-unit & URI linting), `VALID_ACTION_TYPES`, `VALID_AETHER_URI_HOSTS`, and all 42 `material-mono` presets.
- `scripts/generate_widgets.py` — Customizable 42-widget Schema v2 generator (`--palette material-mono|matte-sage|ocean|plum|amber`, `--accent "#HEX"`, or `theme.json` `widgetPalette`/`widgetAccent`). Serves as the reusable widget basis for all custom themes (`2×1`: 7, `4×1`: 7, `2×2`: 10, `4×2`: 11, `4×4`: 7, including live Gregorian calendar grids and dynamic per-digit vector clocks).
- `scripts/generate_wallpaper.py` — Pure-Python 2D flat vector wallpaper generator (`m3-geo`) synced directly to `generate_widgets.py`'s M3 10-role palette. Outputs paired `1220x2712` Home/Lock JPEGs + lossless `.svg` sources and 4-panel mockup `--preview` sheets.
- `scripts/slice_grid.py` — Proportional 6×6 grid slicer matched to `grid_manifest.json` (single `--grid` or folder, optional `--trim`, `--glyph-scale`, `--plate`, `--preview`).
- `docs/AETHER_WIDGETS.md` — Compact Schema v2 reference for building and pairing Aether widgets with `.mtz` themes (works on Antigravity Remote without local skills).
- `samples/icons_raw_bw/` — 196 starter `512x512` monochrome app icons (named by Android package name).
- `samples/grids_6x6/` — 6×6 style-transfer grids (`grid_001.png`..`grid_006.png`), `grid_manifest.json`, and `Prompt.md`.
- `samples/folders_transparent/` — 4 transparent `900x900` folder PNGs.
- `samples/squircle_base_plate.png` — Blank white squircle base plate (`icon_pattern.png`).
- `templates/` — `description.xml.tpl`, `transform_config_light.xml`, `transform_config_dark.xml`.
- `themes/<slug>/` — One folder per theme containing `theme.json`, optional `widgets/`, and any generated icons/wallpaper/preview.
- `output/` — Generated `.mtz` and optional `*_widgets.zip` outputs (gitignored).

## Vibe-Coding Workflow (Preview-First)
1. **Create a theme folder:** Copy or create `themes/<slug>/theme.json` (see `themes/material-mono/theme.json`).
2. **Generate / transform assets:** Use pure Python (`Pillow`) with relative paths — never hard-code OS-specific paths like `B:\`. On Windows with Google Drive sync, avoid passing `--clean` to `scripts/generate_widgets.py` (locked folders trigger `WinError 5`); overwrite `preset.json` files in place instead.
3. **Preview first:** Show a preview image (or sample icon contact sheet) before running a full batch if the user is still exploring the look.
4. **Build & verify:**
   ```bash
   pip install -r requirements.txt
   python scripts/pack_mtz.py themes/<slug>
   ```
   Confirm `OK: Built ...` and `Verify OK: ...` before finishing.
5. **Deliver the `.mtz`:** In Remote sessions, report the exact path in `output/` and remind the user they can download it directly, trigger **Actions → Build MTZ** on GitHub for a downloadable Artifact, or save it to their connected Google Drive.
