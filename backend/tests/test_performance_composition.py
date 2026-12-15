import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.models import VideoRenderJob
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



def test_composition_can_align_optional_voice_asset_and_include_it_in_timeline(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_CAPTURE_DIR", str(tmp_path / "captures"))
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path / "media"))
    project_id, run, cast_id, body_id, face_id = _paired_takes(monkeypatch, tmp_path)

    activated = client.post(
        f"/api/projects/{project_id}/production/activate",
        json={"reason": "Enable voice asset for performance composition test."},
    )
    assert activated.status_code == 200, activated.text
    upload = client.post(
        f"/api/projects/{project_id}/production/media",
        data={"title": "Actor dialogue", "duration_ms": "1800"},
        files={"file": ("dialogue.wav", b"RIFFWAVE", "audio/wav")},
    )
    assert upload.status_code == 201, upload.text
    voice = upload.json()

    url = f"/api/projects/{project_id}/performance-compositions"
    created = client.post(url, json={
        "scene_run_id": run["id"], "cast_member_instance_id": cast_id,
        "body_take_id": body_id, "facial_take_id": face_id,
        "body_offset_ms": 120, "facial_offset_ms": -80,
        "voice_asset_id": voice["id"], "voice_offset_ms": 250,
        "label": "Body face and dialogue",
    })
    assert created.status_code == 201, created.text
    composition = created.json()
    assert composition["voice_asset_id"] == voice["id"]
    assert composition["voice_duration_ms"] == 1800
    assert composition["timeline_start_ms"] == -80
    assert composition["timeline_end_ms"] == 2050
    assert composition["duration_ms"] == 2130

    revision = client.post(f"{url}/{composition['id']}/revisions", json={
        "expected_revision": 1, "body_take_id": body_id, "facial_take_id": face_id,
        "voice_asset_id": voice["id"], "body_offset_ms": 0, "facial_offset_ms": 0,
        "voice_offset_ms": 400, "label": "Dialogue sync adjustment",
    })
    assert revision.status_code == 201, revision.text
    assert revision.json()["voice_offset_ms"] == 400
    assert revision.json()["revision"] == 2


def test_composition_rejects_voice_assets_from_another_project(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_CAPTURE_DIR", str(tmp_path / "captures"))
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path / "media"))
    project_id, run, cast_id, body_id, face_id = _paired_takes(monkeypatch, tmp_path)
    other_project_id, _, _, _, _ = _paired_takes(monkeypatch, tmp_path / "other")

    activated = client.post(
        f"/api/projects/{other_project_id}/production/activate",
        json={"reason": "Create a foreign-project audio asset."},
    )
    assert activated.status_code == 200, activated.text
    upload = client.post(
        f"/api/projects/{other_project_id}/production/media",
        data={"title": "Foreign dialogue", "duration_ms": "900"},
        files={"file": ("foreign.wav", b"RIFFWAVE", "audio/wav")},
    )
    assert upload.status_code == 201, upload.text

    response = client.post(f"/api/projects/{project_id}/performance-compositions", json={
        "scene_run_id": run["id"], "cast_member_instance_id": cast_id,
        "body_take_id": body_id, "facial_take_id": face_id,
        "voice_asset_id": upload.json()["id"],
    })
    assert response.status_code == 404


def test_composition_links_exact_screenplay_dialogue_line_to_cast_character(monkeypatch, tmp_path):
    project_id, run, cast_id, body_id, face_id = _paired_takes(monkeypatch, tmp_path)
    character_id = run["cast_members"][0]["character_id"]
    script = client.post(f"/api/projects/{project_id}/storyboard/scenes/{run['scene_id']}/script", json={
        "elements": [{
            "element_type": "dialogue", "content": "I know what happened.", "character_id": character_id,
        }],
    })
    assert script.status_code == 201, script.text
    scene = next(item for item in script.json()["scenes"] if item["id"] == run["scene_id"])
    line = scene["script_versions"][-1]["elements"][0]

    url = f"/api/projects/{project_id}/performance-compositions"
    created = client.post(url, json={
        "scene_run_id": run["id"], "cast_member_instance_id": cast_id,
        "body_take_id": body_id, "facial_take_id": face_id,
        "dialogue_element_id": line["id"], "label": "Mara dialogue take",
    })
    assert created.status_code == 201, created.text
    result = created.json()
    assert result["dialogue_element_id"] == line["id"]
    assert result["dialogue_text"] == "I know what happened."
    assert result["dialogue_character_name"] == "Mara"
    assert result["dialogue_script_revision"] == 1

    invalid = client.post(url, json={
        "scene_run_id": run["id"], "cast_member_instance_id": cast_id,
        "body_take_id": body_id, "facial_take_id": face_id,
        "dialogue_element_id": str(uuid.uuid4()),
    })
    assert invalid.status_code == 422



def test_headless_3d_manifest_snapshots_immutable_performance_sources(monkeypatch, tmp_path):
    project_id, run, cast_id, body_id, face_id = _paired_takes(monkeypatch, tmp_path)
    composition_response = client.post(f"/api/projects/{project_id}/performance-compositions", json={
        "scene_run_id": run["id"], "cast_member_instance_id": cast_id,
        "body_take_id": body_id, "facial_take_id": face_id,
        "body_offset_ms": 125, "facial_offset_ms": -40,
        "label": "Render snapshot source",
    })
    assert composition_response.status_code == 201, composition_response.text
    composition = composition_response.json()

    selected = client.post(f"/api/projects/{project_id}/takes/{body_id}/select")
    assert selected.status_code == 200, selected.text
    activated = client.post(
        f"/api/projects/{project_id}/production/activate",
        json={"reason": "Enable scene render manifest integration test."},
    )
    assert activated.status_code == 200, activated.text
    sequence_response = client.post(f"/api/projects/{project_id}/edit-sequences", json={
        "name": "Captured performance render",
    })
    assert sequence_response.status_code == 201, sequence_response.text
    sequence = sequence_response.json()
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path / "media"))
    audio_upload = client.post(
        f"/api/projects/{project_id}/production/media",
        data={"title": "Scene music bed", "duration_ms": "1200"},
        files={"file": ("music.wav", b"RIFF\\x24\\x00\\x00\\x00WAVEfmt ", "audio/wav")},
    )
    assert audio_upload.status_code == 201, audio_upload.text
    audio_track = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/audio-tracks",
        json={"name": "Music", "role": "music", "gain": 0.65},
    )
    assert audio_track.status_code == 201, audio_track.text
    audio_clip = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/audio-tracks/{audio_track.json()['id']}/clips",
        json={
            "media_asset_id": audio_upload.json()["id"], "source_in_ms": 100,
            "source_out_ms": 1100, "timeline_start_ms": 200, "gain": 0.8,
        },
    )
    assert audio_clip.status_code == 201, audio_clip.text
    added = client.post(f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/items", json={
        "take_id": body_id, "in_ms": 0, "out_ms": 1000,
    })
    assert added.status_code == 201, added.text

    queued = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/scene-renders?renderer=3d",
    )
    assert queued.status_code == 202, queued.text
    with SessionLocal() as db:
        job = db.get(VideoRenderJob, queued.json()["id"])
        manifest = job.render_manifest
    assert manifest["performance_snapshot_version"] == 1
    assert manifest["capabilities"]["skeletal_animation"] is True
    assert manifest["capabilities"]["facial_animation"] is True
    assert manifest["capabilities"]["voice_performance_mix"] is True
    assert manifest["capabilities"]["sequence_audio_mix"] is True
    assert len(manifest["audio_tracks"]) == 1
    assert manifest["audio_tracks"][0]["role"] == "music"
    assert manifest["audio_tracks"][0]["clips"][0]["source_in_ms"] == 100
    assert manifest["audio_tracks"][0]["clips"][0]["timeline_start_ms"] == 200
    captured = manifest["clips"][0]["captured_performances"]
    assert len(captured) == 1
    snapshot = captured[0]
    assert snapshot["composition_id"] == composition["id"]
    assert snapshot["composition_revision_id"] == composition["revision_id"]
    assert snapshot["composition_revision"] == 1
    assert snapshot["body_take_id"] == body_id
    assert snapshot["facial_take_id"] == face_id
    assert snapshot["body_offset_ms"] == 125
    assert snapshot["facial_offset_ms"] == -40
    assert snapshot["body_chunks"][0]["sha256"]
    assert snapshot["body_chunks"][0]["storage_key"]
    assert snapshot["facial_chunks"][0]["sha256"]
    assert snapshot["facial_chunks"][0]["storage_key"]
