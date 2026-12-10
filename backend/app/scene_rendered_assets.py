"""Read and download immutable completed scene masters."""
import os
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select

from .models import SceneRenderedAsset
from .projects import CurrentUser, DbSession, _membership, _project_or_404

router = APIRouter(tags=["rendered scene assets"])


class SceneRenderedAssetRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    scene_id: uuid.UUID
    render_job_id: uuid.UUID
    manifest_id: uuid.UUID
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    duration_ms: int
    width: int
    height: int
    metadata_json: dict
    created_at: datetime
    download_url: str


def _access(db, project_id, user_id):
    _project_or_404(db, project_id)
    _membership(db, project_id, user_id)


def _path(storage_key: str) -> Path:
    root = Path(os.getenv("STORYFORGE_RENDERED_SCENE_DIR", "/app/storage/rendered-scenes")).resolve()
    candidate = (root / storage_key).resolve()
    if root not in candidate.parents:
        raise HTTPException(status_code=500, detail="Invalid rendered scene storage key.")
    return candidate


@router.get("/api/projects/{project_id}/rendered-scenes", response_model=list[SceneRenderedAssetRead])
def list_rendered_scenes(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    rows = db.scalars(select(SceneRenderedAsset).where(
        SceneRenderedAsset.project_id == project_id,
    ).order_by(SceneRenderedAsset.created_at.desc())).all()
    return [SceneRenderedAssetRead(
        id=row.id, project_id=row.project_id, scene_id=row.scene_id,
        render_job_id=row.render_job_id, manifest_id=row.manifest_id,
        original_filename=row.original_filename, content_type=row.content_type,
        size_bytes=row.size_bytes, sha256=row.sha256, duration_ms=row.duration_ms,
        width=row.width, height=row.height, metadata_json=row.metadata_json or {},
        created_at=row.created_at,
        download_url=f"/api/projects/{project_id}/rendered-scenes/{row.id}/download",
    ) for row in rows]


@router.get("/api/projects/{project_id}/rendered-scenes/{asset_id}/preview")
def preview_rendered_scene(project_id: uuid.UUID, asset_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    row = db.scalar(select(SceneRenderedAsset).where(SceneRenderedAsset.id == asset_id, SceneRenderedAsset.project_id == project_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Rendered scene asset not found.")
    path = _path(row.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Rendered scene media is missing from storage.")
    return FileResponse(path, media_type=row.content_type, filename=row.original_filename, content_disposition_type="inline")


@router.get("/api/projects/{project_id}/rendered-scenes/{asset_id}/download")
def download_rendered_scene(project_id: uuid.UUID, asset_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    row = db.scalar(select(SceneRenderedAsset).where(
        SceneRenderedAsset.id == asset_id,
        SceneRenderedAsset.project_id == project_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Rendered scene asset not found.")
    path = _path(row.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Rendered scene media is missing from storage.")
    return FileResponse(path, media_type=row.content_type, filename=row.original_filename)
