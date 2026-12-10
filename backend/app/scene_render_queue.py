"""Persistent, scene-oriented render submission queue.

Execution is deliberately separate: this module persists immutable manifest
references and queue intent; Node scheduling/leases are introduced separately.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import SceneRenderJob, SceneRenderJobSubmission, SceneRenderManifest, StoryboardScene
from .projects import CurrentUser, DbSession, _membership, _project_or_404

router = APIRouter(tags=["scene render queue"])


class SceneRenderJobSubmit(BaseModel):
    manifest_id: uuid.UUID
    requested_model: str | None = None
    required_capabilities: list[str] = Field(default_factory=list)


class SceneRenderJobRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    scene_id: uuid.UUID
    manifest_id: uuid.UUID
    status: str
    revision_number: int
    queue_position: int
    progress: int
    requested_model: str | None
    required_capabilities: list[str]
    node_id: uuid.UUID | None
    attempt_count: int
    error_message: str
    result_json: dict | None
    submitted_by_user_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


def _access(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, write: bool = False) -> None:
    _project_or_404(db, project_id)
    member = _membership(db, project_id, user_id)
    if write and member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can submit or manage scene renders.")


def _read(row: SceneRenderJob) -> SceneRenderJobRead:
    return SceneRenderJobRead.model_validate(row, from_attributes=True)


@router.post(
    "/api/projects/{project_id}/scene-render-jobs",
    response_model=SceneRenderJobRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def submit_scene_render_job(
    project_id: uuid.UUID, payload: SceneRenderJobSubmit, db: DbSession, user: CurrentUser,
):
    _access(db, project_id, user.id, write=True)
    manifest = db.scalar(select(SceneRenderManifest).where(
        SceneRenderManifest.id == payload.manifest_id,
        SceneRenderManifest.project_id == project_id,
    ))
    if manifest is None:
        raise HTTPException(status_code=404, detail="Scene render manifest not found in this project.")

    # Lock the canonical scene row to serialize submissions for this scene in PostgreSQL.
    scene = db.scalar(select(StoryboardScene).where(
        StoryboardScene.id == manifest.scene_id,
    ).with_for_update())
    if scene is None:
        raise HTTPException(status_code=409, detail="The manifest scene no longer exists.")

    running = db.scalar(select(SceneRenderJob).where(
        SceneRenderJob.scene_id == scene.id,
        SceneRenderJob.status == "rendering",
    ).order_by(SceneRenderJob.created_at).with_for_update())
    pending = db.scalar(select(SceneRenderJob).where(
        SceneRenderJob.scene_id == scene.id,
        SceneRenderJob.status == "queued",
    ).order_by(SceneRenderJob.queue_position, SceneRenderJob.created_at).with_for_update())

    if pending is not None:
        # Coalesce to the newest immutable manifest without changing queue position.
        pending.manifest_id = manifest.id
        pending.revision_number += 1
        pending.submitted_by_user_id = user.id
        pending.requested_model = payload.requested_model
        pending.required_capabilities = sorted(set(payload.required_capabilities))
        pending.updated_at = datetime.now(timezone.utc)
        job = pending
    else:
        next_position = (db.scalar(select(func.max(SceneRenderJob.queue_position))) or 0) + 1
        job = SceneRenderJob(
            project_id=project_id,
            scene_id=scene.id,
            manifest_id=manifest.id,
            status="queued",
            revision_number=1,
            queue_position=next_position,
            submitted_by_user_id=user.id,
            requested_model=payload.requested_model,
            required_capabilities=sorted(set(payload.required_capabilities)),
        )
        db.add(job)
        db.flush()

    db.add(SceneRenderJobSubmission(
        job_id=job.id,
        manifest_id=manifest.id,
        revision_number=job.revision_number,
        submitted_by_user_id=user.id,
    ))
    db.commit()
    db.refresh(job)
    return _read(job)


@router.get("/api/projects/{project_id}/scene-render-jobs", response_model=list[SceneRenderJobRead])
def list_scene_render_jobs(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    rows = db.scalars(select(SceneRenderJob).where(
        SceneRenderJob.project_id == project_id,
    ).order_by(SceneRenderJob.queue_position, SceneRenderJob.created_at)).all()
    return [_read(row) for row in rows]


@router.get("/api/projects/{project_id}/scene-render-jobs/{job_id}", response_model=SceneRenderJobRead)
def get_scene_render_job(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    row = db.scalar(select(SceneRenderJob).where(
        SceneRenderJob.id == job_id,
        SceneRenderJob.project_id == project_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Scene render job not found.")
    return _read(row)


@router.post("/api/projects/{project_id}/scene-render-jobs/{job_id}/cancel", response_model=SceneRenderJobRead)
def cancel_scene_render_job(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id, write=True)
    row = db.scalar(select(SceneRenderJob).where(
        SceneRenderJob.id == job_id,
        SceneRenderJob.project_id == project_id,
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Scene render job not found.")
    if row.status != "queued":
        raise HTTPException(status_code=409, detail="Only queued scene renders can be cancelled before Node execution is available.")
    row.status = "cancelled"
    row.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return _read(row)
