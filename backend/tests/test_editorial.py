from fastapi.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.models import SceneCharacterAssignment, StoryboardScene
from test_scene_runtime import _scene_with_casting

client = TestClient(app)


def _finalized_take(project_id: str, scene_id: str, run_id: str, title: str, timestamp: int):
    take_response = client.post(
        f"/api/projects/{project_id}/scene-runs/{run_id}/takes",
        json={"title": title, "camera_snapshot": {"preset": "wide"}, "state_snapshot": {"blocking": "initial"}},
    )
    assert take_response.status_code == 201, take_response.text
    take = take_response.json()
    events = client.post(
        f"/api/projects/{project_id}/takes/{take['id']}/events",
        json=[{"sequence_number": 0, "timestamp_ms": 0, "event_type": "cue", "payload": {"beat": "start"}},
              {"sequence_number": 1, "timestamp_ms": timestamp, "event_type": "camera", "payload": {"preset": "close"}}],
    )
    assert events.status_code == 200, events.text
    finalized = client.post(
        f"/api/projects/{project_id}/takes/{take['id']}/finalize",
        json={"duration_ms": timestamp + 200},
    )
    assert finalized.status_code == 200, finalized.text
    return take["id"]


def test_non_destructive_edit_sequence_and_immutable_edl_export():
    client, project_id, scene_id, _, _ = _scene_with_casting("Editorial assembly integration")
    run = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id}).json()
    activated = client.post(f"/api/projects/{project_id}/production/activate", json={"reason": "Ready for edit."})
    assert activated.status_code == 200, activated.text
    first_take = _finalized_take(project_id, scene_id, run["id"], "Wide take", 1200)
    selected = client.post(f"/api/projects/{project_id}/takes/{first_take}/select")
    assert selected.status_code == 200
    sequence_response = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Assembly v1"},
    )
    assert sequence_response.status_code == 201, sequence_response.text
    sequence_id = sequence_response.json()["id"]
    item_response = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence_id}/items",
        json={"take_id": first_take, "in_ms": 100, "out_ms": 1000, "transition": "fade",
              "title_overlay": "Opening", "effects": {"grade": "warm"}, "audio_cue": "Station ambience"},
    )
    assert item_response.status_code == 201, item_response.text
    item = item_response.json()["items"][0]
    updated = client.patch(
        f"/api/projects/{project_id}/edit-sequences/{sequence_id}/items/{item['id']}",
        json={"out_ms": 900, "transition": "dissolve"},
    )
    assert updated.status_code == 200
    assert updated.json()["revision_number"] == 3
    assert updated.json()["items"][0]["out_ms"] == 900

    exported = client.post(f"/api/projects/{project_id}/edit-sequences/{sequence_id}/export")
    assert exported.status_code == 201, exported.text
    manifest = exported.json()["manifest"]
    assert manifest["format"] == "storyforge-edit-decision-list"
    assert manifest["duration_ms"] == 800
    assert manifest["clips"][0]["transition"] == "dissolve"
    assert manifest["clips"][0]["title_overlay"] == "Opening"
    assert manifest["rendering"]["status"] == "manifest_only"

    replay = client.get(f"/api/projects/{project_id}/takes/{first_take}")
    assert replay.status_code == 200
    assert replay.json()["status"] == "selected"
    assert replay.json()["duration_ms"] == 1400



def test_scene_scoped_edit_sequence_rejects_take_from_another_scene():
    client, project_id, scene_a_id, character_id, _ = _scene_with_casting("Scene-scoped edit sequence")
    with SessionLocal() as db:
        scene_a = db.get(StoryboardScene, __import__("uuid").UUID(scene_a_id))
        scene_b = StoryboardScene(
            storyboard_id=scene_a.storyboard_id, scene_order=2, title="Scene B",
            summary="", requirements="", created_by_user_id=scene_a.created_by_user_id,
        )
        db.add(scene_b)
        db.flush()
        db.add(SceneCharacterAssignment(
            scene_id=scene_b.id, character_id=__import__("uuid").UUID(character_id),
            role_label="Lead", notes="", assigned_by_user_id=scene_a.created_by_user_id,
        ))
        scene_b_id = str(scene_b.id)
        db.commit()

    run_a = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_a_id}).json()
    run_b = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_b_id}).json()
    assert client.post(f"/api/projects/{project_id}/production/activate", json={"reason": "Ready."}).status_code == 200
    take_a = _finalized_take(project_id, scene_a_id, run_a["id"], "Scene A take", 1000)
    take_b = _finalized_take(project_id, scene_b_id, run_b["id"], "Scene B take", 1000)
    assert client.post(f"/api/projects/{project_id}/takes/{take_a}/select").status_code == 200
    assert client.post(f"/api/projects/{project_id}/takes/{take_b}/select").status_code == 200

    created = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Scene A Edit", "scene_id": scene_a_id, "target_duration_ms": 45000},
    )
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["scene_id"] == scene_a_id
    assert payload["target_duration_ms"] == 45000

    accepted = client.post(
        f"/api/projects/{project_id}/edit-sequences/{payload['id']}/items",
        json={"take_id": take_a, "in_ms": 0, "out_ms": 500},
    )
    assert accepted.status_code == 201, accepted.text
    rejected = client.post(
        f"/api/projects/{project_id}/edit-sequences/{payload['id']}/items",
        json={"take_id": take_b, "in_ms": 0, "out_ms": 500},
    )
    assert rejected.status_code == 422, rejected.text


def test_final_cut_cannot_be_scene_scoped_or_have_scene_target_duration():
    client, project_id, scene_id, _, _ = _scene_with_casting("Final cut remains project scoped")
    response = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Invalid final cut", "sequence_type": "final_cut", "scene_id": scene_id},
    )
    assert response.status_code == 422



def test_scene_render_manifest_is_immutable_snapshot_of_scene_edit():
    client, project_id, scene_id, _, _ = _scene_with_casting("Immutable scene render manifest")
    run = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id}).json()
    assert client.post(f"/api/projects/{project_id}/production/activate", json={"reason": "Ready."}).status_code == 200
    take_id = _finalized_take(project_id, scene_id, run["id"], "Manifest source take", 1600)
    assert client.post(f"/api/projects/{project_id}/takes/{take_id}/select").status_code == 200

    sequence = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Scene render edit", "scene_id": scene_id, "target_duration_ms": 5000},
    )
    assert sequence.status_code == 201, sequence.text
    sequence_id = sequence.json()["id"]
    item = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence_id}/items",
        json={"take_id": take_id, "in_ms": 100, "out_ms": 1100},
    )
    assert item.status_code == 201, item.text
    item_id = item.json()["items"][0]["id"]

    created = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence_id}/scene-render-manifest",
    )
    assert created.status_code == 201, created.text
    frozen = created.json()
    assert frozen["manifest_json"]["format"] == "storyforge-scene-render-manifest"
    assert frozen["manifest_json"]["scene"]["id"] == scene_id
    assert frozen["manifest_json"]["edit"]["target_duration_ms"] == 5000
    assert frozen["manifest_json"]["edit"]["edited_duration_ms"] == 1000
    assert frozen["manifest_sha256"] and len(frozen["manifest_sha256"]) == 64

    changed = client.patch(
        f"/api/projects/{project_id}/edit-sequences/{sequence_id}/items/{item_id}",
        json={"out_ms": 1500},
    )
    assert changed.status_code == 200, changed.text
    replay = client.get(
        f"/api/projects/{project_id}/scene-render-manifests/{frozen['id']}",
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["manifest_sha256"] == frozen["manifest_sha256"]
    assert replay.json()["duration_ms"] == 1000
    assert replay.json()["manifest_json"]["edl"]["clips"][0]["source_out_ms"] == 1100


def test_project_level_edit_cannot_create_scene_render_manifest():
    client, project_id, _, _, _ = _scene_with_casting("No scene manifest for project sequence")
    sequence = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Legacy project sequence"},
    )
    assert sequence.status_code == 201, sequence.text
    response = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence.json()['id']}/scene-render-manifest",
    )
    assert response.status_code == 409
