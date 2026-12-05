"""Versioned alignment of independent body and facial performance takes."""
import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from .models import (
    CastMemberInstance, FacialPerformanceTake, PerformanceCompositionRevision,
    PerformanceTake, ProductionMediaAsset, SceneRun, SceneScriptElement, SceneScriptVersion,
)
from .projects import CurrentUser, DbSession, _membership, _project_or_404

router = APIRouter(tags=["performance composition"])


class CompositionCreate(BaseModel):
    scene_run_id: uuid.UUID
    cast_member_instance_id: uuid.UUID
    body_take_id: uuid.UUID
    facial_take_id: uuid.UUID
    body_offset_ms: int = Field(default=0, ge=-3_600_000, le=3_600_000)
    facial_offset_ms: int = Field(default=0, ge=-3_600_000, le=3_600_000)
    voice_asset_id: uuid.UUID | None = None
    voice_offset_ms: int = Field(default=0, ge=-3_600_000, le=3_600_000)
    dialogue_element_id: uuid.UUID | None = None
    label: str = Field(default="Synchronized performance", min_length=1, max_length=160)


class CompositionRevisionCreate(BaseModel):
    expected_revision: int = Field(ge=1)
    body_take_id: uuid.UUID
    facial_take_id: uuid.UUID
    body_offset_ms: int = Field(default=0, ge=-3_600_000, le=3_600_000)
    facial_offset_ms: int = Field(default=0, ge=-3_600_000, le=3_600_000)
    voice_asset_id: uuid.UUID | None = None
    voice_offset_ms: int = Field(default=0, ge=-3_600_000, le=3_600_000)
    dialogue_element_id: uuid.UUID | None = None
    label: str = Field(default="Synchronized performance", min_length=1, max_length=160)


def _access(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, *, write: bool = False):
    _project_or_404(db, project_id)
    member = _membership(db, project_id, user_id)
    if write and member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can compose performances.")


def _latest(db: Session, project_id: uuid.UUID, composition_id: uuid.UUID):
    rows = db.scalars(
        select(PerformanceCompositionRevision)
        .where(PerformanceCompositionRevision.project_id == project_id,
               PerformanceCompositionRevision.composition_id == composition_id)
        .order_by(PerformanceCompositionRevision.revision.desc())
    ).all()
    if not rows:
        raise HTTPException(status_code=404, detail="Performance composition not found.")
    return rows[0], rows


def _validate_sources(db: Session, project_id: uuid.UUID, run_id: uuid.UUID, cast_id: uuid.UUID,
                      body_id: uuid.UUID, face_id: uuid.UUID, voice_asset_id: uuid.UUID | None = None,
                      dialogue_element_id: uuid.UUID | None = None):
    run = db.scalar(select(SceneRun).where(SceneRun.id == run_id, SceneRun.project_id == project_id))
    if run is None:
        raise HTTPException(status_code=404, detail="Scene run not found in this project.")
    cast = db.scalar(select(CastMemberInstance).where(
        CastMemberInstance.id == cast_id, CastMemberInstance.scene_run_id == run_id,
        CastMemberInstance.instance_status == "ready",
    ))
    if cast is None:
        raise HTTPException(status_code=422, detail="Cast member must belong to this scene run and be active.")
    body = db.scalar(select(PerformanceTake).where(
        PerformanceTake.id == body_id, PerformanceTake.scene_run_id == run_id,
        PerformanceTake.cast_member_instance_id == cast_id,
    ))
    if body is None or body.status not in ("finalized", "selected"):
        raise HTTPException(status_code=422, detail="Body take must be finalized and belong to this Actor in this scene run.")
    face = db.scalar(select(FacialPerformanceTake).where(
        FacialPerformanceTake.id == face_id, FacialPerformanceTake.scene_run_id == run_id,
        FacialPerformanceTake.cast_member_instance_id == cast_id,
    ))
    if face is None or face.status != "finalized":
        raise HTTPException(status_code=422, detail="Facial take must be finalized and belong to this Actor in this scene run.")
    voice = None
    if voice_asset_id is not None:
        voice = db.scalar(select(ProductionMediaAsset).where(
            ProductionMediaAsset.id == voice_asset_id,
            ProductionMediaAsset.project_id == project_id,
        ))
        if voice is None:
            raise HTTPException(status_code=404, detail="Voice recording was not found in this project.")
        if voice.status != "active" or not voice.content_type.startswith("audio/"):
            raise HTTPException(status_code=422, detail="Voice recording must be an active audio asset.")
        if voice.duration_ms is None or voice.duration_ms <= 0:
            raise HTTPException(status_code=422, detail="Voice recording must have a known, positive duration for synchronization.")
    dialogue = None
    if dialogue_element_id is not None:
        dialogue = db.scalar(
            select(SceneScriptElement)
            .join(SceneScriptVersion, SceneScriptVersion.id == SceneScriptElement.script_version_id)
            .where(
                SceneScriptElement.id == dialogue_element_id,
                SceneScriptElement.element_type == "dialogue",
                SceneScriptElement.character_id == cast.character_id,
                SceneScriptVersion.scene_id == run.scene_id,
            )
        )
        if dialogue is None:
            raise HTTPException(status_code=422, detail="Dialogue line must belong to this scene and be assigned to the selected character.")
    return body, face, voice, dialogue


def _read(row: PerformanceCompositionRevision, db: Session):
    body = db.get(PerformanceTake, row.body_take_id)
    face = db.get(FacialPerformanceTake, row.facial_take_id)
    body_duration = body.duration_ms or 0
    face_duration = face.duration_ms or 0
    voice = db.get(ProductionMediaAsset, row.voice_asset_id) if row.voice_asset_id else None
    voice_duration = (voice.duration_ms or 0) if voice is not None else 0
    dialogue = db.get(SceneScriptElement, row.dialogue_element_id) if row.dialogue_element_id else None
    dialogue_version = db.get(SceneScriptVersion, dialogue.script_version_id) if dialogue else None
    channel_starts = [row.body_offset_ms, row.facial_offset_ms]
    channel_ends = [row.body_offset_ms + body_duration, row.facial_offset_ms + face_duration]
    if voice:
        channel_starts.append(row.voice_offset_ms)
        channel_ends.append(row.voice_offset_ms + voice_duration)
    start = min(channel_starts)
    end = max(channel_ends)
    return {
        "id": str(row.composition_id), "revision_id": str(row.id), "revision": row.revision,
        "project_id": str(row.project_id), "scene_run_id": str(row.scene_run_id),
        "cast_member_instance_id": str(row.cast_member_instance_id),
        "body_take_id": str(row.body_take_id), "facial_take_id": str(row.facial_take_id),
        "body_offset_ms": row.body_offset_ms, "facial_offset_ms": row.facial_offset_ms,
        "voice_asset_id": str(row.voice_asset_id) if row.voice_asset_id else None,
        "voice_offset_ms": row.voice_offset_ms,
        "dialogue_element_id": str(row.dialogue_element_id) if row.dialogue_element_id else None,
        "dialogue_text": dialogue.content if dialogue else None,
        "dialogue_character_name": dialogue.character_name_snapshot if dialogue else None,
        "dialogue_script_revision": dialogue_version.revision_number if dialogue_version else None,
        "voice_title": voice.title if voice else None,
        "voice_duration_ms": voice_duration,
        "label": row.label, "created_by_user_id": str(row.created_by_user_id),
        "created_at": row.created_at, "body_duration_ms": body_duration,
        "facial_duration_ms": face_duration, "timeline_start_ms": start,
        "timeline_end_ms": end, "duration_ms": max(0, end - start),
        "alignment": {
            "clock": "scene-run-monotonic-milliseconds",
            "rule": "scene_time_ms = take_timestamp_ms + channel_offset_ms",
            "body_offset_ms": row.body_offset_ms,
            "facial_offset_ms": row.facial_offset_ms,
            "voice_offset_ms": row.voice_offset_ms if voice else None,
        },
    }


@router.get("/api/projects/{project_id}/performance-compositions")
def list_compositions(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    rows = db.scalars(
        select(PerformanceCompositionRevision)
        .where(PerformanceCompositionRevision.project_id == project_id)
        .order_by(PerformanceCompositionRevision.created_at.desc(), PerformanceCompositionRevision.revision.desc())
    ).all()
    latest = {}
    for row in rows:
        latest.setdefault(row.composition_id, row)
    return [_read(row, db) for row in latest.values()]


@router.post("/api/projects/{project_id}/performance-compositions", status_code=status.HTTP_201_CREATED)
def create_composition(project_id: uuid.UUID, payload: CompositionCreate, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id, write=True)
    _validate_sources(db, project_id, payload.scene_run_id, payload.cast_member_instance_id,
                      payload.body_take_id, payload.facial_take_id, payload.voice_asset_id, payload.dialogue_element_id)
    composition_id = uuid.uuid4()
    row = PerformanceCompositionRevision(
        composition_id=composition_id, revision=1, project_id=project_id,
        scene_run_id=payload.scene_run_id, cast_member_instance_id=payload.cast_member_instance_id,
        body_take_id=payload.body_take_id, facial_take_id=payload.facial_take_id,
        body_offset_ms=payload.body_offset_ms, facial_offset_ms=payload.facial_offset_ms,
        voice_asset_id=payload.voice_asset_id, voice_offset_ms=payload.voice_offset_ms,
        dialogue_element_id=payload.dialogue_element_id,
        label=payload.label.strip(), created_by_user_id=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _read(row, db)


@router.get("/api/projects/{project_id}/performance-compositions/{composition_id}/revisions")
def list_composition_revisions(project_id: uuid.UUID, composition_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    _, rows = _latest(db, project_id, composition_id)
    return [_read(row, db) for row in rows]


@router.post("/api/projects/{project_id}/performance-compositions/{composition_id}/revisions", status_code=status.HTTP_201_CREATED)
def create_composition_revision(project_id: uuid.UUID, composition_id: uuid.UUID,
                                payload: CompositionRevisionCreate, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id, write=True)
    latest, _ = _latest(db, project_id, composition_id)
    if payload.expected_revision != latest.revision:
        raise HTTPException(status_code=409, detail={"message": "Composition changed since it was loaded.",
                                                     "current_revision": latest.revision})
    _validate_sources(db, project_id, latest.scene_run_id, latest.cast_member_instance_id,
                      payload.body_take_id, payload.facial_take_id, payload.voice_asset_id, payload.dialogue_element_id)
    row = PerformanceCompositionRevision(
        composition_id=composition_id, revision=latest.revision + 1, project_id=project_id,
        scene_run_id=latest.scene_run_id, cast_member_instance_id=latest.cast_member_instance_id,
        body_take_id=payload.body_take_id, facial_take_id=payload.facial_take_id,
        body_offset_ms=payload.body_offset_ms, facial_offset_ms=payload.facial_offset_ms,
        voice_asset_id=payload.voice_asset_id, voice_offset_ms=payload.voice_offset_ms,
        dialogue_element_id=payload.dialogue_element_id,
        label=payload.label.strip(), created_by_user_id=user.id,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail={"message": "A newer composition revision was saved concurrently."})
    db.refresh(row)
    return _read(row, db)
