"""Persistent, consent-gated facial performances and versioned facial rig profiles."""
import gzip
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import (
    CastMemberInstance, FacialPerformanceChunk, FacialPerformanceTake,
    ProductionAssetFacialRigProfile, SceneRun,
)
from .production_assets import _asset_or_404, _project_access
from .projects import CurrentUser, DbSession, _membership, _project_or_404
from .schemas import (
    FacialPerformanceChunkCreate, FacialPerformanceChunkRead,
    FacialPerformanceFinalize, FacialPerformanceTakeCreate,
    FacialPerformanceTakeRead, FacialRigProfileRead, FacialRigProfileSave,
)

router = APIRouter(tags=["facial performance capture"])


def _capture_root() -> Path:
    return Path(os.getenv("STORYFORGE_CAPTURE_DIR", "/app/storage/captures")).resolve()


def _capture_path(storage_key: str) -> Path:
    root = _capture_root()
    candidate = (root / storage_key).resolve()
    if root not in candidate.parents:
        raise HTTPException(status_code=500, detail="Invalid facial capture storage key.")
    return candidate


def _take_read(take: FacialPerformanceTake) -> FacialPerformanceTakeRead:
    return FacialPerformanceTakeRead.model_validate(take, from_attributes=True)


def _take_or_404(db: Session, project_id: uuid.UUID, take_id: uuid.UUID) -> FacialPerformanceTake:
    take = db.scalar(
        select(FacialPerformanceTake)
        .join(SceneRun, SceneRun.id == FacialPerformanceTake.scene_run_id)
        .where(FacialPerformanceTake.id == take_id, SceneRun.project_id == project_id)
    )
    if take is None:
        raise HTTPException(status_code=404, detail="Facial performance take not found.")
    return take


def _chunk_read(chunk: FacialPerformanceChunk, project_id: uuid.UUID, take_id: uuid.UUID) -> FacialPerformanceChunkRead:
    return FacialPerformanceChunkRead(
        id=chunk.id, chunk_index=chunk.chunk_index, sample_count=chunk.sample_count,
        start_timestamp_ms=chunk.start_timestamp_ms, end_timestamp_ms=chunk.end_timestamp_ms,
        size_bytes=chunk.size_bytes, sha256=chunk.sha256, created_at=chunk.created_at,
        download_url=f"/api/projects/{project_id}/facial-takes/{take_id}/chunks/{chunk.id}",
    )


@router.post(
    "/api/projects/{project_id}/facial-takes",
    response_model=FacialPerformanceTakeRead,
    status_code=status.HTTP_201_CREATED,
)
def create_facial_take(project_id: uuid.UUID, payload: FacialPerformanceTakeCreate, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    member = _membership(db, project_id, user.id)
    if member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can record facial takes.")
    if not payload.performer_consent_confirmed:
        raise HTTPException(status_code=422, detail="Explicit performer consent is required before saving facial data.")
    run = db.scalar(select(SceneRun).where(SceneRun.id == payload.scene_run_id, SceneRun.project_id == project_id))
    if run is None:
        raise HTTPException(status_code=404, detail="Scene run not found in this project.")
    cast = db.scalar(select(CastMemberInstance).where(
        CastMemberInstance.id == payload.cast_member_instance_id,
        CastMemberInstance.scene_run_id == run.id,
    ))
    if cast is None:
        raise HTTPException(status_code=422, detail="Cast member must belong to the selected scene run.")
    take = FacialPerformanceTake(
        scene_run_id=run.id,
        cast_member_instance_id=cast.id,
        title=payload.title.strip(),
        status="recording",
        sample_count=0,
        metadata_json={
            "format": "storyforge.facial-performance",
            "version": 1,
            "capture_source": payload.capture_source,
            "channel_schema": payload.channel_schema,
            "coordinate_space": "normalized_blendshape_intensity",
            "sample_rate_hz": 15,
            "neutral_calibrated": payload.neutral_calibrated,
            "performer_consent_confirmed": True,
            "performer_name_snapshot": payload.performer_name_snapshot or cast.actor_name_snapshot,
            "source_video_stored": False,
        },
        created_by_user_id=user.id,
    )
    db.add(take)
    db.commit()
    db.refresh(take)
    return _take_read(take)


@router.get("/api/projects/{project_id}/facial-takes", response_model=list[FacialPerformanceTakeRead])
def list_facial_takes(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    rows = db.scalars(
        select(FacialPerformanceTake)
        .join(SceneRun, SceneRun.id == FacialPerformanceTake.scene_run_id)
        .where(SceneRun.project_id == project_id)
        .order_by(FacialPerformanceTake.created_at.desc())
    ).all()
    return [_take_read(row) for row in rows]


@router.get("/api/projects/{project_id}/facial-takes/{take_id}", response_model=FacialPerformanceTakeRead)
def get_facial_take(project_id: uuid.UUID, take_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    return _take_read(_take_or_404(db, project_id, take_id))


@router.post(
    "/api/projects/{project_id}/facial-takes/{take_id}/chunks",
    response_model=FacialPerformanceChunkRead,
    status_code=status.HTTP_201_CREATED,
)
def append_facial_chunk(
    project_id: uuid.UUID, take_id: uuid.UUID, payload: FacialPerformanceChunkCreate,
    db: DbSession, user: CurrentUser,
):
    _project_or_404(db, project_id)
    member = _membership(db, project_id, user.id)
    if member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can append facial samples.")
    take = _take_or_404(db, project_id, take_id)
    if take.status != "recording":
        raise HTTPException(status_code=409, detail="Finalized facial takes are immutable.")
    previous = db.scalar(
        select(FacialPerformanceChunk).where(FacialPerformanceChunk.take_id == take.id)
        .order_by(FacialPerformanceChunk.chunk_index.desc()).limit(1)
    )
    expected_index = previous.chunk_index + 1 if previous else 0
    if payload.chunk_index != expected_index:
        raise HTTPException(status_code=409, detail=f"Expected facial chunk index {expected_index}.")
    samples = [sample.model_dump() for sample in payload.samples]
    timestamps = [sample["timestamp_ms"] for sample in samples]
    if previous and timestamps[0] < previous.end_timestamp_ms:
        raise HTTPException(status_code=422, detail="Facial timestamps must be monotonic across chunks.")
    raw = json.dumps(samples, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(raw) > 256 * 1024:
        raise HTTPException(status_code=413, detail="A facial capture chunk cannot exceed 256 KiB uncompressed.")
    compressed = gzip.compress(raw, compresslevel=6)
    chunk_id = uuid.uuid4()
    storage_key = f"facial/{project_id}/{take.id}/{chunk_id}.json.gz"
    destination = _capture_path(storage_key)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(compressed)
    chunk = FacialPerformanceChunk(
        id=chunk_id, take_id=take.id, chunk_index=payload.chunk_index,
        storage_key=storage_key, sha256=hashlib.sha256(compressed).hexdigest(),
        size_bytes=len(compressed), sample_count=len(samples),
        start_timestamp_ms=timestamps[0], end_timestamp_ms=timestamps[-1],
    )
    try:
        db.add(chunk)
        take.sample_count += len(samples)
        db.commit()
        db.refresh(chunk)
    except Exception:
        db.rollback()
        destination.unlink(missing_ok=True)
        raise
    return _chunk_read(chunk, project_id, take.id)


@router.get("/api/projects/{project_id}/facial-takes/{take_id}/chunks", response_model=list[FacialPerformanceChunkRead])
def list_facial_chunks(project_id: uuid.UUID, take_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    take = _take_or_404(db, project_id, take_id)
    chunks = db.scalars(
        select(FacialPerformanceChunk).where(FacialPerformanceChunk.take_id == take.id)
        .order_by(FacialPerformanceChunk.chunk_index)
    ).all()
    return [_chunk_read(chunk, project_id, take.id) for chunk in chunks]


@router.get("/api/projects/{project_id}/facial-takes/{take_id}/chunks/{chunk_id}")
def download_facial_chunk(
    project_id: uuid.UUID, take_id: uuid.UUID, chunk_id: uuid.UUID,
    db: DbSession, user: CurrentUser,
):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    chunk = db.scalar(
        select(FacialPerformanceChunk)
        .join(FacialPerformanceTake, FacialPerformanceTake.id == FacialPerformanceChunk.take_id)
        .join(SceneRun, SceneRun.id == FacialPerformanceTake.scene_run_id)
        .where(
            FacialPerformanceChunk.id == chunk_id,
            FacialPerformanceChunk.take_id == take_id,
            SceneRun.project_id == project_id,
        )
    )
    if chunk is None:
        raise HTTPException(status_code=404, detail="Facial capture chunk not found.")
    path = _capture_path(chunk.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Facial capture chunk is missing from storage.")
    compressed = path.read_bytes()
    if hashlib.sha256(compressed).hexdigest() != chunk.sha256:
        raise HTTPException(status_code=500, detail="Facial capture chunk integrity check failed.")
    try:
        json.loads(gzip.decompress(compressed).decode("utf-8"))
    except (OSError, EOFError, UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="Facial capture chunk cannot be decoded.")
    return Response(content=compressed, media_type="application/gzip", headers={
        "Content-Disposition": f'attachment; filename="facial-chunk-{chunk.chunk_index}.json.gz"',
        "X-Content-SHA256": chunk.sha256,
    })


@router.post("/api/projects/{project_id}/facial-takes/{take_id}/finalize", response_model=FacialPerformanceTakeRead)
def finalize_facial_take(
    project_id: uuid.UUID, take_id: uuid.UUID, payload: FacialPerformanceFinalize,
    db: DbSession, user: CurrentUser,
):
    _project_or_404(db, project_id)
    member = _membership(db, project_id, user.id)
    if member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can finalize facial takes.")
    take = _take_or_404(db, project_id, take_id)
    if take.status != "recording":
        raise HTTPException(status_code=409, detail="Facial take has already been finalized.")
    chunks = db.scalars(
        select(FacialPerformanceChunk).where(FacialPerformanceChunk.take_id == take.id)
        .order_by(FacialPerformanceChunk.chunk_index)
    ).all()
    count = sum(chunk.sample_count for chunk in chunks)
    if not chunks or count != payload.sample_count or count != take.sample_count:
        raise HTTPException(status_code=422, detail="Final sample count does not match the stored chunks.")
    if payload.duration_ms < chunks[-1].end_timestamp_ms:
        raise HTTPException(status_code=422, detail="Take duration cannot end before the final facial sample.")
    take.duration_ms = payload.duration_ms
    take.status = "finalized"
    take.finalized_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(take)
    return _take_read(take)


def _facial_profile_read(asset, row: ProductionAssetFacialRigProfile) -> FacialRigProfileRead:
    return FacialRigProfileRead(
        asset_id=asset.id, asset_version=asset.version, revision=row.revision,
        rig_signature=row.rig_signature, profile=row.profile_json,
        updated_by_user_id=row.updated_by_user_id, updated_at=row.created_at,
    )


def _latest_facial_profile(db: Session, asset_id: uuid.UUID) -> ProductionAssetFacialRigProfile | None:
    return db.scalar(
        select(ProductionAssetFacialRigProfile)
        .where(ProductionAssetFacialRigProfile.asset_id == asset_id)
        .order_by(ProductionAssetFacialRigProfile.revision.desc()).limit(1)
    )


def _facial_character_asset(db: Session, project_id: uuid.UUID, asset_id: uuid.UUID):
    asset = _asset_or_404(db, project_id, asset_id)
    if asset.asset_kind != "character":
        raise HTTPException(status_code=422, detail="Facial rig profiles can only be attached to character assets.")
    return asset


@router.get("/api/projects/{project_id}/production-assets/{asset_id}/facial-rig-profile", response_model=FacialRigProfileRead | None)
def get_facial_rig_profile(project_id: uuid.UUID, asset_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    asset = _facial_character_asset(db, project_id, asset_id)
    row = _latest_facial_profile(db, asset.id)
    return _facial_profile_read(asset, row) if row else None


@router.get("/api/projects/{project_id}/production-assets/{asset_id}/facial-rig-profile/versions", response_model=list[FacialRigProfileRead])
def list_facial_rig_profile_versions(project_id: uuid.UUID, asset_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    asset = _facial_character_asset(db, project_id, asset_id)
    rows = db.scalars(
        select(ProductionAssetFacialRigProfile)
        .where(ProductionAssetFacialRigProfile.asset_id == asset.id)
        .order_by(ProductionAssetFacialRigProfile.revision.desc()).limit(100)
    ).all()
    return [_facial_profile_read(asset, row) for row in rows]


@router.put("/api/projects/{project_id}/production-assets/{asset_id}/facial-rig-profile", response_model=FacialRigProfileRead)
def save_facial_rig_profile(
    project_id: uuid.UUID, asset_id: uuid.UUID, payload: FacialRigProfileSave,
    db: DbSession, user: CurrentUser,
):
    _project_access(db, project_id, user.id, write=True)
    asset = _facial_character_asset(db, project_id, asset_id)
    if asset.status != "active":
        raise HTTPException(status_code=409, detail="Archived character assets cannot receive facial rig profile changes.")
    latest = _latest_facial_profile(db, asset.id)
    current_revision = latest.revision if latest else 0
    if payload.expected_revision != current_revision:
        raise HTTPException(status_code=409, detail={
            "message": "Facial rig profile changed since it was loaded. Reload before saving.",
            "current_revision": current_revision,
        })
    row = ProductionAssetFacialRigProfile(
        asset_id=asset.id, revision=current_revision + 1, rig_signature=payload.rig_signature,
        profile_json=payload.profile, updated_by_user_id=user.id,
    )
    db.add(row)
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        latest = _latest_facial_profile(db, asset.id)
        raise HTTPException(status_code=409, detail={
            "message": "Another collaborator saved this facial rig profile. Reload before saving.",
            "current_revision": latest.revision if latest else 0,
        })
    return _facial_profile_read(asset, row)
