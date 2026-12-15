import json
import struct
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import CastMemberInstance, ProjectLocation, SceneRun, StoryboardScene, VideoRenderJob
from test_audio_pipeline import _production_sequence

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


def test_headless_3d_manifest_snapshots_assigned_asset_version_and_transform(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_ASSET_DIR", str(tmp_path))
    project_id, sequence = _production_sequence("M4.5 renderer asset snapshot")
    sequence_detail = client.get(f"/api/projects/{project_id}/edit-sequences/{sequence['id']}")
    assert sequence_detail.status_code == 200, sequence_detail.text
    scene_id = sequence_detail.json()["items"][0]["scene_id"]

    with SessionLocal() as db:
        run = db.scalar(select(SceneRun).where(SceneRun.scene_id == uuid.UUID(scene_id)))
        assert run is not None
        member = db.scalar(select(CastMemberInstance).where(CastMemberInstance.scene_run_id == run.id))
        assert member is not None
        character_id = str(member.character_id)
        scene = db.get(StoryboardScene, uuid.UUID(scene_id))
        location = ProjectLocation(
            project_id=uuid.UUID(project_id), name="Rainy market square",
            description="A crowded old-town market surrounded by stone buildings.",
            environment_type="urban", time_period="late autumn",
            visual_notes="Wet cobblestones, warm shop windows, muted overcast light.",
            background_activity_profiles=[{"name": "market crowd", "density": "medium"}],
            condition_presets=[{"name": "rain", "weather": "rain"}],
            environment_elements=[{"name": "market stalls", "count": 6}],
            layout_map={"north": "arcade", "center": "fountain"},
            created_by_user_id=run.created_by_user_id,
        )
        db.add(location)
        db.flush()
        scene.location_id = location.id
        scene.environment_conditions = {"time_of_day": "dusk", "season": "autumn", "weather": "rain"}
        db.commit()
        location_id = str(location.id)

    reference = client.post(
        f"/api/projects/{project_id}/characters/{character_id}/references",
        data={"label": "Approved identity portrait", "reference_role": "identity_portrait"},
        files={"file": ("lead.png", b"identity-reference-bytes", "image/png")},
    )
    assert reference.status_code == 201, reference.text
    profile = client.post(
        f"/api/projects/{project_id}/characters/{character_id}/visual-profile",
        json={
            "expected_revision": 0,
            "appearance_json": {"hair": "dark brown", "scar": "left eyebrow"},
            "wardrobe_json": {"default": "charcoal coat"},
            "prompt_guidance": "Keep the eyebrow scar and facial proportions consistent.",
            "references": [{"asset_id": reference.json()["id"], "usage_role": "identity_portrait", "order_index": 0}],
        },
    )
    assert profile.status_code == 201, profile.text

    asset_response = client.post(
        f"/api/projects/{project_id}/production-assets",
        data={"name": "Lead mesh", "asset_kind": "character", "target_id": character_id},
        files={"file": ("lead.glb", _glb(), "model/gltf-binary")},
    )
    assert asset_response.status_code == 201, asset_response.text
    asset = asset_response.json()

    bindings = client.get(f"/api/projects/{project_id}/production-assets/bindings")
    binding = next(row for row in bindings.json() if row["asset_id"] == asset["id"])
    placement = {"position": [2, 0.25, -1], "rotation": [0, 1.2, 0], "scale": [1.5, 1.5, 1.5]}
    updated = client.patch(
        f"/api/projects/{project_id}/production-assets/bindings/{binding['id']}/transform",
        json=placement,
    )
    assert updated.status_code == 200, updated.text

    queued = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/scene-renders?renderer=3d",
    )
    assert queued.status_code == 202, queued.text
    with SessionLocal() as db:
        job = db.get(VideoRenderJob, uuid.UUID(queued.json()["id"]))
        assert job is not None
        manifest = job.render_manifest

    assert manifest["format_version"] == 4
    assert "audio_tracks" in manifest
    assert manifest["asset_snapshot_version"] == 2
    assert manifest["character_identity_snapshot_version"] == 1
    assert manifest["environment_snapshot_version"] == 1
    clip_assets = manifest["clips"][0]["production_assets"]
    assert len(clip_assets) == 1
    snapshot = clip_assets[0]
    assert snapshot["asset_id"] == asset["id"]
    assert snapshot["version"] == asset["version"]
    assert snapshot["sha256"] == asset["sha256"]
    assert snapshot["storage_key"] == f"{project_id}/{asset['id']}.glb"
    assert snapshot["transform"] == placement
    assert snapshot["render_url"].endswith(f"/{asset['id']}.glb")

    character_snapshot = manifest["clips"][0]["character_identity"][0]
    assert character_snapshot["character_id"] == character_id
    assert character_snapshot["profile_revision"] == 1
    assert character_snapshot["appearance"]["scar"] == "left eyebrow"
    assert character_snapshot["references"][0]["asset_id"] == reference.json()["id"]
    assert character_snapshot["references"][0]["sha256"] == reference.json()["sha256"]
    assert character_snapshot["references"][0]["usage_role"] == "identity_portrait"

    environment = manifest["clips"][0]["environment_snapshot"]
    assert environment["location_id"] == location_id
    assert environment["name"] == "Rainy market square"
    assert environment["environment_elements"] == [{"name": "market stalls", "count": 6}]
    assert environment["scene_conditions"] == {"time_of_day": "dusk", "season": "autumn", "weather": "rain"}
