"""Character-specific ARKit-to-GLB morph-target sequence adapter."""
from __future__ import annotations

import json
import math

from .facial import FACIAL_CHANNELS


def build_morph_target_sequence(envelope: dict) -> dict:
    if not isinstance(envelope, dict) or envelope.get("schema") != "storyforge.motion-conditioning" or envelope.get("version") != 1:
        raise ValueError("Unsupported StoryForge motion-conditioning envelope.")
    if envelope.get("channel") != "face" or envelope.get("coordinate_space") != "normalized_blendshape_intensity":
        raise ValueError("Morph-target conditioning requires a normalized facial performance envelope.")
    rig = envelope.get("facial_rig")
    if not isinstance(rig, dict):
        raise ValueError("Character-specific facial rig profile is required.")
    asset_id, asset_version, asset_sha = rig.get("asset_id"), rig.get("asset_version"), rig.get("asset_sha256")
    if not isinstance(asset_id, str) or not asset_id:
        raise ValueError("Facial rig conditioning is missing the pinned character asset ID.")
    if isinstance(asset_version, bool) or not isinstance(asset_version, int) or asset_version < 1:
        raise ValueError("Facial rig conditioning has an invalid character asset version.")
    if not isinstance(asset_sha, str) or len(asset_sha) != 64 or any(c not in "0123456789abcdef" for c in asset_sha.lower()):
        raise ValueError("Facial rig conditioning has an invalid character asset SHA-256.")
    profile = rig.get("profile")
    if not isinstance(profile, dict) or profile.get("schema") != "storyforge.facial-rig-profile" or profile.get("version") != 1:
        raise ValueError("Unsupported character facial rig profile.")
    mappings, scales = profile.get("mappings"), profile.get("scales", {})
    if not isinstance(mappings, dict) or not isinstance(scales, dict):
        raise ValueError("Facial rig mappings and scales must be objects.")
    allowed = set(FACIAL_CHANNELS)
    if set(mappings) - allowed or set(scales) - allowed:
        raise ValueError("Facial rig profile contains an unknown canonical channel.")
    if any(value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 200) for value in mappings.values()):
        raise ValueError("Facial rig morph target names must be non-empty strings or null.")
    targets = [value for value in mappings.values() if value]
    if len(targets) != len(set(targets)):
        raise ValueError("A morph target can only be assigned to one facial channel.")
    for value in scales.values():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or value > 2:
            raise ValueError("Facial rig scales must be finite values between 0 and 2.")
    bindings = {
        channel: (target, max(0.0, min(2.0, float(scales.get(channel, 1.0)))))
        for channel, target in mappings.items() if target
    }
    if not bindings:
        raise ValueError("The character facial rig profile has no mapped morph targets.")
    samples = envelope.get("samples")
    if not isinstance(samples, list) or not samples:
        raise ValueError("The facial envelope must contain at least one sample.")
    previous = -1
    mapped_samples = []
    for sample in samples:
        timestamp = sample.get("timestamp_ms") if isinstance(sample, dict) else None
        if isinstance(timestamp, bool) or not isinstance(timestamp, int) or timestamp < 0 or timestamp <= previous:
            raise ValueError("Facial sample timestamps must be strictly increasing non-negative integers.")
        channels = sample.get("channels")
        if not isinstance(channels, dict):
            raise ValueError("Each facial sample must contain a channels object.")
        if set(channels) - allowed:
            raise ValueError("Facial sample contains an unknown canonical channel.")
        weights = {}
        for channel, (target, scale) in bindings.items():
            value = channels.get(channel, 0.0)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"Facial channel {channel} must be a finite number.")
            weights[target] = max(0.0, min(1.0, float(value) * scale))
        mapped_samples.append({"timestamp_ms": timestamp, "targets": weights})
        previous = timestamp
    offset = envelope.get("offset_ms", 0)
    if isinstance(offset, bool) or not isinstance(offset, int):
        raise ValueError("Facial scene offset must be an integer.")
    return {
        "schema": "storyforge.facial-morph-conditioning",
        "version": 1,
        "composition_id": envelope.get("composition_id"),
        "coordinate_space": "character-glb-morph-target-weights",
        "character_asset": {
            "id": asset_id,
            "version": asset_version,
            "sha256": asset_sha.lower(),
            "rig_signature": rig.get("rig_signature"),
            "facial_rig_profile_revision": rig.get("profile_revision"),
        },
        "offset_ms": offset,
        "duration_ms": envelope.get("duration_ms"),
        "profile_label": profile.get("label") or "",
        "mapped_target_count": len(bindings),
        "samples": mapped_samples,
    }


class StoryForgeFacialMorphTargetSequence:
    """Map recorded facial channels to a character's exact GLB morph-target names."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"conditioning_json": ("STRING", {"multiline": True})}}

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("morph_target_sequence_json",)
    FUNCTION = "generate"
    CATEGORY = "StoryForge/Motion"

    def generate(self, conditioning_json: str):
        try:
            envelope = json.loads(conditioning_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("StoryForge facial morph conditioning must be valid JSON.") from exc
        result = build_morph_target_sequence(envelope)
        return (json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False),)
