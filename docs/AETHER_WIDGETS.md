# Aether Widgets Integration Guide (Schema v2)

Reference for **MTZ-Engine** agents (including **Antigravity Remote** / cloud sandboxes) to build, validate, and bundle **Aether** home screen widgets inside `.mtz` themes (`aether_widgets/`) — matching **Aether v1.0.13+**.

## Folder Convention

Place widgets inside any theme folder under `themes/<slug>/widgets/` (auto-detected by `scripts/pack_mtz.py`, or override with `"widgetsDir"` in `theme.json`):

```text
themes/<slug>/
  theme.json
  widgets/
    <widget-slug>/          # Auto-packed into aether_widgets/<widget-slug>.aether
      preset.json           # Required, Schema v2, UTF-8
      fonts/                # Optional .ttf / .otf (<= 12 MB each)
      assets/               # Optional .png / .jpg / .webp
    loose-widget.json       # Also accepted (validated & copied as-is)
    prebuilt.aether         # Also accepted (.aether / .zip bundle or pack)
```

Optional `theme.json` fields:
- `"widgetsDir": "widgets"` — Override widgets folder path (default: auto-detect `themes/<slug>/widgets/`).
- `"exportWidgetPack": true` — Also emit standalone `output/<THEME>_widgets.zip` next to `<THEME>.mtz` (can also pass `--export-widget-pack` CLI flag).
- `"widgetPalette": "material-mono"` — Built-in adaptive dark/light palette (`material-mono`, `matte-sage`, `ocean`, `plum`, `amber`) OR an override object (`{"base": "material-mono", "primary": ["#FF...", "#FF..."]}`). If `themes/<slug>/widgets/` does not exist yet, `pack_mtz.py` auto-generates 20 paired widgets from this basis.
- `"widgetAccent": "#7DA6D6"` — Derive a matching 10-role dark/light tonal widget palette automatically from one accent hex.
- `"widgetIdPrefix": "mm"` — Custom widget ID/folder prefix (defaults to `mm` for `material-mono` or folder slug for custom themes).
- `"widgetAuthor": "MTZ-Engine"` — Override `author` embedded inside generated `preset.json` files (defaults to `theme.json` `"author"`).

## CLI Commands

```bash
# Generate/refresh the 20-widget custom-theme basis (or use --palette / --accent)
python scripts/generate_widgets.py themes/material-mono
python scripts/generate_widgets.py themes/my-sage --palette matte-sage --preview

# Validate widgets folder (strict Schema v2 errors, heuristic warnings)
python scripts/pack_widgets.py themes/material-mono/widgets

# Export a standalone widget pack (.zip)
python scripts/pack_widgets.py themes/material-mono/widgets --out output/MATERIAL_MONO_widgets.zip

# Build .mtz (auto-bundles aether_widgets/ if widgets/ exists) and verify both MTZ + widgets
python scripts/pack_mtz.py themes/material-mono

# Build .mtz + standalone *_widgets.zip
python scripts/pack_mtz.py themes/material-mono --export-widget-pack

# Verify an existing .mtz, .aether, .zip, .json, or widgets/ folder
python scripts/pack_widgets.py --verify output/MATERIAL_MONO.mtz
```

## MTZ Pairing & Palette Rules

- Reuse the `.mtz` theme's exact neutral/ink/accent hexes, corner radius, stroke weight, and custom `.ttf`/`.otf` font (if present).
- **10-Role Palette Contract (`[dark, light]`):** Always keep the same surface hierarchy when creating custom palettes so inner tiles, pills, and tracks never collapse:
  - `lowest` / `low` — Outer widget card base (`material-mono`: `#FF000000` / `#FFF4F4F4`; `lowest` `#FF000000` / `#FFFFFFFF`)
  - `base` — Elevated inner cards, scallops, clovers, and search well (`#FF141414` / `#FFFFFFFF`)
  - `high` — Inactive toggle pills & secondary icon buttons (`#FF242424` / `#FFE2E2E2`)
  - `highest` — Progress/slider tracks & highest accent chips (`#FF343434` / `#FFCECECE`)
  - `primary` / `on_pri` — Active toggle pill & hero glyph (`#FFFFFFFF` / `#FF000000` dark, inverted light)
  - `ink` / `muted` / `outline` — Primary text, secondary labels, and subtle dividers
- Always keep `aether_widgets/` as the single canonical folder inside `.mtz` — never scatter widget files in MIUI/HyperOS system module folders.
- Keep one primary accent hue so Aether Studio's **Quick Style** recolors cleanly.
- If referencing any `assets/...` or `fonts/...` file, put the real file inside that widget folder so `pack_widgets.py` bundles it into `.aether` with exact case-sensitive relative forward-slash paths.

## Canvas Sizes & Archetypes

Only the **5 real Android `AppWidgetProvider` slots** exist in Aether (`SLOT_2X1`, `SLOT_4X1`, `SLOT_2X2`, `SLOT_4X2`, `SLOT_4X4`):
- `2×1`: `160×84` / `200×100` (`cornerRadius: 22–26`)
- `4×1`: `340×84`, `400×100`, or `460×100` (POCO/HyperOS `4.58:1` slot parity, `cornerRadius: 26–28` or `50` full pill)
- `2×2`: `200×200` (`cornerRadius: 24–28`)
- `4×2`: `400×190` (`cornerRadius: 24–28`)
- `4×4`: `400×400` (`cornerRadius: 28–36`)

Never emit `1×1`, `4×3`, `4×5`, or `4×6` (`400×300`/`400×500`/`400×600`) canvases — they letterbox inside `SLOT_4X4`/`SLOT_2X2` on HyperOS/POCO Launcher. Always pin 1 test widget per slot on device before scaling a pack.
- Analog Dial (`4×4`): `400×400` (`cornerRadius: 200`, `backgroundColor: "#00000000"`)
- Full-bleed Layer-0 cards/pills: set `canvas.backgroundColor: "#00000000"` whenever Layer 0 is already an opaque background rect so scaled widgets avoid light anti-aliased edge halos.

## Strict Schema v2 Rules

- **Valid UTF-8 JSON:** Double quotes, no comments, no trailing commas, no `null` on numeric/boolean/enum fields.
- **Root required:** `schemaVersion: 2`, string `id`, string `name`, string `author`, `canvas`, `layers`, `touchZones`. Never output `globals`.
- **Colors:** Android `#AARRGGBB` (alpha first, e.g. `"#26FFFFFF"`, clear `"#00000000"`) or `#RRGGBB`. Never CSS `#RRGGBBAA`.
- **Layer `type`:** `"shape"`, `"text"`, `"path"`, `"image"`, `"group"` only.
- **`rotation`:** Always a string (`"45"`, `"{{hour_angle}}"`), never a raw number.
- **Required fields:** `path` needs `pathData`, `viewportWidth`, `viewportHeight`; `image` needs `src`.
- **Shapes:** `rect`, `pill`, `circle`, `triangle`, `right_triangle`, `hexagon`, `slice`, `arc`, `bar`, `line`. `arc` uses `strokeColor` + `strokeWidth` + `trackColor` + `progressToken`.
- **Text math:** `height >= fontSize * 1.38 * maxLines`. Write natural casing with `"uppercase": true` instead of hardcoded ALL CAPS.
- **Touch zones & per-layer `onTap`:** You can attach `"onTap": { "type": "..." }` directly on any layer (auto-compiled to a `TouchZone`, resolving `GroupLayer` offsets) OR provide explicit `touchZones` (unique string `id`, `x`, `y`, `width`, `height`, `action: { "type": "..." }`). Explicit `touchZones` win ties over `layer.onTap`. Interactive buttons `>= 56×56`.
  - Standard actions: `launch_app` (`packageName`), `open_uri` (`uri`), `toggle_state` (`key`), `cycle_state` (`key`, optional `count` default `2`), `toggle_flashlight`, `toggle_ringer`, `refresh_weather`, `refresh`, `media_play_pause`, `media_next`, `media_prev`, `open_media_app`, `volume_up`, `volume_down`.
  - Shizuku 1-tap curated toggles (silent on success, auto-fallback to Android Settings panel when Shizuku is off; zero arbitrary shell commands allowed): `toggle_wifi`, `toggle_bluetooth`, `toggle_data`, `toggle_airplane`, `toggle_dnd`, `toggle_dark_mode`, `toggle_power_save`, `toggle_auto_rotate`, `toggle_location`, `toggle_nfc`, `toggle_auto_brightness`.
  - Multi-fallback Aether URIs (prefer over hardcoded packages so Xiaomi/HyperOS & AOSP both work): `aether://clock`, `aether://timer`, `aether://calendar`, `aether://media`, `aether://aether`, `aether://wifi`, `aether://bluetooth`, `aether://data`, `aether://weather`, `aether://calculator`, `aether://recorder`, `aether://notes`, `aether://gemini`, `aether://search`, `aether://drive`, `aether://photos`, `aether://fit`, `aether://maps`, `aether://home`, `aether://wallet`, `aether://contacts`, `aether://battery`, `aether://sound`, `aether://modes`, `aether://vpn`.
- **Studio editability:** Omit `locked` (or set `false`). Material You / M3 cards use flat tonal surface fills with **zero outer border stroke** (reserve full-canvas stroked `rect` `x: 1, y: 1, width: W-2, height: H-2, fillColor: "#00000000"` strictly for dark-glass / hardware archetypes). Group related parts via `type: "group"` (`layoutMode`: `"free"|"row"|"column"`).
- **Visibility & string conditions (`visibleWhen`, `fillColor`, `color`):** `"$if(mi(state)=PLAYING, 1, 0)$"`, `"$if(bi(charging)=1, 1, 0)$"`. Quote strings containing spaces or Unicode emojis: `"$if(wi(cond)=\"Partly Cloudy\", 1, 0)$"`, `"$if(\"{{weather_hr1_icon}}\"=\"☀\", 1, 0)$"`. Note `TouchZone` does not filter by `visibleWhen` (`effectiveTouchZones()` stays fixed across `cycle_state` pages, so place shared controls in a fixed dock row and keep cycled panels non-interactive). `PathLayer` does not support `progressToken` — use rounded `"shape": "bar"` / `"arc"` with `segments` + `progressToken` for live meters.
- **Limits (matches Aether `WidgetRepository.kt`):**
  - Candidate JSON `<= 2 MB`, font `<= 12 MB`
  - Single `.aether` bundle: `<= 300` entries, `<= 40 MB` total, `<= 12 MB` per entry
  - Multi-widget pack / `aether_widgets/`: `<= 1200` entries, `<= 120 MB` total, `<= 40 MB` per entry

## Common Live Tokens (`{{...}}`)

- **Time/Date:** `time:HH:mm`, `time:h:mm`, `time:h:mm a`, `time:HH`, `time:mm`, `ampm`, `greeting`, `date:EEE, MMM d`, `date:d MMM`, `day_of_week`, `day_short`, `day_num`, `month_full`, `month_short`, `year`, `next_alarm_time`.
- **Battery:** `battery` (no `%` suffix), `battery_full` (has `%`), `battery_state`, `charging_symbol` (`⚡` or empty), `battery_pct` (`0–1`), `battery_angle` (`0–360`).
- **Progress (`0–1`):** `battery_pct`, `ram_pct`, `storage_pct`, `media_pct`, `volume_media_pct`, `brightness_pct`, `day_pct`, `month_pct`, `year_pct`.
- **Angles (`0–360°`):** `hour_angle`, `minute_angle`, `second_angle`, `battery_angle`.
- **Media:** `media_title`, `media_artist`, `media_state`, `media_play_icon`, `media_art` (`image.src` only).
- **Weather / Forecast / AQI:** `weather_temp`, `weather_temp_f`, `weather_feels`, `weather_cond`, `weather_icon`, `weather_hi`, `weather_lo`, `weather_humidity`, `weather_wind`, `weather_city`, `weather_sunrise`, `weather_sunset`, `weather_aqi`, `weather_hr1..3_time`, `weather_hr1..3_temp`, `weather_hr1..3_icon`, `weather_d1..3_day`, `weather_d1..3_hi`, `weather_d1..3_lo`, `weather_d1..3_icon`.
- **Unit formatting (avoid double-suffixing):** `battery` has **no** `%`. Pre-formatted with units: `battery_full`/`ram_used`/`storage_used`/`cpu_used`/`brightness`/`volume_media`/`volume_ring`/`volume_alarm`/`weather_humidity`/`bt_device_battery` (`%`), `weather_temp*`/`weather_feels`/`weather_hi`/`weather_lo`/`weather_hr*_temp`/`weather_d*_hi`/`weather_d*_lo` (`°` only, **no** `C`/`F`), `battery_temp*` (`°C`/`°F`), `battery_voltage` (`V`), `ram_*_gb`/`storage_free`/`storage_total` (`GB`), `weather_wind` (`km/h`), `refresh_rate` (`Hz`), `wifi_rssi` (`dBm`).
- **Calendar (next 3 events):** `cal_title`, `cal_time`, `cal_date`, `cal_location`, `cal_countdown`, plus `cal2_*` and `cal3_*`.
- **System / Shizuku cached reads (zero idle polling):** `cpu_used`, `cpu_pct`, `ram_used`, `storage_used`, `refresh_rate`, `bt_device_name`, `bt_device_battery`, `wifi_ssid`, `wifi_rssi`, `network_type`, `wifi_state`, `wifi_toggle_state`, `wifi_enabled`, `bluetooth_state`, `bluetooth_enabled`, `data_state`, `data_enabled`, `flashlight_state`, `flashlight_enabled`, `airplane_mode`, `airplane_enabled`, `dnd_state`, `dnd_enabled`, `autorotate_state`, `autorotate_enabled`, `location_state`, `location_enabled`, `nfc_state`, `nfc_enabled`, `auto_brightness_state`, `auto_brightness_enabled`, `power_save_enabled`, `dark_mode_enabled`, `cycle:<key>`.
- **Dynamic formulas (`fillColor`, `strokeColor`, `color`, `visibleWhen`):** `nc(wifi|wifi_connected|network_type|ssid|rssi|bt|bt_name|bt_battery|data|airplane|flashlight|dnd|dark|powersave|autorotate|location|nfc|autobrightness)`, `st(<key>)`, `cy(<key>)`, `wi(temp|flike|cond|icon|city|hum|wind|hi|lo)`, `wf(max|min|cond|icon|day, [idx])`, `aq()`, `ai(sunrise|sunset)`, `ni(count|title|app)`, `ci(title|time|date|loc|countdown, [idx])`, `bi(level|status|temp|charging|plugged|voltage|health)`, `si(darkmode|brightness|ringer|vol_ring|vol_alarm|refresh_rate|powersave|uptime|alarm|alarmt)`, `rm(mused|mfree|mtot|fsfree|fstot|fsused|cused)`.
- **Tap micro-animations (`animX`, `animY`, `anim()`, `{{anim_t}}`, `lerp(a, b, t)`, `lerpColor(fromHex, toHex, t)`):** Optional string formula offsets/colors evaluated during 6-frame (~260ms) ease-out tap transitions (`anim()` goes `0→1`, rests at `1`). For **multi-toggle cards**, prefer pure state formulas (`"fillColor": "$if(nc(wifi)=1, #FFF2F2F2, #FF242428)$"`) so the engine's per-pixel crossfade glides only the tapped tile without flashing untouched sibling tiles. Reserve `anim()` / `lerp()` / `animX` / `animY` for spatial motion (sliding switch thumb `"animX": "$if(nc(data)=1, lerp(0, 138, anim()), lerp(138, 0, anim()))$"`) or single-key transitions (controlled by **Tap Animations** in Widget Engine settings).

## Pre-Output 6-Point Audit

1. Valid JSON, no `globals`, `schemaVersion: 2`.
2. Root has string `id`, `name`, `author`; unique `touchZones[].id` and valid `action.type`.
3. Layer `type` in `{shape, text, path, image, group}`; string `rotation`; `pathData` / `src` present.
4. Colors use `#AARRGGBB` (alpha first) or `#RRGGBB`.
5. `text` height `>= fontSize * 1.38 * maxLines`; natural casing + `uppercase: true`; `locked` omitted/`false`.
6. Every referenced `assets/` or `fonts/` file exists with exact relative forward-slash path.
