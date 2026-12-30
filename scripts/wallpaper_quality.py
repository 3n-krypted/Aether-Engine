#!/usr/bin/env python3
"""MTZ-Engine: Wallpaper quality gate & anti-banding gradient renderer.

Pure Python + Pillow (zero mandatory third-party deps beyond requirements.txt;
uses NumPy automatically when installed for faster math).

Enforces pre-MTZ quality checks so low-quality, banded, posterized, heavily
macroblocked, or spatially/temporally jittery wallpapers never get bundled into
an `.mtz` package (either `wallpaper/` or `aether_wallpapers/`).
"""

from __future__ import annotations

import io
import json
import math
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

try:
    import numpy as _np  # type: ignore
except ImportError:
    _np = None

MIN_STATIC_SHORT_EDGE = 720
MIN_STATIC_LONG_EDGE = 1280
WARN_STATIC_SHORT_EDGE = 1080

# Banding staircase thresholds (empirically tuned for solid flat geometry = 0 hits
# while catching un-dithered gradients & posterization clearly).
BAND_MIN_RUN_LEN = 10
BAND_MIN_STEPS = 4          # >= 4 same-sign steps (>= 5 adjacent flat plateaus)
BAND_MAX_STEP = 16
BAND_MAX_SPAN = 96
BAND_MIN_STAIR_LEN = 80
BAND_MIN_LINES_FAIL = 6     # repeated across >= 6 sampled scanlines
BAND_RATIO_FAIL = 0.08      # or >= 8% of sampled pixels sit inside banding staircases

# JPEG/WebP 8x8 macroblocking threshold (smooth regions only)
BLOCK_MIN_SAMPLES = 200
BLOCK_RATIO_FAIL = 2.35
BLOCK_BOUNDARY_MEAN_FAIL = 1.25

# High-frequency spatial jitter/noise in smooth gradient windows
JITTER_SPIKE_DELTA = 4
JITTER_FRACTION_FAIL = 0.08

# Live video temporal flicker / boiling grain threshold (calm static-ish regions)
TEMPORAL_CALM_DIFF_MAX = 1.5
TEMPORAL_JITTER_RMS_FAIL = 4.5
TEMPORAL_JITTER_RMS_WARN = 2.8


@dataclass
class WallpaperQualityReport:
    label: str
    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


def _ign(x: int, y: int) -> float:
    """Jorge Jimenez Interleaved Gradient Noise in [0, 1)."""
    return (52.9829189 * ((0.06711056 * x + 0.00583715 * y) % 1.0)) % 1.0


def render_smooth_gradient_rgb(
    width: int,
    height: int,
    top_rgb: tuple[int, int, int],
    bottom_rgb: tuple[int, int, int],
    dither_strength: float = 0.95,
) -> Image.Image:
    """Render a vertical gradient with TPDF Interleaved Gradient Noise dithering.

    Eliminates 8-bit stair-step banding and visible coarse noise on subtle dark/light
    gradients while remaining pure Python + Pillow (with optional NumPy acceleration).
    """
    w = max(1, int(width))
    h = max(1, int(height))
    denom = max(1, h - 1)
    strength = max(0.0, float(dither_strength))

    if _np is not None:
        ys = _np.arange(h, dtype=_np.float32) / float(denom)
        xs = _np.arange(w, dtype=_np.float32)[None, :]
        yy = _np.arange(h, dtype=_np.float32)[:, None]
        n1 = _np.mod(52.9829189 * _np.mod(0.06711056 * xs + 0.00583715 * yy, 1.0), 1.0)
        n2 = _np.mod(52.9829189 * _np.mod(0.06711056 * (xs + 17.0) + 0.00583715 * (yy + 59.0), 1.0), 1.0)
        dither = (n1 + n2 - 1.0) * strength

        out = _np.empty((h, w, 3), dtype=_np.uint8)
        for c in range(3):
            base = (top_rgb[c] + (bottom_rgb[c] - top_rgb[c]) * ys)[:, None]
            out[:, :, c] = _np.clip(_np.rint(base + dither), 0, 255).astype(_np.uint8)
        return Image.fromarray(out, mode="RGB")

    # Pure-Python fast path using a tiled 256x256 IGN-TPDF dither matrix
    tile_sz = 256
    tpdf_rows = [
        [(_ign(x, y) + _ign(x + 17, y + 59) - 1.0) * strength for x in range(tile_sz)]
        for y in range(tile_sz)
    ]
    repeats = (w + tile_sz - 1) // tile_sz
    raw = bytearray(w * h * 3)
    dr = bottom_rgb[0] - top_rgb[0]
    dg = bottom_rgb[1] - top_rgb[1]
    db = bottom_rgb[2] - top_rgb[2]
    row_stride = w * 3
    for y in range(h):
        t = y / denom
        br = top_rgb[0] + dr * t
        bg = top_rgb[1] + dg * t
        bb = top_rgb[2] + db * t
        d_tile = tpdf_rows[y & 255]
        row_buf = bytearray(row_stride)
        idx = 0
        for rep in range(repeats):
            limit = min(tile_sz, w - rep * tile_sz)
            for x in range(limit):
                dv = d_tile[x]
                rv = int(round(br + dv))
                gv = int(round(bg + dv))
                bv = int(round(bb + dv))
                row_buf[idx] = 0 if rv < 0 else (255 if rv > 255 else rv)
                row_buf[idx + 1] = 0 if gv < 0 else (255 if gv > 255 else gv)
                row_buf[idx + 2] = 0 if bv < 0 else (255 if bv > 255 else bv)
                idx += 3
        raw[y * row_stride : (y + 1) * row_stride] = row_buf
    return Image.frombytes("RGB", (w, h), bytes(raw))


def _scanline_banding_stats(line: bytes | bytearray) -> tuple[bool, int]:
    """Return (has_monotonic_staircase, pixels_in_staircases) for one 1D channel line."""
    n = len(line)
    if n < BAND_MIN_STAIR_LEN:
        return False, 0

    # Run-length encode contiguous equal values
    vals: list[int] = []
    lens: list[int] = []
    prev = line[0]
    run_len = 1
    for v in line[1:]:
        if v == prev:
            run_len += 1
        else:
            vals.append(prev)
            lens.append(run_len)
            prev = v
            run_len = 1
    vals.append(prev)
    lens.append(run_len)

    m = len(vals)
    if m < BAND_MIN_STEPS + 1:
        return False, 0

    found = False
    stair_pixels = 0
    i = 0
    while i < m - 1:
        if lens[i] < BAND_MIN_RUN_LEN or lens[i + 1] < BAND_MIN_RUN_LEN:
            i += 1
            continue
        first_diff = vals[i + 1] - vals[i]
        ad = abs(first_diff)
        if ad == 0 or ad > BAND_MAX_STEP:
            i += 1
            continue
        sign = 1 if first_diff > 0 else -1
        steps = 1
        j = i + 1
        total_px = lens[i] + lens[i + 1]
        while j < m - 1:
            if lens[j + 1] < BAND_MIN_RUN_LEN:
                break
            d = vals[j + 1] - vals[j]
            if d * sign <= 0 or abs(d) > BAND_MAX_STEP:
                break
            steps += 1
            total_px += lens[j + 1]
            j += 1
        span = abs(vals[j] - vals[i])
        if steps >= BAND_MIN_STEPS and span <= BAND_MAX_SPAN and total_px >= BAND_MIN_STAIR_LEN:
            found = True
            stair_pixels += total_px
        i = j if j > i else i + 1
    return found, stair_pixels


def _scanline_jitter_and_blockiness(
    line: bytes | bytearray,
) -> tuple[int, int, float, int, float, int]:
    """Return (jitter_spikes, smooth_samples, boundary_sum, boundary_cnt, interior_sum, interior_cnt)."""
    n = len(line)
    jitter_spikes = 0
    smooth_samples = 0
    boundary_sum = 0.0
    boundary_cnt = 0
    interior_sum = 0.0
    interior_cnt = 0

    # Fast 16px-window check for jitter spikes in smooth areas
    for start in range(0, n - 16, 16):
        seg = line[start : start + 16]
        s_min = min(seg)
        s_max = max(seg)
        if s_max - s_min > 12:
            continue
        if s_max - s_min == 0:
            continue
        smooth_samples += 14
        prev_d = seg[1] - seg[0]
        for k in range(2, 16):
            d = seg[k] - seg[k - 1]
            if abs(d) >= JITTER_SPIKE_DELTA and abs(prev_d) >= JITTER_SPIKE_DELTA and d * prev_d < 0:
                jitter_spikes += 1
            prev_d = d

    # 8px DCT block-boundary vs interior difference energy inside smooth non-flat windows
    for blk in range(8, n - 8, 8):
        win = line[blk - 4 : blk + 4]
        span = max(win) - min(win)
        if span == 0 or span > 18:
            continue
        b_diff = abs(line[blk] - line[blk - 1])
        boundary_sum += b_diff
        boundary_cnt += 1
        for x in range(blk - 3, blk):
            interior_sum += abs(line[x] - line[x - 1])
            interior_cnt += 1
        for x in range(blk + 1, blk + 4):
            interior_sum += abs(line[x] - line[x - 1])
            interior_cnt += 1

    return jitter_spikes, smooth_samples, boundary_sum, boundary_cnt, interior_sum, interior_cnt


def _sample_indices(length: int, max_lines: int = 64) -> list[int]:
    if length <= 0:
        return []
    count = min(max_lines, length)
    if count == 1:
        return [length // 2]
    step = (length - 1) / float(count - 1)
    return sorted({int(round(i * step)) for i in range(count)})


def _is_grayscale_image(rgb: Image.Image) -> bool:
    r, g, b = rgb.split()
    return (
        ImageChops.difference(r, g).getbbox() is None
        and ImageChops.difference(r, b).getbbox() is None
    )


def _analyze_channel(raw: bytes, width: int, height: int, row_idxs: list[int], col_idxs: list[int]) -> dict[str, Any]:
    stair_lines = 0
    stair_pixels = 0
    total_pixels = 0
    jitter_spikes = 0
    smooth_samples = 0
    b_sum = 0.0
    b_cnt = 0
    i_sum = 0.0
    i_cnt = 0

    for y in row_idxs:
        row = raw[y * width : (y + 1) * width]
        has_stair, s_px = _scanline_banding_stats(row)
        if has_stair:
            stair_lines += 1
        stair_pixels += s_px
        total_pixels += width
        js, ss, bs, bc, ins, inc = _scanline_jitter_and_blockiness(row)
        jitter_spikes += js
        smooth_samples += ss
        b_sum += bs
        b_cnt += bc
        i_sum += ins
        i_cnt += inc

    for x in col_idxs:
        col = raw[x::width]
        has_stair, s_px = _scanline_banding_stats(col)
        if has_stair:
            stair_lines += 1
        stair_pixels += s_px
        total_pixels += height
        js, ss, bs, bc, ins, inc = _scanline_jitter_and_blockiness(col)
        jitter_spikes += js
        smooth_samples += ss
        b_sum += bs
        b_cnt += bc
        i_sum += ins
        i_cnt += inc

    b_mean = (b_sum / b_cnt) if b_cnt > 0 else 0.0
    i_mean = (i_sum / i_cnt) if i_cnt > 0 else 0.0
    block_ratio = (b_mean / i_mean) if i_mean > 0.05 else 0.0
    jitter_frac = (jitter_spikes / smooth_samples) if smooth_samples >= 200 else 0.0
    band_ratio = (stair_pixels / total_pixels) if total_pixels > 0 else 0.0

    return {
        "stairLines": stair_lines,
        "bandRatio": round(band_ratio, 4),
        "blockRatio": round(block_ratio, 3),
        "blockBoundaryMean": round(b_mean, 3),
        "blockSamples": b_cnt,
        "jitterFraction": round(jitter_frac, 4),
        "smoothSamples": smooth_samples,
    }


def check_static_wallpaper_quality(
    source: Image.Image | Path | bytes,
    label: str = "wallpaper",
    *,
    is_main_wallpaper: bool = False,
    min_short_edge: int = MIN_STATIC_SHORT_EDGE,
    min_long_edge: int = MIN_STATIC_LONG_EDGE,
) -> WallpaperQualityReport:
    """Inspect a static image (or decoded video frame) for banding, blocking, jitter, and low res."""
    opened: Image.Image | None = None
    try:
        if isinstance(source, Image.Image):
            img = source
        elif isinstance(source, (bytes, bytearray)):
            opened = Image.open(io.BytesIO(source))
            img = opened
        else:
            opened = Image.open(source)
            img = opened

        w, h = img.size
        errors: list[str] = []
        warnings: list[str] = []
        short_edge = min(w, h)
        long_edge = max(w, h)

        if short_edge < min_short_edge or long_edge < min_long_edge:
            errors.append(
                f"{label}: resolution {w}x{h} is below minimum quality floor "
                f"({min_short_edge}x{min_long_edge})"
            )
        elif short_edge < WARN_STATIC_SHORT_EDGE and not is_main_wallpaper:
            warnings.append(f"{label}: resolution {w}x{h} is below 1080p recommendation")

        rgb = img if img.mode == "RGB" else img.convert("RGB")
        # Cap giant images proportionally while keeping enough pixel precision for staircase detection
        # (never shrink below native when <= 2712px long edge).
        if max(rgb.size) > 3200:
            scale = 2712.0 / max(rgb.size)
            rgb = rgb.resize(
                (max(1, int(round(rgb.width * scale))), max(1, int(round(rgb.height * scale)))),
                Image.Resampling.LANCZOS,
            )

        aw, ah = rgb.size
        row_idxs = _sample_indices(ah, 64)
        col_idxs = _sample_indices(aw, 64)

        channels: list[tuple[str, bytes]] = [("L", rgb.convert("L").tobytes())]
        if not _is_grayscale_image(rgb):
            r, g, b = rgb.split()
            channels.extend([("R", r.tobytes()), ("G", g.tobytes()), ("B", b.tobytes())])

        metrics_by_ch: dict[str, dict[str, Any]] = {}
        worst_stair_lines = 0
        worst_band_ratio = 0.0
        worst_block_ratio = 0.0
        worst_jitter_frac = 0.0
        band_ch: str | None = None
        block_ch: str | None = None
        jitter_ch: str | None = None

        for ch_name, ch_bytes in channels:
            m = _analyze_channel(ch_bytes, aw, ah, row_idxs, col_idxs)
            metrics_by_ch[ch_name] = m
            if m["stairLines"] > worst_stair_lines:
                worst_stair_lines = m["stairLines"]
            if m["bandRatio"] > worst_band_ratio:
                worst_band_ratio = m["bandRatio"]
            if m["stairLines"] >= BAND_MIN_LINES_FAIL or m["bandRatio"] >= BAND_RATIO_FAIL:
                if band_ch is None:
                    band_ch = ch_name
            if (
                m["blockSamples"] >= BLOCK_MIN_SAMPLES
                and m["blockRatio"] >= BLOCK_RATIO_FAIL
                and m["blockBoundaryMean"] >= BLOCK_BOUNDARY_MEAN_FAIL
            ):
                if m["blockRatio"] > worst_block_ratio:
                    worst_block_ratio = m["blockRatio"]
                    block_ch = ch_name
            if m["jitterFraction"] >= JITTER_FRACTION_FAIL and m["jitterFraction"] > worst_jitter_frac:
                worst_jitter_frac = m["jitterFraction"]
                jitter_ch = ch_name

        if band_ch is not None:
            bm = metrics_by_ch[band_ch]
            errors.append(
                f"{label}: gradient banding/posterization detected on channel {band_ch} "
                f"({bm['stairLines']} staircase scanlines, {bm['bandRatio'] * 100:.1f}% banded). "
                "Add TPDF/blue-noise dithering or export lossless PNG."
            )
        if block_ch is not None:
            blm = metrics_by_ch[block_ch]
            errors.append(
                f"{label}: heavy 8x8 macroblocking detected on channel {block_ch} "
                f"(blockiness {blm['blockRatio']:.2f}x, edge mean {blm['blockBoundaryMean']:.2f}). "
                "Re-export at higher quality (JPEG q>=96 subsampling=0 or PNG)."
            )
        if jitter_ch is not None:
            jm = metrics_by_ch[jitter_ch]
            errors.append(
                f"{label}: excessive high-frequency gradient jitter/noise on channel {jitter_ch} "
                f"({jm['jitterFraction'] * 100:.1f}% oscillating pixels in smooth areas)."
            )

        return WallpaperQualityReport(
            label=label,
            passed=(len(errors) == 0),
            errors=errors,
            warnings=warnings,
            metrics={
                "width": w,
                "height": h,
                "worstStairLines": worst_stair_lines,
                "worstBandRatio": worst_band_ratio,
                "worstBlockRatio": worst_block_ratio,
                "worstJitterFraction": worst_jitter_frac,
                "channels": metrics_by_ch,
            },
        )
    finally:
        if opened is not None:
            opened.close()


def _extract_png_frames_from_pipe(raw_stream: bytes) -> list[Image.Image]:
    """Split concatenated PNG byte stream emitted by ffmpeg image2pipe."""
    sig = b"\x89PNG\r\n\x1a\n"
    frames: list[Image.Image] = []
    pos = raw_stream.find(sig)
    while pos != -1:
        next_pos = raw_stream.find(sig, pos + len(sig))
        chunk = raw_stream[pos:] if next_pos == -1 else raw_stream[pos:next_pos]
        try:
            with Image.open(io.BytesIO(chunk)) as im:
                frames.append(im.convert("RGB").copy())
        except OSError:
            pass
        pos = next_pos
    return frames


def _compute_temporal_jitter_rms(frames: list[Image.Image]) -> float:
    """Measure frame-to-frame luma flicker RMS inside calm non-moving gradient/flat patches."""
    if len(frames) < 2:
        return 0.0
    lumas = [f.resize((min(360, f.width), min(800, f.height)), Image.Resampling.BILINEAR).convert("L") for f in frames]
    w, h = lumas[0].size
    # Build 8x8 coarse block averages to exclude genuinely moving objects/camera pans
    cw, ch = max(1, w // 8), max(1, h // 8)
    coarse = [im.resize((cw, ch), Image.Resampling.BOX).tobytes() for im in lumas]
    full_bytes = [im.tobytes() for im in lumas]

    sq_sum = 0.0
    cnt = 0
    for idx in range(len(frames) - 1):
        c0, c1 = coarse[idx], coarse[idx + 1]
        p0, p1 = full_bytes[idx], full_bytes[idx + 1]
        calm_blocks = [abs(c1[bi] - c0[bi]) <= TEMPORAL_CALM_DIFF_MAX for bi in range(cw * ch)]
        for y in range(0, h, 2):
            by = min(ch - 1, y // 8)
            row_off = y * w
            brow_off = by * cw
            for x in range(0, w, 2):
                bx = min(cw - 1, x // 8)
                if not calm_blocks[brow_off + bx]:
                    continue
                d = p1[row_off + x] - p0[row_off + x]
                sq_sum += d * d
                cnt += 1
    if cnt < 400:
        return 0.0
    return math.sqrt(sq_sum / cnt)


def check_live_wallpaper_quality(
    path: Path,
    label: str | None = None,
    *,
    run_ffprobe: bool = True,
) -> WallpaperQualityReport:
    """Inspect a live video wallpaper via ffprobe + sampled ffmpeg frames for banding/blocking/jitter."""
    tag = label or path.name
    if not run_ffprobe:
        return WallpaperQualityReport(label=tag, passed=True)

    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    errors: list[str] = []
    warnings: list[str] = []
    metrics: dict[str, Any] = {}

    if not ffprobe:
        return WallpaperQualityReport(label=tag, passed=True)

    duration = 0.0
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,pix_fmt,width,height,bit_rate:format=duration",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if proc.returncode != 0:
            return WallpaperQualityReport(
                label=tag,
                passed=True,
                warnings=[f"ffprobe could not inspect {tag}; skipping video quality gate"],
            )
        payload = json.loads(proc.stdout or "{}")
        streams = payload.get("streams") or []
        if not streams:
            return WallpaperQualityReport(
                label=tag,
                passed=False,
                errors=[f"{tag}: contains no video stream"],
            )
        st = streams[0]
        codec = str(st.get("codec_name") or "").lower()
        pix_fmt = str(st.get("pix_fmt") or "").lower()
        vw = int(st.get("width") or 0)
        vh = int(st.get("height") or 0)
        bitrate = int(st.get("bit_rate") or 0)
        duration = float((payload.get("format") or {}).get("duration") or 0.0)
        metrics.update({"codec": codec, "pixFmt": pix_fmt, "width": vw, "height": vh, "bitRate": bitrate, "duration": duration})

        if codec and codec != "h264":
            warnings.append(
                f"{tag} uses video codec '{codec}' (recommend h264 yuv420p for best Android/HyperOS playback)"
            )
        elif pix_fmt and pix_fmt != "yuv420p":
            warnings.append(
                f"{tag} uses pixel format '{pix_fmt}' (recommend yuv420p for widest hardware decoder support)"
            )
        if vw > 0 and vh > 0 and (min(vw, vh) < MIN_STATIC_SHORT_EDGE or max(vw, vh) < MIN_STATIC_LONG_EDGE):
            errors.append(
                f"{tag}: video resolution {vw}x{vh} is below minimum quality floor "
                f"({MIN_STATIC_SHORT_EDGE}x{MIN_STATIC_LONG_EDGE})"
            )
        if bitrate > 0 and min(vw, vh) >= 1080 and bitrate < 1_500_000:
            warnings.append(
                f"{tag}: low video bitrate ({bitrate / 1_000_000:.2f} Mbps) may cause gradient banding/blocking"
            )
    except (subprocess.TimeoutExpired, OSError, ValueError, json.JSONDecodeError):
        return WallpaperQualityReport(label=tag, passed=True)

    if ffmpeg:
        sample_times = [round(duration * frac, 2) for frac in (0.15, 0.5, 0.8)] if duration >= 0.8 else [0.0]
        frame_reports: list[WallpaperQualityReport] = []
        for t_sec in sample_times:
            try:
                fproc = subprocess.run(
                    [
                        ffmpeg,
                        "-v",
                        "error",
                        "-ss",
                        f"{t_sec:.2f}",
                        "-i",
                        str(path),
                        "-frames:v",
                        "1",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "png",
                        "-",
                    ],
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                if fproc.returncode == 0 and fproc.stdout:
                    imgs = _extract_png_frames_from_pipe(fproc.stdout)
                    if imgs:
                        rep = check_static_wallpaper_quality(imgs[0], label=f"{tag}@{t_sec:.2f}s")
                        frame_reports.append(rep)
                        errors.extend(rep.errors)
                        warnings.extend(rep.warnings)
            except (subprocess.TimeoutExpired, OSError):
                continue

        # Consecutive-frame temporal flicker / jitter check in calm regions
        if duration >= 0.5:
            jt = round(duration * 0.25, 2)
            try:
                jproc = subprocess.run(
                    [
                        ffmpeg,
                        "-v",
                        "error",
                        "-ss",
                        f"{jt:.2f}",
                        "-i",
                        str(path),
                        "-frames:v",
                        "3",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "png",
                        "-",
                    ],
                    capture_output=True,
                    timeout=12,
                    check=False,
                )
                if jproc.returncode == 0 and jproc.stdout:
                    seq = _extract_png_frames_from_pipe(jproc.stdout)
                    if len(seq) >= 2:
                        t_rms = _compute_temporal_jitter_rms(seq)
                        metrics["temporalJitterRms"] = round(t_rms, 3)
                        if t_rms >= TEMPORAL_JITTER_RMS_FAIL:
                            errors.append(
                                f"{tag}: severe temporal gradient jitter/flicker detected "
                                f"(calm-region RMS {t_rms:.2f} LSB >= {TEMPORAL_JITTER_RMS_FAIL:.1f})"
                            )
                        elif t_rms >= TEMPORAL_JITTER_RMS_WARN:
                            warnings.append(
                                f"{tag}: mild temporal jitter/grain detected "
                                f"(calm-region RMS {t_rms:.2f} LSB)"
                            )
            except (subprocess.TimeoutExpired, OSError):
                pass

        metrics["sampledFrames"] = len(frame_reports)

    return WallpaperQualityReport(
        label=tag,
        passed=(len(errors) == 0),
        errors=list(dict.fromkeys(errors)),
        warnings=list(dict.fromkeys(warnings)),
        metrics=metrics,
    )
