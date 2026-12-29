#!/usr/bin/env python3
"""Aether-Engine: HyperOS / MIUI MAML fancy_icons animated icon generator.

Generates `fancy_icons/<package>/` bundles compatible with HyperOS/MIUI
`back_home_finish` app-close animations (512x512 by default):
  - `manifest.xml`: Multi-channel decoupled MAML <Icon> with optional
    multi-keyframe tracks, FramerateController (0 -> 120 -> 0 fps),
    parameterized BackEaseOut(p) / QuintEaseOut / QuartEaseOut curves,
    BroadcastBinder (`icon_am_style`), and quiet fallback image handling.
  - `1.png`: 512x512 RGBA base plate (also acts as `xfermode="dst_in"` clip mask
    in layered mode, or the full animated icon in single-image mode).
  - `2.png`: 512x512 RGBA transparent glyph layer (layered mode only).
  - `quietImage.png`: 512x512 RGBA static composed fallback image.

The preset JSON schema and all 12 built-in IDs are kept 1:1 with Aether Android
(`feature/themes/.../studio/IconAnimModels.kt`).
"""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from generate_icons import (
    CANVAS_SIZE,
    render_base_png_bytes,
    render_glyph_only_png_bytes,
)

DEFAULT_ANIM_SIZE = CANVAS_SIZE
DEFAULT_ANIM_PRESET_ID = "horizon-rise"
HYPEROS_CLOSE_WINDOW_MS = 720
SETTLE_BUFFER_MS = 40
FC_TAIL_MS = 80
SAFE_FIT_END_MS = HYPEROS_CLOSE_WINDOW_MS - SETTLE_BUFFER_MS
VALID_EASINGS = (
    "BackEaseOut",
    "QuartEaseOut",
    "QuintEaseOut",
    "CubicEaseOut",
    "CubicEaseInOut",
    "Linear",
)
BACK_EASE_PARAM_RE = re.compile(r"^BackEaseOut\((\d+(?:\.\d+)?)\)$")
VALID_TRACK_PROPS = (
    "x",
    "y",
    "scale",
    "rotationZ",
    "rotationX",
    "alpha",
    "baseX",
    "baseY",
    "baseScale",
)
VALID_MOTIONS = (
    "pop_bounce",
    "zoom_settle",
    "spin_settle",
    "slide_in",
    "tilt_drop",
    "flip_3d",
    "gentle_pulse",
    "fade_rise",
)
VALID_DIRECTIONS = (
    "up",
    "down",
    "left",
    "right",
    "bottom-right",
    "bottom-left",
)


def is_valid_easing(easing: str) -> bool:
    if not easing:
        return True
    if easing in VALID_EASINGS:
        return True
    m = BACK_EASE_PARAM_RE.fullmatch(easing.strip())
    if not m:
        return False
    val = float(m.group(1))
    return 0.5 <= val <= 3.5


def normalize_easing(easing: str) -> str:
    """Normalize valid legacy parameterized BackEaseOut(p) to official MAML BackEaseOut."""
    cleaned = easing.strip()
    if not cleaned:
        return ""
    if BACK_EASE_PARAM_RE.fullmatch(cleaned):
        return "BackEaseOut"
    return cleaned


@dataclass(frozen=True)
class IconAnimKeyframe:
    time_ms: int
    value: float
    easing: str = "Linear"

    def validate(self) -> None:
        if not (0 <= self.time_ms <= 3000):
            raise ValueError(f"Keyframe timeMs must be in [0, 3000], got {self.time_ms}")
        if not is_valid_easing(self.easing):
            raise ValueError(f"Invalid keyframe easing '{self.easing}'")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "IconAnimKeyframe":
        kf = cls(
            time_ms=int(data.get("timeMs", data.get("time_ms", 0))),
            value=float(data.get("value", 0.0)),
            easing=str(data.get("easing", "Linear")).strip(),
        )
        kf.validate()
        return kf


@dataclass(frozen=True)
class IconAnimTrack:
    prop: str
    from_val: float = 0.0
    to_val: float = 0.0
    delay_ms: int = 0
    duration_ms: int = 700
    easing: str = "QuintEaseOut"
    frames: tuple[IconAnimKeyframe, ...] = field(default_factory=tuple)

    def effective_frames(self) -> tuple[IconAnimKeyframe, ...]:
        if self.frames:
            return self.frames
        if self.delay_ms > 0:
            return (
                IconAnimKeyframe(0, self.from_val, self.easing),
                IconAnimKeyframe(self.delay_ms, self.from_val, self.easing),
                IconAnimKeyframe(self.delay_ms + self.duration_ms, self.to_val, ""),
            )
        return (
            IconAnimKeyframe(0, self.from_val, self.easing),
            IconAnimKeyframe(self.duration_ms, self.to_val, ""),
        )

    def end_ms(self) -> int:
        if self.frames:
            return max(f.time_ms for f in self.frames)
        return self.delay_ms + self.duration_ms

    def validate(self) -> None:
        if self.prop not in VALID_TRACK_PROPS:
            raise ValueError(f"Unknown track prop '{self.prop}'. Valid: {VALID_TRACK_PROPS}")
        if not is_valid_easing(self.easing):
            raise ValueError(f"Invalid easing '{self.easing}'")
        if not (0 <= self.delay_ms <= 1500):
            raise ValueError(f"Track delayMs must be in [0, 1500], got {self.delay_ms}")
        if not (50 <= self.duration_ms <= 2500):
            raise ValueError(f"Track durationMs must be in [50, 2500], got {self.duration_ms}")
        if self.frames:
            if len(self.frames) < 2:
                raise ValueError(f"Multi-keyframe track '{self.prop}' needs at least 2 frames")
            prev_t = -1
            for kf in self.frames:
                kf.validate()
                if kf.time_ms <= prev_t:
                    raise ValueError(
                        f"Keyframe times for track '{self.prop}' must be strictly increasing ({prev_t} -> {kf.time_ms})"
                    )
                prev_t = kf.time_ms

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "IconAnimTrack":
        raw_frames = data.get("frames") or []
        frames = tuple(IconAnimKeyframe.from_dict(f) for f in raw_frames if isinstance(f, dict))
        t = cls(
            prop=str(data["prop"]).strip(),
            from_val=float(data.get("from", data.get("from_val", frames[0].value if frames else 0.0))),
            to_val=float(data.get("to", data.get("to_val", frames[-1].value if frames else 0.0))),
            delay_ms=int(data.get("delayMs", data.get("delay_ms", 0))),
            duration_ms=int(data.get("durationMs", data.get("duration_ms", 700))),
            easing=str(data.get("easing", "QuintEaseOut")).strip(),
            frames=frames,
        )
        t.validate()
        return t


@dataclass(frozen=True)
class IconAnimPreset:
    id: str
    name: str
    motion: str = "fade_rise"
    duration_ms: int = 700
    delay_ms: int = 20
    easing: str = "QuartEaseOut"
    intensity: float = 1.0
    direction: str = "up"
    base_recoil: bool = True
    scale_factor: float = 1.0
    rotation_deg: float = 0.0
    offset_px: float = 380.0
    tracks: tuple[IconAnimTrack, ...] = field(default_factory=tuple)

    def validate(self) -> None:
        if not self.id or not self.id.strip():
            raise ValueError("Animation preset 'id' must be non-empty")
        if self.motion not in VALID_MOTIONS:
            raise ValueError(f"Unknown motion '{self.motion}'. Valid: {VALID_MOTIONS}")
        if not is_valid_easing(self.easing):
            raise ValueError(f"Unknown easing '{self.easing}'. Valid: {VALID_EASINGS} or BackEaseOut(p)")
        if self.direction not in VALID_DIRECTIONS:
            raise ValueError(f"Unknown direction '{self.direction}'. Valid: {VALID_DIRECTIONS}")
        if not (150 <= self.duration_ms <= 2500):
            raise ValueError(f"durationMs must be in [150, 2500], got {self.duration_ms}")
        if not (0 <= self.delay_ms <= 500):
            raise ValueError(f"delayMs must be in [0, 500], got {self.delay_ms}")
        if not (0.1 <= self.intensity <= 2.5):
            raise ValueError(f"intensity must be in [0.1, 2.5], got {self.intensity}")
        if not (0.2 <= self.scale_factor <= 4.0):
            raise ValueError(f"scaleFactor must be in [0.2, 4.0], got {self.scale_factor}")
        if not (-720.0 <= self.rotation_deg <= 720.0):
            raise ValueError(f"rotationDeg must be in [-720, 720], got {self.rotation_deg}")
        if not (0.0 <= self.offset_px <= 512.0):
            raise ValueError(f"offsetPx must be in [0, 512], got {self.offset_px}")
        for tr in self.tracks:
            tr.validate()

    @classmethod
    def from_dict(cls, data: dict[str, Any], fallback_id: str = "custom") -> "IconAnimPreset":
        pid = str(data.get("id", fallback_id)).strip() or fallback_id
        raw_tracks = data.get("tracks") or []
        tracks = tuple(IconAnimTrack.from_dict(t) for t in raw_tracks if isinstance(t, dict))
        preset = cls(
            id=pid,
            name=str(data.get("name", pid.replace("-", " ").title())),
            motion=str(data.get("motion", "fade_rise")).strip().lower(),
            duration_ms=int(data.get("durationMs", data.get("duration_ms", 700))),
            delay_ms=int(data.get("delayMs", data.get("delay_ms", 20))),
            easing=str(data.get("easing", "QuartEaseOut")).strip(),
            intensity=float(data.get("intensity", 1.0)),
            direction=str(data.get("direction", "up")).strip().lower(),
            base_recoil=bool(data.get("baseRecoil", data.get("base_recoil", True))),
            scale_factor=float(data.get("scaleFactor", data.get("scale_factor", 1.0))),
            rotation_deg=float(data.get("rotationDeg", data.get("rotation_deg", 0.0))),
            offset_px=float(data.get("offsetPx", data.get("offset_px", 380.0))),
            tracks=tracks,
        )
        preset.validate()
        return preset


# 12 presets (all 650ms default to fit HyperOS 4.0's ~722–750ms hero_flight close window),
# synced 1:1 with Aether Android IconAnimModels.kt
BUILTIN_ANIM_PRESETS: dict[str, IconAnimPreset] = {
    # --- 3 Upward Variations ---
    "horizon-rise": IconAnimPreset(
        id="horizon-rise",
        name="Horizon Rise",
        motion="fade_rise",
        duration_ms=650,
        delay_ms=15,
        easing="QuartEaseOut",
        direction="up",
        base_recoil=False,
        scale_factor=1.0,
        offset_px=380.0,
        tracks=(
            IconAnimTrack("y", 380.0, 0.0, 15, 685, "QuartEaseOut"),
            IconAnimTrack("alpha", 60.0, 255.0, 15, 233, "CubicEaseOut"),
        ),
    ),
    "buoyant-float": IconAnimPreset(
        id="buoyant-float",
        name="Buoyant Float",
        motion="fade_rise",
        duration_ms=650,
        delay_ms=0,
        easing="QuartEaseOut",
        direction="up",
        base_recoil=False,
        scale_factor=0.82,
        offset_px=320.0,
        tracks=(
            IconAnimTrack(
                "y",
                from_val=320.0,
                to_val=0.0,
                delay_ms=0,
                duration_ms=700,
                easing="QuartEaseOut",
                frames=(
                    IconAnimKeyframe(0, 320.0, "QuartEaseOut"),
                    IconAnimKeyframe(370, -36.0, "CubicEaseInOut"),
                    IconAnimKeyframe(700, 0.0, ""),
                ),
            ),
            IconAnimTrack(
                "scale",
                from_val=0.82,
                to_val=1.0,
                delay_ms=0,
                duration_ms=700,
                easing="QuartEaseOut",
                frames=(
                    IconAnimKeyframe(0, 0.82, "QuartEaseOut"),
                    IconAnimKeyframe(370, 1.07, "CubicEaseInOut"),
                    IconAnimKeyframe(700, 1.0, ""),
                ),
            ),
            IconAnimTrack("alpha", 40.0, 255.0, 0, 238, "CubicEaseOut"),
        ),
    ),
    "flip-up": IconAnimPreset(
        id="flip-up",
        name="Flip Up",
        motion="flip_3d",
        duration_ms=650,
        delay_ms=14,
        easing="QuintEaseOut",
        direction="up",
        base_recoil=False,
        scale_factor=1.28,
        rotation_deg=85.0,
        offset_px=340.0,
        tracks=(
            IconAnimTrack("y", 340.0, 0.0, 14, 629, "QuartEaseOut"),
            IconAnimTrack("rotationX", 85.0, 0.0, 14, 686, "QuintEaseOut"),
            IconAnimTrack("scale", 1.28, 1.0, 14, 657, "BackEaseOut"),
            IconAnimTrack("alpha", 50.0, 255.0, 14, 200, "CubicEaseOut"),
        ),
    ),
    # --- 3 New Distinct Motions ---
    "deep-bloom": IconAnimPreset(
        id="deep-bloom",
        name="Deep Bloom",
        motion="gentle_pulse",
        duration_ms=650,
        delay_ms=15,
        easing="BackEaseOut",
        direction="up",
        base_recoil=False,
        scale_factor=0.35,
        offset_px=0.0,
        tracks=(
            IconAnimTrack("scale", 0.35, 1.0, 15, 685, "BackEaseOut"),
            IconAnimTrack("alpha", 40.0, 255.0, 15, 219, "CubicEaseOut"),
        ),
    ),
    "slide-swipe": IconAnimPreset(
        id="slide-swipe",
        name="Slide Swipe",
        motion="slide_in",
        duration_ms=650,
        delay_ms=15,
        easing="QuintEaseOut",
        direction="left",
        base_recoil=False,
        scale_factor=1.0,
        offset_px=380.0,
        tracks=(
            IconAnimTrack("x", 380.0, 0.0, 15, 685, "QuintEaseOut"),
            IconAnimTrack("alpha", 90.0, 255.0, 15, 209, "CubicEaseOut"),
        ),
    ),
    "clockwork-step": IconAnimPreset(
        id="clockwork-step",
        name="Clockwork Step",
        motion="spin_settle",
        duration_ms=650,
        delay_ms=13,
        easing="QuartEaseOut",
        direction="up",
        base_recoil=False,
        scale_factor=1.32,
        rotation_deg=-180.0,
        offset_px=0.0,
        tracks=(
            IconAnimTrack(
                "rotationZ",
                from_val=-180.0,
                to_val=0.0,
                delay_ms=13,
                duration_ms=700,
                easing="QuartEaseOut",
                frames=(
                    IconAnimKeyframe(0, -180.0, "Linear"),
                    IconAnimKeyframe(13, -180.0, "QuartEaseOut"),
                    IconAnimKeyframe(296, -45.0, "Linear"),
                    IconAnimKeyframe(363, -45.0, "BackEaseOut"),
                    IconAnimKeyframe(700, 0.0, ""),
                ),
            ),
            IconAnimTrack("scale", 1.32, 1.0, 13, 579, "QuintEaseOut"),
        ),
    ),
    # --- 6 Classics (renamed cleanly, all 650ms default pacing) ---
    "camera-zoom": IconAnimPreset(
        id="camera-zoom",
        name="Camera Zoom",
        motion="zoom_settle",
        duration_ms=650,
        delay_ms=51,
        easing="QuintEaseOut",
        base_recoil=False,
        scale_factor=3.0,
        offset_px=0.0,
        tracks=(
            IconAnimTrack("scale", 3.0, 1.0, 51, 649, "QuintEaseOut"),
        ),
    ),
    "spin-360": IconAnimPreset(
        id="spin-360",
        name="Spin 360",
        motion="spin_settle",
        duration_ms=650,
        delay_ms=19,
        easing="QuintEaseOut",
        base_recoil=False,
        scale_factor=1.4,
        rotation_deg=360.0,
        offset_px=110.0,
        tracks=(
            IconAnimTrack("rotationZ", 360.0, 0.0, 19, 681, "QuintEaseOut"),
            IconAnimTrack("scale", 1.4, 1.0, 19, 542, "BackEaseOut"),
            IconAnimTrack("y", -110.0, 0.0, 19, 492, "BackEaseOut"),
        ),
    ),
    "swing-drop": IconAnimPreset(
        id="swing-drop",
        name="Swing Drop",
        motion="tilt_drop",
        duration_ms=650,
        delay_ms=15,
        easing="BackEaseOut",
        direction="down",
        base_recoil=False,
        scale_factor=1.0,
        rotation_deg=90.0,
        offset_px=380.0,
        tracks=(
            IconAnimTrack("y", -380.0, 0.0, 15, 656, "BackEaseOut"),
            IconAnimTrack("rotationZ", 90.0, 0.0, 15, 685, "BackEaseOut"),
            IconAnimTrack("alpha", 0.0, 255.0, 15, 306, "QuartEaseOut"),
        ),
    ),
    "corner-sweep": IconAnimPreset(
        id="corner-sweep",
        name="Corner Sweep",
        motion="slide_in",
        duration_ms=650,
        delay_ms=14,
        easing="QuartEaseOut",
        direction="bottom-right",
        base_recoil=False,
        scale_factor=1.0,
        offset_px=256.0,
        tracks=(
            IconAnimTrack("x", -256.0, 0.0, 14, 686, "QuartEaseOut"),
            IconAnimTrack("y", 256.0, 0.0, 14, 686, "QuartEaseOut"),
        ),
    ),
    "toss-spin": IconAnimPreset(
        id="toss-spin",
        name="Toss Spin",
        motion="tilt_drop",
        duration_ms=650,
        delay_ms=19,
        easing="QuintEaseOut",
        direction="down",
        base_recoil=False,
        scale_factor=1.95,
        rotation_deg=45.0,
        offset_px=420.0,
        tracks=(
            IconAnimTrack("y", -420.0, 0.0, 19, 458, "QuintEaseOut"),
            IconAnimTrack("scale", 1.95, 1.0, 19, 458, "QuintEaseOut"),
            IconAnimTrack("x", 210.0, 0.0, 229, 433, "BackEaseOut"),
            IconAnimTrack("rotationZ", 45.0, 0.0, 280, 420, "QuintEaseOut"),
        ),
    ),
    "unfold-3d": IconAnimPreset(
        id="unfold-3d",
        name="3D Unfold",
        motion="flip_3d",
        duration_ms=650,
        delay_ms=22,
        easing="QuintEaseOut",
        direction="down",
        base_recoil=False,
        scale_factor=1.6,
        rotation_deg=-90.0,
        offset_px=256.0,
        tracks=(
            IconAnimTrack("scale", 1.6, 1.0, 22, 664, "BackEaseOut"),
            IconAnimTrack("rotationX", -90.0, 0.0, 22, 678, "QuintEaseOut"),
            IconAnimTrack("y", -256.0, 0.0, 22, 635, "QuintEaseOut"),
        ),
    ),
}


def resolve_anim_preset(
    spec: str | dict[str, Any] | None,
    custom_presets: dict[str, IconAnimPreset] | None = None,
) -> IconAnimPreset:
    """Resolve a preset ID string or inline dict override against built-in + custom presets."""
    registry = dict(BUILTIN_ANIM_PRESETS)
    if custom_presets:
        registry.update(custom_presets)

    if spec is None:
        return registry[DEFAULT_ANIM_PRESET_ID]
    if isinstance(spec, str):
        key = spec.strip()
        if key not in registry:
            raise ValueError(f"Unknown icon animation preset '{key}'. Known: {sorted(registry)}")
        return registry[key]
    if isinstance(spec, dict):
        base_id = str(spec.get("basePreset") or spec.get("id") or DEFAULT_ANIM_PRESET_ID)
        if base_id in registry and "motion" not in spec and "tracks" not in spec:
            base = registry[base_id]
            merged = {
                "id": str(spec.get("id", base.id)),
                "name": str(spec.get("name", base.name)),
                "motion": base.motion,
                "durationMs": spec.get("durationMs", base.duration_ms),
                "delayMs": spec.get("delayMs", base.delay_ms),
                "easing": spec.get("easing", base.easing),
                "intensity": spec.get("intensity", base.intensity),
                "direction": spec.get("direction", base.direction),
                "baseRecoil": spec.get("baseRecoil", base.base_recoil),
                "scaleFactor": spec.get("scaleFactor", base.scale_factor),
                "rotationDeg": spec.get("rotationDeg", base.rotation_deg),
                "offsetPx": spec.get("offsetPx", base.offset_px),
                "tracks": [
                    {
                        "prop": t.prop,
                        "from": t.from_val,
                        "to": t.to_val,
                        "delayMs": t.delay_ms,
                        "durationMs": t.duration_ms,
                        "easing": t.easing,
                        "frames": [
                            {"timeMs": f.time_ms, "value": f.value, "easing": f.easing}
                            for f in t.frames
                        ],
                    }
                    for t in base.tracks
                ],
            }
            return IconAnimPreset.from_dict(merged, fallback_id=base.id)
        return IconAnimPreset.from_dict(spec, fallback_id=base_id)
    raise ValueError(f"Unsupported animation preset spec type: {type(spec).__name__}")


def _fmt(val: float) -> str:
    if abs(val - round(val)) < 1e-4:
        return str(int(round(val)))
    return f"{val:.3f}".rstrip("0").rstrip(".")


def _direction_vector(direction: str) -> tuple[float, float]:
    return {
        "up": (0.0, 1.0),
        "down": (0.0, -1.0),
        "left": (1.0, 0.0),
        "right": (-1.0, 0.0),
        "bottom-right": (-1.0, 1.0),
        "bottom-left": (1.0, 1.0),
    }.get(direction, (0.0, 1.0))


def _ease_attr(easing: str) -> str:
    norm = normalize_easing(easing)
    if not norm or norm == "Linear":
        return ""
    return f' easeType="{norm}"'


def _var_anim_frames_xml(name: str, frames: tuple[IconAnimKeyframe, ...]) -> str:
    lines: list[str] = []
    last_idx = len(frames) - 1
    for idx, kf in enumerate(frames):
        is_flat_hold = idx < last_idx and abs(kf.value - frames[idx + 1].value) <= 1e-4
        ea = "" if (idx == last_idx or is_flat_hold) else _ease_attr(kf.easing)
        lines.append(f'      <AniFrame value="{_fmt(kf.value)}" time="{kf.time_ms}"{ea} />')
    joined = "\n".join(lines)
    return (
        f'  <Var name="{name}">\n'
        f'    <VariableAnimation loop="false">\n'
        f'{joined}\n'
        f'    </VariableAnimation>\n'
        f'  </Var>'
    )


def _prop_identity(prop: str) -> float:
    if prop in ("scale", "baseScale"):
        return 1.0
    if prop == "alpha":
        return 255.0
    return 0.0


def _scale_keyframe_val(prop: str, val: float, inten: float, coord_scale: float) -> float:
    ident = _prop_identity(prop)
    out = val if prop == "alpha" else ident + (val - ident) * inten
    if prop in ("x", "y", "baseX", "baseY"):
        out = ident + (out - ident) * coord_scale
    return out


def _append_optional_base_recoil(
    tracks: list[IconAnimTrack],
    preset: IconAnimPreset,
    coord_scale: float,
) -> list[IconAnimTrack]:
    if not preset.base_recoil or any(t.prop.startswith("base") for t in tracks):
        return tracks
    inten = preset.intensity
    delay = min((t.delay_ms for t in tracks if not t.prop.startswith("alpha")), default=preset.delay_ms)
    max_end = max((t.end_ms() for t in tracks), default=preset.duration_ms)
    dur = max(200, max_end - delay)

    y_track = next((t for t in tracks if t.prop == "y"), None)
    x_track = next((t for t in tracks if t.prop == "x"), None)
    scale_track = next((t for t in tracks if t.prop == "scale"), None)

    out = list(tracks)
    if y_track is not None:
        mag = min(18.0 * coord_scale, max(6.0 * coord_scale, abs(y_track.from_val) * 0.05))
        sign = -1.0 if y_track.from_val >= 0.0 else 1.0
        out.append(IconAnimTrack("baseY", sign * mag, 0.0, delay, dur, "BackEaseOut"))
    elif x_track is not None:
        mag = min(18.0 * coord_scale, max(6.0 * coord_scale, abs(x_track.from_val) * 0.05))
        sign = -1.0 if x_track.from_val < 0.0 else 1.0
        out.append(IconAnimTrack("baseX", sign * mag, 0.0, delay, dur, "BackEaseOut"))
    elif scale_track is not None:
        base_scale = max(0.85, 1.0 - 0.05 * inten)
        out.append(IconAnimTrack("baseScale", base_scale, 1.0, delay, dur, "BackEaseOut"))
    return out


def _frames_motion_start_ms(frames: tuple[IconAnimKeyframe, ...]) -> int:
    if not frames:
        return 0
    for idx in range(len(frames) - 1):
        if abs(frames[idx].value - frames[idx + 1].value) > 1e-4:
            return frames[idx].time_ms
    return frames[0].time_ms


def _track_motion_start_ms(track: IconAnimTrack) -> int:
    return _frames_motion_start_ms(track.frames) if track.frames else track.delay_ms


def _preset_to_tracks(preset: IconAnimPreset, coord_scale: float) -> list[IconAnimTrack]:
    inten = preset.intensity
    target_delay = preset.delay_ms
    if preset.tracks:
        nominal_start = min(_track_motion_start_ms(t) for t in preset.tracks)
        nominal_end = max(t.end_ms() for t in preset.tracks)
        dur_ratio = (preset.duration_ms / nominal_end) if nominal_end > 0 else 1.0
        scaled: list[IconAnimTrack] = []
        for t in preset.tracks:
            if t.frames:
                skip = 0
                last_idx = len(t.frames) - 1
                while (
                    skip < last_idx
                    and t.frames[skip].time_ms < nominal_start
                    and abs(t.frames[skip].value - t.frames[skip + 1].value) <= 1e-4
                ):
                    skip += 1
                source_frames = t.frames[skip:] or t.frames
                shifted: list[IconAnimKeyframe] = []
                prev_t = -1
                for kf in source_frames:
                    raw_t = target_delay + int(round((kf.time_ms - nominal_start) * dur_ratio))
                    st = max(prev_t + 1 if prev_t >= 0 else 0, raw_t)
                    prev_t = st
                    shifted.append(
                        IconAnimKeyframe(
                            time_ms=st,
                            value=_scale_keyframe_val(t.prop, kf.value, inten, coord_scale),
                            easing=normalize_easing(kf.easing),
                        )
                    )
                if shifted[0].time_ms > 0:
                    new_frames = (IconAnimKeyframe(0, shifted[0].value, ""), *shifted)
                else:
                    new_frames = tuple(shifted)
                first_motion_t = _frames_motion_start_ms(new_frames)
                scaled.append(
                    IconAnimTrack(
                        prop=t.prop,
                        from_val=new_frames[0].value,
                        to_val=new_frames[-1].value,
                        delay_ms=max(0, first_motion_t),
                        duration_ms=max(50, new_frames[-1].time_ms - first_motion_t),
                        easing=normalize_easing(t.easing),
                        frames=new_frames,
                    )
                )
            else:
                new_delay = max(0, target_delay + int(round((t.delay_ms - nominal_start) * dur_ratio)))
                scaled.append(
                    IconAnimTrack(
                        prop=t.prop,
                        from_val=_scale_keyframe_val(t.prop, t.from_val, inten, coord_scale),
                        to_val=t.to_val,
                        delay_ms=new_delay,
                        duration_ms=max(50, int(round(t.duration_ms * dur_ratio))),
                        easing=normalize_easing(t.easing),
                    )
                )
        return _append_optional_base_recoil(scaled, preset, coord_scale)

    # Legacy single-curve fallback for simple custom presets without explicit tracks
    sx_dir, sy_dir = _direction_vector(preset.direction)
    eff_scale = 1.0 + (preset.scale_factor - 1.0) * inten
    eff_rot = preset.rotation_deg * inten
    eff_off = preset.offset_px * inten * coord_scale
    d = preset.delay_ms
    dur = preset.duration_ms
    ease = normalize_easing(preset.easing)

    out: list[IconAnimTrack] = []
    m = preset.motion
    if m == "pop_bounce":
        out.append(IconAnimTrack("scale", eff_scale, 1.0, d, dur, ease))
        if abs(eff_off) > 1e-4:
            out.append(IconAnimTrack("y", sy_dir * eff_off, 0.0, d, dur, ease))
    elif m == "zoom_settle":
        out.append(IconAnimTrack("scale", eff_scale, 1.0, d, dur, ease))
    elif m == "spin_settle":
        out.append(IconAnimTrack("rotationZ", eff_rot, 0.0, d, dur, ease))
    elif m == "slide_in":
        if abs(sx_dir * eff_off) > 1e-4:
            out.append(IconAnimTrack("x", sx_dir * eff_off, 0.0, d, dur, ease))
        if abs(sy_dir * eff_off) > 1e-4:
            out.append(IconAnimTrack("y", sy_dir * eff_off, 0.0, d, dur, ease))
    elif m == "tilt_drop":
        out.append(IconAnimTrack("scale", eff_scale, 1.0, d, dur, ease))
        out.append(IconAnimTrack("rotationZ", eff_rot, 0.0, d, dur, ease))
        out.append(IconAnimTrack("y", sy_dir * eff_off, 0.0, d, dur, ease))
    elif m == "flip_3d":
        out.append(IconAnimTrack("scale", eff_scale, 1.0, d, dur, ease))
        out.append(IconAnimTrack("rotationX", eff_rot, 0.0, d, dur, ease))
    elif m == "gentle_pulse":
        out.append(IconAnimTrack("scale", eff_scale, 1.0, d, dur, ease))
    elif m == "fade_rise":
        out.append(IconAnimTrack("y", sy_dir * eff_off, 0.0, d, dur, ease))
        out.append(IconAnimTrack("alpha", 40.0, 255.0, d, max(160, dur // 3), "CubicEaseOut"))

    return _append_optional_base_recoil(out, preset, coord_scale)


VAR_NAME_BY_PROP = {
    "x": "amX",
    "y": "amY",
    "scale": "amScale",
    "rotationZ": "amRotZ",
    "rotationX": "amRotX",
    "alpha": "amAlpha",
    "baseX": "amBaseX",
    "baseY": "amBaseY",
    "baseScale": "amBaseScale",
}


def estimated_end_ms(preset: IconAnimPreset) -> int:
    preset.validate()
    tracks = _preset_to_tracks(preset, 1.0)
    if not tracks:
        return preset.delay_ms + preset.duration_ms
    return max(t.effective_frames()[-1].time_ms for t in tracks)


def render_maml_manifest(
    preset: IconAnimPreset,
    *,
    layered: bool = True,
    canvas_size: int = DEFAULT_ANIM_SIZE,
) -> bytes:
    """Render a HyperOS/MIUI MAML fancy_icons manifest.xml for the given preset."""
    preset.validate()
    if canvas_size <= 0:
        raise ValueError(f"canvas_size must be positive, got {canvas_size}")

    half = canvas_size * 0.5
    half_s = _fmt(half)
    size_s = str(canvas_size)
    coord_scale = canvas_size / 512.0

    tracks = _preset_to_tracks(preset, coord_scale)
    if not layered or not preset.base_recoil:
        tracks = [t for t in tracks if not t.prop.startswith("base")]

    active_props: set[str] = set()
    vars_to_play: list[str] = []
    var_blocks: list[str] = []
    max_end = 200
    min_delay = 9999

    for t in tracks:
        ident = _prop_identity(t.prop)
        eff_frames = t.effective_frames()
        # Keep multi-keyframe return-to-rest tracks (e.g. baseY 0 -> -14 -> 0).
        if all(abs(kf.value - ident) <= 1e-4 for kf in eff_frames):
            continue
        vn = VAR_NAME_BY_PROP[t.prop]
        end_ms = eff_frames[-1].time_ms
        max_end = max(max_end, end_ms)
        min_delay = min(min_delay, _frames_motion_start_ms(eff_frames))
        var_blocks.append(_var_anim_frames_xml(vn, eff_frames))
        vars_to_play.append(vn)
        active_props.add(t.prop)

    if min_delay == 9999:
        min_delay = preset.delay_ms
    # +40ms settle buffer (~5 frames @ 120Hz) fits inside HyperOS 4.0's ~722–750ms close overlay.
    icon_ani_end = max_end + SETTLE_BUFFER_MS
    fc_end = max_end + FC_TAIL_MS

    img_attrs: list[str] = []
    if "scale" in active_props:
        img_attrs.append('scale="#amScale"')
    if "rotationZ" in active_props:
        img_attrs.append('rotationZ="#amRotZ"')
    if "rotationX" in active_props:
        img_attrs.append('rotationX="#amRotX"')
    if "alpha" in active_props:
        img_attrs.append('alpha="#amAlpha"')

    base_attrs: list[str] = []
    if "baseScale" in active_props:
        base_attrs.append(f'scale="#amBaseScale" centerX="{half_s}" centerY="{half_s}"')

    x_expr = f"{half_s}+#amX" if "x" in active_props else half_s
    y_expr = f"{half_s}+#amY" if "y" in active_props else half_s
    bx_expr = f"{half_s}+#amBaseX" if "baseX" in active_props else half_s
    by_expr = f"{half_s}+#amBaseY" if "baseY" in active_props else half_s
    extra_attr_str = (" " + " ".join(img_attrs)) if img_attrs else ""
    base_attr_str = (" " + " ".join(base_attrs)) if base_attrs else ""

    reset_cmds = "\n".join(
        f'      <AnimationCommand target="{vn}" command="play(0,0)" />'
        for vn in ["iconAni", *vars_to_play]
    )
    play_cmds = "\n".join(
        f'      <Command value="play" target="{vn}.animation" />'
        for vn in vars_to_play
    )
    vars_xml = "\n".join(var_blocks)

    icon_ani_frames = (
        f'      <AniFrame value="0" time="0" />\n'
        f'      <AniFrame value="0" time="{min_delay}" easeType="QuartEaseOut" />\n'
        f'      <AniFrame value="1" time="{icon_ani_end}" />'
        if min_delay > 0
        else (
            f'      <AniFrame value="0" time="0" easeType="QuartEaseOut" />\n'
            f'      <AniFrame value="1" time="{icon_ani_end}" />'
        )
    )

    if layered:
        group_body = (
            f'    <Image x="{bx_expr}" y="{by_expr}" w="{size_s}" h="{size_s}" '
            f'align="center" alignV="center"{base_attr_str} src="1.png" />\n'
            f'    <Group name="icon" clip="true" w="{size_s}" h="{size_s}" layered="true">\n'
            f'      <Image x="{x_expr}" y="{y_expr}" w="{size_s}" h="{size_s}" '
            f'centerX="{half_s}" centerY="{half_s}" align="center" alignV="center"'
            f'{extra_attr_str} src="2.png" />\n'
            f'      <Image x="{half_s}" y="{half_s}" w="{size_s}" h="{size_s}" '
            f'align="center" alignV="center" src="1.png" xfermode="dst_in" />\n'
            f'    </Group>'
        )
    else:
        group_body = (
            f'    <Image x="{x_expr}" y="{y_expr}" w="{size_s}" h="{size_s}" '
            f'centerX="{half_s}" centerY="{half_s}" align="center" alignV="center"'
            f'{extra_attr_str} src="1.png" />'
        )

    xml_str = (
        f'<?xml version="1.0" encoding="utf-8"?>\n'
        f'<Icon version="1" frameRate="120" width="{size_s}" height="{size_s}" '
        f'resDensity="480" scaleByDensity="false">\n'
        f'  <VariableBinders>\n'
        f'    <BroadcastBinder action="initialization">\n'
        f'      <Variable name="icon_am_style" type="number" extra="icon_am_style2" />\n'
        f'    </BroadcastBinder>\n'
        f'  </VariableBinders>\n'
        f'  <ExternalCommands>\n'
        f'    <Trigger action="init,present,back_home_cancel">\n'
        f'      <VariableCommand name="useQuietImage" expression="1" />\n'
        f'{reset_cmds}\n'
        f'    </Trigger>\n'
        f'    <Trigger action="back_home_start">\n'
        f'      <VariableCommand name="useQuietImage" expression="0" />\n'
        f'    </Trigger>\n'
        f'    <Trigger action="back_home_finish">\n'
        f'      <VariableCommand name="useQuietImage" expression="0" />\n'
        f'{play_cmds}\n'
        f'      <AnimationCommand target="iconAni" command="play" />\n'
        f'      <Command target="fc.animation" value="play" />\n'
        f'    </Trigger>\n'
        f'    <Trigger action="pause">\n'
        f'      <AnimationCommand target="iconAni" command="play(0,0)" />\n'
        f'      <VariableCommand name="useQuietImage" expression="1" />\n'
        f'    </Trigger>\n'
        f'  </ExternalCommands>\n'
        f'  <FramerateController name="fc" loop="false" initPause="true">\n'
        f'    <ControlPoint time="0" frameRate="0" />\n'
        f'    <ControlPoint time="1" frameRate="120" />\n'
        f'    <ControlPoint time="{fc_end}" frameRate="120" />\n'
        f'    <ControlPoint time="{fc_end + 1}" frameRate="0" />\n'
        f'  </FramerateController>\n'
        f'{vars_xml}\n'
        f'  <Var name="iconAni">\n'
        f'    <VariableAnimation name="iconAnimation" initPause="true" loop="false">\n'
        f'{icon_ani_frames}\n'
        f'      <Triggers>\n'
        f'        <Trigger action="end" condition="#iconAnimation.current_frame==-1">\n'
        f'          <VariableCommand name="useQuietImage" expression="1" />\n'
        f'        </Trigger>\n'
        f'      </Triggers>\n'
        f'    </VariableAnimation>\n'
        f'  </Var>\n'
        f'  <Group visibility="#icon_am_style{{2">\n'
        f'{group_body}\n'
        f'  </Group>\n'
        f'  <Group visibility="#icon_am_style==2">\n'
        f'    <Image x="{half_s}" y="{half_s}" w="{size_s}" h="{size_s}" '
        f'align="center" alignV="center" src="quietImage.png" />\n'
        f'  </Group>\n'
        f'</Icon>\n'
    )
    xml_bytes = xml_str.encode("utf-8")
    ET.fromstring(xml_bytes)
    return xml_bytes


def parse_anim_config(
    cfg: dict[str, Any],
    force_enable: bool = False,
    force_disable: bool = False,
) -> tuple[bool, dict[str, Any]]:
    if force_disable:
        return False, {}
    raw = cfg.get("iconAnimation")
    if raw is None:
        return True, {}
    if isinstance(raw, bool):
        return (raw or force_enable), {}
    if isinstance(raw, dict):
        enabled = bool(raw.get("enabled", True)) or force_enable
        return enabled, raw
    return True, {}


def _load_custom_presets(anim_cfg: dict[str, Any]) -> dict[str, IconAnimPreset]:
    out: dict[str, IconAnimPreset] = {}
    raw_presets = anim_cfg.get("presets") or {}
    if isinstance(raw_presets, dict):
        for key, spec in raw_presets.items():
            if isinstance(spec, dict):
                out[key] = IconAnimPreset.from_dict({**spec, "id": spec.get("id", key)}, fallback_id=key)
    return out


def _png_ihdr_size(png_bytes: bytes) -> tuple[int, int] | None:
    if len(png_bytes) >= 24 and png_bytes[:8] == b"\x89PNG\r\n\x1a\n" and png_bytes[12:16] == b"IHDR":
        return (
            int.from_bytes(png_bytes[16:20], "big"),
            int.from_bytes(png_bytes[20:24], "big"),
        )
    return None


def _resize_png_bytes(png_bytes: bytes, size: int) -> bytes:
    if _png_ihdr_size(png_bytes) == (size, size):
        return png_bytes
    with Image.open(io.BytesIO(png_bytes)) as im:
        if im.size == (size, size):
            return png_bytes
        rgba = im if im.mode == "RGBA" else im.convert("RGBA")
        resized = rgba.resize((size, size), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def generate_fancy_icons_svg_in_memory(
    anim_cfg: dict[str, Any],
    *,
    base_svg_text: str,
    glyph_paths: list[Path],
    plate_hex: str,
    glyph_hex: str,
    glyph_scale: float = 1.0,
    quiet_icons_by_stem: dict[str, bytes] | None = None,
    base_png_bytes: bytes | None = None,
    glyph_texts_by_stem: dict[str, str] | None = None,
) -> tuple[list[tuple[str, bytes]], int]:
    """Generate layered fancy_icons/<pkg>/* entries for SVG icon packs."""
    size = int(anim_cfg.get("size", DEFAULT_ANIM_SIZE))
    custom_presets = _load_custom_presets(anim_cfg)
    default_preset = resolve_anim_preset(anim_cfg.get("defaultPreset"), custom_presets)
    overrides = anim_cfg.get("overrides") or {}
    exclude = {str(x).strip() for x in (anim_cfg.get("exclude") or [])}

    if base_png_bytes is not None and _png_ihdr_size(base_png_bytes) == (size, size):
        base_png = base_png_bytes
    else:
        base_png = render_base_png_bytes(base_svg_text, plate_hex, size=size, label="fancy_base")

    decoded_base_im: Image.Image | None = None
    manifest_cache: dict[IconAnimPreset, bytes] = {}
    entries: list[tuple[str, bytes]] = []
    pkg_count = 0

    for gp in glyph_paths:
        pkg = gp.stem
        if pkg in exclude:
            continue
        spec = overrides.get(pkg)
        preset = resolve_anim_preset(spec, custom_presets) if spec is not None else default_preset
        if preset not in manifest_cache:
            manifest_cache[preset] = render_maml_manifest(preset, layered=True, canvas_size=size)

        glyph_txt = (
            glyph_texts_by_stem[pkg]
            if (glyph_texts_by_stem is not None and pkg in glyph_texts_by_stem)
            else gp.read_text(encoding="utf-8")
        )
        glyph_png = render_glyph_only_png_bytes(
            glyph_txt,
            glyph_hex=glyph_hex,
            glyph_scale=glyph_scale,
            size=size,
        )

        quiet_raw = (quiet_icons_by_stem or {}).get(pkg)
        if quiet_raw is not None:
            quiet_png = _resize_png_bytes(quiet_raw, size)
        else:
            if decoded_base_im is None:
                with Image.open(io.BytesIO(base_png)) as b_im:
                    decoded_base_im = b_im.convert("RGBA")
            with Image.open(io.BytesIO(glyph_png)) as g_im:
                comp = decoded_base_im.copy()
                comp.alpha_composite(g_im if g_im.mode == "RGBA" else g_im.convert("RGBA"))
                buf = io.BytesIO()
                comp.save(buf, format="PNG", optimize=True)
                quiet_png = buf.getvalue()

        prefix = f"fancy_icons/{pkg}"
        entries.append((f"{prefix}/manifest.xml", manifest_cache[preset]))
        entries.append((f"{prefix}/1.png", base_png))
        entries.append((f"{prefix}/2.png", glyph_png))
        entries.append((f"{prefix}/quietImage.png", quiet_png))
        pkg_count += 1

    return entries, pkg_count


def generate_fancy_icons_single_in_memory(
    anim_cfg: dict[str, Any],
    icon_paths: list[Path],
) -> tuple[list[tuple[str, bytes]], int]:
    """Generate single-image fancy_icons/<pkg>/* entries for legacy raster icon packs."""
    size = int(anim_cfg.get("size", DEFAULT_ANIM_SIZE))
    custom_presets = _load_custom_presets(anim_cfg)
    default_preset = resolve_anim_preset(anim_cfg.get("defaultPreset"), custom_presets)
    overrides = anim_cfg.get("overrides") or {}
    exclude = {str(x).strip() for x in (anim_cfg.get("exclude") or [])}

    manifest_cache: dict[IconAnimPreset, bytes] = {}
    entries: list[tuple[str, bytes]] = []
    pkg_count = 0

    for pf in icon_paths:
        pkg = pf.stem
        if pkg in exclude or pkg.startswith(("icon_", "folder_bg_")):
            continue
        spec = overrides.get(pkg)
        preset = resolve_anim_preset(spec, custom_presets) if spec is not None else default_preset
        if preset not in manifest_cache:
            manifest_cache[preset] = render_maml_manifest(preset, layered=False, canvas_size=size)

        png_bytes = _resize_png_bytes(pf.read_bytes(), size)
        prefix = f"fancy_icons/{pkg}"
        entries.append((f"{prefix}/manifest.xml", manifest_cache[preset]))
        entries.append((f"{prefix}/1.png", png_bytes))
        entries.append((f"{prefix}/quietImage.png", png_bytes))
        pkg_count += 1

    return entries, pkg_count


def validate_fancy_icons_in_zip(iz: Any) -> int:
    """Validate every fancy_icons/<pkg>/manifest.xml inside an open icons ZipFile."""
    inames = set(iz.namelist())
    manifests = sorted(n for n in inames if n.startswith("fancy_icons/") and n.endswith("/manifest.xml"))
    parsed_cache: dict[bytes, tuple[tuple[str, ...], bool]] = {}
    for mpath in manifests:
        folder = mpath.rsplit("/", 1)[0]
        raw = iz.read(mpath)
        cached = parsed_cache.get(raw)
        if cached is None:
            root = ET.fromstring(raw)
            if root.tag != "Icon":
                raise AssertionError(f"Expected <Icon> root in {mpath}, got <{root.tag}>")
            img_srcs = tuple(src for elem in root.iter("Image") if (src := elem.attrib.get("src")))
            has_datetime = any(e.tag == "DateTime" for e in root.iter())
            cached = (img_srcs, has_datetime)
            parsed_cache[raw] = cached
        img_srcs, has_datetime = cached
        for src in img_srcs:
            expected = f"{folder}/{src}"
            if expected not in inames:
                raise AssertionError(f"Missing image '{src}' referenced by {mpath}")
        if f"{folder}/quietImage.png" not in inames and f"{folder}/bbg.png" not in inames:
            if not has_datetime:
                raise AssertionError(f"Missing quietImage.png in {folder}")
    return len(manifests)
