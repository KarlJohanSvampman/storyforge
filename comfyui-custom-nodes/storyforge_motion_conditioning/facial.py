"""ComfyUI adapter for StoryForge ARKit-style facial performance envelopes.

Produces an animated 2D expression-guide IMAGE batch. A compatible workflow
must explicitly consume this as facial control video; it is not a native
ARKit/morph-target input to Wan TI2V or Wan Fun Control.
"""
from __future__ import annotations

import json
import math
from typing import Any

FACIAL_CHANNELS = (
    "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft",
    "browOuterUpRight", "cheekPuff", "cheekSquintLeft", "cheekSquintRight",
    "eyeBlinkLeft", "eyeBlinkRight", "eyeLookDownLeft", "eyeLookDownRight",
    "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight",
    "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft", "eyeSquintRight",
    "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen",
    "jawRight", "mouthClose", "mouthDimpleLeft", "mouthDimpleRight",
    "mouthFrownLeft", "mouthFrownRight", "mouthFunnel", "mouthLeft",
    "mouthLowerDownLeft", "mouthLowerDownRight", "mouthPressLeft",
    "mouthPressRight", "mouthPucker", "mouthRight", "mouthRollLower",
    "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper",
    "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft",
    "mouthStretchRight", "mouthUpperUpLeft", "mouthUpperUpRight",
    "noseSneerLeft", "noseSneerRight", "tongueOut",
)
MAX_FRAMES = 241
MAX_PIXELS_PER_BATCH = 32_000_000


def _clamp(value: Any) -> float:
    if isinstance(value, bool):
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, number)) if math.isfinite(number) else 0.0


def _sample_channels(sample: dict) -> dict[str, float]:
    channels = sample.get("channels")
    if not isinstance(channels, dict):
        return {}
    return {name: _clamp(value) for name, value in channels.items() if name in FACIAL_CHANNELS}


def _interpolate_face_samples(samples: list[dict], timestamp_ms: float) -> dict[str, float]:
    if timestamp_ms <= samples[0]["timestamp_ms"]:
        return _sample_channels(samples[0])
    if timestamp_ms >= samples[-1]["timestamp_ms"]:
        return _sample_channels(samples[-1])
    for left, right in zip(samples, samples[1:]):
        start, end = left["timestamp_ms"], right["timestamp_ms"]
        if start <= timestamp_ms <= end:
            a, b = _sample_channels(left), _sample_channels(right)
            ratio = (timestamp_ms - start) / max(1, end - start)
            return {name: a.get(name, 0.0) + (b.get(name, 0.0) - a.get(name, 0.0)) * ratio
                    for name in FACIAL_CHANNELS}
    return {}


def _pixel(buf: bytearray, width: int, height: int, x: int, y: int,
           color: tuple[int, int, int], thickness: int = 2) -> None:
    radius = max(0, thickness // 2)
    for oy in range(-radius, radius + 1):
        for ox in range(-radius, radius + 1):
            px, py = x + ox, y + oy
            if 0 <= px < width and 0 <= py < height:
                index = (py * width + px) * 3
                buf[index:index + 3] = bytes(color)


def _line(buf: bytearray, width: int, height: int, a: tuple[int, int],
          b: tuple[int, int], color: tuple[int, int, int], thickness: int = 2) -> None:
    x0, y0 = a
    x1, y1 = b
    dx, sx = abs(x1 - x0), 1 if x0 < x1 else -1
    dy, sy = -abs(y1 - y0), 1 if y0 < y1 else -1
    error = dx + dy
    while True:
        _pixel(buf, width, height, x0, y0, color, thickness)
        if x0 == x1 and y0 == y1:
            break
        twice = 2 * error
        if twice >= dy:
            error += dy
            x0 += sx
        if twice <= dx:
            error += dx
            y0 += sy


def _polyline(buf: bytearray, width: int, height: int, points: list[tuple[int, int]],
              color: tuple[int, int, int], thickness: int = 2) -> None:
    for first, second in zip(points, points[1:]):
        _line(buf, width, height, first, second, color, thickness)


def render_facial_guide(channels: dict[str, float], width: int = 512,
                        height: int = 512) -> bytes:
    """Render a fixed-layout expression guide whose geometry follows ARKit channels."""
    if width < 128 or height < 128 or width > 1024 or height > 1024 or width * height > MAX_PIXELS_PER_BATCH:
        raise ValueError("Facial guide dimensions are outside the supported pixel budget.")
    c = {name: _clamp(channels.get(name, 0.0)) for name in FACIAL_CHANNELS}
    buf = bytearray(width * height * 3)
    sx, sy = width / 512.0, height / 512.0

    def p(x: float, y: float) -> tuple[int, int]:
        return int(round(x * sx)), int(round(y * sy))

    white, feature, accent = (230, 230, 230), (90, 210, 255), (255, 190, 90)
    # Stable face silhouette and nose provide a spatial anchor across frames.
    outline = [p(256 + 150 * math.cos(i * math.pi / 32),
                 260 + 195 * math.sin(i * math.pi / 32)) for i in range(65)]
    _polyline(buf, width, height, outline, white, max(2, width // 180))
    _polyline(buf, width, height, [p(256, 205), p(250, 260), p(256, 285)], white)
    _line(buf, width, height, p(242, 292), p(256, 298), white)
    _line(buf, width, height, p(256, 298), p(270, 292), white)

    # Brows respond independently to inner/outer lift and brow-down channels.
    for side, center_x, down_key, outer_key in (
        ("left", 190, "browDownLeft", "browOuterUpLeft"),
        ("right", 322, "browDownRight", "browOuterUpRight"),
    ):
        inner = c["browInnerUp"] * 20
        down = c[down_key] * 24
        outer = c[outer_key] * 22
        y_inner = 184 - inner + down
        y_outer = 184 - outer + down
        _polyline(buf, width, height,
                  [p(center_x - 42, y_outer), p(center_x - 18, 176 - outer + down),
                   p(center_x + 12, y_inner), p(center_x + 42, 183 - inner + down)],
                  feature, max(3, width // 140))

    # Eyelid aperture, gaze and squint/blink are independently represented.
    for center_x, blink_key, wide_key, squint_key, look_up, look_down, look_in, look_out in (
        (190, "eyeBlinkLeft", "eyeWideLeft", "eyeSquintLeft",
         "eyeLookUpLeft", "eyeLookDownLeft", "eyeLookInLeft", "eyeLookOutLeft"),
        (322, "eyeBlinkRight", "eyeWideRight", "eyeSquintRight",
         "eyeLookUpRight", "eyeLookDownRight", "eyeLookInRight", "eyeLookOutRight"),
    ):
        aperture = max(2.0, 20 * (1 - c[blink_key]) + 8 * c[wide_key] - 8 * c[squint_key])
        gaze_x = (c[look_out] - c[look_in]) * 12
        gaze_y = (c[look_down] - c[look_up]) * 10
        _polyline(buf, width, height,
                  [p(center_x - 48, 232), p(center_x - 24, 232 - aperture),
                   p(center_x, 232 - aperture * 0.75), p(center_x + 24, 232 - aperture),
                   p(center_x + 48, 232)], white, max(2, width // 180))
        _polyline(buf, width, height,
                  [p(center_x - 48, 232), p(center_x - 24, 232 + aperture),
                   p(center_x, 232 + aperture * 0.75), p(center_x + 24, 232 + aperture),
                   p(center_x + 48, 232)], white, max(2, width // 180))
        radius = max(2, int(7 * sy * (1 - c[blink_key])))
        gx, gy = p(center_x + gaze_x, 232 + gaze_y)
        for oy in range(-radius, radius + 1):
            for ox in range(-radius, radius + 1):
                if ox * ox + oy * oy <= radius * radius:
                    _pixel(buf, width, height, gx + ox, gy + oy, accent, 2)

    # Mouth corners lift/fall asymmetrically; jaw opening controls vertical gap.
    smile_l = c["mouthSmileLeft"]
    smile_r = c["mouthSmileRight"]
    frown_l = c["mouthFrownLeft"]
    frown_r = c["mouthFrownRight"]
    stretch = max(c["mouthStretchLeft"], c["mouthStretchRight"])
    pucker = max(c["mouthPucker"], c["mouthFunnel"])
    jaw_open = max(c["jawOpen"], c["mouthLowerDownLeft"], c["mouthLowerDownRight"])
    close = c["mouthClose"]
    half_width = 54 + 28 * stretch - 20 * pucker
    left_y = 354 - 28 * smile_l + 25 * frown_l
    right_y = 354 - 28 * smile_r + 25 * frown_r
    mid_y = 354 + 12 * (smile_l + smile_r - frown_l - frown_r) - 4 * c["mouthShrugUpper"]
    opening = max(1.0, 8 + 62 * jaw_open - 7 * close - 18 * pucker)
    _polyline(buf, width, height,
              [p(256 - half_width, left_y), p(256 - half_width * 0.55, mid_y - opening * 0.25),
               p(256, mid_y), p(256 + half_width * 0.55, mid_y - opening * 0.25),
               p(256 + half_width, right_y)], feature, max(3, width // 140))
    _polyline(buf, width, height,
              [p(256 - half_width, left_y), p(256 - half_width * 0.55, mid_y + opening * 0.5),
               p(256, mid_y + opening), p(256 + half_width * 0.55, mid_y + opening * 0.5),
               p(256 + half_width, right_y)], feature, max(3, width // 140))
    if c["tongueOut"] > 0.05:
        _line(buf, width, height, p(256, mid_y + opening * 0.6),
              p(256, mid_y + opening + 22 * c["tongueOut"]), accent, max(3, width // 100))
    # Cheek puff/squint and nose sneer are visualized as small side markers.
    for center_x, puff, squint, sneer in (
        (125, c["cheekPuff"], c["cheekSquintLeft"], c["noseSneerLeft"]),
        (387, c["cheekPuff"], c["cheekSquintRight"], c["noseSneerRight"]),
    ):
        y = 300 - 16 * squint
        radius = 3 + int(13 * puff + 7 * squint + 5 * sneer)
        _line(buf, width, height, p(center_x - radius, y), p(center_x + radius, y), accent, 3)
    return bytes(buf)


class StoryForgeFacialExpressionSequence:
    """Convert a StoryForge facial performance envelope into an IMAGE batch."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "conditioning_json": ("STRING", {"multiline": True}),
            "width": ("INT", {"default": 512, "min": 128, "max": 1024, "step": 8}),
            "height": ("INT", {"default": 512, "min": 128, "max": 1024, "step": 8}),
            "fps": ("INT", {"default": 24, "min": 1, "max": 60}),
            "scene_start_ms": ("INT", {"default": 0, "min": 0, "max": 86400000}),
            "duration_ms": ("INT", {"default": 0, "min": 0, "max": 10000}),
        }}

    RETURN_TYPES = ("IMAGE", "INT")
    RETURN_NAMES = ("facial_guide_frames", "fps")
    FUNCTION = "generate"
    CATEGORY = "StoryForge/Motion"

    def generate(self, conditioning_json: str, width: int = 512, height: int = 512,
                 fps: int = 24, scene_start_ms: int = 0, duration_ms: int = 0):
        try:
            envelope = json.loads(conditioning_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("StoryForge facial conditioning must be valid JSON.") from exc
        if not isinstance(envelope, dict) or envelope.get("schema") != "storyforge.motion-conditioning" or envelope.get("version") != 1:
            raise ValueError("Unsupported StoryForge motion-conditioning envelope.")
        if envelope.get("channel") != "face" or envelope.get("coordinate_space") != "normalized_blendshape_intensity":
            raise ValueError("The facial node requires a face channel in normalized blendshape intensity.")
        samples = envelope.get("samples")
        if not isinstance(samples, list) or not samples:
            raise ValueError("The facial envelope must contain at least one sample.")
        previous = -1
        for sample in samples:
            timestamp = sample.get("timestamp_ms") if isinstance(sample, dict) else None
            if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp < 0 or timestamp <= previous:
                raise ValueError("Facial sample timestamps must be strictly increasing and non-negative.")
            if not isinstance(sample.get("channels"), dict):
                raise ValueError("Each facial sample must contain a channels object.")
            previous = timestamp
        if width < 128 or height < 128 or width > 1024 or height > 1024 or width * height > MAX_PIXELS_PER_BATCH:
            raise ValueError("Facial guide dimensions exceed the supported pixel budget.")
        if not 1 <= fps <= 60:
            raise ValueError("Facial guide FPS must be between 1 and 60.")
        offset = envelope.get("offset_ms", 0)
        if isinstance(offset, bool) or not isinstance(offset, (int, float)) or not math.isfinite(offset):
            raise ValueError("Facial scene offset must be finite.")
        duration = duration_ms or envelope.get("duration_ms") or int(samples[-1]["timestamp_ms"] + offset - scene_start_ms)
        if not isinstance(duration, (int, float)) or duration <= 0 or duration > 10000:
            raise ValueError("Facial guide duration must be between 1 and 10000 ms.")
        frame_count = max(1, int(math.ceil(duration * fps / 1000)))
        if frame_count > MAX_FRAMES or width * height * frame_count > MAX_PIXELS_PER_BATCH:
            raise ValueError("Facial guide batch exceeds the safe frame/pixel budget.")
        try:
            import numpy as np
            import torch
        except ImportError as exc:
            raise RuntimeError("StoryForgeFacialExpressionSequence requires the NumPy and PyTorch bundled with ComfyUI.") from exc
        frames = []
        for index in range(frame_count):
            scene_time = scene_start_ms + index * 1000.0 / fps
            take_time = scene_time - float(offset)
            channels = _interpolate_face_samples(samples, take_time)
            raw = render_facial_guide(channels, width, height)
            array = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 3)).copy()
            frames.append(torch.from_numpy(array).float().div_(255.0))
        return (torch.stack(frames, dim=0), fps)
