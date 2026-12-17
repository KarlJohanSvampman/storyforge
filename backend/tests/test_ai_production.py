import json
import struct
import uuid

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Project, ProjectCharacter
from test_scene_runtime import _scene_with_casting

client = TestClient(app)


def _glb():
    document = json.dumps({
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": []}],
        "nodes": [],
    }).encode()
    document += b" " * ((4 - len(document) % 4) % 4)
    total = 12 + 8 + len(document)
    return b"glTF" + struct.pack("<II", 2, total) + struct.pack("<II", len(document), 0x4E4F534A) + document


def _production_run(label: str):
    _, project_id, scene_id, character_id, _ = _scene_with_casting(label)
    run = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id})
    assert run.status_code == 201, run.text
    activated = client.post(
        f"/api/projects/{project_id}/production/activate",
        json={"reason": "Prepare AI shot package tests."},
    )
    assert activated.status_code == 200, activated.text
    return project_id, scene_id, character_id, run.json()["id"]


def _identity_and_asset(project_id: str, character_id: str, monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_ASSET_DIR", str(tmp_path))
    base = f"/api/projects/{project_id}/characters/{character_id}"
    portrait = client.post(
        base + "/references",
        data={"label": "Master portrait", "reference_role": "identity_portrait"},
        files={"file": ("mara.png", b"mara-portrait-v1", "image/png")},
    )
    assert portrait.status_code == 201, portrait.text
    approved = client.post(
        base + "/references",
        data={"label": "Approved previous render", "reference_role": "approved_render"},
        files={"file": ("mara-approved.png", b"approved-render-v1", "image/png")},
    )
    assert approved.status_code == 201, approved.text
    profile = client.post(base + "/visual-profile", json={
        "expected_revision": 0,
        "appearance_json": {
            "overall_description": "A woman in her early thirties with dark hair and green eyes.",
            "hair_colour": "dark brown",
            "eyes": "green",
            "distinguishing_features": "small scar over the left eyebrow",
        },
        "wardrobe_json": {"default_outfit": "dark wool coat", "continuity_rules": ["silver ring on right hand"]},
        "voice_json": {"language": "English", "quality": "low and warm"},
        "performance_json": {"posture": "guarded", "gestures": ["small precise hand movements"]},
        "prompt_guidance": "Preserve the exact face, scar, hair and silver ring.",
        "references": [
            {"asset_id": portrait.json()["id"], "usage_role": "identity_portrait", "order_index": 0},
            {"asset_id": approved.json()["id"], "usage_role": "approved_render", "order_index": 1},
        ],
    })
    assert profile.status_code == 201, profile.text

    asset = client.post(
        f"/api/projects/{project_id}/production-assets",
        data={"name": "Mara character model", "asset_kind": "character", "target_id": character_id},
        files={"file": ("mara.glb", _glb(), "model/gltf-binary")},
    )
    assert asset.status_code == 201, asset.text
    return profile.json(), portrait.json(), approved.json(), asset.json()


def test_ai_shot_package_pins_character_identity_and_reference_versions(monkeypatch, tmp_path):
    project_id, _, character_id, run_id = _production_run("AI shot package identity pinning")
    first_profile, portrait, approved, character_asset = _identity_and_asset(
        project_id, character_id, monkeypatch, tmp_path,
    )
    url = f"/api/projects/{project_id}/scene-runs/{run_id}/ai-shots"
    payload = {
        "shot_key": "scene-01-shot-01",
        "shot_order": 1,
        "title": "Mara enters the station",
        "duration_ms": 4800,
        "shot_intent": "Introduce Mara in a quiet, atmospheric wide shot.",
        "prompt": "Photorealistic live-action cinematic footage.",
        "camera_spec": {"lens_mm": 35, "framing": "wide", "movement": "slow push-in"},
        "generation_constraints": {"aspect_ratio": "16:9", "frame_rate": 24, "no_subtitles": True},
        "continuity_reference_asset_ids": [approved["id"]],
    }
    created = client.post(url, json=payload)
    assert created.status_code == 201, created.text
    first = created.json()
    manifest = first["manifest_json"]

    assert first["revision"] == 1
    assert manifest["schema"] == "storyforge.ai-shot-package"
    assert manifest["generation"]["requested_output"] == "photorealistic_live_action_video"
    assert manifest["generation"]["replace_previs_manikins_with_realistic_people"] is True
    assert manifest["shot"]["camera"]["lens_mm"] == 35
    assert manifest["characters"][0]["visual_identity"]["profile_id"] == first_profile["id"]
    assert manifest["characters"][0]["visual_identity"]["revision"] == 1
    assert manifest["characters"][0]["visual_identity"]["references"][0]["sha256"] == portrait["sha256"]
    assert manifest["characters"][0]["production_asset"]["id"] == character_asset["id"]
    assert manifest["continuity"]["previous_shot_references"][0]["sha256"] == approved["sha256"]
    assert manifest["readiness"]["ready_for_generation"] is False
    assert any("previs video" in warning for warning in manifest["readiness"]["warnings"])

    # A new character profile revision must not mutate an already prepared shot.
    profile_url = f"/api/projects/{project_id}/characters/{character_id}/visual-profile"
    changed = client.post(profile_url, json={
        "expected_revision": 1,
        "appearance_json": {"hair_colour": "auburn"},
        "prompt_guidance": "The hair colour is now auburn in the revised look.",
    })
    assert changed.status_code == 201, changed.text

    next_shot = client.post(url, json=payload)
    assert next_shot.status_code == 201, next_shot.text
    second = next_shot.json()
    assert second["revision"] == 2
    assert second["manifest_json"]["characters"][0]["visual_identity"]["revision"] == 2
    assert second["manifest_sha256"] != first["manifest_sha256"]

    archived = client.patch(
        f"/api/projects/{project_id}/characters/{character_id}/references/{portrait['id']}/archive"
    )
    assert archived.status_code == 200
    replay = client.get(f"/api/projects/{project_id}/ai-shots/{first['id']}")
    assert replay.status_code == 200
    assert replay.json()["manifest_json"]["characters"][0]["visual_identity"]["references"][0]["sha256"] == portrait["sha256"]
    assert replay.json()["manifest_sha256"] == first["manifest_sha256"]


def test_ai_shot_package_versions_listing_and_project_boundaries(monkeypatch, tmp_path):
    project_id, _, character_id, run_id = _production_run("AI shot package versions")
    _, _, approved, _ = _identity_and_asset(project_id, character_id, monkeypatch, tmp_path)
    url = f"/api/projects/{project_id}/scene-runs/{run_id}/ai-shots"
    payload = {
        "shot_key": "close-up-01",
        "shot_order": 2,
        "title": "Mara close-up",
        "duration_ms": 2200,
        "continuity_reference_asset_ids": [approved["id"]],
    }
    first = client.post(url, json=payload)
    assert first.status_code == 201, first.text
    second = client.post(url, json=payload)
    assert second.status_code == 201, second.text
    assert second.json()["revision"] == 2

    versions = client.get(f"/api/projects/{project_id}/ai-shots/{second.json()['id']}/versions")
    assert versions.status_code == 200
    assert [row["revision"] for row in versions.json()] == [2, 1]

    latest = client.get(url)
    assert latest.status_code == 200
    assert len(latest.json()) == 1
    assert latest.json()[0]["revision"] == 2

    other_project, _, _, _ = _production_run("AI shot package other project")
    foreign = client.post(
        f"/api/projects/{other_project}/scene-runs/{run_id}/ai-shots",
        json=payload,
    )
    assert foreign.status_code == 404

    invalid = client.post(url, json={**payload, "shot_key": "bad key"})
    assert invalid.status_code == 422


def test_ai_shot_package_collects_synchronized_performance_and_audio_sources(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_CAPTURE_DIR", str(tmp_path / "captures"))
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path / "media"))
    project_id, scene_id, character_id, run_id = _production_run("AI shot package performance sources")
    run_response = client.get(f"/api/projects/{project_id}/scene-runs/{run_id}")
    assert run_response.status_code == 200
    cast_id = run_response.json()["cast_members"][0]["id"]

    body = client.post(f"/api/projects/{project_id}/scene-runs/{run_id}/takes", json={
        "title": "Mara body performance",
        "cast_member_instance_id": cast_id,
        "camera_snapshot": {"preset": "close", "lens_mm": 50},
        "state_snapshot": {"blocking": "turns toward camera"},
    })
    assert body.status_code == 201, body.text
    body_finalized = client.post(
        f"/api/projects/{project_id}/takes/{body.json()['id']}/finalize",
        json={"duration_ms": 1200},
    )
    assert body_finalized.status_code == 200, body_finalized.text

    facial = client.post(f"/api/projects/{project_id}/facial-takes", json={
        "scene_run_id": run_id,
        "cast_member_instance_id": cast_id,
        "title": "Mara facial performance",
        "performer_consent_confirmed": True,
    })
    assert facial.status_code == 201, facial.text
    chunk = client.post(f"/api/projects/{project_id}/facial-takes/{facial.json()['id']}/chunks", json={
        "chunk_index": 0,
        "samples": [
            {"timestamp_ms": 0, "channels": {"jawOpen": 0.0}},
            {"timestamp_ms": 40, "channels": {"jawOpen": 0.5}},
        ],
    })
    assert chunk.status_code == 201, chunk.text
    facial_finalized = client.post(
        f"/api/projects/{project_id}/facial-takes/{facial.json()['id']}/finalize",
        json={"duration_ms": 40, "sample_count": 2},
    )
    assert facial_finalized.status_code == 200, facial_finalized.text

    composition = client.post(f"/api/projects/{project_id}/performance-compositions", json={
        "scene_run_id": run_id,
        "cast_member_instance_id": cast_id,
        "body_take_id": body.json()["id"],
        "facial_take_id": facial.json()["id"],
        "body_offset_ms": 10,
        "facial_offset_ms": 20,
        "label": "Mara synchronized performance",
    })
    assert composition.status_code == 201, composition.text

    audio = client.post(
        f"/api/projects/{project_id}/production/media",
        data={"title": "Station ambience", "duration_ms": 5000},
        files={"file": ("station.wav", b"RIFFWAVE-audio-fixture", "audio/wav")},
    )
    assert audio.status_code == 201, audio.text

    package = client.post(f"/api/projects/{project_id}/scene-runs/{run_id}/ai-shots", json={
        "shot_key": "performance-close-up",
        "shot_order": 3,
        "title": "Mara reacts",
        "duration_ms": 1200,
        "audio_reference_asset_ids": [audio.json()["id"]],
    })
    assert package.status_code == 201, package.text
    manifest = package.json()["manifest_json"]
    assert len(manifest["performances"]) == 1
    performance = manifest["performances"][0]
    assert performance["body_offset_ms"] == 10
    assert performance["facial_offset_ms"] == 20
    assert performance["body"]["id"] == body.json()["id"]
    assert performance["facial"]["id"] == facial.json()["id"]
    assert performance["facial"]["capture_chunks"][0]["sha256"] == chunk.json()["sha256"]
    assert manifest["audio"]["reference_assets"][0]["sha256"] == audio.json()["sha256"]
    assert manifest["audio"]["reference_assets"][0]["download_url"].endswith(f"/{audio.json()['id']}/download")



def test_provider_generation_brief_keeps_environment_activity_and_blocking_separate():
    from app.ai_production import _generation_brief

    brief = _generation_brief(
        {
            "title": "Evacuation",
            "intent": "A tense wide shot as people flee the station.",
            "prompt": "Photorealistic live-action footage.",
            "camera": {"framing": "wide", "movement": "handheld"},
            "duration_ms": 6000,
            "generation_constraints": {"aspect_ratio": "16:9"},
        },
        {"title": "Station evacuation", "summary": "An emergency unfolds."},
        {
            "location": {"name": "Central Station", "description": "A large urban railway station."},
            "context_snapshot": {
                "location": {"name": "Central Station", "description": "A large urban railway station."},
                "selected_conditions": {"time_of_day": "night", "weather": "rain"},
                "selected_background_activity_profile": {
                    "name": "Emergency evacuation",
                    "activities": ["people running toward exits", "staff directing passengers"],
                    "soundscape": ["alarms", "crowd shouting"],
                },
            },
        },
        [{
            "cast_member_instance": {"character_name": "Mara"},
            "visual_identity": {"revision": 3, "prompt_guidance": "Preserve her established face."},
            "story_character": {"description": "A railway officer."},
        }],
        {"people_markers": [{
            "kind": "crowd", "count": 18, "position": {"x": 40, "y": 65},
            "activity": "running toward the west exit",
        }]},
        {"reference_assets": [{"title": "Station alarm", "content_type": "audio/wav"}]},
    )

    assert brief["schema"] == "storyforge.provider-generation-brief"
    sections = brief["sections"]
    assert "Central Station" in sections["permanent_environment"]
    assert '"weather": "rain"' in sections["environment_conditions"]
    assert "Emergency evacuation" in sections["selected_background_activity"]
    assert "staff directing passengers" in sections["selected_background_activity"]
    assert '"count": 18' in sections["scene_specific_blocking"]
    assert '"Mara"' in sections["principal_character_identity"]
    assert "Station alarm" in sections["sound_and_audio_references"]
    assert "do not reduce it to crowd density" in brief["prompt_text"]



def test_ai_worker_receives_provider_ready_generation_request():
    from app.ai_production_jobs import _provider_generation_request

    manifest = {
        "shot": {"prompt": "A cinematic wide shot.", "duration_ms": 4000},
        "generation": {"requested_output": "photorealistic_live_action_video"},
        "generation_brief": {
            "prompt_text": "PRODUCTION INSTRUCTIONS\\nPreserve the scene context.",
            "sections": {"selected_background_activity": "Passengers board a train."},
            "instructions": ["Keep extras distinct from principal characters."],
        },
        "environment": {"context_snapshot": {"location": {"name": "Central Station"}}},
        "characters": [{"story_character": {"name": "Mara"}}],
        "scene_blocking": {"people_markers": [{"type": "crowd", "count": 12}]},
        "continuity": {"previous_shot_references": [{"sha256": "abc"}]},
        "audio": {"reference_assets": [{"download_url": "/signed/audio"}]},
        "production_assets": [{"id": "prop-1"}],
        "performances": [{"body": {"id": "take-1"}}],
        "previs": [{"id": "previs-1"}],
    }

    request = _provider_generation_request(manifest)
    assert request["schema"] == "storyforge.provider-generation-request"
    assert request["prompt_text"] == manifest["generation_brief"]["prompt_text"]
    assert request["sections"]["selected_background_activity"] == "Passengers board a train."
    assert request["environment"] == manifest["environment"]
    assert request["characters"] == manifest["characters"]
    assert request["scene_blocking"] == manifest["scene_blocking"]
    assert request["continuity"] == manifest["continuity"]
    assert request["audio"] == manifest["audio"]
    assert request["performances"] == manifest["performances"]

def test_ai_worker_profile_heartbeat_and_authenticated_catalog(monkeypatch):
    from app.ai_production_jobs import _worker_secret

    monkeypatch.setenv("STORYFORGE_AI_WORKER_TOKEN", "test-worker-secret")
    payload = {
        "worker_id": "render-node-3060",
        "worker_name": "RTX 3060 Render Node",
        "default_profile_id": "wan22-ti2v-5b-lowvram",
        "profiles": [{
            "profile_id": "wan22-ti2v-5b-lowvram",
            "name": "Wan 2.2 TI2V-5B · Low VRAM",
            "model_name": "Wan 2.2 TI2V-5B",
            "default_parameters": {"width": 480, "height": 272, "frame_count": 33},
        }],
    }
    unauthorized = client.post("/api/ai-production/worker/profiles/heartbeat", json=payload)
    assert unauthorized.status_code == 401
    registered = client.post(
        "/api/ai-production/worker/profiles/heartbeat", json=payload,
        headers={"X-StoryForge-Worker-Token": "test-worker-secret"},
    )
    assert registered.status_code == 200, registered.text
    assert registered.json()["profile_count"] == 1
    # Paths are not part of the accepted schema or persisted profile representation.
    unsafe = {**payload, "profiles": [{**payload["profiles"][0], "workflow_path": "/etc/private/workflow.json"}]}
    accepted = client.post(
        "/api/ai-production/worker/profiles/heartbeat", json=unsafe,
        headers={"X-StoryForge-Worker-Token": "test-worker-secret"},
    )
    assert accepted.status_code == 200, accepted.text
    assert "workflow_path" not in accepted.json()

    _production_run("AI worker profile catalog authentication")
    catalog = client.get("/api/ai-production/profiles")
    assert catalog.status_code == 200, catalog.text
    listed = [row for row in catalog.json()["profiles"] if row["profile_id"] == "wan22-ti2v-5b-lowvram"]
    assert len(listed) == 1
    assert listed[0]["available"] is True
    assert listed[0]["worker_name"] == "RTX 3060 Render Node"
    assert "workflow_path" not in listed[0]


def test_ai_worker_generation_request_supports_legacy_packages():
    from app.ai_production_jobs import _provider_generation_request

    request = _provider_generation_request({"shot": {"prompt": "Legacy shot prompt."}})
    assert request["prompt_text"] == "Legacy shot prompt."
