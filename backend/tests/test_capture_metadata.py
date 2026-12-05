import pytest
from pydantic import ValidationError

from app.schemas import CaptureMetadataEnvelope


def payload(**overrides):
    value = {
        "schema_version": 1,
        "clock_id": "scene-run:00000000-0000-0000-0000-000000000001",
        "channels": [{
            "channel": "body",
            "source": "quest-headset",
            "device": {"model": "Quest"},
            "device_capabilities": {
                "tracking_modes": ["inside_out", "hand_tracking"],
                "sensors": ["head", "left_hand", "right_hand"],
                "max_sample_rate_hz": 90,
            },
            "clock_quality": {
                "offset_ms": 1.25,
                "drift_ppm": -2.4,
                "jitter_ms": 0.35,
                "uncertainty_ms": 0.8,
                "rms_residual_ms": 0.22,
                "sample_count": 24,
            },
            "clock_id": "scene-run:00000000-0000-0000-0000-000000000001",
            "anchors": [
                {"source_timestamp_ms": 1000, "scene_timestamp_ms": 5000},
                {"source_timestamp_ms": 2000, "scene_timestamp_ms": 6000},
            ],
            "expected_interval_ms": 20,
            "calibration_snapshot": {"actor_zone": "zone-a"},
        }],
    }
    value.update(overrides)
    return value


def test_capture_metadata_accepts_valid_scene_clock_envelope():
    result = CaptureMetadataEnvelope.model_validate(payload())
    assert result.schema_version == 1
    channel = result.channels[0]
    assert channel.anchors[1].scene_timestamp_ms == 6000
    assert channel.calibration_snapshot == {"actor_zone": "zone-a"}
    assert channel.device_capabilities["tracking_modes"] == ["inside_out", "hand_tracking"]
    assert channel.clock_quality is not None
    assert channel.clock_quality.drift_ppm == -2.4
    assert channel.clock_quality.sample_count == 24


def test_capture_metadata_rejects_non_monotonic_source_anchors():
    value = payload()
    value["channels"][0]["anchors"][1]["source_timestamp_ms"] = 900
    with pytest.raises(ValidationError, match="source anchors must increase strictly"):
        CaptureMetadataEnvelope.model_validate(value)


def test_capture_metadata_rejects_non_monotonic_scene_anchors():
    value = payload()
    value["channels"][0]["anchors"][1]["scene_timestamp_ms"] = 4900
    with pytest.raises(ValidationError, match="scene anchors must increase strictly"):
        CaptureMetadataEnvelope.model_validate(value)


def test_capture_metadata_rejects_duplicate_channels():
    value = payload()
    value["channels"].append({**value["channels"][0]})
    with pytest.raises(ValidationError, match="duplicate channel names"):
        CaptureMetadataEnvelope.model_validate(value)


def test_capture_metadata_rejects_mixed_scene_clocks():
    value = payload()
    value["channels"][0]["clock_id"] = "scene-run:other"
    with pytest.raises(ValidationError, match="All capture channels"):
        CaptureMetadataEnvelope.model_validate(value)


def test_capture_metadata_rejects_invalid_expected_interval():
    value = payload()
    value["channels"][0]["expected_interval_ms"] = 0
    with pytest.raises(ValidationError):
        CaptureMetadataEnvelope.model_validate(value)


def test_capture_metadata_rejects_non_finite_clock_timestamps():
    value = payload()
    value["channels"][0]["anchors"][0]["source_timestamp_ms"] = float("nan")
    with pytest.raises(ValidationError):
        CaptureMetadataEnvelope.model_validate(value)



def test_capture_metadata_rejects_negative_clock_quality_values():
    value = payload()
    value["channels"][0]["clock_quality"] = {"jitter_ms": -0.1}
    with pytest.raises(ValidationError):
        CaptureMetadataEnvelope.model_validate(value)


def test_capture_metadata_rejects_empty_clock_quality_snapshot():
    value = payload()
    value["channels"][0]["clock_quality"] = {}
    with pytest.raises(ValidationError, match="at least one measurement"):
        CaptureMetadataEnvelope.model_validate(value)
