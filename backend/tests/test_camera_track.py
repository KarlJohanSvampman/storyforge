import pytest
from pydantic import ValidationError

from app.schemas import PerformanceEventCreate


def payload():
    return {
        "sequence_number": 0,
        "timestamp_ms": 120,
        "event_type": "camera",
        "payload": {
            "track_version": 1,
            "keyframe": True,
            "position": [1.0, 2.0, 4.0],
            "target": [0.0, 1.0, 0.0],
            "rotation_euler": [0.0, 0.0, 0.0],
            "fov_degrees": 44.0,
            "focus_distance_m": 4.12,
            "focal_length_mm": 29.8,
        },
    }


def test_camera_track_keyframe_schema_accepts_complete_sample():
    event = PerformanceEventCreate.model_validate(payload())
    assert event.payload["track_version"] == 1
    assert event.payload["position"] == [1.0, 2.0, 4.0]


@pytest.mark.parametrize("field,value", [
    ("position", [0, 1]),
    ("target", [0, float("nan"), 0]),
    ("rotation_euler", [0, 0]),
    ("fov_degrees", 180),
    ("focus_distance_m", -1),
    ("focal_length_mm", 0),
])
def test_camera_track_rejects_invalid_optics_or_vectors(field, value):
    data = payload()
    data["payload"][field] = value
    with pytest.raises(ValidationError):
        PerformanceEventCreate.model_validate(data)


def test_camera_track_version_only_allowed_for_camera_keyframe_events():
    data = payload()
    data["event_type"] = "transform"
    with pytest.raises(ValidationError):
        PerformanceEventCreate.model_validate(data)

    data = payload()
    data["payload"]["keyframe"] = False
    with pytest.raises(ValidationError):
        PerformanceEventCreate.model_validate(data)

    data = payload()
    data["payload"]["track_version"] = True
    with pytest.raises(ValidationError):
        PerformanceEventCreate.model_validate(data)


def test_legacy_camera_preset_events_remain_valid():
    data = payload()
    data["payload"] = {"preset": "wide"}
    event = PerformanceEventCreate.model_validate(data)
    assert event.payload == {"preset": "wide"}
