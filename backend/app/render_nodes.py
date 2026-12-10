"""Standalone AI render Node registration, scheduling and leased job protocol."""
import hashlib
import hmac
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import RenderNode, SceneRenderJob, SceneRenderManifest
from .projects import CurrentUser, DbSession

router = APIRouter(tags=["render Nodes"])
LEASE_SECONDS = 120
NODE_OFFLINE_SECONDS = 90


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _node_or_401(db: Session, node_id: uuid.UUID, authorization: str | None) -> RenderNode:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Render Node bearer token required.")
    token = authorization.split(" ", 1)[1].strip()
    node = db.get(RenderNode, node_id)
    if node is None or not hmac.compare_digest(node.token_sha256, _sha(token)):
        raise HTTPException(status_code=401, detail="Invalid Render Node credentials.")
    if node.status == "disabled":
        raise HTTPException(status_code=403, detail="This Render Node has been disabled.")
    return node


def _lease_or_401(job: SceneRenderJob, lease_token: str | None) -> None:
    if not lease_token or not job.lease_token_hash or not hmac.compare_digest(job.lease_token_hash, _sha(lease_token)):
        raise HTTPException(status_code=401, detail="A valid job lease token is required.")


class RenderNodeRegister(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    supported_models: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    hardware_info: dict[str, Any] = Field(default_factory=dict)
    max_parallel_jobs: int = Field(default=1, ge=1, le=64)


class RenderNodeHeartbeat(BaseModel):
    supported_models: list[str] | None = None
    capabilities: list[str] | None = None
    hardware_info: dict[str, Any] | None = None
    max_parallel_jobs: int | None = Field(default=None, ge=1, le=64)


class RenderNodeRead(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    supported_models: list[str]
    capabilities: list[str]
    hardware_info: dict[str, Any]
    max_parallel_jobs: int
    active_jobs: int
    last_heartbeat_at: datetime | None
    created_at: datetime


class NodeJobRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    scene_id: uuid.UUID
    manifest_id: uuid.UUID
    revision_number: int
    status: str
    progress: int
    attempt_count: int
    lease_token: str
    lease_expires_at: datetime
    manifest_json: dict
    manifest_sha256: str


class NodeJobProgress(BaseModel):
    progress: int = Field(ge=0, le=100)


class NodeJobResult(BaseModel):
    result: dict[str, Any]


class NodeJobFailure(BaseModel):
    error_message: str = Field(min_length=1, max_length=4000)


def _node_read(db: Session, node: RenderNode) -> RenderNodeRead:
    active = db.scalar(select(func.count(SceneRenderJob.id)).where(
        SceneRenderJob.node_id == node.id,
        SceneRenderJob.status.in_(("assigned", "rendering")),
    )) or 0
    return RenderNodeRead(
        id=node.id, name=node.name, status=node.status,
        supported_models=node.supported_models or [], capabilities=node.capabilities or [],
        hardware_info=node.hardware_info or {}, max_parallel_jobs=node.max_parallel_jobs,
        active_jobs=active, last_heartbeat_at=node.last_heartbeat_at, created_at=node.created_at,
    )


def _recover_expired_leases(db: Session, now: datetime) -> None:
    expired = db.scalars(select(SceneRenderJob).where(
        SceneRenderJob.status.in_(("assigned", "rendering")),
        SceneRenderJob.lease_expires_at < now,
    ).with_for_update()).all()
    for job in expired:
        job.status = "queued"
        job.node_id = None
        job.lease_token_hash = None
        job.lease_expires_at = None
        job.assigned_at = None
        job.progress = 0
        job.error_message = "Render Node lease expired; returned to queue."
        job.updated_at = now


def _compatible(job: SceneRenderJob, node: RenderNode) -> bool:
    models = set(node.supported_models or [])
    capabilities = set(node.capabilities or [])
    if job.requested_model and job.requested_model not in models:
        return False
    return set(job.required_capabilities or []).issubset(capabilities)


@router.post("/api/render-nodes/register", status_code=status.HTTP_201_CREATED)
def register_render_node(
    payload: RenderNodeRegister, db: DbSession,
    enrollment_token: str | None = Header(default=None, alias="X-Node-Enrollment-Token"),
):
    configured = os.getenv("STORYFORGE_NODE_ENROLLMENT_TOKEN", "").strip()
    if not configured:
        raise HTTPException(status_code=503, detail="Render Node enrollment is not configured on this server.")
    if not enrollment_token or not hmac.compare_digest(configured, enrollment_token):
        raise HTTPException(status_code=401, detail="Invalid Render Node enrollment token.")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Node name cannot be blank.")
    if db.scalar(select(RenderNode.id).where(RenderNode.name == name)):
        raise HTTPException(status_code=409, detail="A Render Node with this name is already registered.")
    token = secrets.token_urlsafe(40)
    node = RenderNode(
        name=name, token_sha256=_sha(token), status="online",
        supported_models=sorted(set(payload.supported_models)),
        capabilities=sorted(set(payload.capabilities)),
        hardware_info=payload.hardware_info,
        max_parallel_jobs=payload.max_parallel_jobs,
        last_heartbeat_at=_now(),
    )
    db.add(node)
    db.commit()
    db.refresh(node)
    return {"node": _node_read(db, node), "token": token}


@router.get("/api/render-nodes", response_model=list[RenderNodeRead])
def list_render_nodes(db: DbSession, user: CurrentUser):
    now = _now()
    nodes = db.scalars(select(RenderNode).order_by(RenderNode.name)).all()
    for node in nodes:
        if node.status == "online" and node.last_heartbeat_at and node.last_heartbeat_at < now - timedelta(seconds=NODE_OFFLINE_SECONDS):
            node.status = "offline"
    db.commit()
    return [_node_read(db, node) for node in nodes]


@router.post("/api/render-nodes/{node_id}/heartbeat", response_model=RenderNodeRead)
def render_node_heartbeat(
    node_id: uuid.UUID, payload: RenderNodeHeartbeat, db: DbSession,
    authorization: str | None = Header(default=None),
):
    node = _node_or_401(db, node_id, authorization)
    if payload.supported_models is not None:
        node.supported_models = sorted(set(payload.supported_models))
    if payload.capabilities is not None:
        node.capabilities = sorted(set(payload.capabilities))
    if payload.hardware_info is not None:
        node.hardware_info = payload.hardware_info
    if payload.max_parallel_jobs is not None:
        node.max_parallel_jobs = payload.max_parallel_jobs
    node.status = "online"
    node.last_heartbeat_at = _now()
    db.commit()
    db.refresh(node)
    return _node_read(db, node)


@router.post("/api/render-nodes/{node_id}/claim", response_model=NodeJobRead | None)
def claim_render_job(
    node_id: uuid.UUID, db: DbSession, authorization: str | None = Header(default=None),
):
    now = _now()
    node = _node_or_401(db, node_id, authorization)
    node = db.scalar(select(RenderNode).where(RenderNode.id == node.id).with_for_update())
    node.status = "online"
    node.last_heartbeat_at = now
    _recover_expired_leases(db, now)
    active_count = db.scalar(select(func.count(SceneRenderJob.id)).where(
        SceneRenderJob.node_id == node.id,
        SceneRenderJob.status.in_(("assigned", "rendering")),
    )) or 0
    if active_count >= node.max_parallel_jobs:
        db.commit()
        return None

    candidates = db.scalars(select(SceneRenderJob).where(
        SceneRenderJob.status == "queued",
    ).order_by(SceneRenderJob.queue_position, SceneRenderJob.created_at).with_for_update(skip_locked=True).limit(100)).all()
    for job in candidates:
        if not _compatible(job, node):
            continue
        scene_active = db.scalar(select(SceneRenderJob.id).where(
            SceneRenderJob.scene_id == job.scene_id,
            SceneRenderJob.status.in_(("assigned", "rendering")),
        ).limit(1))
        if scene_active is not None:
            continue
        manifest = db.get(SceneRenderManifest, job.manifest_id)
        if manifest is None:
            job.status = "failed"
            job.error_message = "Immutable scene render manifest is missing."
            job.completed_at = now
            continue
        lease_token = secrets.token_urlsafe(40)
        job.status = "assigned"
        job.node_id = node.id
        job.lease_token_hash = _sha(lease_token)
        job.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
        job.assigned_at = now
        job.attempt_count += 1
        job.progress = 0
        job.error_message = ""
        job.updated_at = now
        db.commit()
        db.refresh(job)
        return NodeJobRead(
            id=job.id, project_id=job.project_id, scene_id=job.scene_id,
            manifest_id=job.manifest_id, revision_number=job.revision_number,
            status=job.status, progress=job.progress, attempt_count=job.attempt_count,
            lease_token=lease_token, lease_expires_at=job.lease_expires_at,
            manifest_json=manifest.manifest_json, manifest_sha256=manifest.manifest_sha256,
        )
    db.commit()
    return None


def _owned_job(db: Session, node: RenderNode, job_id: uuid.UUID, lease_token: str | None) -> SceneRenderJob:
    job = db.scalar(select(SceneRenderJob).where(
        SceneRenderJob.id == job_id,
        SceneRenderJob.node_id == node.id,
    ).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="Job is not assigned to this Render Node.")
    _lease_or_401(job, lease_token)
    if job.lease_expires_at is None or job.lease_expires_at < _now():
        raise HTTPException(status_code=409, detail="Job lease has expired.")
    return job


@router.post("/api/render-nodes/{node_id}/jobs/{job_id}/start")
def start_render_job(
    node_id: uuid.UUID, job_id: uuid.UUID, db: DbSession,
    authorization: str | None = Header(default=None),
    lease_token: str | None = Header(default=None, alias="X-Job-Lease-Token"),
):
    node = _node_or_401(db, node_id, authorization)
    job = _owned_job(db, node, job_id, lease_token)
    if job.status != "assigned":
        raise HTTPException(status_code=409, detail="Only assigned jobs can be started.")
    job.status = "rendering"
    job.started_at = _now()
    job.lease_expires_at = _now() + timedelta(seconds=LEASE_SECONDS)
    job.updated_at = _now()
    db.commit()
    return {"status": job.status, "lease_expires_at": job.lease_expires_at}


@router.post("/api/render-nodes/{node_id}/jobs/{job_id}/heartbeat")
def render_job_heartbeat(
    node_id: uuid.UUID, job_id: uuid.UUID, payload: NodeJobProgress, db: DbSession,
    authorization: str | None = Header(default=None),
    lease_token: str | None = Header(default=None, alias="X-Job-Lease-Token"),
):
    node = _node_or_401(db, node_id, authorization)
    job = _owned_job(db, node, job_id, lease_token)
    if job.status not in ("assigned", "rendering"):
        raise HTTPException(status_code=409, detail="Job is no longer active.")
    job.progress = payload.progress
    job.lease_expires_at = _now() + timedelta(seconds=LEASE_SECONDS)
    job.updated_at = _now()
    node.last_heartbeat_at = _now()
    db.commit()
    return {"status": job.status, "progress": job.progress, "lease_expires_at": job.lease_expires_at}


@router.post("/api/render-nodes/{node_id}/jobs/{job_id}/complete")
def complete_render_job(
    node_id: uuid.UUID, job_id: uuid.UUID, payload: NodeJobResult, db: DbSession,
    authorization: str | None = Header(default=None),
    lease_token: str | None = Header(default=None, alias="X-Job-Lease-Token"),
):
    node = _node_or_401(db, node_id, authorization)
    job = _owned_job(db, node, job_id, lease_token)
    if job.status != "rendering":
        raise HTTPException(status_code=409, detail="Only a rendering job can be completed.")
    job.status = "completed"
    job.progress = 100
    job.result_json = payload.result
    job.completed_at = _now()
    job.updated_at = _now()
    job.lease_token_hash = None
    job.lease_expires_at = None
    db.commit()
    return {"status": job.status, "completed_at": job.completed_at}


@router.post("/api/render-nodes/{node_id}/jobs/{job_id}/fail")
def fail_render_job(
    node_id: uuid.UUID, job_id: uuid.UUID, payload: NodeJobFailure, db: DbSession,
    authorization: str | None = Header(default=None),
    lease_token: str | None = Header(default=None, alias="X-Job-Lease-Token"),
):
    node = _node_or_401(db, node_id, authorization)
    job = _owned_job(db, node, job_id, lease_token)
    if job.status not in ("assigned", "rendering"):
        raise HTTPException(status_code=409, detail="Job is no longer active.")
    job.status = "failed"
    job.error_message = payload.error_message
    job.completed_at = _now()
    job.updated_at = _now()
    job.lease_token_hash = None
    job.lease_expires_at = None
    db.commit()
    return {"status": job.status, "completed_at": job.completed_at}
