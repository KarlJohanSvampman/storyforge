import uuid

from fastapi.testclient import TestClient

from app.main import app
from test_scene_runtime import _scene_with_casting


def test_performance_take_records_ordered_replayable_events() -> None:
    client, project_id, scene_id, _, _ = _scene_with_casting("Performance take integration")
    run_response = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id})
    assert run_response.status_code == 201
    run = run_response.json()
    cast_member_id = run["cast_members"][0]["id"]

    take_response = client.post(
        f"/api/projects/{project_id}/scene-runs/{run['id']}/takes",
        json={
            "title": "Opening performance",
            "cast_member_instance_id": cast_member_id,
            "camera_snapshot": {"position": [0, 1.6, 4], "fov": 50},
        },
    )
    assert take_response.status_code == 201, take_response.text
    take = take_response.json()
    assert take["status"] == "recording"
    assert take["take_number"] == 1

    capture_metadata = {
        "schema_version": 1,
        "clock_id": f"scene-run:{run['id']}",
        "channels": [{
            "channel": "body",
            "source": "quest-headset",
            "device": {"model": "Quest", "firmware": "1.2.3"},
            "device_capabilities": {
                "tracking_modes": ["inside_out", "hand_tracking"],
                "sensors": ["head", "left_hand", "right_hand"],
                "max_sample_rate_hz": 90,
            },
            "clock_id": f"scene-run:{run['id']}",
            "anchors": [
                {"source_timestamp_ms": 1000, "scene_timestamp_ms": 5000},
                {"source_timestamp_ms": 2000, "scene_timestamp_ms": 6000},
            ],
            "expected_interval_ms": 11.1,
            "calibration_snapshot": {
                "profile_id": "quest-body-v2",
                "actor_zone": "zone-a",
                "origin": [0, 0, 0],
            },
            "clock_quality": {
                "offset_ms": 1.25,
                "drift_ppm": -2.4,
                "jitter_ms": 0.35,
                "uncertainty_ms": 0.8,
                "rms_residual_ms": 0.22,
                "max_residual_ms": 0.51,
                "sample_count": 24,
            },
        }],
    }
    metadata_response = client.put(
        f"/api/projects/{project_id}/takes/{take['id']}/capture-metadata",
        json=capture_metadata,
    )
    assert metadata_response.status_code == 200, metadata_response.text
    assert metadata_response.json()["capture_metadata"]["channels"][0]["device_capabilities"]["max_sample_rate_hz"] == 90

    events = client.post(
        f"/api/projects/{project_id}/takes/{take['id']}/events",
        json=[
            {"sequence_number": 0, "timestamp_ms": 0, "event_type": "transform", "payload": {"position": [0, 0, 0]}},
            {"sequence_number": 1, "timestamp_ms": 120, "event_type": "gesture", "payload": {"name": "wave", "weight": 0.8}},
            {"sequence_number": 2, "timestamp_ms": 240, "event_type": "camera", "payload": {"position": [1, 1.6, 4]}},
        ],
    )
    assert events.status_code == 200, events.text
    assert [item["sequence_number"] for item in events.json()["events"]] == [0, 1, 2]

    finalized = client.post(
        f"/api/projects/{project_id}/takes/{take['id']}/finalize",
        json={"duration_ms": 300},
    )
    assert finalized.status_code == 200
    assert finalized.json()["status"] == "finalized"
    assert finalized.json()["duration_ms"] == 300
    assert finalized.json()["capture_metadata"]["channels"][0]["calibration_snapshot"]["profile_id"] == "quest-body-v2"
    assert finalized.json()["capture_metadata"]["channels"][0]["clock_quality"]["rms_residual_ms"] == 0.22

    metadata_after_finalize = client.put(
        f"/api/projects/{project_id}/takes/{take['id']}/capture-metadata",
        json=capture_metadata,
    )
    assert metadata_after_finalize.status_code == 409

    replay = client.get(f"/api/projects/{project_id}/takes/{take['id']}")
    assert replay.status_code == 200
    assert len(replay.json()["events"]) == 3
    replay_metadata = replay.json()["capture_metadata"]
    replay_channel = replay_metadata["channels"][0]
    assert replay_metadata["schema_version"] == capture_metadata["schema_version"]
    assert replay_metadata["clock_id"] == capture_metadata["clock_id"]
    assert replay_channel["channel"] == "body"
    assert replay_channel["device"] == capture_metadata["channels"][0]["device"]
    assert replay_channel["device_capabilities"] == capture_metadata["channels"][0]["device_capabilities"]
    assert replay_channel["calibration_snapshot"] == capture_metadata["channels"][0]["calibration_snapshot"]
    assert replay_channel["clock_quality"]["drift_ppm"] == -2.4
    assert replay_channel["clock_quality"]["sample_count"] == 24
    assert replay_channel["anchors"][1]["scene_timestamp_ms"] == 6000


def test_performance_event_sequence_and_finalized_immutability() -> None:
    client, project_id, scene_id, _, _ = _scene_with_casting("Performance event validation")
    run = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id}).json()
    take = client.post(f"/api/projects/{project_id}/scene-runs/{run['id']}/takes", json={}).json()

    bad_sequence = client.post(
        f"/api/projects/{project_id}/takes/{take['id']}/events",
        json=[{"sequence_number": 1, "timestamp_ms": 0, "event_type": "cue", "payload": {}}],
    )
    assert bad_sequence.status_code == 409

    finalized = client.post(f"/api/projects/{project_id}/takes/{take['id']}/finalize", json={"duration_ms": 0})
    assert finalized.status_code == 200
    after = client.post(
        f"/api/projects/{project_id}/takes/{take['id']}/events",
        json=[{"sequence_number": 0, "timestamp_ms": 0, "event_type": "cue", "payload": {}}],
    )
    assert after.status_code == 409


def test_camera_track_editor_creates_non_destructive_optimistic_revisions() -> None:
    client, project_id, scene_id, _, _ = _scene_with_casting("Camera track revision integration")
    run = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id}).json()
    take = client.post(
        f"/api/projects/{project_id}/scene-runs/{run['id']}/takes",
        json={"title": "Camera edit source"},
    ).json()
    source_keyframes = [
        {
            "sequence_number": 0, "timestamp_ms": 100, "event_type": "camera",
            "payload": {
                "track_version": 1, "keyframe": True,
                "position": [1.0, 2.0, 4.0], "target": [0.0, 1.0, 0.0],
                "rotation_euler": [0.0, 0.1, 0.0],
                "fov_degrees": 44.0, "focus_distance_m": 4.12, "focal_length_mm": 29.8,
            },
        },
        {
            "sequence_number": 1, "timestamp_ms": 200, "event_type": "camera",
            "payload": {
                "track_version": 1, "keyframe": True,
                "position": [2.0, 2.0, 4.0], "target": [0.0, 1.0, 0.0],
                "rotation_euler": [0.0, 0.2, 0.0],
                "fov_degrees": 50.0, "focus_distance_m": 4.5, "focal_length_mm": 25.7,
            },
        },
        {
            "sequence_number": 2, "timestamp_ms": 200, "event_type": "camera",
            "payload": {
                "track_version": 1, "keyframe": True,
                "position": [2.5, 2.0, 4.0], "target": [0.0, 1.0, 0.0],
                "rotation_euler": [0.0, 0.25, 0.0],
                "fov_degrees": 52.0, "focus_distance_m": 4.6, "focal_length_mm": 24.7,
            },
        },
    ]
    appended = client.post(
        f"/api/projects/{project_id}/takes/{take['id']}/events",
        json=source_keyframes,
    )
    assert appended.status_code == 200, appended.text
    finalized = client.post(
        f"/api/projects/{project_id}/takes/{take['id']}/finalize",
        json={"duration_ms": 300},
    )
    assert finalized.status_code == 200

    track_url = f"/api/projects/{project_id}/takes/{take['id']}/camera-track"
    baseline = client.get(track_url)
    assert baseline.status_code == 200, baseline.text
    assert baseline.json()["revision"] == 0
    assert [item["timestamp_ms"] for item in baseline.json()["keyframes"]] == [100, 200]
    assert baseline.json()["keyframes"][1]["position"] == [2.5, 2.0, 4.0]

    edited_keyframes = baseline.json()["keyframes"]
    edited_keyframes[0]["position"] = [3.0, 2.0, 4.0]
    saved = client.put(track_url, json={"expected_revision": 0, "keyframes": edited_keyframes})
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 1
    assert saved.json()["keyframes"][0]["position"] == [3.0, 2.0, 4.0]

    stale = client.put(track_url, json={"expected_revision": 0, "keyframes": edited_keyframes})
    assert stale.status_code == 409

    out_of_range = [dict(item) for item in edited_keyframes]
    out_of_range[-1] = {**out_of_range[-1], "timestamp_ms": 301}
    rejected = client.put(track_url, json={"expected_revision": 1, "keyframes": out_of_range})
    assert rejected.status_code == 422

    cleared = client.put(track_url, json={"expected_revision": 1, "keyframes": []})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["revision"] == 2
    assert cleared.json()["keyframes"] == []

    original_take = client.get(f"/api/projects/{project_id}/takes/{take['id']}")
    assert original_take.status_code == 200
    assert len(original_take.json()["events"]) == 3
    assert original_take.json()["events"][0]["payload"]["position"] == [1.0, 2.0, 4.0]
