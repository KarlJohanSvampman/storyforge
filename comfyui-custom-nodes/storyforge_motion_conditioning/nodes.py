"""ComfyUI nodes for converting StoryForge canonical body captures to pose frames.

The generated IMAGE batch is intended for Wan 2.2 Fun Control's pose-control
video input. It is not a generic Wan TI2V conditioning input.
"""
from __future__ import annotations

import json
import math
from typing import Any

BONES = (
    ("left_shoulder", "right_shoulder", (255, 128, 0)),
    ("left_shoulder", "left_elbow", (255, 64, 64)),
    ("left_elbow", "left_wrist", (255, 64, 64)),
    ("right_shoulder", "right_elbow", (64, 128, 255)),
    ("right_elbow", "right_wrist", (64, 128, 255)),
    ("left_shoulder", "chest", (255, 192, 64)),
    ("right_shoulder", "chest", (64, 192, 255)),
    ("chest", "spine", (192, 192, 64)),
    ("spine", "pelvis", (192, 192, 64)),
    ("pelvis", "left_hip", (255, 96, 160)),
    ("left_hip", "left_knee", (255, 96, 160)),
    ("left_knee", "left_ankle", (255, 96, 160)),
    ("pelvis", "right_hip", (96, 192, 255)),
    ("right_hip", "right_knee", (96, 192, 255)),
    ("right_knee", "right_ankle", (96, 192, 255)),
    ("chest", "neck", (192, 224, 96)),
    ("neck", "head", (192, 224, 96)),
)
JOINTS = tuple(dict.fromkeys(name for a, b, _ in BONES for name in (a, b)))
MAX_PIXELS_PER_BATCH = 32_000_000
MAX_FRAMES = 241


def _finite_point(value: Any) -> tuple[float, float, float] | None:
    if not isinstance(value, dict):
        return None
    try:
        point = (float(value["x"]), float(value["y"]), float(value["z"]))
    except (KeyError, TypeError, ValueError):
        return None
    return point if all(math.isfinite(v) for v in point) else None


def _sample_joints(sample: dict) -> dict[str, tuple[float, float, float]]:
    skeleton = sample.get("skeleton")
    joints = skeleton.get("joints") if isinstance(skeleton, dict) else None
    if not isinstance(joints, dict):
        return {}
    return {name: point for name, value in joints.items()
            if name in JOINTS and (point := _finite_point(value)) is not None}


def _interpolate_samples(samples: list[dict], take_time_ms: float) -> dict[str, tuple[float, float, float]]:
    if take_time_ms <= samples[0]["timestamp_ms"]:
        return _sample_joints(samples[0])
    if take_time_ms >= samples[-1]["timestamp_ms"]:
        return _sample_joints(samples[-1])
    for left, right in zip(samples, samples[1:]):
        start, end = left["timestamp_ms"], right["timestamp_ms"]
        if start <= take_time_ms <= end:
            a, b = _sample_joints(left), _sample_joints(right)
            ratio = (take_time_ms - start) / max(1, end - start)
            return {name: tuple(a[name][i] + (b[name][i] - a[name][i]) * ratio for i in range(3))
                    for name in a.keys() & b.keys()}
    return {}


def _put_pixel(buffer: bytearray, width: int, height: int, x: int, y: int,
               color: tuple[int, int, int]) -> None:
    if 0 <= x < width and 0 <= y < height:
        offset = (y * width + x) * 3
        buffer[offset:offset + 3] = bytes(color)


def _draw_line(buffer: bytearray, width: int, height: int, a: tuple[int, int],
               b: tuple[int, int], color: tuple[int, int, int]) -> None:
    x0, y0 = a
    x1, y1 = b
    dx, sx = abs(x1 - x0), 1 if x0 < x1 else -1
    dy, sy = -abs(y1 - y0), 1 if y0 < y1 else -1
    error = dx + dy
    while True:
        for oy in (-1, 0, 1):
            for ox in (-1, 0, 1):
                _put_pixel(buffer, width, height, x0 + ox, y0 + oy, color)
        if x0 == x1 and y0 == y1:
            break
        twice = 2 * error
        if twice >= dy:
            error += dy
            x0 += sx
        if twice <= dx:
            error += dx
            y0 += sy


def render_pose_frame(joints: dict[str, tuple[float, float, float]],
                      width: int, height: int) -> bytes:
    """Render a deterministic front-view pose map from actor-local metre joints."""
    if width < 64 or height < 64 or width * height > MAX_PIXELS_PER_BATCH:
        raise ValueError("Pose frame dimensions are outside the supported pixel budget.")
    frame = bytearray(width * height * 3)

    def project(point: tuple[float, float, float]) -> tuple[int, int]:
        x = int(round((point[0] / 2.4 + 0.5) * (width - 1)))
        y = int(round((1.0 - point[1] / 2.2) * (height - 1)))
        return x, y

    for start, end, color in BONES:
        if start in joints and end in joints:
            _draw_line(frame, width, height, project(joints[start]), project(joints[end]), color)
    for name, point in joints.items():
        x, y = project(point)
        color = (255, 255, 255) if name == "head" else (240, 240, 240)
        radius = max(3, min(7, width // 100))
        for oy in range(-radius, radius + 1):
            for ox in range(-radius, radius + 1):
                if ox * ox + oy * oy <= radius * radius:
                    _put_pixel(frame, width, height, x + ox, y + oy, color)
    return bytes(frame)


class StoryForgeBodyPoseSequence:
    """Turn a StoryForge motion-conditioning JSON envelope into an IMAGE batch."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "conditioning_json": ("STRING", {"multiline": True}),
            "width": ("INT", {"default": 480, "min": 64, "max": 1024, "step": 8}),
            "height": ("INT", {"default": 272, "min": 64, "max": 1024, "step": 8}),
            "fps": ("INT", {"default": 24, "min": 1, "max": 60}),
            "scene_start_ms": ("INT", {"default": 0, "min": 0, "max": 86400000}),
            "duration_ms": ("INT", {"default": 0, "min": 0, "max": 10000}),
        }}

    RETURN_TYPES = ("IMAGE", "INT")
    RETURN_NAMES = ("pose_frames", "fps")
    FUNCTION = "generate"
    CATEGORY = "StoryForge/Motion"

    def generate(self, conditioning_json: str, width: int = 480, height: int = 272,
                 fps: int = 24, scene_start_ms: int = 0, duration_ms: int = 0):
        try:
            envelope = json.loads(conditioning_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("StoryForge body conditioning must be valid JSON.") from exc
        if not isinstance(envelope, dict) or envelope.get("schema") != "storyforge.motion-conditioning" or envelope.get("version") != 1:
            raise ValueError("Unsupported StoryForge motion-conditioning envelope.")
        if envelope.get("channel") != "body" or envelope.get("coordinate_space") != "actor-local-meters":
            raise ValueError("The pose node requires a body channel in actor-local metres.")
        samples = envelope.get("samples")
        if not isinstance(samples, list) or not samples:
            raise ValueError("The body envelope must contain at least one sample.")
        previous = -1
        for sample in samples:
            timestamp = sample.get("timestamp_ms") if isinstance(sample, dict) else None
            if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp < 0 or timestamp <= previous:
                raise ValueError("Body sample timestamps must be strictly increasing and non-negative.")
            previous = timestamp
        if width < 64 or height < 64 or width > 1024 or height > 1024 or width * height > MAX_PIXELS_PER_BATCH:
            raise ValueError("Pose output dimensions exceed the supported pixel budget.")
        if not 1 <= fps <= 60:
            raise ValueError("Pose output FPS must be between 1 and 60.")
        offset = envelope.get("offset_ms", 0)
        if isinstance(offset, bool) or not isinstance(offset, (int, float)) or not math.isfinite(offset):
            raise ValueError("Body scene offset must be finite.")
        duration = duration_ms or envelope.get("duration_ms") or int(samples[-1]["timestamp_ms"] + offset - scene_start_ms)
        if not isinstance(duration, (int, float)) or duration <= 0 or duration > 10000:
            raise ValueError("Pose output duration must be between 1 and 10000 ms.")
        frame_count = max(1, int(math.ceil(duration * fps / 1000)))
        if frame_count > MAX_FRAMES or width * height * frame_count > MAX_PIXELS_PER_BATCH:
            raise ValueError("Pose batch exceeds the safe frame/pixel budget; shorten the shot or lower its resolution.")
        try:
            import numpy as np
            import torch
        except ImportError as exc:
            raise RuntimeError("StoryForgeBodyPoseSequence requires the NumPy and PyTorch bundled with ComfyUI.") from exc

        frames = []
        for index in range(frame_count):
            scene_time = scene_start_ms + index * 1000.0 / fps
            take_time = scene_time - float(offset)
            joints = _interpolate_samples(samples, take_time)
            raw = render_pose_frame(joints, width, height)
            array = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 3)).copy()
            frames.append(torch.from_numpy(array).float().div_(255.0))
        return (torch.stack(frames, dim=0), fps)


NODE_CLASS_MAPPINGS = {"StoryForgeBodyPoseSequence": StoryForgeBodyPoseSequence}
NODE_DISPLAY_NAME_MAPPINGS = {"StoryForgeBodyPoseSequence": "StoryForge Body Pose Sequence"}
