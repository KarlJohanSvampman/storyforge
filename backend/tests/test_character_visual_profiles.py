import uuid

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Project, ProjectCharacter
from test_audio_pipeline import _production_sequence

client = TestClient(app)


def _character(project_id: str) -> str:
    with SessionLocal() as db:
        project = db.get(Project, uuid.UUID(project_id))
        character = ProjectCharacter(
            project_id=project.id,
            name="Mara",
            created_by_user_id=project.owner_user_id,
        )
        db.add(character)
        db.commit()
        db.refresh(character)
        return str(character.id)


def _upload_reference(url: str, label: str, role: str, filename: str, content: bytes, mime: str):
    return client.post(
        url,
        data={"label": label, "reference_role": role},
        files={"file": (filename, content, mime)},
    )


def test_character_visual_profile_versions_and_reference_assets(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_ASSET_DIR", str(tmp_path))
    project_id, _ = _production_sequence("Character visual identity")
    character_id = _character(project_id)
    base_url = f"/api/projects/{project_id}/characters/{character_id}"
    references_url = base_url + "/references"
    profile_url = base_url + "/visual-profile"

    portrait = _upload_reference(
        references_url, "Master portrait", "identity_portrait",
        "mara-front.png", b"image-reference-v1", "image/png",
    )
    assert portrait.status_code == 201, portrait.text
    portrait_asset = portrait.json()
    assert portrait_asset["media_type"] == "image"
    assert portrait_asset["version"] == 1
    assert (tmp_path / "character-references" / project_id / f"{portrait_asset['id']}.png").is_file()

    voice = _upload_reference(
        references_url, "Voice sample", "voice_sample",
        "mara-voice.wav", b"voice-reference", "audio/wav",
    )
    assert voice.status_code == 201, voice.text
    assert voice.json()["media_type"] == "audio"

    first = client.post(profile_url, json={
        "expected_revision": 0,
        "appearance_json": {
            "age_appearance": "early thirties",
            "hair": {"colour": "dark brown", "style": "shoulder length"},
            "eyes": "green",
            "face": "oval with a small scar over the left eyebrow",
            "body": {"build": "slim", "height": "average"},
        },
        "wardrobe_json": {"default_outfit": "dark wool coat", "continuity_rules": ["silver ring on right hand"]},
        "voice_json": {"language": "English", "quality": "low, warm, slightly breathy"},
        "performance_json": {"posture": "guarded", "gestures": ["small precise hand movements"]},
        "prompt_guidance": "Preserve the exact facial identity and the small eyebrow scar.",
        "references": [
            {"asset_id": portrait_asset["id"], "usage_role": "identity_portrait", "order_index": 0},
            {"asset_id": voice.json()["id"], "usage_role": "voice_sample", "order_index": 1},
        ],
    })
    assert first.status_code == 201, first.text
    assert first.json()["revision"] == 1
    assert len(first.json()["references"]) == 2
    assert first.json()["references"][0]["asset"]["sha256"] == portrait_asset["sha256"]

    next_portrait = _upload_reference(
        references_url, "Master portrait", "identity_portrait",
        "mara-front-v2.png", b"image-reference-v2", "image/png",
    )
    assert next_portrait.status_code == 201
    assert next_portrait.json()["version"] == 2

    second = client.post(profile_url, json={
        "expected_revision": 1,
        "appearance_json": {"hair": {"colour": "dark brown", "style": "shoulder length"}},
        "wardrobe_json": {"default_outfit": "dark wool coat"},
        "references": [
            {"asset_id": next_portrait.json()["id"], "usage_role": "identity_portrait", "order_index": 0},
            {"asset_id": portrait_asset["id"], "usage_role": "previous_shot", "order_index": 1},
        ],
    })
    assert second.status_code == 201, second.text
    assert second.json()["revision"] == 2

    history = client.get(profile_url + "/versions")
    assert history.status_code == 200
    assert [item["revision"] for item in history.json()] == [2, 1]
    assert history.json()[1]["appearance_json"]["age_appearance"] == "early thirties"

    stale = client.post(profile_url, json={"expected_revision": 1})
    assert stale.status_code == 409

    downloaded = client.get(base_url + f"/references/{portrait_asset['id']}/download")
    assert downloaded.status_code == 200
    assert downloaded.content == b"image-reference-v1"


def test_character_visual_profile_rejects_foreign_assets_and_wrong_media(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_ASSET_DIR", str(tmp_path))
    project_id, _ = _production_sequence("Character reference boundaries")
    first_character = _character(project_id)
    second_character = _character(project_id)
    first_url = f"/api/projects/{project_id}/characters/{first_character}"
    second_url = f"/api/projects/{project_id}/characters/{second_character}"

    foreign = _upload_reference(
        first_url + "/references", "Portrait", "identity_portrait",
        "portrait.png", b"portrait", "image/png",
    )
    assert foreign.status_code == 201

    wrong_usage = client.post(first_url + "/visual-profile", json={
        "expected_revision": 0,
        "references": [{"asset_id": foreign.json()["id"], "usage_role": "voice_sample"}],
    })
    assert wrong_usage.status_code == 422

    rejected = client.post(second_url + "/visual-profile", json={
        "expected_revision": 0,
        "references": [{"asset_id": foreign.json()["id"], "usage_role": "identity_portrait"}],
    })
    assert rejected.status_code == 422

    wrong_media = _upload_reference(
        first_url + "/references", "Bad voice", "voice_sample",
        "voice.png", b"not-audio", "image/png",
    )
    assert wrong_media.status_code == 422

    unsupported = _upload_reference(
        first_url + "/references", "Unsupported", "other",
        "script.exe", b"nope", "application/octet-stream",
    )
    assert unsupported.status_code == 415


def test_character_reference_archive_preserves_existing_profile_snapshot(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_ASSET_DIR", str(tmp_path))
    project_id, _ = _production_sequence("Character reference archive")
    character_id = _character(project_id)
    base_url = f"/api/projects/{project_id}/characters/{character_id}"
    uploaded = _upload_reference(
        base_url + "/references", "Approved still", "approved_render",
        "approved.png", b"approved-still", "image/png",
    )
    assert uploaded.status_code == 201
    asset_id = uploaded.json()["id"]

    saved = client.post(base_url + "/visual-profile", json={
        "expected_revision": 0,
        "references": [{"asset_id": asset_id, "usage_role": "approved_render"}],
    })
    assert saved.status_code == 201

    archived = client.patch(base_url + f"/references/{asset_id}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert client.get(base_url + "/references").json() == []
    # Historical profiles retain the exact reference even after it is archived.
    history = client.get(base_url + "/visual-profile/versions")
    assert history.status_code == 200
    assert history.json()[0]["references"][0]["asset"]["status"] == "archived"
