"""Idea-first public project profiles and audience feedback."""

import hashlib
import re
import subprocess
import uuid

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .audio import _safe_path
from .models import (
    Project, ProjectCreditConsent, ProjectShowcaseProfile, ProductionVideoAsset,
    ShowcaseRating, ShowcaseReview, User, VideoRenderJob,
)
from .projects import CurrentUser, DbSession, _membership
from .schemas import ShowcaseProfileUpdate, ShowcaseRatingUpsert, ShowcaseReviewUpsert

router = APIRouter(tags=["project showcase"])


def _slugify(value: str, project_id: uuid.UUID) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:140].strip("-") or "project"
    return f"{base}-{str(project_id)[:8]}"


def _profile_for_project(db: Session, project: Project) -> ProjectShowcaseProfile:
    profile = db.scalar(select(ProjectShowcaseProfile).where(ProjectShowcaseProfile.project_id == project.id))
    if profile is None:
        profile = ProjectShowcaseProfile(
            project_id=project.id, slug=_slugify(project.title, project.id),
            visibility="private", tagline="", synopsis=project.description or project.logline or "",
            selected_trailer_ids=[], screenshots=[],
        )
        db.add(profile)
        db.flush()
    return profile


def _profile_by_slug(db: Session, slug: str, public_only: bool = False) -> ProjectShowcaseProfile:
    profile = db.scalar(select(ProjectShowcaseProfile).where(ProjectShowcaseProfile.slug == slug))
    allowed = {"public"} if public_only else {"public", "unlisted"}
    if profile is None or profile.visibility not in allowed:
        raise HTTPException(status_code=404, detail="Project profile not found.")
    return profile


def _validated_video(db: Session, project_id: uuid.UUID, asset_id: uuid.UUID) -> ProductionVideoAsset:
    asset = db.scalar(select(ProductionVideoAsset).where(
        ProductionVideoAsset.id == asset_id, ProductionVideoAsset.project_id == project_id,
        ProductionVideoAsset.status == "active", ProductionVideoAsset.content_type == "video/mp4",
    ))
    if asset is None:
        raise HTTPException(status_code=404, detail="An active MP4 video from this project is required.")
    job = db.scalar(select(VideoRenderJob).where(
        VideoRenderJob.id == asset.render_job_id, VideoRenderJob.project_id == project_id,
        VideoRenderJob.status == "completed",
    ))
    if (job is None or job.sequence_id != asset.sequence_id
        or job.sequence_revision != asset.sequence_revision
        or job.output_sha256 != asset.sha256 or job.output_storage_key != asset.storage_key
        or job.output_size_bytes != asset.size_bytes or job.output_content_type != asset.content_type):
        raise HTTPException(status_code=409, detail="The selected video does not match a completed render.")
    path = _safe_path(asset.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="The selected video file is missing.")
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != asset.sha256:
        raise HTTPException(status_code=409, detail="The selected video failed integrity verification.")
    return asset


def _profile_settings(profile: ProjectShowcaseProfile, db: Session) -> dict:
    project = db.get(Project, profile.project_id)
    selected_ids = [uuid.UUID(str(item)) for item in (profile.selected_trailer_ids or [])]
    trailers = []
    for asset_id in selected_ids:
        asset = db.get(ProductionVideoAsset, asset_id)
        if asset is not None and asset.project_id == profile.project_id and asset.status == "active":
            trailers.append({"id": str(asset.id), "title": asset.title, "duration_ms": asset.duration_ms,
                "width": asset.width, "height": asset.height})
    return {
        "project_id": str(profile.project_id), "slug": profile.slug, "visibility": profile.visibility,
        "tagline": profile.tagline, "synopsis": profile.synopsis,
        "selected_trailer_ids": [str(item) for item in selected_ids], "trailers": trailers,
        "screenshots": profile.screenshots or [],
        "public_url": f"/projects/{profile.slug}" if profile.visibility != "private" else None,
        "project": {"title": project.title, "logline": project.logline, "genre": project.genre,
            "format": project.format, "category": project.category} if project else None,
    }


@router.get("/api/projects/{project_id}/showcase")
def get_project_showcase_settings(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    membership = _membership(db, project_id, user.id)
    if membership.role not in {"owner", "editor"}:
        raise HTTPException(status_code=403, detail="Only project owners and editors can manage showcase settings.")
    profile = _profile_for_project(db, project)
    db.commit()
    db.refresh(profile)
    return _profile_settings(profile, db)


@router.put("/api/projects/{project_id}/showcase")
def update_project_showcase_settings(project_id: uuid.UUID, payload: ShowcaseProfileUpdate, db: DbSession, user: CurrentUser):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    membership = _membership(db, project_id, user.id)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only the project owner can publish or curate the public profile.")
    profile = _profile_for_project(db, project)
    trailer_ids = list(dict.fromkeys(payload.selected_trailer_ids))
    if len(trailer_ids) > 8:
        raise HTTPException(status_code=422, detail="A public profile can feature at most eight trailer versions.")
    for asset_id in trailer_ids:
        _validated_video(db, project_id, asset_id)

    screenshots = []
    for item in payload.screenshots:
        try:
            asset_id = uuid.UUID(str(item.get("asset_id", "")))
            time_ms = int(item.get("time_ms", -1))
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(status_code=422, detail="Each screenshot needs a valid video asset and time in milliseconds.")
        if time_ms < 0:
            raise HTTPException(status_code=422, detail="Screenshot time cannot be negative.")
        asset = _validated_video(db, project_id, asset_id)
        if time_ms >= asset.duration_ms:
            raise HTTPException(status_code=422, detail="A screenshot time must fall within its source video.")
        caption = str(item.get("caption", "")).strip()
        if len(caption) > 240:
            raise HTTPException(status_code=422, detail="Screenshot captions must be 240 characters or fewer.")
        screenshots.append({"asset_id": str(asset.id), "time_ms": time_ms, "caption": caption})

    profile.visibility = payload.visibility
    profile.tagline = payload.tagline
    profile.synopsis = payload.synopsis
    profile.selected_trailer_ids = [str(item) for item in trailer_ids]
    profile.screenshots = screenshots
    db.commit()
    db.refresh(profile)
    return _profile_settings(profile, db)
