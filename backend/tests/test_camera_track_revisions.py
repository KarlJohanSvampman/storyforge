import pytest
from pydantic import ValidationError

from app.schemas import CameraTrackSave


def frame(timestamp_ms=100, x=1.0):
    return {
        "timestamp_ms": timestamp_ms,
        "position": [x, 2.0, 4.0],
        "target": [0.0, 1.0, 0.0],
        "rotation_euler": [0.0, 0.1, 0.0],
        "fov_degrees": 44.0,
        "focus_distance_m": 4.12,
        "focal_length_mm": 29.8,
    }


def test_camera_track_revision_accepts_sorted_keyframes_and_empty_track():
    track = CameraTrackSave.model_validate({
        "expected_revision": 0,
        "keyframes": [frame(100), frame(250, 2.0)],
    })
    assert [item.timestamp_ms for item in track.keyframes] == [100, 250]
    empty = CameraTrackSave.model_validate({"expected_revision": 1, "keyframes": []})
    assert empty.keyframes == []


@pytest.mark.parametrize("frames", [
    [frame(250), frame(100)],
    [frame(100), frame(100, 2.0)],
])
def test_camera_track_revision_rejects_non_monotonic_or_duplicate_times(frames):
    with pytest.raises(ValidationError):
        CameraTrackSave.model_validate({"expected_revision": 0, "keyframes": frames})


@pytest.mark.parametrize("field,value", [
    ("position", [0.0, float("nan"), 0.0]),
    ("target", [0.0, 1.0]),
    ("rotation_euler", [0.0, True, 0.0]),
    ("fov_degrees", 180.0),
    ("focus_distance_m", -0.1),
    ("focal_length_mm", 0.0),
])
def test_camera_track_revision_rejects_invalid_keyframe_data(field, value):
    data = frame()
    data[field] = value
    with pytest.raises(ValidationError):
        CameraTrackSave.model_validate({"expected_revision": 0, "keyframes": [data]})


def test_camera_track_revision_rejects_boolean_revision():
    with pytest.raises(ValidationError):
        CameraTrackSave.model_validate({"expected_revision": True, "keyframes": []})

    invalid_timestamp = frame()
    invalid_timestamp["timestamp_ms"] = True
    with pytest.raises(ValidationError):
        CameraTrackSave.model_validate({"expected_revision": 0, "keyframes": [invalid_timestamp]})


def test_camera_track_revision_caps_keyframe_count():
    with pytest.raises(ValidationError):
        CameraTrackSave.model_validate({
            "expected_revision": 0,
            "keyframes": [frame(index) for index in range(501)],
        })
