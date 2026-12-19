import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import (
    CharacterReferenceAsset, CharacterVisualProfileReference, CharacterVisualProfileRevision,
    NarrativeDraft, NarrativeDraftVersion, ProductionAsset, ProductionAssetBinding,
    ProductionAssetFacialRigProfile, ProductionAssetRigProfile, Project, ProjectCharacter, Storyboard,
)


def _project_with_character(title: str) -> tuple[TestClient, str, str, uuid.UUID]:
    client = TestClient(app)
    response = client.post("/api/projects", json={"title": title, "format": "movie", "category": "fiction"})
    assert response.status_code == 201
    project_id = uuid.UUID(response.json()["id"])
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        project.current_phase = "storyboard"
        character = ProjectCharacter(
            project_id=project_id, name="Mara", description="A determined investigator.",
            visual_description="Short dark hair, green coat.", personality_notes="Observant and direct.",
            controller_type="ai_agent", control_mode="autonomous",
            control_settings={"voice": "warm"}, status="active",
            created_by_user_id=project.owner_user_id,
        )
        db.add(character)
        db.flush()
        draft = NarrativeDraft(
            project_id=project_id, title="Approved narrative",
            current_version_number=1, created_by_user_id=project.owner_user_id,
        )
        db.add(draft)
        db.flush()
        narrative = NarrativeDraftVersion(
            draft_id=draft.id, version_number=1, title="Approved", content="Story",
            author_user_id=project.owner_user_id, parent_version_id=None, origin="manual",
        )
        db.add(narrative)
        db.flush()
        db.add(Storyboard(
            project_id=project_id, narrative_version_id=narrative.id,
            title="Storyboard", created_by_user_id=project.owner_user_id,
        ))
        db.commit()
        return client, str(project_id), str(character.id), project.owner_user_id


def test_character_import_copies_identity_and_visual_references(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("STORYFORGE_ASSET_DIR", str(tmp_path))
    client, source_project_id, source_character_id, owner_id = _project_with_character("Original film")
    _, target_project_id, _, _ = _project_with_character("Sequel")

    source_key = f"{source_project_id}/portrait.png"
    source_path = tmp_path / source_key
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_bytes(b"fake-image-content")
    model_key = f"{source_project_id}/character.glb"
    model_path = tmp_path / model_key
    model_path.write_bytes(b"fake-glb-model")

    with SessionLocal() as db:
        profile = CharacterVisualProfileRevision(
            project_id=uuid.UUID(source_project_id), character_id=uuid.UUID(source_character_id),
            revision=1, appearance_json={"hair": "dark"}, wardrobe_json={"coat": "green"},
            voice_json={"accent": "Swedish"}, performance_json={"mannerisms": ["observant"]},
            prompt_guidance="Keep the face consistent.", created_by_user_id=owner_id,
        )
        db.add(profile)
        db.flush()
        reference = CharacterReferenceAsset(
            project_id=uuid.UUID(source_project_id), character_id=uuid.UUID(source_character_id),
            label="Identity portrait", reference_role="identity_portrait", media_type="image",
            original_filename="portrait.png", file_format="png", content_type="image/png",
            size_bytes=len(b"fake-image-content"), sha256="a" * 64, storage_key=source_key,
            version=1, metadata_json={}, status="active", created_by_user_id=owner_id,
        )
        db.add(reference)
        db.flush()
        db.add(CharacterVisualProfileReference(
            revision_id=profile.id, asset_id=reference.id,
            usage_role="identity_portrait", order_index=0, notes="Main reference",
        ))
        model = ProductionAsset(
            project_id=uuid.UUID(source_project_id), asset_kind="character", name="Mara model",
            description="Character model", original_filename="character.glb", file_format="glb",
            content_type="model/gltf-binary", size_bytes=len(b"fake-glb-model"), sha256="b" * 64,
            storage_key=model_key, version=1, gltf_version="2.0", metadata_json={"has_skins": True},
            status="active", created_by_user_id=owner_id,
        )
        db.add(model)
        db.flush()
        db.add(ProductionAssetBinding(
            project_id=uuid.UUID(source_project_id), asset_id=model.id, target_type="character",
            target_id=uuid.UUID(source_character_id),
            transform_json={"position": [1, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]},
            updated_by_user_id=owner_id,
        ))
        db.add(ProductionAssetRigProfile(
            asset_id=model.id, revision=1, rig_signature="body-rig",
            profile_json={"root": "Hips"}, updated_by_user_id=owner_id,
        ))
        db.add(ProductionAssetFacialRigProfile(
            asset_id=model.id, revision=1, rig_signature="face-rig",
            profile_json={"jaw": "Jaw"}, updated_by_user_id=owner_id,
        ))
        db.commit()

    response = client.post(
        f"/api/projects/{target_project_id}/storyboard/characters/import",
        json={"source_project_id": source_project_id, "source_character_id": source_character_id},
    )
    assert response.status_code == 201, response.text
    imported = response.json()
    assert imported["name"] == "Mara"
    assert imported["description"] == "A determined investigator."
    assert imported["source_project_id"] == source_project_id
    assert imported["source_character_id"] == source_character_id
    assert imported["controller_type"] == "ai_agent"

    with SessionLocal() as db:
        copied_profile = db.scalar(select(CharacterVisualProfileRevision).where(
            CharacterVisualProfileRevision.character_id == uuid.UUID(imported["id"]),
        ))
        assert copied_profile is not None
        assert copied_profile.appearance_json == {"hair": "dark"}
        copied_reference = db.scalar(select(CharacterReferenceAsset).where(
            CharacterReferenceAsset.character_id == uuid.UUID(imported["id"]),
        ))
        assert copied_reference is not None
        assert copied_reference.storage_key != source_key
        assert (tmp_path / copied_reference.storage_key).read_bytes() == b"fake-image-content"
        copied_link = db.scalar(select(CharacterVisualProfileReference).where(
            CharacterVisualProfileReference.revision_id == copied_profile.id,
        ))
        assert copied_link is not None and copied_link.asset_id == copied_reference.id
        copied_binding = db.scalar(select(ProductionAssetBinding).where(
            ProductionAssetBinding.project_id == uuid.UUID(target_project_id),
            ProductionAssetBinding.target_id == uuid.UUID(imported["id"]),
            ProductionAssetBinding.target_type == "character",
        ))
        assert copied_binding is not None
        copied_model = db.get(ProductionAsset, copied_binding.asset_id)
        assert copied_model is not None and copied_model.project_id == uuid.UUID(target_project_id)
        assert (tmp_path / copied_model.storage_key).read_bytes() == b"fake-glb-model"
        assert db.scalar(select(ProductionAssetRigProfile).where(ProductionAssetRigProfile.asset_id == copied_model.id)) is not None
        assert db.scalar(select(ProductionAssetFacialRigProfile).where(ProductionAssetFacialRigProfile.asset_id == copied_model.id)) is not None

    duplicate = client.post(
        f"/api/projects/{target_project_id}/storyboard/characters/import",
        json={"source_project_id": source_project_id, "source_character_id": source_character_id},
    )
    assert duplicate.status_code == 409


def test_character_is_its_own_performance_role() -> None:
    client, project_id, character_id, _ = _project_with_character("Character role defaults")
    updated = client.patch(
        f"/api/projects/{project_id}/storyboard/characters/{character_id}",
        json={"controller_type": "user", "control_mode": "direct"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["controller_type"] == "user"
    assert updated.json()["control_mode"] == "direct"
    assert updated.json()["controller_user_id"] is not None


def test_character_import_rejects_same_project_source() -> None:
    client, project_id, character_id, _ = _project_with_character("No self import")
    response = client.post(
        f"/api/projects/{project_id}/storyboard/characters/import",
        json={"source_project_id": project_id, "source_character_id": character_id},
    )
    assert response.status_code == 422
