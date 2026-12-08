"""Persistent visual identity profiles and reference media for StoryForge characters."""
import hashlib
import os
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    CharacterReferenceAsset,
    CharacterVisualProfileReference,
    CharacterVisualProfileRevision,
    ProjectCharacter,
)
from .projects import CurrentUser, DbSession, _membership, _project_or_404
from .schemas import (
    CharacterReferenceAssetRead,
    CharacterVisualProfileCreate,
    CharacterVisualProfileRead,
)

router = APIRouter(
    prefix="/api/projects/{project_id}/characters/{character_id}",
    tags=["character visual identity"],
)

MAX_REFERENCE_BYTES = 250 * 1024 * 1024
ALLOWED_FILES = {
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".webp": ("image", "image/webp"),
    ".mp4": ("video", "video/mp4"),
    ".mov": ("video", "video/quicktime"),
    ".webm": ("video", "video/webm"),
    ".wav": ("audio", "audio/wav"),
    ".mp3": ("audio", "audio/mpeg"),
    ".m4a": ("audio", "audio/mp4"),
    ".ogg": ("audio", "audio/ogg"),
}
REFERENCE_ROLES = {
    "identity_portrait", "turnaround", "expression", "wardrobe",
    "movement", "approved_render", "previous_shot", "voice_sample", "other",
}


def _access(db: Session, project_id: uuid.UUID, character_id: uuid.UUID, user_id: uuid.UUID, *, write: bool = False):
    project = _project_or_404(db, project_id)
    membership = _membership(db, project_id, user_id)
    character = db.scalar(select(ProjectCharacter).where(
        ProjectCharacter.id == character_id,
        ProjectCharacter.project_id == project_id,
    ))
    if character is None:
        raise HTTPException(status_code=404, detail="Character not found in this project.")
    if character.status != "active":
        raise HTTPException(status_code=409, detail="Archived characters are read-only.")
    if write and membership.role == "viewer":
        raise HTTPException(status_code=403, detail="Viewers cannot modify character visual identity.")
    if write and project.current_phase == "published":
        raise HTTPException(status_code=409, detail="Character visual identity is read-only after publication.")
    return project, character


def _storage_path(storage_key: str) -> Path:
    root = Path(os.getenv("STORYFORGE_ASSET_DIR", "/app/storage/assets")).resolve()
    candidate = (root / storage_key).resolve()
    if root not in candidate.parents:
        raise HTTPException(status_code=500, detail="Invalid reference asset storage key.")
    return candidate


def _asset_read(asset: CharacterReferenceAsset) -> CharacterReferenceAssetRead:
    return CharacterReferenceAssetRead(
        id=asset.id,
        project_id=asset.project_id,
        character_id=asset.character_id,
        label=asset.label,
        reference_role=asset.reference_role,
        media_type=asset.media_type,
        original_filename=asset.original_filename,
        file_format=asset.file_format,
        content_type=asset.content_type,
        size_bytes=asset.size_bytes,
        sha256=asset.sha256,
        version=asset.version,
        metadata_json=asset.metadata_json or {},
        status=asset.status,
        download_url=f"/api/projects/{asset.project_id}/characters/{asset.character_id}/references/{asset.id}/download",
        created_by_user_id=asset.created_by_user_id,
        created_at=asset.created_at,
    )


def _profile_read(db: Session, revision: CharacterVisualProfileRevision) -> CharacterVisualProfileRead:
    links = db.scalars(
        select(CharacterVisualProfileReference)
        .where(CharacterVisualProfileReference.revision_id == revision.id)
        .order_by(CharacterVisualProfileReference.order_index, CharacterVisualProfileReference.id)
    ).all()
    references = []
    for link in links:
        asset = db.get(CharacterReferenceAsset, link.asset_id)
        if asset is not None:
            references.append({
                "asset": _asset_read(asset),
                "usage_role": link.usage_role,
                "order_index": link.order_index,
                "notes": link.notes,
            })
    return CharacterVisualProfileRead(
        id=revision.id,
        project_id=revision.project_id,
        character_id=revision.character_id,
        revision=revision.revision,
        appearance_json=revision.appearance_json or {},
        wardrobe_json=revision.wardrobe_json or {},
        voice_json=revision.voice_json or {},
        performance_json=revision.performance_json or {},
        prompt_guidance=revision.prompt_guidance,
        references=references,
        created_by_user_id=revision.created_by_user_id,
        created_at=revision.created_at,
    )


def _latest_profile(db: Session, character_id: uuid.UUID):
    return db.scalar(
        select(CharacterVisualProfileRevision)
        .where(CharacterVisualProfileRevision.character_id == character_id)
        .order_by(CharacterVisualProfileRevision.revision.desc())
        .limit(1)
    )


@router.get("/visual-profile", response_model=CharacterVisualProfileRead | None)
def get_visual_profile(project_id: uuid.UUID, character_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, character_id, user.id)
    revision = _latest_profile(db, character_id)
    return _profile_read(db, revision) if revision else None


@router.get("/visual-profile/versions", response_model=list[CharacterVisualProfileRead])
def list_visual_profile_versions(project_id: uuid.UUID, character_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, character_id, user.id)
    revisions = db.scalars(
        select(CharacterVisualProfileRevision)
        .where(CharacterVisualProfileRevision.character_id == character_id)
        .order_by(CharacterVisualProfileRevision.revision.desc())
    ).all()
    return [_profile_read(db, revision) for revision in revisions]


@router.post("/visual-profile", response_model=CharacterVisualProfileRead, status_code=status.HTTP_201_CREATED)
def create_visual_profile_revision(
    project_id: uuid.UUID,
    character_id: uuid.UUID,
    payload: CharacterVisualProfileCreate,
    db: DbSession,
    user: CurrentUser,
):
    _access(db, project_id, character_id, user.id, write=True)
    latest = _latest_profile(db, character_id)
    current_revision = latest.revision if latest else 0
    if payload.expected_revision != current_revision:
        raise HTTPException(
            status_code=409,
            detail=f"Visual profile changed. Expected revision {payload.expected_revision}, current revision is {current_revision}.",
        )

    reference_ids = [item.asset_id for item in payload.references]
    if len(reference_ids) != len(set(reference_ids)):
        raise HTTPException(status_code=422, detail="A reference asset can only appear once in a profile revision.")
    assets = {}
    if reference_ids:
        found = db.scalars(select(CharacterReferenceAsset).where(
            CharacterReferenceAsset.id.in_(reference_ids),
            CharacterReferenceAsset.project_id == project_id,
            CharacterReferenceAsset.character_id == character_id,
            CharacterReferenceAsset.status == "active",
        )).all()
        assets = {asset.id: asset for asset in found}
        if len(assets) != len(reference_ids):
            raise HTTPException(status_code=422, detail="Every profile reference must be an active asset belonging to this character.")
        for item in payload.references:
            media_type = assets[item.asset_id].media_type
            if item.usage_role == "voice_sample" and media_type != "audio":
                raise HTTPException(status_code=422, detail="Voice sample references must use audio assets.")
            if item.usage_role == "movement" and media_type != "video":
                raise HTTPException(status_code=422, detail="Movement references must use video assets.")
            if item.usage_role in {"identity_portrait", "turnaround", "expression", "wardrobe"} and media_type != "image":
                raise HTTPException(status_code=422, detail=f"{item.usage_role} references must use image assets.")
            if item.usage_role in {"approved_render", "previous_shot"} and media_type == "audio":
                raise HTTPException(status_code=422, detail=f"{item.usage_role} references must use image or video assets.")

    revision = CharacterVisualProfileRevision(
        project_id=project_id,
        character_id=character_id,
        revision=current_revision + 1,
        appearance_json=payload.appearance_json,
        wardrobe_json=payload.wardrobe_json,
        voice_json=payload.voice_json,
        performance_json=payload.performance_json,
        prompt_guidance=payload.prompt_guidance.strip(),
        created_by_user_id=user.id,
    )
    db.add(revision)
    db.flush()
    for item in payload.references:
        db.add(CharacterVisualProfileReference(
            revision_id=revision.id,
            asset_id=item.asset_id,
            usage_role=item.usage_role,
            order_index=item.order_index,
            notes=item.notes.strip(),
        ))
    db.commit()
    db.refresh(revision)
    return _profile_read(db, revision)


@router.get("/references", response_model=list[CharacterReferenceAssetRead])
def list_character_references(project_id: uuid.UUID, character_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, character_id, user.id)
    assets = db.scalars(select(CharacterReferenceAsset).where(
        CharacterReferenceAsset.project_id == project_id,
        CharacterReferenceAsset.character_id == character_id,
        CharacterReferenceAsset.status == "active",
    ).order_by(CharacterReferenceAsset.label, CharacterReferenceAsset.version.desc())).all()
    return [_asset_read(asset) for asset in assets]


@router.post("/references", response_model=CharacterReferenceAssetRead, status_code=status.HTTP_201_CREATED)
async def upload_character_reference(
    project_id: uuid.UUID,
    character_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    label: str = Form(..., min_length=1, max_length=160),
    reference_role: str = Form(...),
    file: UploadFile = File(...),
):
    _access(db, project_id, character_id, user.id, write=True)
    label = label.strip()
    if not label:
        raise HTTPException(status_code=422, detail="Reference label cannot be blank.")
    if reference_role not in REFERENCE_ROLES:
        raise HTTPException(status_code=422, detail="Unsupported character reference role.")

    filename = Path(file.filename or "").name
    extension = Path(filename).suffix.lower()
    file_info = ALLOWED_FILES.get(extension)
    if file_info is None:
        raise HTTPException(status_code=415, detail="Supported references are PNG/JPEG/WebP images, MP4/MOV/WebM video and WAV/MP3/M4A/OGG audio.")
    media_type, content_type = file_info
    if reference_role == "voice_sample" and media_type != "audio":
        raise HTTPException(status_code=422, detail="Voice samples must be audio files.")
    if reference_role == "movement" and media_type != "video":
        raise HTTPException(status_code=422, detail="Movement references must be video files.")
    if reference_role in {"identity_portrait", "turnaround", "expression", "wardrobe"} and media_type != "image":
        raise HTTPException(status_code=422, detail=f"{reference_role} references must be images.")
    if reference_role in {"approved_render", "previous_shot"} and media_type == "audio":
        raise HTTPException(status_code=422, detail=f"{reference_role} references must be images or videos.")

    chunks = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_REFERENCE_BYTES:
            raise HTTPException(status_code=413, detail="Character reference files are limited to 250 MiB.")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=422, detail="The uploaded reference is empty.")

    version = (db.scalar(select(func.max(CharacterReferenceAsset.version)).where(
        CharacterReferenceAsset.character_id == character_id,
        CharacterReferenceAsset.label == label,
    )) or 0) + 1
    asset_id = uuid.uuid4()
    storage_key = f"character-references/{project_id}/{asset_id}.{extension[1:]}"
    destination = _storage_path(storage_key)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    asset = CharacterReferenceAsset(
        id=asset_id,
        project_id=project_id,
        character_id=character_id,
        label=label,
        reference_role=reference_role,
        media_type=media_type,
        original_filename=filename,
        file_format=extension[1:],
        content_type=content_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_key=storage_key,
        version=version,
        metadata_json={},
        created_by_user_id=user.id,
    )
    try:
        db.add(asset)
        db.commit()
        db.refresh(asset)
    except Exception:
        db.rollback()
        destination.unlink(missing_ok=True)
        raise
    return _asset_read(asset)


@router.get("/references/{asset_id}/download")
def download_character_reference(project_id: uuid.UUID, character_id: uuid.UUID, asset_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, character_id, user.id)
    asset = db.scalar(select(CharacterReferenceAsset).where(
        CharacterReferenceAsset.id == asset_id,
        CharacterReferenceAsset.project_id == project_id,
        CharacterReferenceAsset.character_id == character_id,
    ))
    if asset is None:
        raise HTTPException(status_code=404, detail="Character reference not found.")
    path = _storage_path(asset.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Character reference file is missing from storage.")
    return FileResponse(path, media_type=asset.content_type, filename=asset.original_filename)


@router.patch("/references/{asset_id}/archive", response_model=CharacterReferenceAssetRead)
def archive_character_reference(project_id: uuid.UUID, character_id: uuid.UUID, asset_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, character_id, user.id, write=True)
    asset = db.scalar(select(CharacterReferenceAsset).where(
        CharacterReferenceAsset.id == asset_id,
        CharacterReferenceAsset.project_id == project_id,
        CharacterReferenceAsset.character_id == character_id,
    ))
    if asset is None:
        raise HTTPException(status_code=404, detail="Character reference not found.")
    asset.status = "archived"
    db.commit()
    db.refresh(asset)
    return _asset_read(asset)
