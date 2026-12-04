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
    assert result.channels[0].anchors[1].scene_timestamp_ms == 6000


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
