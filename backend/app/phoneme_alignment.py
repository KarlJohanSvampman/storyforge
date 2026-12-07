"""Queued, English phoneme alignment for performance dialogue."""
import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from .models import (
    PhonemeAlignmentJob, ProductionMediaAsset,
    SceneScriptElement,
)
from .projects import CurrentUser, DbSession
from .performance_composition import _access, _latest

router = APIRouter(tags=["phoneme alignment"])


class AlignmentRequest(BaseModel):
    language_code: str = "en"


def _serialize(job: PhonemeAlignmentJob) -> dict:
    return {
        "id": str(job.id),
        "composition_id": str(job.composition_id),
        "composition_revision_id": str(job.composition_revision_id),
        "language_code": job.language_code,
        "status": job.status,
        "phonemes": job.phonemes or [],
        "aligner_name": job.aligner_name,
        "model_name": job.model_name,
        "error_message": job.error_message,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
    }


@router.post(
    "/api/projects/{project_id}/performance-compositions/{composition_id}/alignment",
    status_code=status.HTTP_202_ACCEPTED,
)
def create_alignment(
    project_id: uuid.UUID,
    composition_id: uuid.UUID,
    payload: AlignmentRequest,
    db: DbSession,
    user: CurrentUser,
):
    if payload.language_code != "en":
        raise HTTPException(status_code=422, detail="Only English phoneme alignment is currently supported.")
    _access(db, project_id, user.id, write=True)
    revision, _ = _latest(db, project_id, composition_id)
    if revision.voice_asset_id is None:
        raise HTTPException(status_code=422, detail="Add a voice recording before requesting phoneme alignment.")
    if revision.dialogue_element_id is None:
        raise HTTPException(status_code=422, detail="Link a screenplay dialogue line before requesting phoneme alignment.")

    voice = db.scalar(select(ProductionMediaAsset).where(
        ProductionMediaAsset.id == revision.voice_asset_id,
        ProductionMediaAsset.project_id == project_id,
        ProductionMediaAsset.status == "active",
    ))
    dialogue = db.get(SceneScriptElement, revision.dialogue_element_id)
    if voice is None or dialogue is None or not dialogue.content.strip():
        raise HTTPException(status_code=422, detail="The linked voice recording or dialogue text is unavailable.")

    job = PhonemeAlignmentJob(
        project_id=project_id,
        composition_id=composition_id,
        composition_revision_id=revision.id,
        voice_asset_id=voice.id,
        voice_storage_key=voice.storage_key,
        dialogue_text=dialogue.content,
        language_code=payload.language_code,
        status="queued",
        created_by_user_id=user.id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return _serialize(job)


@router.get("/api/projects/{project_id}/performance-compositions/{composition_id}/alignment")
def latest_alignment(
    project_id: uuid.UUID,
    composition_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
):
    _access(db, project_id, user.id)
    revision, _ = _latest(db, project_id, composition_id)
    job = db.scalar(
        select(PhonemeAlignmentJob)
        .where(
            PhonemeAlignmentJob.project_id == project_id,
            PhonemeAlignmentJob.composition_id == composition_id,
            PhonemeAlignmentJob.composition_revision_id == revision.id,
        )
        .order_by(PhonemeAlignmentJob.created_at.desc())
        .limit(1)
    )
    return _serialize(job) if job else None
