"""Durable, provider-neutral queue and worker API for standalone AI video servers."""
import hmac
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AIProductionJob, AIProductionShotPackage
from .projects import CurrentUser, DbSession, _membership, _project_or_404

router = APIRouter(tags=["AI production jobs"])


def _project_access(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, *, write: bool = False):
    _project_or_404(db, project_id)
    member = _membership(db, project_id, user_id)
    if write and member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can manage AI production jobs.")


def _worker_auth(token: str | None) -> None:
    expected = os.getenv("STORYFORGE_AI_WORKER_TOKEN", "").strip()
    if not expected or not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="AI worker authentication failed.")


def _read(row: AIProductionJob) -> dict:
    return {
        "id": row.id, "project_id": row.project_id, "package_id": row.package_id,
        "attempt": row.attempt, "idempotency_key": row.idempotency_key,
        "status": row.status, "progress": row.progress,
        "remote_job_id": row.remote_job_id, "provider_name": row.provider_name,
        "model_name": row.model_name, "result": row.result_json,
        "error_message": row.error_message, "created_by_user_id": row.created_by_user_id,
        "reviewed_by_user_id": row.reviewed_by_user_id, "created_at": row.created_at,
        "claimed_at": row.claimed_at, "completed_at": row.completed_at,
        "reviewed_at": row.reviewed_at,
    }


class JobCreate(BaseModel):
    package_id: uuid.UUID
    idempotency_key: str = Field(min_length=8, max_length=160)


class WorkerUpdate(BaseModel):
    status: str = Field(pattern="^(claimed|processing|review|failed|cancelled)$")
    progress: int = Field(default=0, ge=0, le=100)
    remote_job_id: str | None = Field(default=None, max_length=200)
    provider_name: str | None = Field(default=None, max_length=100)
    model_name: str | None = Field(default=None, max_length=160)
    result: dict | None = None
    error_message: str = Field(default="", max_length=10000)


class ReviewInput(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    notes: str = Field(default="", max_length=10000)


@router.post("/api/projects/{project_id}/ai-production/jobs", status_code=status.HTTP_201_CREATED)
def enqueue_ai_production_job(project_id: uuid.UUID, payload: JobCreate, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id, write=True)
    package = db.scalar(select(AIProductionShotPackage).where(
        AIProductionShotPackage.id == payload.package_id,
        AIProductionShotPackage.project_id == project_id,
    ))
    if package is None:
        raise HTTPException(status_code=404, detail="Shot package not found in this project.")
    existing = db.scalar(select(AIProductionJob).where(AIProductionJob.idempotency_key == payload.idempotency_key))
    if existing:
        if existing.project_id != project_id or existing.package_id != package.id:
            raise HTTPException(status_code=409, detail="Idempotency key is already associated with a different production job.")
        return _read(existing)
    attempt = (db.scalar(select(AIProductionJob.attempt).where(
        AIProductionJob.package_id == package.id,
    ).order_by(AIProductionJob.attempt.desc()).limit(1)) or 0) + 1
    row = AIProductionJob(
        project_id=project_id, package_id=package.id, attempt=attempt,
        idempotency_key=payload.idempotency_key, status="queued",
        created_by_user_id=user.id,
    )
    db.add(row)
    package.status = "queued"
    db.commit()
    db.refresh(row)
    return _read(row)


@router.get("/api/projects/{project_id}/ai-production/jobs")
def list_ai_production_jobs(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    rows = db.scalars(select(AIProductionJob).where(
        AIProductionJob.project_id == project_id,
    ).order_by(AIProductionJob.created_at.desc()).limit(200)).all()
    return [_read(row) for row in rows]


@router.get("/api/projects/{project_id}/ai-production/jobs/{job_id}")
def get_ai_production_job(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    row = db.scalar(select(AIProductionJob).where(
        AIProductionJob.id == job_id, AIProductionJob.project_id == project_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    return _read(row)


@router.post("/api/projects/{project_id}/ai-production/jobs/{job_id}/cancel")
def cancel_ai_production_job(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id, write=True)
    row = db.scalar(select(AIProductionJob).where(
        AIProductionJob.id == job_id, AIProductionJob.project_id == project_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    if row.status == "queued":
        row.status = "cancelled"
    elif row.status in ("claimed", "processing"):
        row.status = "cancel_requested"
    elif row.status not in ("cancelled", "failed", "review", "approved", "rejected"):
        raise HTTPException(status_code=409, detail=f"Cannot cancel a job in state '{row.status}'.")
    db.commit()
    db.refresh(row)
    return _read(row)


@router.post("/api/ai-production/worker/claim")
def claim_ai_production_job(db: DbSession, x_storyforge_worker_token: str | None = Header(default=None)):
    """Claim the oldest queued job. Configure STORYFORGE_AI_WORKER_TOKEN on StoryForge and the worker."""
    _worker_auth(x_storyforge_worker_token)
    row = db.scalar(select(AIProductionJob).where(
        AIProductionJob.status == "queued",
    ).order_by(AIProductionJob.created_at).with_for_update(skip_locked=True).limit(1))
    if row is None:
        return {"job": None}
    package = db.get(AIProductionShotPackage, row.package_id)
    if package is None:
        row.status = "failed"
        row.error_message = "The referenced shot package no longer exists."
        db.commit()
        return {"job": None}
    row.status = "claimed"
    row.claimed_at = datetime.now(timezone.utc)
    package.status = "processing"
    db.commit()
    db.refresh(row)
    return {"job": _read(row), "package": {
        "id": str(package.id), "revision": package.revision,
        "manifest_sha256": package.manifest_sha256, "manifest": package.manifest_json,
    }}


@router.post("/api/ai-production/worker/jobs/{job_id}/update")
def update_ai_production_job(
    job_id: uuid.UUID, payload: WorkerUpdate, db: DbSession,
    x_storyforge_worker_token: str | None = Header(default=None),
):
    _worker_auth(x_storyforge_worker_token)
    row = db.get(AIProductionJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    if row.status in ("approved", "rejected", "cancelled", "failed"):
        raise HTTPException(status_code=409, detail="This job is already in a terminal state.")
    if row.status == "cancel_requested" and payload.status not in ("cancelled", "failed"):
        raise HTTPException(status_code=409, detail="Cancellation has been requested; worker must stop the remote job.")
    if payload.status == "review" and payload.result is None:
        raise HTTPException(status_code=422, detail="A completed job must include result metadata.")
    row.status = payload.status
    row.progress = payload.progress
    row.remote_job_id = payload.remote_job_id or row.remote_job_id
    row.provider_name = payload.provider_name or row.provider_name
    row.model_name = payload.model_name or row.model_name
    if payload.result is not None:
        row.result_json = payload.result
    row.error_message = payload.error_message
    if payload.status in ("review", "failed", "cancelled"):
        row.completed_at = datetime.now(timezone.utc)
    package = db.get(AIProductionShotPackage, row.package_id)
    if package:
        package.status = "generated" if payload.status == "review" else ("rejected" if payload.status == "failed" else package.status)
    db.commit()
    db.refresh(row)
    return _read(row)


@router.post("/api/projects/{project_id}/ai-production/jobs/{job_id}/review")
def review_ai_production_job(
    project_id: uuid.UUID, job_id: uuid.UUID, payload: ReviewInput,
    db: DbSession, user: CurrentUser,
):
    _project_access(db, project_id, user.id, write=True)
    row = db.scalar(select(AIProductionJob).where(
        AIProductionJob.id == job_id, AIProductionJob.project_id == project_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    if row.status != "review":
        raise HTTPException(status_code=409, detail="Only completed jobs awaiting review can be approved or rejected.")
    row.status = payload.decision
    row.reviewed_by_user_id = user.id
    row.reviewed_at = datetime.now(timezone.utc)
    if row.result_json is None:
        row.result_json = {}
    row.result_json = {**row.result_json, "review_notes": payload.notes}
    package = db.get(AIProductionShotPackage, row.package_id)
    if package:
        package.status = payload.decision
    db.commit()
    db.refresh(row)
    return _read(row)
