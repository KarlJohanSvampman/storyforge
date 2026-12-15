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
    assert client.post(f"/api/projects/{project_id}/production/activate", json={"reason": "Ready for Final Cut."}).status_code == 200
    final_cut = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Strictly eligible final cut", "sequence_type": "final_cut"},
    )
    assert final_cut.status_code == 201, final_cut.text
    final_cut_id = final_cut.json()["id"]
    fake_source_id = "00000000-0000-0000-0000-000000000001"
    for source_payload in (
        {"take_id": fake_source_id, "in_ms": 0, "out_ms": 500},
        {"ai_production_job_id": fake_source_id, "in_ms": 0, "out_ms": 500},
        {"production_video_asset_id": fake_source_id, "in_ms": 0, "out_ms": 500},
    ):
        rejected = client.post(
            f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/items",
            json=source_payload,
        )
        assert rejected.status_code == 422, rejected.text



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
    activated = client.post(f"/api/projects/{project_id}/production/activate", json={"reason": "Ready for editorial checks."})
    assert activated.status_code == 200, activated.text
    sequence = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Legacy project sequence"},
    )
    assert sequence.status_code == 201, sequence.text
    response = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence.json()['id']}/scene-render-manifest",
    )
    assert response.status_code == 409


def _scene_manifest_for_queue(project_id, scene_id, take_id, name, out_ms):
    sequence = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": name, "scene_id": scene_id},
    )
    assert sequence.status_code == 201, sequence.text
    sequence_id = sequence.json()["id"]
    item = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence_id}/items",
        json={"take_id": take_id, "in_ms": 0, "out_ms": out_ms},
    )
    assert item.status_code == 201, item.text
    response = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence_id}/scene-render-manifest",
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_scene_render_queue_coalesces_pending_manifest_without_reordering():
    from app.models import SceneRenderJobSubmission

    client, project_id, scene_id, _, _ = _scene_with_casting("Scene render queue coalescing")
    run = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id}).json()
    assert client.post(f"/api/projects/{project_id}/production/activate", json={"reason": "Ready."}).status_code == 200
    take_id = _finalized_take(project_id, scene_id, run["id"], "Queue source take", 1800)
    assert client.post(f"/api/projects/{project_id}/takes/{take_id}/select").status_code == 200

    first_manifest = _scene_manifest_for_queue(project_id, scene_id, take_id, "Queue edit v1", 900)
    second_manifest = _scene_manifest_for_queue(project_id, scene_id, take_id, "Queue edit v2", 1200)
    first = client.post(
        f"/api/projects/{project_id}/scene-render-jobs",
        json={"manifest_id": first_manifest["id"]},
    )
    assert first.status_code == 202, first.text
    first_job = first.json()

    second = client.post(
        f"/api/projects/{project_id}/scene-render-jobs",
        json={"manifest_id": second_manifest["id"]},
    )
    assert second.status_code == 202, second.text
    latest = second.json()
    assert latest["id"] == first_job["id"]
    assert latest["manifest_id"] == second_manifest["id"]
    assert latest["revision_number"] == 2
    assert latest["queue_position"] == first_job["queue_position"]

    with SessionLocal() as db:
        history = db.query(SceneRenderJobSubmission).filter_by(job_id=first_job["id"]).order_by(
            SceneRenderJobSubmission.revision_number
        ).all()
        assert [row.revision_number for row in history] == [1, 2]
        assert [str(row.manifest_id) for row in history] == [first_manifest["id"], second_manifest["id"]]


def test_running_scene_job_is_immutable_and_latest_successor_is_coalesced():
    from app.models import SceneRenderJob, SceneRenderJobSubmission

    client, project_id, scene_id, _, _ = _scene_with_casting("Scene render running successor")
    run = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id}).json()
    assert client.post(f"/api/projects/{project_id}/production/activate", json={"reason": "Ready."}).status_code == 200
    take_id = _finalized_take(project_id, scene_id, run["id"], "Running queue source", 1800)
    assert client.post(f"/api/projects/{project_id}/takes/{take_id}/select").status_code == 200

    manifest_one = _scene_manifest_for_queue(project_id, scene_id, take_id, "Running edit v1", 700)
    manifest_two = _scene_manifest_for_queue(project_id, scene_id, take_id, "Running edit v2", 900)
    manifest_three = _scene_manifest_for_queue(project_id, scene_id, take_id, "Running edit v3", 1100)
    running_response = client.post(
        f"/api/projects/{project_id}/scene-render-jobs",
        json={"manifest_id": manifest_one["id"]},
    )
    assert running_response.status_code == 202, running_response.text
    running_id = running_response.json()["id"]

    with SessionLocal() as db:
        running = db.get(SceneRenderJob, __import__("uuid").UUID(running_id))
        running.status = "rendering"
        db.commit()

    successor_one = client.post(
        f"/api/projects/{project_id}/scene-render-jobs",
        json={"manifest_id": manifest_two["id"]},
    )
    assert successor_one.status_code == 202, successor_one.text
    successor_id = successor_one.json()["id"]
    assert successor_id != running_id

    successor_two = client.post(
        f"/api/projects/{project_id}/scene-render-jobs",
        json={"manifest_id": manifest_three["id"]},
    )
    assert successor_two.status_code == 202, successor_two.text
    assert successor_two.json()["id"] == successor_id
    assert successor_two.json()["manifest_id"] == manifest_three["id"]
    assert successor_two.json()["revision_number"] == 2

    with SessionLocal() as db:
        running = db.get(SceneRenderJob, __import__("uuid").UUID(running_id))
        successor = db.get(SceneRenderJob, __import__("uuid").UUID(successor_id))
        history = db.query(SceneRenderJobSubmission).filter_by(job_id=successor_id).order_by(
            SceneRenderJobSubmission.revision_number
        ).all()
        assert running.status == "rendering"
        assert str(running.manifest_id) == manifest_one["id"]
        assert successor.status == "queued"
        assert [str(row.manifest_id) for row in history] == [manifest_two["id"], manifest_three["id"]]


def test_render_node_registration_matching_lease_and_completion(monkeypatch, tmp_path):
    from app.models import RenderNode, SceneRenderJob

    monkeypatch.setenv("STORYFORGE_NODE_ENROLLMENT_TOKEN", "test-enrollment-secret")
    _, project_id, scene_id, _, _ = _scene_with_casting("Render Node protocol integration")
    run = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id}).json()
    assert client.post(f"/api/projects/{project_id}/production/activate", json={"reason": "Ready."}).status_code == 200
    take_id = _finalized_take(project_id, scene_id, run["id"], "Node source take", 1600)
    assert client.post(f"/api/projects/{project_id}/takes/{take_id}/select").status_code == 200
    manifest = _scene_manifest_for_queue(project_id, scene_id, take_id, "Node render edit", 1000)
    submitted = client.post(
        f"/api/projects/{project_id}/scene-render-jobs",
        json={
            "manifest_id": manifest["id"],
            "requested_model": "cinema-model-v2",
            "required_capabilities": ["video-generation", "character-consistency"],
        },
    )
    assert submitted.status_code == 202, submitted.text

    # This scheduler is global across projects. Isolate the compatibility assertion
    # from queued work left by other integration tests.
    with SessionLocal() as db:
        db.query(SceneRenderJob).filter(
            SceneRenderJob.status == "queued",
            SceneRenderJob.id != __import__("uuid").UUID(submitted.json()["id"]),
        ).update({"status": "cancelled"})
        db.commit()

    registered = client.post(
        "/api/render-nodes/register",
        headers={"X-Node-Enrollment-Token": "test-enrollment-secret"},
        json={
            "name": "integration-node",
            "supported_models": ["cinema-model-v1"],
            "capabilities": ["video-generation"],
        },
    )
    assert registered.status_code == 201, registered.text
    node = registered.json()["node"]
    node_token = registered.json()["token"]
    auth = {"Authorization": f"Bearer {node_token}"}

    # Model and capability matching prevents an incompatible worker from claiming.
    no_match = client.post(f"/api/render-nodes/{node['id']}/claim", headers=auth)
    assert no_match.status_code == 200
    assert no_match.json() is None

    heartbeat = client.post(
        f"/api/render-nodes/{node['id']}/heartbeat",
        headers=auth,
        json={
            "supported_models": ["cinema-model-v2"],
            "capabilities": ["video-generation", "character-consistency"],
            "max_parallel_jobs": 1,
        },
    )
    assert heartbeat.status_code == 200, heartbeat.text
    claimed = client.post(f"/api/render-nodes/{node['id']}/claim", headers=auth)
    assert claimed.status_code == 200, claimed.text
    job = claimed.json()
    assert job["status"] == "assigned"
    assert job["manifest_sha256"] == manifest["manifest_sha256"]
    assert job["manifest_json"]["scene"]["id"] == scene_id

    with SessionLocal() as db:
        stored_node = db.get(RenderNode, __import__("uuid").UUID(node["id"]))
        stored_job = db.get(SceneRenderJob, __import__("uuid").UUID(job["id"]))
        assert stored_node.token_sha256 != node_token
        assert stored_job.status == "assigned"
        assert stored_job.attempt_count == 1

    lease_headers = {**auth, "X-Job-Lease-Token": job["lease_token"]}
    started = client.post(
        f"/api/render-nodes/{node['id']}/jobs/{job['id']}/start",
        headers=lease_headers,
    )
    assert started.status_code == 200, started.text
    progress = client.post(
        f"/api/render-nodes/{node['id']}/jobs/{job['id']}/heartbeat",
        headers=lease_headers,
        json={"progress": 63},
    )
    assert progress.status_code == 200
    assert progress.json()["progress"] == 63

    monkeypatch.setenv("STORYFORGE_RENDERED_SCENE_DIR", str(tmp_path))
    uploaded = client.post(
        f"/api/render-nodes/{node['id']}/jobs/{job['id']}/artifact",
        headers=lease_headers,
        files={"file": ("scene-final.mp4", b"test-mp4-bytes", "video/mp4")},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["sha256"]
    completed = client.post(
        f"/api/render-nodes/{node['id']}/jobs/{job['id']}/complete",
        headers=lease_headers,
        json={"result": {"duration_ms": 1000, "width": 1920, "height": 1080,
                         "metadata": {"model": "cinema-model-v2"}}},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["rendered_asset_id"]

    assets = client.get(f"/api/projects/{project_id}/rendered-scenes")
    assert assets.status_code == 200, assets.text
    asset = next(row for row in assets.json() if row["id"] == completed.json()["rendered_asset_id"])
    assert asset["scene_id"] == scene_id
    assert asset["duration_ms"] == 1000
    assert asset["sha256"] == uploaded.json()["sha256"]
    downloaded = client.get(f"/api/projects/{project_id}/rendered-scenes/{asset['id']}/download")
    assert downloaded.status_code == 200
    assert downloaded.content == b"test-mp4-bytes"
    project_jobs = client.get(f"/api/projects/{project_id}/scene-render-jobs")
    assert project_jobs.status_code == 200
    final_job = next(row for row in project_jobs.json() if row["id"] == job["id"])
    assert final_job["status"] == "completed"
    assert final_job["progress"] == 100
