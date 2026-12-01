import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from test_scene_runtime import _scene_with_casting
from test_facial_performance import _channels

client = TestClient(app)


def _paired_takes(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_CAPTURE_DIR", str(tmp_path / "captures"))
    _, project_id, scene_id, _, _ = _scene_with_casting("Body face sync")
    run_response = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id})
    assert run_response.status_code == 201, run_response.text
    run = run_response.json()
    cast_id = run["cast_members"][0]["id"]

    body = client.post(f"/api/projects/{project_id}/scene-runs/{run['id']}/takes", json={
        "title": "Body performance", "cast_member_instance_id": cast_id,
    })
    assert body.status_code == 201, body.text
    body_id = body.json()["id"]
    chunk = client.post(f"/api/projects/{project_id}/takes/{body_id}/capture-chunks", json={
        "chunk_index": 0,
        "samples": [
            {"timestamp_ms": 0, "head": {"x": 0, "y": 1.7, "z": 0}, "left_wrist": None, "right_wrist": None},
            {"timestamp_ms": 1000, "head": {"x": 0.1, "y": 1.7, "z": 0}, "left_wrist": None, "right_wrist": None},
        ],
    })
    assert chunk.status_code == 201, chunk.text
    finalized_body = client.post(f"/api/projects/{project_id}/takes/{body_id}/finalize", json={"duration_ms": 1000})
    assert finalized_body.status_code == 200, finalized_body.text

    facial = client.post(f"/api/projects/{project_id}/facial-takes", json={
        "scene_run_id": run["id"], "cast_member_instance_id": cast_id,
        "title": "Facial performance", "performer_consent_confirmed": True,
    })
    assert facial.status_code == 201, facial.text
    face_id = facial.json()["id"]
    face_chunk = client.post(f"/api/projects/{project_id}/facial-takes/{face_id}/chunks", json={
        "chunk_index": 0, "samples": [
            {"timestamp_ms": 0, "channels": _channels(0.1)},
            {"timestamp_ms": 900, "channels": _channels(0.7)},
        ],
    })
    assert face_chunk.status_code == 201, face_chunk.text
    finalized_face = client.post(f"/api/projects/{project_id}/facial-takes/{face_id}/finalize", json={
        "duration_ms": 900, "sample_count": 2,
    })
    assert finalized_face.status_code == 200, finalized_face.text
    return project_id, run, cast_id, body_id, face_id


def test_body_and_face_takes_compose_on_scene_clock_and_are_versioned(monkeypatch, tmp_path):
    project_id, run, cast_id, body_id, face_id = _paired_takes(monkeypatch, tmp_path)
    url = f"/api/projects/{project_id}/performance-compositions"
    created = client.post(url, json={
        "scene_run_id": run["id"], "cast_member_instance_id": cast_id,
        "body_take_id": body_id, "facial_take_id": face_id,
        "body_offset_ms": 120, "facial_offset_ms": -80, "label": "Synchronized close-up",
    })
    assert created.status_code == 201, created.text
    composition = created.json()
    assert composition["revision"] == 1
    assert composition["timeline_start_ms"] == -80
    assert composition["timeline_end_ms"] == 1120
    assert composition["alignment"]["rule"] == "scene_time_ms = take_timestamp_ms + channel_offset_ms"

    revision = client.post(f"{url}/{composition['id']}/revisions", json={
        "expected_revision": 1, "body_take_id": body_id, "facial_take_id": face_id,
        "body_offset_ms": 0, "facial_offset_ms": 25, "label": "Fine sync",
    })
    assert revision.status_code == 201, revision.text
    assert revision.json()["revision"] == 2

    stale = client.post(f"{url}/{composition['id']}/revisions", json={
        "expected_revision": 1, "body_take_id": body_id, "facial_take_id": face_id,
    })
    assert stale.status_code == 409
    listed = client.get(url)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["revision"] == 2
    history = client.get(f"{url}/{composition['id']}/revisions")
    assert [row["revision"] for row in history.json()] == [2, 1]


def test_composition_rejects_unrelated_or_unfinalized_takes(monkeypatch, tmp_path):
    project_id, run, cast_id, body_id, face_id = _paired_takes(monkeypatch, tmp_path)
    url = f"/api/projects/{project_id}/performance-compositions"
    response = client.post(url, json={
        "scene_run_id": run["id"], "cast_member_instance_id": str(uuid.uuid4()),
        "body_take_id": body_id, "facial_take_id": face_id,
    })
    assert response.status_code == 422

    response = client.post(url, json={
        "scene_run_id": run["id"], "cast_member_instance_id": cast_id,
        "body_take_id": body_id, "facial_take_id": str(uuid.uuid4()),
    })
    assert response.status_code == 422
