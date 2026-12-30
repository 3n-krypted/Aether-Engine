#!/usr/bin/env python3
"""MTZ-Engine: Cross-platform Xiaomi / HyperOS .mtz builder & verifier.

Usage:
    python scripts/pack_mtz.py themes/material-mono
    python scripts/pack_mtz.py themes/my-theme --out output/MY_THEME.mtz
    python scripts/pack_mtz.py --verify output/MY_THEME.mtz
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from PIL import Image, ImageDraw, ImageOps

from generate_icons import (
    DEFAULT_GLYPH_DIR,
    GeneratedIconSet,
    generate_icons_in_memory,
    resolve_base_svg_path,
)
from generate_icon_animations import (
    generate_fancy_icons_single_in_memory,
    generate_fancy_icons_svg_in_memory,
    parse_anim_config,
    validate_fancy_icons_in_zip,
)
from generate_wallpaper import encode_wallpaper_jpeg_bytes, generate_wallpapers_for_theme
from generate_widgets import generate_for_theme
from pack_live_wallpapers import (
    PackagedLiveWallpaper,
    collect_live_wallpapers,
    verify_bundled_live_wallpapers_in_mtz,
)
from wallpaper_quality import check_static_wallpaper_quality, render_smooth_gradient_rgb
from pack_widgets import (
    PackagedWidget,
    collect_and_pack_widgets,
    verify_bundled_widgets_in_mtz,
    write_standalone_widget_pack,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = REPO_ROOT / "templates"
SAMPLES_DIR = REPO_ROOT / "samples"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "output"

FOLDER_SLOTS = (
    "res/drawable-xxhdpi/icon_folder.png",
    "res/drawable-xxhdpi/icon_folder_light.png",
    "res/drawable-xxhdpi/folder_bg_grid_four_reserved.png",
    "res/drawable-xxhdpi/folder_bg_grid_four_light_reserved.png",
)

FORBIDDEN_TOP_LEVEL = {
    "com.android.systemui",
    "miui.systemui.plugin",
    "framework-res",
    "framework-miui-res",
    "com.miui.home",
    "com.miui.fliphome",
}


def resolve_repo_path(raw: str | None, base_dir: Path) -> Path | None:
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        return p
    rel_to_theme = (base_dir / p).resolve()
    if rel_to_theme.exists():
        return rel_to_theme
    return (REPO_ROOT / p).resolve()


def parse_hex_rgb(hex_color: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 6:
        try:
            return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
        except ValueError:
            pass
    return fallback


def make_transparent_folder_bytes() -> bytes:
    img = Image.new("RGBA", (900, 900), (0, 0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def make_gradient_wallpaper(
    width: int,
    height: int,
    top_hex: str = "#1C1F24",
    bottom_hex: str = "#0E1013",
) -> Image.Image:
    top = parse_hex_rgb(top_hex, (28, 31, 36))
    bot = parse_hex_rgb(bottom_hex, (14, 16, 19))
    return render_smooth_gradient_rgb(width, height, top, bot, dither_strength=0.95)


def is_svg_icon_mode(cfg: dict) -> bool:
    if "iconSvg" in cfg:
        return bool(cfg["iconSvg"])
    if cfg.get("iconsDir"):
        return False
    svg_keys = (
        "iconGlyphDir",
        "iconBase",
        "iconPalette",
        "iconAccent",
        "iconBaseColor",
        "iconGlyphColor",
        "iconPreset",
    )
    return any(k in cfg for k in svg_keys)


def make_launcher_preview(
    wallpaper: Image.Image,
    icon_sources: list[Path] | list[tuple[str, bytes]],
) -> bytes:
    pw, ph = 1080, 2400
    canvas = wallpaper.resize((pw, ph), Image.Resampling.LANCZOS).convert("RGBA")

    cols = 4
    icon_size = 180
    gap_x = 60
    gap_y = 90
    total_w = cols * icon_size + (cols - 1) * gap_x
    start_x = (pw - total_w) // 2
    start_y = 320

    preferred = [
        "com.android.camera.png",
        "com.android.gallery3d.png",
        "com.android.settings.png",
        "com.android.chrome.png",
        "com.android.contacts.png",
        "com.android.mms.png",
        "com.android.deskclock.png",
        "com.android.music.png",
        "com.android.providers.downloads.png",
        "com.android.soundrecorder.png",
        "com.android.bluetooth.png",
        "android.png",
    ]
    normalized: list[tuple[str, Path | bytes]] = [
        (item.name, item) if isinstance(item, Path) else (item[0], item[1])
        for item in icon_sources
    ]
    by_name = {name: payload for name, payload in normalized}
    chosen: list[tuple[str, Path | bytes]] = []
    for name in preferred:
        if name in by_name:
            chosen.append((name, by_name[name]))
    for pair in normalized:
        if len(chosen) >= 16:
            break
        if pair not in chosen:
            chosen.append(pair)

    for idx, (_name, payload) in enumerate(chosen[:16]):
        row = idx // cols
        col = idx % cols
        x = start_x + col * (icon_size + gap_x)
        y = start_y + row * (icon_size + gap_y)
        src: Path | io.BytesIO = payload if isinstance(payload, Path) else io.BytesIO(payload)
        with Image.open(src) as im:
            tile = im.convert("RGBA").resize((icon_size, icon_size), Image.Resampling.LANCZOS)
            canvas.alpha_composite(tile, (x, y))

    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, format="JPEG", quality=92, subsampling=0)
    return buf.getvalue()


INVALID_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _xml_text(field_name: str, value: object) -> str:
    raw = str(value)
    if INVALID_XML_CTRL_RE.search(raw):
        raise ValueError(f"Invalid XML control character found in description field '{field_name}'")
    return xml_escape(raw, {'"': "&quot;", "'": "&apos;"})


def render_description_xml(cfg: dict) -> bytes:
    tpl = (TEMPLATES_DIR / "description.xml.tpl").read_text(encoding="utf-8")
    replacements = {
        "{{TITLE}}": _xml_text("title", cfg.get("title", "Untitled Theme")),
        "{{AUTHOR}}": _xml_text("author", cfg.get("author", "MTZ-Engine")),
        "{{DESIGNER}}": _xml_text("designer", cfg.get("designer", cfg.get("author", "MTZ-Engine"))),
        "{{VERSION}}": _xml_text("version", cfg.get("version", "1.0")),
        "{{UI_VERSION}}": _xml_text("uiVersion", cfg.get("uiVersion", 17)),
        "{{EDITOR_VERSION}}": _xml_text("editorVersion", cfg.get("editorVersion", "2.0.8")),
        "{{MIUI_ADAPTER_VERSION}}": _xml_text("miuiAdapterVersion", cfg.get("miuiAdapterVersion", "3.3")),
    }
    for k, v in replacements.items():
        tpl = tpl.replace(k, v)
    xml_bytes = tpl.encode("utf-8")
    # Fail fast before writing an invalid package
    ET.fromstring(xml_bytes)
    return xml_bytes


def build_mtz(
    theme_dir: Path,
    out_path: Path | None = None,
    export_widget_pack: bool = False,
    animate: bool = False,
    no_animate: bool = False,
    skip_quality_check: bool = False,
) -> Path:
    cfg_path = theme_dir / "theme.json"
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Missing theme config: {cfg_path}")

    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    title = str(cfg.get("title", theme_dir.name))
    slug = str(cfg.get("outputName", title.replace(" ", "_")))
    if not slug.lower().endswith(".mtz"):
        slug = f"{slug}.mtz"

    mtz_out = out_path or (DEFAULT_OUTPUT_DIR / slug)
    mtz_out.parent.mkdir(parents=True, exist_ok=True)

    svg_icon_set: GeneratedIconSet | None = None
    icon_paths: list[Path] = []
    icon_sources: list[Path] | list[tuple[str, bytes]] = []

    if is_svg_icon_mode(cfg):
        svg_icon_set = generate_icons_in_memory(cfg, theme_dir)
        icon_sources = svg_icon_set.icons
        filter_mode = str(cfg.get("fallbackFilter") or svg_icon_set.fallback_filter).lower()
    else:
        icons_dir = resolve_repo_path(cfg.get("iconsDir"), theme_dir)
        if icons_dir is None or not icons_dir.is_dir():
            raise FileNotFoundError(f"Icons directory not found: {cfg.get('iconsDir')}")
        icon_paths = sorted(p for p in icons_dir.glob("*.png") if p.is_file())
        if not icon_paths:
            raise ValueError(f"No .png icons found in {icons_dir}")
        icon_sources = icon_paths
        filter_mode = str(cfg.get("fallbackFilter", "light")).lower()

    # Fallback filter config (light or dark plate)
    custom_transform = resolve_repo_path(cfg.get("transformConfig"), theme_dir)
    if custom_transform and custom_transform.is_file():
        transform_bytes = custom_transform.read_bytes()
    else:
        tpl_name = "transform_config_dark.xml" if filter_mode == "dark" else "transform_config_light.xml"
        transform_bytes = (TEMPLATES_DIR / tpl_name).read_bytes()

    # Optional icon_pattern (fallback base plate) & icon_mask
    # In SVG mode, icon_pattern (and optional icon_mask) are generated from the exact same base SVG.
    pattern_path = resolve_repo_path(cfg.get("iconPattern"), theme_dir)
    mask_path = resolve_repo_path(cfg.get("iconMask"), theme_dir)
    # Optional custom folder dir (defaults to samples/folders_transparent/, falling back lazily to alpha=0 900x900 PNGs)
    folder_dir = resolve_repo_path(cfg.get("folderDir"), theme_dir)
    default_folder_dir = SAMPLES_DIR / "folders_transparent"
    transparent_folder_bytes: bytes | None = None

    # HyperOS MAML animated icons (fancy_icons/<pkg>/ — uniform Horizon Rise ON by default)
    anim_enabled, anim_cfg = parse_anim_config(cfg, force_enable=animate, force_disable=no_animate)
    fancy_entries: list[tuple[str, bytes]] = []
    fancy_count = 0
    if anim_enabled:
        if svg_icon_set is not None:
            glyph_dir = resolve_repo_path(cfg.get("iconGlyphDir"), theme_dir) or DEFAULT_GLYPH_DIR
            glyph_paths = sorted(p for p in glyph_dir.glob("*.svg") if p.is_file())
            base_path = resolve_base_svg_path(cfg.get("iconBase") or "squircle", theme_dir)
            quiet_map = {Path(fname).stem: png for fname, png in svg_icon_set.icons}
            fancy_entries, fancy_count = generate_fancy_icons_svg_in_memory(
                anim_cfg,
                base_svg_text=base_path.read_text(encoding="utf-8"),
                glyph_paths=glyph_paths,
                plate_hex=svg_icon_set.plate_hex,
                glyph_hex=svg_icon_set.glyph_hex,
                glyph_scale=svg_icon_set.glyph_scale,
                quiet_icons_by_stem=quiet_map,
                base_png_bytes=svg_icon_set.icon_pattern,
            )
        else:
            fancy_entries, fancy_count = generate_fancy_icons_single_in_memory(anim_cfg, icon_paths)

    # Build inner `icons` ZIP (DEFLATED)
    icons_buf = io.BytesIO()
    with zipfile.ZipFile(icons_buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as iz:
        iz.writestr("transform_config.xml", transform_bytes)
        if pattern_path and pattern_path.is_file():
            iz.write(pattern_path, arcname="res/drawable-xxhdpi/icon_pattern.png")
        elif svg_icon_set is not None:
            iz.writestr("res/drawable-xxhdpi/icon_pattern.png", svg_icon_set.icon_pattern)

        if mask_path and mask_path.is_file():
            iz.write(mask_path, arcname="res/drawable-xxhdpi/icon_mask.png")
        elif svg_icon_set is not None and svg_icon_set.icon_mask is not None:
            iz.writestr("res/drawable-xxhdpi/icon_mask.png", svg_icon_set.icon_mask)

        for slot in FOLDER_SLOTS:
            fname = Path(slot).name
            custom_folder = folder_dir / fname if folder_dir else None
            default_folder = default_folder_dir / fname
            if custom_folder and custom_folder.is_file():
                iz.write(custom_folder, arcname=slot)
            elif default_folder.is_file():
                iz.write(default_folder, arcname=slot)
            else:
                if transparent_folder_bytes is None:
                    transparent_folder_bytes = make_transparent_folder_bytes()
                iz.writestr(slot, transparent_folder_bytes)

        if svg_icon_set is not None:
            for fname, png_bytes in svg_icon_set.icons:
                iz.writestr(f"res/drawable-xxhdpi/{fname}", png_bytes)
        else:
            for pf in icon_paths:
                iz.write(pf, arcname=f"res/drawable-xxhdpi/{pf.name}")

        for arcname, payload in fancy_entries:
            iz.writestr(arcname, payload)

    # Wallpaper (1220x2712 JPEG q=98, subsampling=0; preserves pure 'L' grayscale for achromatic themes)
    wp_style = cfg.get("wallpaperStyle")
    wp_path = resolve_repo_path(cfg.get("wallpaper"), theme_dir)
    lock_wp_cfg = cfg.get("lockWallpaper")
    lock_wp_path = resolve_repo_path(lock_wp_cfg, theme_dir) if lock_wp_cfg else None

    if wp_style and (
        wp_path is None
        or not wp_path.is_file()
        or (lock_wp_cfg and (lock_wp_path is None or not lock_wp_path.is_file()))
    ):
        gen_home, gen_lock = generate_wallpapers_for_theme(theme_dir, cfg=cfg)
        wp_path = gen_home
        if lock_wp_cfg:
            lock_wp_path = gen_lock

    if wp_path and wp_path.is_file():
        with Image.open(wp_path) as raw_wp:
            wp_img = raw_wp if raw_wp.mode == "RGB" else raw_wp.convert("RGB")
            if wp_img.size != (1220, 2712):
                wp_img = ImageOps.fit(wp_img, (1220, 2712), method=Image.Resampling.LANCZOS)
            elif wp_img is raw_wp:
                wp_img = wp_img.copy()
    else:
        wp_colors = cfg.get("wallpaperGradient", ["#1C1F24", "#0E1013"])
        wp_img = make_gradient_wallpaper(1220, 2712, wp_colors[0], wp_colors[1])
    wp_bytes = encode_wallpaper_jpeg_bytes(wp_img, quality=98)

    if lock_wp_path and lock_wp_path.is_file():
        with Image.open(lock_wp_path) as raw_lwp:
            lock_wp_img = raw_lwp if raw_lwp.mode == "RGB" else raw_lwp.convert("RGB")
            if lock_wp_img.size != (1220, 2712):
                lock_wp_img = ImageOps.fit(lock_wp_img, (1220, 2712), method=Image.Resampling.LANCZOS)
            elif lock_wp_img is raw_lwp:
                lock_wp_img = lock_wp_img.copy()
        lock_wp_bytes = encode_wallpaper_jpeg_bytes(lock_wp_img, quality=98)
    else:
        lock_wp_bytes = wp_bytes

    if not skip_quality_check:
        for wp_label, encoded in (
            ("wallpaper/default_wallpaper.jpg", wp_bytes),
            ("wallpaper/default_lock_wallpaper.jpg", lock_wp_bytes),
        ):
            if wp_label.endswith("lock_wallpaper.jpg") and lock_wp_bytes is wp_bytes:
                continue
            qrep = check_static_wallpaper_quality(encoded, label=wp_label, is_main_wallpaper=True)
            for qw in qrep.warnings:
                print(f"WARN [{wp_label}]: {qw}")
            if not qrep.passed:
                raise ValueError("Wallpaper quality gate failed: " + "; ".join(qrep.errors))

    # Preview launcher (1080x2400 JPEG)
    prev_path = resolve_repo_path(cfg.get("preview"), theme_dir)
    if prev_path and prev_path.is_file():
        with Image.open(prev_path) as raw_prev:
            prev_rgb = raw_prev if raw_prev.mode == "RGB" else raw_prev.convert("RGB")
            p_buf = io.BytesIO()
            prev_rgb.save(p_buf, format="JPEG", quality=92, subsampling=0)
            prev_bytes_out = p_buf.getvalue()
    else:
        prev_bytes_out = make_launcher_preview(wp_img, icon_sources)

    desc_bytes = render_description_xml(cfg)

    # Optional Aether Widgets (bundled strictly under aether_widgets/)
    raw_widgets_dir = cfg.get("widgetsDir")
    if raw_widgets_dir:
        widgets_dir = resolve_repo_path(str(raw_widgets_dir), theme_dir)
        if widgets_dir is None or not widgets_dir.is_dir():
            raise FileNotFoundError(f"Widgets directory not found: {raw_widgets_dir}")
    else:
        default_widgets_dir = theme_dir / "widgets"
        has_existing = default_widgets_dir.is_dir() and any(default_widgets_dir.iterdir())
        if has_existing:
            widgets_dir = default_widgets_dir
        elif any(k in cfg for k in ("widgetPalette", "widgetAccent", "widgetBase")):
            widgets_dir = generate_for_theme(theme_dir, cfg=cfg)
        else:
            widgets_dir = None

    packaged_widgets: list[PackagedWidget] = []
    if widgets_dir is not None:
        packaged_widgets = collect_and_pack_widgets(widgets_dir)
        for pw in packaged_widgets:
            for warn in pw.warnings:
                print(f"WARN [widget {pw.arcname}]: {warn}")

    # Optional Aether Bundled Wallpapers (videos, static images, or mixed under aether_wallpapers/)
    packaged_live_wallpapers: list[PackagedLiveWallpaper] = collect_live_wallpapers(
        theme_dir, cfg, resolve_repo_path, check_quality=not skip_quality_check
    )
    for plw in packaged_live_wallpapers:
        for warn in plw.warnings:
            print(f"WARN [aether_wallpapers/{plw.arcname}]: {warn}")

    # Outer .mtz archive (STORED, icons + wallpaper + optional aether_widgets/ + optional aether_wallpapers/)
    with zipfile.ZipFile(mtz_out, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr("description.xml", desc_bytes)
        z.writestr("icons", icons_buf.getvalue())
        z.writestr("wallpaper/default_wallpaper.jpg", wp_bytes)
        z.writestr("wallpaper/default_lock_wallpaper.jpg", lock_wp_bytes)
        z.writestr("preview/preview_launcher_0.jpg", prev_bytes_out)
        for pw in packaged_widgets:
            z.writestr(f"aether_widgets/{pw.arcname}", pw.data)
        for plw in packaged_live_wallpapers:
            z.writestr(f"aether_wallpapers/{plw.arcname}", plw.data)

    size_mb = mtz_out.stat().st_size / (1024 * 1024)
    widget_suffix = f" | {len(packaged_widgets)} aether widget(s)" if packaged_widgets else ""
    live_suffix = f" | {len(packaged_live_wallpapers)} bundled wallpaper(s)" if packaged_live_wallpapers else ""
    anim_suffix = f" | {fancy_count} animated icon(s)" if fancy_count else ""
    if svg_icon_set is not None:
        icon_summary = (
            f"{len(svg_icon_set.icons)} SVG icons "
            f"({svg_icon_set.base_name}, {svg_icon_set.plate_hex}/{svg_icon_set.glyph_hex}, "
            f"CR {svg_icon_set.contrast_ratio:.2f}:1, filter={filter_mode})"
        )
    else:
        icon_summary = f"{len(icon_paths)} icons"
    print(f"OK: Built {mtz_out} ({size_mb:.2f} MB) | {icon_summary}{anim_suffix}{live_suffix}{widget_suffix}")

    should_export_pack = export_widget_pack or bool(cfg.get("exportWidgetPack", False))
    if should_export_pack and packaged_widgets:
        pack_out = mtz_out.with_name(f"{mtz_out.stem}_widgets.zip")
        write_standalone_widget_pack(packaged_widgets, pack_out)
        print(f"OK: Exported standalone widget pack {pack_out} ({len(packaged_widgets)} item(s))")

    return mtz_out


def verify_mtz(mtz_path: Path, skip_quality_check: bool = False) -> None:
    if not mtz_path.is_file():
        raise FileNotFoundError(f"MTZ not found: {mtz_path}")

    with zipfile.ZipFile(mtz_path, "r") as z:
        names = z.namelist()
        bad = FORBIDDEN_TOP_LEVEL.intersection(names)
        if bad:
            raise AssertionError(f"Forbidden System/Framework modules found: {sorted(bad)}")
        for required in ("description.xml", "icons", "wallpaper/default_wallpaper.jpg", "preview/preview_launcher_0.jpg"):
            if required not in names:
                raise AssertionError(f"Missing top-level entry: {required}")

        try:
            ET.fromstring(z.read("description.xml"))
        except ET.ParseError as exc:
            raise AssertionError(f"Invalid XML in description.xml: {exc}") from exc

        with zipfile.ZipFile(io.BytesIO(z.read("icons")), "r") as iz:
            inames = iz.namelist()
            if "transform_config.xml" not in inames:
                raise AssertionError("Missing transform_config.xml inside icons archive")
            try:
                ET.fromstring(iz.read("transform_config.xml"))
            except ET.ParseError as exc:
                raise AssertionError(f"Invalid XML in transform_config.xml: {exc}") from exc
            for slot in FOLDER_SLOTS:
                if slot not in inames:
                    raise AssertionError(f"Missing folder slot inside icons archive: {slot}")
            app_icons = [n for n in inames if n.startswith("res/drawable-xxhdpi/") and n.endswith(".png")]
            print(f"Verify OK: {mtz_path.name} | {len(names)} top entries | {len(app_icons)} drawable PNGs")
            print("XML OK: description.xml & transform_config.xml valid")
            anim_count = validate_fancy_icons_in_zip(iz)
            if anim_count > 0:
                print(f"Animated Icons OK: {anim_count} package(s)")

        home_wp_bytes = z.read("wallpaper/default_wallpaper.jpg")
        with Image.open(io.BytesIO(home_wp_bytes)) as wp:
            if wp.size != (1220, 2712):
                raise AssertionError(f"Expected 1220x2712 wallpaper, got {wp.size}")
            if not skip_quality_check:
                hrep = check_static_wallpaper_quality(
                    home_wp_bytes, label="wallpaper/default_wallpaper.jpg", is_main_wallpaper=True
                )
                for qw in hrep.warnings:
                    print(f"WARN [wallpaper]: {qw}")
                if not hrep.passed:
                    raise AssertionError("; ".join(hrep.errors))
            if "wallpaper/default_lock_wallpaper.jpg" in names:
                lock_wp_bytes = z.read("wallpaper/default_lock_wallpaper.jpg")
                with Image.open(io.BytesIO(lock_wp_bytes)) as lwp:
                    if lwp.size != (1220, 2712):
                        raise AssertionError(f"Expected 1220x2712 lock wallpaper, got {lwp.size}")
                    if not skip_quality_check and lock_wp_bytes != home_wp_bytes:
                        lrep = check_static_wallpaper_quality(
                            lock_wp_bytes, label="wallpaper/default_lock_wallpaper.jpg", is_main_wallpaper=True
                        )
                        for qw in lrep.warnings:
                            print(f"WARN [lock_wallpaper]: {qw}")
                        if not lrep.passed:
                            raise AssertionError("; ".join(lrep.errors))
                    print(f"Wallpaper OK: home {wp.size} {wp.mode} | lock {lwp.size} {lwp.mode}")
            else:
                print(f"Wallpaper OK: {wp.size} {wp.mode}")

        widget_count, widget_warnings = verify_bundled_widgets_in_mtz(z)
        if widget_count > 0:
            for warn in widget_warnings:
                print(f"WARN [aether_widgets]: {warn}")
            print(f"Aether Widgets OK: {widget_count} item(s) | {len(widget_warnings)} warning(s)")

        live_count, live_warnings = verify_bundled_live_wallpapers_in_mtz(
            z, check_quality=not skip_quality_check
        )
        if live_count > 0:
            for warn in live_warnings:
                print(f"WARN [aether_wallpapers]: {warn}")
            print(f"Bundled Wallpapers OK: {live_count} item(s) | {len(live_warnings)} warning(s)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & verify Xiaomi/HyperOS .mtz packages.")
    parser.add_argument("theme_dir", nargs="?", help="Path to theme folder containing theme.json")
    parser.add_argument("--out", help="Optional output .mtz path")
    parser.add_argument(
        "--export-widget-pack",
        action="store_true",
        help="Also export standalone output/<THEME>_widgets.zip when widgets are present",
    )
    anim_group = parser.add_mutually_exclusive_group()
    anim_group.add_argument(
        "--animate",
        action="store_true",
        help="Force-enable HyperOS fancy_icons app-close animations (default preset: horizon-rise)",
    )
    anim_group.add_argument(
        "--no-animate",
        action="store_true",
        help="Disable HyperOS fancy_icons app-close animations (override default-ON Horizon Rise)",
    )
    parser.add_argument("--verify", help="Verify an existing .mtz file only")
    parser.add_argument(
        "--skip-quality-check",
        action="store_true",
        help="Bypass the pre-MTZ anti-banding / anti-blocking / anti-jitter wallpaper quality gate",
    )
    args = parser.parse_args()

    if args.verify:
        verify_mtz(Path(args.verify), skip_quality_check=args.skip_quality_check)
        return 0

    if not args.theme_dir:
        parser.error("Provide a theme directory (e.g. themes/material-mono) or --verify <file.mtz>")

    out_path = Path(args.out) if args.out else None
    built = build_mtz(
        Path(args.theme_dir),
        out_path=out_path,
        export_widget_pack=args.export_widget_pack,
        animate=args.animate,
        no_animate=args.no_animate,
        skip_quality_check=args.skip_quality_check,
    )
    verify_mtz(built, skip_quality_check=args.skip_quality_check)
    return 0


if __name__ == "__main__":
    sys.exit(main())
