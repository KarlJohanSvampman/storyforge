"""Idea-first public project profiles and audience feedback."""

import hashlib
import re
import subprocess
import uuid

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .audio import _safe_path
from .review_abuse import record_review_action
from .models import (
    CastingAssignment, CreatorProfile, Project, ProjectCharacter, ProjectCreditConsent, ProjectShowcaseProfile,
    ProductionVideoAsset, ShowcaseRating, ShowcaseReview, ShowcaseReviewReport, ShowcaseReviewModerationEvent, User, VideoRenderJob,
)
from .projects import CurrentUser, DbSession, _membership
from .schemas import (ShowcaseProfileUpdate, ShowcaseRatingUpsert, ShowcaseReviewModerationUpdate,
    ShowcaseReviewReportCreate, ShowcaseReviewUpsert)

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
        or job.output_size_bytes != asset.size_bytes or job.output_content_type != asset.content_type
        or job.duration_ms != asset.duration_ms or job.width != asset.width or job.height != asset.height):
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
        "selected_trailer_ids": [item["id"] for item in trailers], "trailers": trailers,
        "screenshots": profile.screenshots or [],
        "hero_screenshot_index": profile.hero_screenshot_index,
        "hero_image_url": (f"/api/public/projects/{profile.slug}/screenshots/{profile.hero_screenshot_index}" if profile.hero_screenshot_index is not None else (f"/api/public/projects/{profile.slug}/screenshots/0" if profile.screenshots else None)),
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
    hero_index = payload.hero_screenshot_index
    if hero_index is not None and hero_index >= len(screenshots):
        raise HTTPException(status_code=422, detail="Choose a hero image from the selected screenshots, or clear the selection.")
    profile.screenshots = screenshots
    profile.hero_screenshot_index = hero_index
    db.commit()
    db.refresh(profile)
    return _profile_settings(profile, db)


@router.get("/api/public/projects")
def list_public_project_showcases(
    db: DbSession,
    genre: str | None = Query(default=None, max_length=80),
    category: str | None = Query(default=None, max_length=20),
    format: str | None = Query(default=None, max_length=20),
    creator: str | None = Query(default=None, max_length=120),
    q: str | None = Query(default=None, max_length=160),
    sort: str = Query(default="recent", pattern="^(recent|popular|top_rated)$"),
    limit: int = Query(default=12, ge=1, le=40),
    offset: int = Query(default=0, ge=0, le=10000),
):
    ratings = select(
        ShowcaseRating.profile_id.label("profile_id"),
        func.count(ShowcaseRating.id).label("rating_count"),
        func.avg(ShowcaseRating.score).label("average_score"),
    ).where(ShowcaseRating.subject_type == "idea").group_by(ShowcaseRating.profile_id).subquery()
    statement = select(
        ProjectShowcaseProfile, Project, User, CreatorProfile.public_slug,
        func.coalesce(ratings.c.rating_count, 0), ratings.c.average_score,
    ).join(Project, Project.id == ProjectShowcaseProfile.project_id).join(
        User, User.id == Project.owner_user_id,
    ).outerjoin(CreatorProfile, CreatorProfile.user_id == User.id).outerjoin(
        ratings, ratings.c.profile_id == ProjectShowcaseProfile.id,
    ).where(ProjectShowcaseProfile.visibility == "public")
    if genre and genre.strip():
        statement = statement.where(Project.genre.ilike(f"%{genre.strip()}%"))
    if category in {"fiction", "documentary"}:
        statement = statement.where(Project.category == category)
    if format in {"movie", "tv_series"}:
        statement = statement.where(Project.format == format)
    if creator and creator.strip():
        statement = statement.where(User.display_name.ilike(f"%{creator.strip()}%"))
    if q and q.strip():
        term = f"%{q.strip()}%"
        statement = statement.where(
            Project.title.ilike(term) | Project.logline.ilike(term) |
            ProjectShowcaseProfile.tagline.ilike(term) |
            ProjectShowcaseProfile.synopsis.ilike(term)
        )
    if sort == "popular":
        ordering = (func.coalesce(ratings.c.rating_count, 0).desc(), ProjectShowcaseProfile.updated_at.desc())
    elif sort == "top_rated":
        ordering = (ratings.c.average_score.desc().nullslast(), func.coalesce(ratings.c.rating_count, 0).desc(), ProjectShowcaseProfile.updated_at.desc())
    else:
        ordering = (ProjectShowcaseProfile.updated_at.desc(),)
    rows = db.execute(statement.order_by(*ordering, ProjectShowcaseProfile.id).limit(limit).offset(offset)).all()
    return [{
        "slug": profile.slug, "title": project.title, "tagline": profile.tagline,
        "synopsis": profile.synopsis, "genre": project.genre, "category": project.category,
        "format": project.format, "creator_name": owner.display_name,
        "profile_url": f"/projects/{profile.slug}",
        "trailer_count": len(profile.selected_trailer_ids or []),
        "screenshot_count": len(profile.screenshots or []),
        "cover_image_url": (f"/api/public/projects/{profile.slug}/screenshots/{profile.hero_screenshot_index}" if profile.hero_screenshot_index is not None else (f"/api/public/projects/{profile.slug}/screenshots/0" if profile.screenshots else None)),
        "idea_rating_count": int(rating_count or 0),
        "idea_average_score": round(float(average_score), 2) if average_score is not None else None,
        "creator_profile_url": f"/creators/{creator_slug}" if creator_slug and db.scalar(select(CreatorProfile.visibility).where(CreatorProfile.public_slug == creator_slug)) == "public" else None,
    } for profile, project, owner, creator_slug, rating_count, average_score in rows]


@router.get("/api/public/projects/{slug}")
def get_public_project_showcase(slug: str, db: DbSession):
    profile = _profile_by_slug(db, slug)
    db.execute(update(ProjectShowcaseProfile).where(
        ProjectShowcaseProfile.id == profile.id,
    ).values(
        view_count=ProjectShowcaseProfile.view_count + 1,
        last_viewed_at=func.now(),
    ))
    db.commit()
    db.refresh(profile)
    project = db.get(Project, profile.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project profile not found.")
    owner = db.get(User, project.owner_user_id)
    consents = db.scalars(select(ProjectCreditConsent).where(
        ProjectCreditConsent.project_id == project.id,
        ProjectCreditConsent.revoked_at.is_(None),
    ).order_by(ProjectCreditConsent.category, ProjectCreditConsent.role_label, ProjectCreditConsent.public_name)).all()
    credits = []
    for item in consents:
        credit = {"category": item.category, "role_label": item.role_label, "public_name": item.public_name}
        if item.category == "cast":
            assignment = db.scalar(select(CastingAssignment).where(
                CastingAssignment.project_id == project.id,
                CastingAssignment.actor_id == item.actor_id,
                CastingAssignment.status == "active",
            ))
            if assignment is None:
                continue
            character = db.get(ProjectCharacter, assignment.character_id)
            credit["character_name"] = character.name if character else None
        credits.append(credit)
    trailers = []
    for asset_id in profile.selected_trailer_ids or []:
        try:
            asset = _validated_video(db, project.id, uuid.UUID(str(asset_id)))
        except (HTTPException, ValueError):
            continue
        trailers.append({"id": str(asset.id), "title": asset.title, "duration_ms": asset.duration_ms,
            "width": asset.width, "height": asset.height,
            "video_url": f"/api/public/projects/{profile.slug}/trailers/{asset.id}"})
    screenshots = [{
        "index": index, "caption": item.get("caption", ""),
        "image_url": f"/api/public/projects/{profile.slug}/screenshots/{index}",
    } for index, item in enumerate(profile.screenshots or [])]
    return {
        "slug": profile.slug, "visibility": profile.visibility,
        "title": project.title, "tagline": profile.tagline, "synopsis": profile.synopsis,
        "logline": project.logline, "genre": project.genre, "category": project.category,
        "format": project.format, "creator_name": owner.display_name if owner else "StoryForge creator",
        "credits": credits, "trailers": trailers, "screenshots": screenshots,
        "hero_image_index": profile.hero_screenshot_index,
        "hero_image_url": (f"/api/public/projects/{profile.slug}/screenshots/{profile.hero_screenshot_index}" if profile.hero_screenshot_index is not None and profile.hero_screenshot_index < len(screenshots) else (screenshots[0]["image_url"] if screenshots else None)),
        "idea_feedback": _feedback_summary(db, profile.id, "idea", None),
    }


@router.get("/api/projects/{project_id}/showcase/analytics")
def get_project_showcase_analytics(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    membership = _membership(db, project_id, user.id)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only the project owner can view showcase analytics.")
    profile = db.scalar(select(ProjectShowcaseProfile).where(
        ProjectShowcaseProfile.project_id == project_id,
    ))
    if profile is None:
        raise HTTPException(status_code=404, detail="Project showcase not found.")
    ratings = db.execute(select(
        func.count(ShowcaseRating.id), func.avg(ShowcaseRating.score),
    ).where(
        ShowcaseRating.profile_id == profile.id,
        ShowcaseRating.subject_type == "idea",
        ShowcaseRating.subject_key == "idea",
    )).one()
    visible_reviews = db.scalar(select(func.count(ShowcaseReview.id)).where(
        ShowcaseReview.profile_id == profile.id,
        ShowcaseReview.subject_type == "idea",
        ShowcaseReview.subject_key == "idea",
        ShowcaseReview.status == "visible",
    )) or 0
    return {
        "profile_views": profile.view_count,
        "last_viewed_at": profile.last_viewed_at.isoformat() if profile.last_viewed_at else None,
        "idea_rating_count": int(ratings[0] or 0),
        "idea_average_score": round(float(ratings[1]), 2) if ratings[1] is not None else None,
        "visible_idea_review_count": int(visible_reviews),
    }


@router.get("/api/public/projects/{slug}/trailers/{asset_id}")
def get_public_project_trailer(slug: str, asset_id: uuid.UUID, db: DbSession):
    profile = _profile_by_slug(db, slug)
    if str(asset_id) not in {str(item) for item in (profile.selected_trailer_ids or [])}:
        raise HTTPException(status_code=404, detail="Trailer not found.")
    asset = _validated_video(db, profile.project_id, asset_id)
    return FileResponse(_safe_path(asset.storage_key), media_type="video/mp4",
        filename=f"{profile.slug}-trailer-{str(asset.id)[:8]}.mp4",
        headers={"Cache-Control": "public, max-age=3600", "Accept-Ranges": "bytes"})


@router.get("/api/public/projects/{slug}/screenshots/{index}")
def get_public_project_screenshot(slug: str, index: int, db: DbSession):
    profile = _profile_by_slug(db, slug)
    screenshots = profile.screenshots or []
    if index < 0 or index >= len(screenshots):
        raise HTTPException(status_code=404, detail="Screenshot not found.")
    item = screenshots[index]
    asset = _validated_video(db, profile.project_id, uuid.UUID(str(item["asset_id"])))
    path = _safe_path(asset.storage_key)
    try:
        result = subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-ss",
            f"{int(item['time_ms']) / 1000:.3f}", "-i", str(path),
            "-frames:v", "1", "-f", "image2pipe", "-vcodec", "mjpeg", "-",
        ], check=True, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(status_code=503, detail="Screenshot frame could not be generated.")
    if not result.stdout:
        raise HTTPException(status_code=404, detail="Screenshot frame is unavailable.")
    return Response(result.stdout, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


def _feedback_target(db: Session, profile: ProjectShowcaseProfile, subject_type: str, trailer_asset_id: uuid.UUID | None):
    if subject_type == "idea":
        if trailer_asset_id is not None:
            raise HTTPException(status_code=422, detail="Idea feedback cannot target a trailer.")
        return "idea", None
    if subject_type != "trailer" or trailer_asset_id is None:
        raise HTTPException(status_code=422, detail="Trailer feedback requires a selected trailer.")
    if str(trailer_asset_id) not in {str(item) for item in (profile.selected_trailer_ids or [])}:
        raise HTTPException(status_code=404, detail="Trailer not found.")
    _validated_video(db, profile.project_id, trailer_asset_id)
    return str(trailer_asset_id), trailer_asset_id


def _feedback_summary(db: Session, profile_id: uuid.UUID, subject_type: str, trailer_asset_id: uuid.UUID | None):
    subject_key = "idea" if subject_type == "idea" else str(trailer_asset_id)
    counts = db.execute(select(func.count(ShowcaseRating.id), func.avg(ShowcaseRating.score)).where(
        ShowcaseRating.profile_id == profile_id, ShowcaseRating.subject_type == subject_type,
        ShowcaseRating.subject_key == subject_key,
    )).one()
    reviews = db.scalars(select(ShowcaseReview).where(
        ShowcaseReview.profile_id == profile_id, ShowcaseReview.subject_type == subject_type,
        ShowcaseReview.subject_key == subject_key, ShowcaseReview.status == "visible",
    ).order_by(ShowcaseReview.created_at.desc()).limit(50)).all()
    output_reviews = []
    for review in reviews:
        author = db.get(User, review.user_id)
        output_reviews.append({"id": str(review.id), "body": review.body,
            "author_name": author.display_name if author else "StoryForge member",
            "created_at": review.created_at.isoformat() if review.created_at else None})
    return {"rating_count": int(counts[0] or 0),
        "average_score": round(float(counts[1]), 2) if counts[1] is not None else None,
        "reviews": output_reviews}


@router.get("/api/public/projects/{slug}/feedback")
def get_public_project_feedback(
    slug: str, db: DbSession,
    subject_type: str = Query(default="idea", pattern="^(idea|trailer)$"),
    trailer_asset_id: uuid.UUID | None = None,
):
    profile = _profile_by_slug(db, slug)
    _, trailer_id = _feedback_target(db, profile, subject_type, trailer_asset_id)
    return _feedback_summary(db, profile.id, subject_type, trailer_id)


@router.put("/api/public/projects/{slug}/rating")
def upsert_public_project_rating(slug: str, payload: ShowcaseRatingUpsert, db: DbSession, user: CurrentUser):
    profile = _profile_by_slug(db, slug)
    subject_key, trailer_id = _feedback_target(db, profile, payload.subject_type, payload.trailer_asset_id)
    rating = db.scalar(select(ShowcaseRating).where(
        ShowcaseRating.profile_id == profile.id, ShowcaseRating.user_id == user.id,
        ShowcaseRating.subject_key == subject_key,
    ))
    if rating is None:
        db.add(ShowcaseRating(profile_id=profile.id, user_id=user.id,
            subject_type=payload.subject_type, subject_key=subject_key,
            trailer_asset_id=trailer_id, score=payload.score))
    else:
        rating.score = payload.score
    db.commit()
    return {"saved": True, "score": payload.score, "subject_type": payload.subject_type}


@router.put("/api/public/projects/{slug}/review")
def upsert_public_project_review(slug: str, payload: ShowcaseReviewUpsert, db: DbSession, user: CurrentUser):
    profile = _profile_by_slug(db, slug)
    subject_key, trailer_id = _feedback_target(db, profile, payload.subject_type, payload.trailer_asset_id)
    review = db.scalar(select(ShowcaseReview).where(
        ShowcaseReview.profile_id == profile.id, ShowcaseReview.user_id == user.id,
        ShowcaseReview.subject_key == subject_key,
    ))
    record_review_action(db, user.id, "review_submit")
    if review is None:
        db.add(ShowcaseReview(profile_id=profile.id, user_id=user.id,
            subject_type=payload.subject_type, subject_key=subject_key,
            trailer_asset_id=trailer_id, body=payload.body))
    else:
        review.body = payload.body
        review.status = "visible"
    db.commit()
    return {"saved": True, "subject_type": payload.subject_type}


@router.post("/api/public/projects/{slug}/reviews/{review_id}/reports", status_code=201)
def report_public_project_review(
    slug: str, review_id: uuid.UUID, payload: ShowcaseReviewReportCreate,
    db: DbSession, user: CurrentUser,
):
    profile = _profile_by_slug(db, slug)
    review = db.scalar(select(ShowcaseReview).where(
        ShowcaseReview.id == review_id,
        ShowcaseReview.profile_id == profile.id,
    ).with_for_update())
    if review is None or review.status != "visible":
        raise HTTPException(status_code=404, detail="Review not found.")
    if review.user_id == user.id:
        raise HTTPException(status_code=409, detail="You cannot report your own review.")
    existing = db.scalar(select(ShowcaseReviewReport).where(
        ShowcaseReviewReport.review_id == review.id,
        ShowcaseReviewReport.reporter_user_id == user.id,
    ))
    if existing is not None:
        raise HTTPException(status_code=409, detail="You have already reported this review.")
    record_review_action(db, user.id, "review_report")
    db.add(ShowcaseReviewReport(
        review_id=review.id, reporter_user_id=user.id, reason=payload.reason,
    ))
    db.flush()
    report_count = db.scalar(select(func.count(ShowcaseReviewReport.id)).where(
        ShowcaseReviewReport.review_id == review.id,
        ShowcaseReviewReport.status == "open",
    )) or 0
    if report_count >= 3:
        review.status = "hidden"
    db.commit()
    return {"reported": True, "review_hidden": review.status == "hidden"}


@router.get("/api/projects/{project_id}/showcase/reports")
def list_project_showcase_review_reports(
    project_id: uuid.UUID, db: DbSession, user: CurrentUser,
):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    membership = _membership(db, project_id, user.id)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only the project owner can moderate showcase reviews.")
    profile = db.scalar(select(ProjectShowcaseProfile).where(
        ProjectShowcaseProfile.project_id == project_id,
    ))
    if profile is None:
        return {"reviews": []}
    rows = db.execute(
        select(ShowcaseReview, User.display_name)
        .join(User, User.id == ShowcaseReview.user_id)
        .where(ShowcaseReview.profile_id == profile.id)
        .order_by(ShowcaseReview.updated_at.desc())
        .limit(200)
    ).all()
    reviews = []
    for review, author_name in rows:
        reports = db.scalars(select(ShowcaseReviewReport).where(
            ShowcaseReviewReport.review_id == review.id,
        ).order_by(ShowcaseReviewReport.created_at.asc())).all()
        events = db.execute(
            select(ShowcaseReviewModerationEvent, User.display_name)
            .join(User, User.id == ShowcaseReviewModerationEvent.actor_user_id)
            .where(ShowcaseReviewModerationEvent.review_id == review.id)
            .order_by(ShowcaseReviewModerationEvent.created_at.asc())
        ).all()
        if not reports and not events and review.status == "visible":
            continue
        reviews.append({
            "id": str(review.id), "subject_type": review.subject_type,
            "subject_key": review.subject_key, "body": review.body,
            "author_name": author_name, "status": review.status,
            "reports": [{"reason": item.reason, "status": item.status,
                "created_at": item.created_at.isoformat() if item.created_at else None}
                for item in reports],
            "moderation_history": [{
                "actor_name": actor_name, "previous_status": event.previous_status,
                "new_status": event.new_status, "reason": event.reason,
                "created_at": event.created_at.isoformat() if event.created_at else None,
            } for event, actor_name in events],
        })
    return {"reviews": reviews}


@router.put("/api/projects/{project_id}/showcase/reviews/{review_id}/moderation")
def moderate_project_showcase_review(
    project_id: uuid.UUID, review_id: uuid.UUID,
    payload: ShowcaseReviewModerationUpdate, db: DbSession, user: CurrentUser,
):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    membership = _membership(db, project_id, user.id)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only the project owner can moderate showcase reviews.")
    profile = db.scalar(select(ProjectShowcaseProfile).where(
        ProjectShowcaseProfile.project_id == project_id,
    ))
    if profile is None:
        raise HTTPException(status_code=404, detail="Project showcase not found.")
    review = db.scalar(select(ShowcaseReview).where(
        ShowcaseReview.id == review_id, ShowcaseReview.profile_id == profile.id,
    ).with_for_update())
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found.")
    previous_status = review.status
    review.status = payload.status
    db.add(ShowcaseReviewModerationEvent(
        review_id=review.id, actor_user_id=user.id,
        previous_status=previous_status, new_status=payload.status,
        reason=payload.reason,
    ))
    db.query(ShowcaseReviewReport).filter(
        ShowcaseReviewReport.review_id == review.id,
        ShowcaseReviewReport.status == "open",
    ).update({"status": "resolved"}, synchronize_session=False)
    db.commit()
    return {"id": str(review.id), "status": review.status, "reports_resolved": True}
