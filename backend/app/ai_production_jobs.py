"""Durable, provider-neutral queue, signed media transfer and generated-video ingestion."""
import hashlib
import hmac
import os
import re
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .audio import _media_root
from .models import (
    AIProductionJob, AIProductionShotPackage, AIWorkerProfile, CharacterReferenceAsset,
    FacialPerformanceChunk, FacialPerformanceTake, PerformanceCaptureChunk, PerformanceTake, ProductionAsset,
    ProductionMediaAsset, ProductionVideoAsset, ProjectCharacter, SceneRun,
    CastMemberInstance,
)
from .projects import CurrentUser, DbSession, _membership, _project_or_404

router = APIRouter(tags=["AI production jobs"])
MAX_OUTPUT_BYTES = 2 * 1024 * 1024 * 1024
MAX_OUTPUT_DURATION_MS = 60 * 60 * 1000
VIDEO_TYPES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
}


def _project_access(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, *, write: bool = False):
    _project_or_404(db, project_id)
    member = _membership(db, project_id, user_id)
    if write and member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can manage AI production jobs.")


def _worker_secret() -> str:
    return os.getenv("STORYFORGE_AI_WORKER_TOKEN", "").strip()


def _worker_auth(token: str | None) -> None:
    expected = _worker_secret()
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
        "output": ({
            "filename": row.output_filename, "content_type": row.output_content_type,
            "size_bytes": row.output_size_bytes, "sha256": row.output_sha256,
            "duration_ms": row.output_duration_ms, "width": row.output_width,
            "height": row.output_height,
            "download_url": f"/api/projects/{row.project_id}/ai-production/jobs/{row.id}/output",
        } if row.output_storage_key else None),
    }


class JobCreate(BaseModel):
    package_id: uuid.UUID
    idempotency_key: str = Field(min_length=8, max_length=160)


class WorkerUpdate(BaseModel):
    status: str = Field(pattern="^(claimed|processing|failed|cancelled)$")
    progress: int = Field(default=0, ge=0, le=100)
    remote_job_id: str | None = Field(default=None, max_length=200)
    provider_name: str | None = Field(default=None, max_length=100)
    model_name: str | None = Field(default=None, max_length=160)
    error_message: str = Field(default="", max_length=10000)


class ReviewInput(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    notes: str = Field(default="", max_length=10000)


class WorkerProfileEntry(BaseModel):
    profile_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]{1,63}$")
    name: str = Field(min_length=1, max_length=160)
    model_name: str = Field(min_length=1, max_length=160)
    default_parameters: dict = Field(default_factory=dict)


class WorkerProfilesHeartbeat(BaseModel):
    worker_id: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._-]+$")
    worker_name: str = Field(min_length=1, max_length=120)
    default_profile_id: str = Field(min_length=2, max_length=64)
    profiles: list[WorkerProfileEntry] = Field(min_length=1, max_length=32)


def _sign_media(job_id: uuid.UUID, kind: str, resource_id: uuid.UUID, expires: int) -> str:
    secret = _worker_secret()
    payload = f"{job_id}:{kind}:{resource_id}:{expires}"
    signature = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{signature}"


def _verify_media_token(job_id: uuid.UUID, kind: str, resource_id: uuid.UUID, token: str) -> None:
    try:
        expires_text, signature = token.split(".", 1)
        expires = int(expires_text)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=401, detail="Invalid or expired media access token.")
    now = int(datetime.now(timezone.utc).timestamp())
    if expires < now or expires > now + 3600:
        raise HTTPException(status_code=401, detail="Invalid or expired media access token.")
    expected = _sign_media(job_id, kind, resource_id, expires).split(".", 1)[1]
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=401, detail="Invalid media access token.")


def _signed_media_url(job_id: uuid.UUID, kind: str, resource_id: str) -> str:
    parsed = uuid.UUID(resource_id)
    expires = int(datetime.now(timezone.utc).timestamp()) + 1800
    token = _sign_media(job_id, kind, parsed, expires)
    path = f"/api/ai-production/worker/jobs/{job_id}/media/{kind}/{parsed}?token={quote(token)}"
    base = os.getenv("STORYFORGE_PUBLIC_BASE_URL", "").rstrip("/")
    return f"{base}{path}" if base else path


def _media_kind(download_url: str) -> str | None:
    if "/production-assets/" in download_url:
        return "production_asset"
    if "/characters/" in download_url and "/references/" in download_url:
        return "character_reference"
    if "/capture-chunks/" in download_url:
        return "body_capture_chunk"
    if "/facial-takes/" in download_url and "/chunks/" in download_url:
        return "facial_capture_chunk"
    if "/production/media/" in download_url:
        return "production_media_asset"
    if "/production/videos/" in download_url:
        return "production_video_asset"
    return None


def _worker_manifest(manifest: dict, job_id: uuid.UUID) -> dict:
    import copy
    result = copy.deepcopy(manifest)

    def visit(value):
        if isinstance(value, dict):
            url = value.get("download_url")
            resource_id = value.get("id")
            kind = _media_kind(url) if isinstance(url, str) else None
            if kind and resource_id:
                try:
                    value["download_url"] = _signed_media_url(job_id, kind, resource_id)
                except ValueError:
                    pass
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(result)
    return result


def _provider_generation_request(manifest: dict) -> dict:
    """Expose the immutable shot brief as a ready-to-submit provider request."""
    brief = manifest.get("generation_brief") or {}
    shot = manifest.get("shot") or {}
    prompt_text = brief.get("prompt_text") or shot.get("prompt") or shot.get("shot_intent") or ""
    if not prompt_text.strip():
        prompt_text = "Generate the requested shot using the structured shot, scene, environment and character data in this request."
    return {
        "schema": "storyforge.provider-generation-request",
        "schema_version": 1,
        "prompt_text": prompt_text,
        "sections": brief.get("sections") or {},
        "instructions": brief.get("instructions") or [],
        "shot": manifest.get("shot") or {},
        "generation": manifest.get("generation") or {},
        "environment": manifest.get("environment") or {},
        "characters": manifest.get("characters") or [],
        "scene_blocking": manifest.get("scene_blocking") or {},
        "continuity": manifest.get("continuity") or {},
        "audio": manifest.get("audio") or {},
        "production_assets": manifest.get("production_assets") or [],
        "performances": manifest.get("performances") or [],
        "previs": manifest.get("previs") or [],
    }


def _media_file(kind: str, resource_id: uuid.UUID, job: AIProductionJob, db: Session) -> tuple[Path, str, str]:
    if kind == "production_asset":
        row = db.scalar(select(ProductionAsset).where(ProductionAsset.id == resource_id, ProductionAsset.project_id == job.project_id))
        root = Path(os.getenv("STORYFORGE_ASSET_DIR", "/app/storage/assets")).resolve()
        filename = row.original_filename if row else ""
        content_type = row.content_type if row else "application/octet-stream"
    elif kind == "character_reference":
        row = db.scalar(select(CharacterReferenceAsset).where(CharacterReferenceAsset.id == resource_id, CharacterReferenceAsset.project_id == job.project_id))
        root = Path(os.getenv("STORYFORGE_ASSET_DIR", "/app/storage/assets")).resolve()
        filename = row.original_filename if row else ""
        content_type = row.content_type if row else "application/octet-stream"
    elif kind in ("body_capture_chunk", "facial_capture_chunk"):
        model = PerformanceCaptureChunk if kind == "body_capture_chunk" else FacialPerformanceChunk
        row = db.get(model, resource_id)
        root = Path(os.getenv("STORYFORGE_CAPTURE_DIR", "/app/storage/captures")).resolve()
        filename = f"{resource_id}.json.gz"
        content_type = "application/gzip"
        if row:
            take = db.get(__import__("app.models", fromlist=["PerformanceTake"]).PerformanceTake if kind == "body_capture_chunk" else __import__("app.models", fromlist=["FacialPerformanceTake"]).FacialPerformanceTake, row.take_id)
            if take:
                run = db.get(SceneRun, take.scene_run_id) if kind == "body_capture_chunk" else None
                if kind == "body_capture_chunk" and run and run.project_id != job.project_id:
                    row = None
                elif kind == "facial_capture_chunk":
                    from .models import FacialPerformanceTake
                    face_take = db.get(FacialPerformanceTake, row.take_id)
                    if face_take:
                        run = db.get(SceneRun, face_take.scene_run_id)
                        if run is None or run.project_id != job.project_id:
                            row = None
        if row is None:
            filename = ""
            content_type = "application/octet-stream"
    elif kind in ("production_media_asset", "production_video_asset"):
        model = ProductionMediaAsset if kind == "production_media_asset" else ProductionVideoAsset
        row = db.scalar(select(model).where(model.id == resource_id, model.project_id == job.project_id))
        root = _media_root()
        filename = row.original_filename if row else ""
        content_type = row.content_type if row else "application/octet-stream"
    else:
        raise HTTPException(status_code=404, detail="Unknown media resource.")
    if row is None:
        raise HTTPException(status_code=404, detail="Media resource not found for this job.")
    path = (root / row.storage_key).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Media file is unavailable.")
    return path, filename, content_type


@router.post("/api/projects/{project_id}/ai-production/jobs", status_code=status.HTTP_201_CREATED)
def enqueue_ai_production_job(project_id: uuid.UUID, payload: JobCreate, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id, write=True)
    package = db.scalar(select(AIProductionShotPackage).where(AIProductionShotPackage.id == payload.package_id, AIProductionShotPackage.project_id == project_id))
    if package is None:
        raise HTTPException(status_code=404, detail="Shot package not found in this project.")
    existing = db.scalar(select(AIProductionJob).where(AIProductionJob.idempotency_key == payload.idempotency_key))
    if existing:
        if existing.project_id != project_id or existing.package_id != package.id:
            raise HTTPException(status_code=409, detail="Idempotency key is already associated with a different production job.")
        return _read(existing)
    attempt = (db.scalar(select(AIProductionJob.attempt).where(AIProductionJob.package_id == package.id).order_by(AIProductionJob.attempt.desc()).limit(1)) or 0) + 1
    row = AIProductionJob(project_id=project_id, package_id=package.id, attempt=attempt, idempotency_key=payload.idempotency_key, status="queued", created_by_user_id=user.id)
    db.add(row)
    package.status = "queued"
    db.commit()
    db.refresh(row)
    return _read(row)


@router.get("/api/projects/{project_id}/ai-production/jobs/{job_id}/preview")
def preview_ai_production_output(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    row = db.scalar(select(AIProductionJob).where(
        AIProductionJob.id == job_id, AIProductionJob.project_id == project_id,
    ))
    if row is None or not row.output_storage_key or row.status not in ("review", "approved", "rejected"):
        raise HTTPException(status_code=404, detail="Generated footage is not available.")
    path = (_media_root() / row.output_storage_key).resolve()
    root = _media_root().resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Generated footage is missing from storage.")
    return FileResponse(path, media_type=row.output_content_type, filename=row.output_filename, content_disposition_type="inline")


@router.get("/api/projects/{project_id}/ai-production/jobs")
def list_ai_production_jobs(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    rows = db.scalars(select(AIProductionJob).where(AIProductionJob.project_id == project_id).order_by(AIProductionJob.created_at.desc()).limit(200)).all()
    return [_read(row) for row in rows]


@router.get("/api/projects/{project_id}/ai-production/jobs/{job_id}")
def get_ai_production_job(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    row = db.scalar(select(AIProductionJob).where(AIProductionJob.id == job_id, AIProductionJob.project_id == project_id))
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    return _read(row)


@router.post("/api/projects/{project_id}/ai-production/jobs/{job_id}/cancel")
def cancel_ai_production_job(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id, write=True)
    row = db.scalar(select(AIProductionJob).where(AIProductionJob.id == job_id, AIProductionJob.project_id == project_id))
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


@router.post("/api/ai-production/worker/profiles/heartbeat")
def heartbeat_ai_worker_profiles(
    payload: WorkerProfilesHeartbeat, db: DbSession,
    x_storyforge_worker_token: str | None = Header(default=None),
):
    """Publish safe profile metadata from the authenticated worker; workflow paths are never accepted."""
    _worker_auth(x_storyforge_worker_token)
    profile_ids = [profile.profile_id for profile in payload.profiles]
    if len(profile_ids) != len(set(profile_ids)):
        raise HTTPException(status_code=422, detail="Worker profile IDs must be unique.")
    if payload.default_profile_id not in profile_ids:
        raise HTTPException(status_code=422, detail="The worker default profile must be included in its profile list.")

    now = datetime.now(timezone.utc)
    existing = db.scalars(select(AIWorkerProfile).where(AIWorkerProfile.worker_id == payload.worker_id)).all()
    by_profile = {row.profile_id: row for row in existing}
    for row in existing:
        if row.profile_id not in profile_ids:
            db.delete(row)
    for profile in payload.profiles:
        row = by_profile.get(profile.profile_id)
        if row is None:
            row = AIWorkerProfile(worker_id=payload.worker_id, profile_id=profile.profile_id,
                                  worker_name=payload.worker_name, profile_name=profile.name,
                                  model_name=profile.model_name, default_profile_id=payload.default_profile_id,
                                  default_parameters={
                                      key: value for key, value in profile.default_parameters.items()
                                      if key in {"width", "height", "frame_count", "frame_rate"}
                                      and isinstance(value, int) and not isinstance(value, bool)
                                  }, last_seen_at=now)
            db.add(row)
        else:
            row.worker_name = payload.worker_name
            row.profile_name = profile.name
            row.model_name = profile.model_name
            row.default_profile_id = payload.default_profile_id
            row.default_parameters = {
                key: value for key, value in profile.default_parameters.items()
                if key in {"width", "height", "frame_count", "frame_rate"}
                and isinstance(value, int) and not isinstance(value, bool)
            }
            row.last_seen_at = now
    db.commit()
    return {"status": "ok", "worker_id": payload.worker_id, "profile_count": len(profile_ids)}


@router.get("/api/ai-production/profiles")
def list_available_ai_profiles(db: DbSession, user: CurrentUser):
    """List worker-advertised profiles, including stale entries so users can prepare offline."""
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(AIWorkerProfile).order_by(AIWorkerProfile.profile_name, AIWorkerProfile.worker_name)).all()
    profiles = []
    for row in rows:
        last_seen = row.last_seen_at
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        profiles.append({
            "worker_id": row.worker_id,
            "worker_name": row.worker_name,
            "profile_id": row.profile_id,
            "name": row.profile_name,
            "model_name": row.model_name,
            "default_parameters": row.default_parameters or {},
            "is_default": row.profile_id == row.default_profile_id,
            "available": last_seen >= now - timedelta(seconds=120),
            "last_seen_at": last_seen,
        })
    return {"profiles": profiles}


@router.post("/api/ai-production/worker/claim")
def claim_ai_production_job(db: DbSession, x_storyforge_worker_token: str | None = Header(default=None)):
    _worker_auth(x_storyforge_worker_token)
    row = db.scalar(select(AIProductionJob).where(AIProductionJob.status == "queued").order_by(AIProductionJob.created_at).with_for_update(skip_locked=True).limit(1))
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
    worker_manifest = _worker_manifest(package.manifest_json, row.id)
    generation_request = _provider_generation_request(worker_manifest)
    generation_request["source_manifest_sha256"] = package.manifest_sha256
    return {"job": _read(row), "package": {
        "id": str(package.id), "revision": package.revision,
        "manifest_sha256": package.manifest_sha256,
        "manifest": worker_manifest,
        "generation_request": generation_request,
    }, "media_base_url": os.getenv("STORYFORGE_PUBLIC_BASE_URL", "").rstrip("/") or None}


@router.get("/api/ai-production/worker/jobs/{job_id}/status")
def get_ai_production_worker_status(
    job_id: uuid.UUID, db: DbSession,
    x_storyforge_worker_token: str | None = Header(default=None),
):
    """Authenticated status polling so a worker can observe owner cancellation."""
    _worker_auth(x_storyforge_worker_token)
    row = db.get(AIProductionJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    return {"id": str(row.id), "status": row.status, "progress": row.progress}


@router.get("/api/ai-production/worker/jobs/{job_id}/media/{kind}/{resource_id}")
def download_worker_media(
    job_id: uuid.UUID, kind: str, resource_id: uuid.UUID, token: str,
    db: DbSession,
):
    row = db.get(AIProductionJob, job_id)
    if row is None or row.status not in ("claimed", "processing", "cancel_requested"):
        raise HTTPException(status_code=404, detail="The job is not active.")
    _verify_media_token(job_id, kind, resource_id, token)
    path, filename, content_type = _media_file(kind, resource_id, row, db)
    return FileResponse(path, media_type=content_type, filename=filename)


@router.post("/api/ai-production/worker/jobs/{job_id}/update")
def update_ai_production_job(job_id: uuid.UUID, payload: WorkerUpdate, db: DbSession, x_storyforge_worker_token: str | None = Header(default=None)):
    _worker_auth(x_storyforge_worker_token)
    row = db.get(AIProductionJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    if row.status in ("approved", "rejected", "cancelled", "failed", "review"):
        raise HTTPException(status_code=409, detail="This job is already in a terminal or review state.")
    if row.status == "cancel_requested" and payload.status not in ("cancelled", "failed"):
        raise HTTPException(status_code=409, detail="Cancellation has been requested; worker must stop the remote job.")
    row.status = payload.status
    row.progress = payload.progress
    row.remote_job_id = payload.remote_job_id or row.remote_job_id
    row.provider_name = payload.provider_name or row.provider_name
    row.model_name = payload.model_name or row.model_name
    row.error_message = payload.error_message
    if payload.status in ("failed", "cancelled"):
        row.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return _read(row)


@router.post("/api/ai-production/worker/jobs/{job_id}/output", status_code=status.HTTP_201_CREATED)
async def upload_ai_production_output(
    job_id: uuid.UUID, db: DbSession,
    x_storyforge_worker_token: str | None = Header(default=None),
    file: UploadFile = File(...),
    duration_ms: int = Form(..., gt=0, le=MAX_OUTPUT_DURATION_MS),
    width: int = Form(..., gt=0, le=16384),
    height: int = Form(..., gt=0, le=16384),
    provider_name: str = Form(default="", max_length=100),
    model_name: str = Form(default="", max_length=160),
):
    _worker_auth(x_storyforge_worker_token)
    row = db.get(AIProductionJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    if row.status not in ("claimed", "processing"):
        raise HTTPException(status_code=409, detail="Only active jobs can receive generated footage.")
    filename = Path((file.filename or "").replace("\\", "/")).name
    extension = Path(filename).suffix.lower()
    expected_type = VIDEO_TYPES.get(extension)
    if expected_type is None or (file.content_type or "").split(";")[0].lower() != expected_type:
        raise HTTPException(status_code=415, detail="Upload an MP4, WebM or QuickTime video with a matching media type.")
    job_dir = _media_root() / "ai-production" / str(row.project_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    output_id = uuid.uuid4()
    storage_key = f"ai-production/{row.project_id}/{output_id}{extension}"
    destination = _media_root() / storage_key
    temporary = destination.with_suffix(destination.suffix + ".part")
    digest = hashlib.sha256()
    size = 0
    try:
        with temporary.open("wb") as target:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_OUTPUT_BYTES:
                    raise HTTPException(status_code=413, detail="Generated video uploads are limited to 2 GiB.")
                digest.update(chunk)
                target.write(chunk)
        if size == 0:
            raise HTTPException(status_code=422, detail="Generated video is empty.")
        with temporary.open("rb") as source:
            header = source.read(16)
        if extension == ".mp4" and b"ftyp" not in header:
            raise HTTPException(status_code=422, detail="The MP4 file signature is invalid.")
        if extension == ".webm" and not header.startswith(bytes.fromhex("1a45dfa3")):
            raise HTTPException(status_code=422, detail="The WebM file signature is invalid.")
        if extension == ".mov" and b"ftyp" not in header:
            raise HTTPException(status_code=422, detail="The QuickTime file signature is invalid.")
        os.replace(temporary, destination)
        row.output_storage_key = storage_key
        row.output_filename = filename[:255]
        row.output_content_type = expected_type
        row.output_size_bytes = size
        row.output_sha256 = digest.hexdigest()
        row.output_duration_ms = duration_ms
        row.output_width = width
        row.output_height = height
        row.provider_name = provider_name.strip() or row.provider_name
        row.model_name = model_name.strip() or row.model_name
        row.progress = 100
        row.status = "review"
        row.completed_at = datetime.now(timezone.utc)
        row.result_json = {
            "output": {"filename": row.output_filename, "content_type": expected_type,
                "size_bytes": size, "sha256": row.output_sha256, "duration_ms": duration_ms,
                "width": width, "height": height},
        }
        package = db.get(AIProductionShotPackage, row.package_id)
        if package:
            package.status = "generated"
        db.commit()
        db.refresh(row)
        return _read(row)
    except Exception:
        db.rollback()
        temporary.unlink(missing_ok=True)
        if row.output_storage_key is None:
            destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


@router.get("/api/projects/{project_id}/ai-production/jobs/{job_id}/output")
def download_ai_production_output(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    row = db.scalar(select(AIProductionJob).where(AIProductionJob.id == job_id, AIProductionJob.project_id == project_id))
    if row is None or not row.output_storage_key or row.status not in ("review", "approved", "rejected"):
        raise HTTPException(status_code=404, detail="Generated footage is not available.")
    path = (_media_root() / row.output_storage_key).resolve()
    root = _media_root().resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Generated footage is missing from storage.")
    return FileResponse(path, media_type=row.output_content_type, filename=row.output_filename)


@router.get("/api/projects/{project_id}/ai-production/jobs")
def list_ai_production_jobs(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    rows = db.scalars(select(AIProductionJob).where(AIProductionJob.project_id == project_id).order_by(AIProductionJob.created_at.desc()).limit(200)).all()
    return [_read(row) for row in rows]


@router.get("/api/projects/{project_id}/ai-production/jobs/{job_id}")
def get_ai_production_job(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    row = db.scalar(select(AIProductionJob).where(AIProductionJob.id == job_id, AIProductionJob.project_id == project_id))
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    return _read(row)


@router.post("/api/projects/{project_id}/ai-production/jobs/{job_id}/cancel")
def cancel_ai_production_job(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id, write=True)
    row = db.scalar(select(AIProductionJob).where(AIProductionJob.id == job_id, AIProductionJob.project_id == project_id))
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
    _worker_auth(x_storyforge_worker_token)
    row = db.scalar(select(AIProductionJob).where(AIProductionJob.status == "queued").order_by(AIProductionJob.created_at).with_for_update(skip_locked=True).limit(1))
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
        "manifest_sha256": package.manifest_sha256,
        "manifest": _worker_manifest(package.manifest_json, row.id),
    }, "media_base_url": os.getenv("STORYFORGE_PUBLIC_BASE_URL", "").rstrip("/") or None}


@router.post("/api/projects/{project_id}/ai-production/jobs/{job_id}/review")
def review_ai_production_job(project_id: uuid.UUID, job_id: uuid.UUID, payload: ReviewInput, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id, write=True)
    row = db.scalar(select(AIProductionJob).where(AIProductionJob.id == job_id, AIProductionJob.project_id == project_id))
    if row is None:
        raise HTTPException(status_code=404, detail="AI production job not found.")
    if row.status != "review":
        raise HTTPException(status_code=409, detail="Only completed jobs awaiting review can be approved or rejected.")
    if not row.output_storage_key:
        raise HTTPException(status_code=409, detail="A generated video file must be uploaded before approval.")
    row.status = payload.decision
    row.reviewed_by_user_id = user.id
    row.reviewed_at = datetime.now(timezone.utc)
    row.result_json = {**(row.result_json or {}), "review_notes": payload.notes}
    package = db.get(AIProductionShotPackage, row.package_id)
    if package:
        package.status = payload.decision
    if payload.decision == "approved":
        run = db.get(SceneRun, package.scene_run_id) if package else None
        cast = db.scalars(select(CastMemberInstance).where(CastMemberInstance.scene_run_id == run.id, CastMemberInstance.instance_status == "ready")).all() if run else []
        root = Path(os.getenv("STORYFORGE_ASSET_DIR", "/app/storage/assets")).resolve()
        source = (_media_root() / row.output_storage_key).resolve()
        if root not in source.parents:
            root.mkdir(parents=True, exist_ok=True)
        for member in cast:
            character = db.get(ProjectCharacter, member.character_id)
            if character is None or character.status != "active":
                continue
            label = f"AI shot {package.shot_key} r{row.attempt}"
            version = (db.scalar(select(func.max(CharacterReferenceAsset.version)).where(
                CharacterReferenceAsset.character_id == character.id,
                CharacterReferenceAsset.label == label,
            )) or 0) + 1
            reference_id = uuid.uuid4()
            ext = Path(row.output_filename or "generated.mp4").suffix.lower().lstrip(".") or "mp4"
            key = f"{row.project_id}/{reference_id}.{ext}"
            target = root / key
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            db.add(CharacterReferenceAsset(
                id=reference_id, project_id=row.project_id, character_id=character.id,
                label=label, reference_role="approved_render", media_type="video",
                original_filename=row.output_filename or "generated.mp4", file_format=ext[:8],
                content_type=row.output_content_type or "video/mp4",
                size_bytes=row.output_size_bytes, sha256=row.output_sha256,
                storage_key=key, version=version,
                metadata_json={"ai_production_job_id": str(row.id), "shot_key": package.shot_key,
                    "shot_package_id": str(package.id), "duration_ms": row.output_duration_ms,
                    "width": row.output_width, "height": row.output_height},
                created_by_user_id=user.id,
            ))
    db.commit()
    db.refresh(row)
    return _read(row)
