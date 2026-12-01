import gzip
import json
import struct
import uuid

from fastapi.testclient import TestClient

from app.main import app
from test_scene_runtime import _scene_with_casting

client = TestClient(app)


def _glb():
    document = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": []}).encode()
    document += b" " * ((4 - len(document) % 4) % 4)
    total = 12 + 8 + len(document)
    return b"glTF" + struct.pack("<II", 2, total) + struct.pack("<II", len(document), 0x4E4F534A) + document


def _scene_run():
    _, project_id, scene_id, character_id, _ = _scene_with_casting("Facial persistence")
    run_response = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id})
    assert run_response.status_code == 201, run_response.text
    return project_id, character_id, run_response.json()


def _channels(value=0.0):
    names = [
        "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
        "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft", "eyeBlinkRight",
        "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft",
        "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft", "eyeSquintRight",
        "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen", "jawRight", "mouthClose",
        "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft", "mouthFrownRight", "mouthFunnel",
        "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight", "mouthPressLeft", "mouthPressRight",
        "mouthPucker", "mouthRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower",
        "mouthShrugUpper", "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
        "mouthUpperUpLeft", "mouthUpperUpRight", "noseSneerLeft", "noseSneerRight", "tongueOut",
    ]
    return {name: value for name in names}


def test_facial_take_requires_consent_and_persists_compressed_chunks(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_CAPTURE_DIR", str(tmp_path))
    project_id, _, run = _scene_run()
    cast_id = run["cast_members"][0]["id"]
    url = f"/api/projects/{project_id}/facial-takes"
    payload = {
        "scene_run_id": run["id"], "cast_member_instance_id": cast_id,
        "title": "Close-up take 1", "performer_consent_confirmed": True,
        "neutral_calibrated": True, "performer_name_snapshot": "Stage Actor",
    }
    denied = client.post(url, json={**payload, "performer_consent_confirmed": False})
    assert denied.status_code == 422
    created = client.post(url, json=payload)
    assert created.status_code == 201, created.text
    take = created.json()
    assert take["status"] == "recording"
    assert take["metadata_json"]["source_video_stored"] is False
    assert take["metadata_json"]["performer_consent_confirmed"] is True

    samples = [
        {"timestamp_ms": 0, "channels": _channels(0.0)},
        {"timestamp_ms": 67, "channels": _channels(0.4)},
        {"timestamp_ms": 134, "channels": _channels(0.8)},
    ]
    chunk = client.post(f"{url}/{take['id']}/chunks", json={"chunk_index": 0, "samples": samples})
    assert chunk.status_code == 201, chunk.text
    chunk_data = chunk.json()
    assert chunk_data["sample_count"] == 3
    stored = client.get(f"{url}/{take['id']}/chunks/{chunk_data['id']}")
    assert stored.status_code == 200
    decoded = json.loads(gzip.decompress(stored.content))
    assert decoded[2]["channels"]["jawOpen"] == 0.8

    finalized = client.post(f"{url}/{take['id']}/finalize", json={"duration_ms": 140, "sample_count": 3})
    assert finalized.status_code == 200, finalized.text
    assert finalized.json()["status"] == "finalized"
    assert finalized.json()["sample_count"] == 3
    rejected_append = client.post(f"{url}/{take['id']}/chunks", json={"chunk_index": 1, "samples": samples[:1]})
    assert rejected_append.status_code == 409
    listed = client.get(url)
    assert listed.status_code == 200
    assert any(item["id"] == take["id"] for item in listed.json())


def test_facial_take_validates_cast_run_scope_and_channel_values(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_CAPTURE_DIR", str(tmp_path))
    project_id, _, run = _scene_run()
    wrong_run = uuid.uuid4()
    response = client.post(f"/api/projects/{project_id}/facial-takes", json={
        "scene_run_id": str(wrong_run),
        "cast_member_instance_id": run["cast_members"][0]["id"],
        "performer_consent_confirmed": True,
    })
    assert response.status_code == 404

    created = client.post(f"/api/projects/{project_id}/facial-takes", json={
        "scene_run_id": run["id"],
        "cast_member_instance_id": run["cast_members"][0]["id"],
        "performer_consent_confirmed": True,
    })
    assert created.status_code == 201
    bad = client.post(f"/api/projects/{project_id}/facial-takes/{created.json()['id']}/chunks", json={
        "chunk_index": 0, "samples": [{"timestamp_ms": 0, "channels": {"jawOpen": 1.5}}],
    })
    assert bad.status_code == 422


def test_facial_rig_profile_is_versioned_per_character_asset(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_ASSET_DIR", str(tmp_path))
    project_id, character_id, _ = _scene_run()
    assets_url = f"/api/projects/{project_id}/production-assets"
    uploaded = client.post(assets_url, data={
        "name": "Lead face", "asset_kind": "character", "target_id": character_id,
    }, files={"file": ("lead.glb", _glb(), "model/gltf-binary")})
    assert uploaded.status_code == 201, uploaded.text
    asset = uploaded.json()
    profile_url = f"{assets_url}/{asset['id']}/facial-rig-profile"
    assert client.get(profile_url).json() is None
    profile = {
        "schema": "storyforge.facial-rig-profile", "version": 1, "label": "Lead facial rig",
        "mappings": {"jawOpen": "Jaw_Open", "mouthSmileLeft": "Smile_L"},
        "scales": {"jawOpen": 1.2},
    }
    saved = client.put(profile_url, json={"profile": profile, "expected_revision": 0, "rig_signature": "sha256:test"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 1
    changed = {**profile, "label": "Updated facial rig"}
    stale = client.put(profile_url, json={"profile": changed, "expected_revision": 0})
    assert stale.status_code == 409
    updated = client.put(profile_url, json={"profile": changed, "expected_revision": 1})
    assert updated.status_code == 200
    assert updated.json()["revision"] == 2
    history = client.get(profile_url + "/versions")
    assert [item["revision"] for item in history.json()] == [2, 1]
