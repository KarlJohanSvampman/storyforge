"""Persistent creator identities and public creator discovery."""

import re
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    CreatorProfile, Project, ProjectShowcaseProfile, PublishedRelease,
    ReleaseRating, User,
)
from .projects import CurrentUser, DbSession

router = APIRouter(tags=["creator profiles"])


class CreatorProfileUpdate(BaseModel):
    bio: str = Field(default="", max_length=2400)
    avatar_url: str | None = Field(default=None, max_length=500)
    website_url: str | None = Field(default=None, max_length=500)
    visibility: Literal["private", "public"] = "private"

    @field_validator("bio")
    @classmethod
    def clean_bio(cls, value: str) -> str:
        return value.strip()

    @field_validator("avatar_url", "website_url")
    @classmethod
    def validate_web_url(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("Links must begin with http:// or https://.")
        return value


def _slug(name: str, user_id: uuid.UUID) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:140].strip("-") or "creator"
    return f"{base}-{str(user_id)[:8]}"


def _get_or_create_profile(db: Session, user: User) -> CreatorProfile:
    profile = db.scalar(select(CreatorProfile).where(CreatorProfile.user_id == user.id))
    if profile is None:
        profile = CreatorProfile(
            user_id=user.id, public_slug=_slug(user.display_name, user.id),
            bio="", visibility="private",
        )
        db.add(profile)
        db.flush()
    return profile


def _profile_payload(profile: CreatorProfile, user: User) -> dict:
    return {
        "id": str(profile.id), "user_id": str(user.id),
        "creator_name": user.display_name, "public_slug": profile.public_slug,
        "bio": profile.bio, "avatar_url": profile.avatar_url,
        "website_url": profile.website_url, "visibility": profile.visibility,
        "public_url": f"/creators/{profile.public_slug}" if profile.visibility == "public" else None,
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
    }


@router.get("/api/me/creator-profile")
def get_my_creator_profile(db: DbSession, user: CurrentUser):
    profile = _get_or_create_profile(db, user)
    db.commit()
    db.refresh(profile)
    return _profile_payload(profile, user)


@router.put("/api/me/creator-profile")
def update_my_creator_profile(payload: CreatorProfileUpdate, db: DbSession, user: CurrentUser):
    profile = _get_or_create_profile(db, user)
    for field, value in payload.model_dump().items():
        setattr(profile, field, value)
    db.commit()
    db.refresh(profile)
    return _profile_payload(profile, user)


@router.get("/api/public/discovery/facets")
def public_discovery_facets(db: DbSession):
    release_genres = select(PublishedRelease.genre.label("genre")).where(
        PublishedRelease.visibility == "public", PublishedRelease.genre != "",
    )
    idea_genres = select(Project.genre.label("genre")).join(
        ProjectShowcaseProfile, ProjectShowcaseProfile.project_id == Project.id,
    ).where(ProjectShowcaseProfile.visibility == "public", Project.genre != "")
    genres = sorted({str(row[0]).strip() for row in db.execute(release_genres.union(idea_genres)).all() if row[0] and str(row[0]).strip()}, key=str.casefold)

    creators = db.execute(
        select(CreatorProfile.public_slug, User.display_name)
        .join(User, User.id == CreatorProfile.user_id)
        .where(CreatorProfile.visibility == "public")
        .order_by(User.display_name)
    ).all()
    return {
        "genres": genres,
        "categories": [{"value": "fiction", "label": "Fiction"}, {"value": "documentary", "label": "Documentary"}],
        "formats": [{"value": "movie", "label": "Film"}, {"value": "tv_series", "label": "TV series"}],
        "creators": [{"slug": slug, "name": name, "url": f"/creators/{slug}"} for slug, name in creators],
    }


@router.get("/api/public/creators/{slug}")
def get_public_creator_profile(slug: str, db: DbSession):
    profile = db.scalar(select(CreatorProfile).where(
        CreatorProfile.public_slug == slug, CreatorProfile.visibility == "public",
    ))
    if profile is None:
        raise HTTPException(status_code=404, detail="Creator profile not found.")
    user = db.get(User, profile.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Creator profile not found.")

    releases = db.scalars(select(PublishedRelease).where(
        PublishedRelease.creator_user_id == user.id,
        PublishedRelease.visibility == "public",
    ).order_by(PublishedRelease.published_at.desc()).limit(100)).all()
    release_ids = [item.id for item in releases]
    rating_rows = db.execute(select(
        ReleaseRating.release_id, func.count(ReleaseRating.id), func.avg(ReleaseRating.score),
    ).where(ReleaseRating.release_id.in_(release_ids)).group_by(ReleaseRating.release_id)).all() if release_ids else []
    rating_counts = {rid: int(count) for rid, count, _ in rating_rows}
    rating_averages = {rid: round(float(avg), 2) if avg is not None else None for rid, _, avg in rating_rows}
    total_ratings = sum(rating_counts.values())
    weighted_score = sum((rating_averages.get(item.id) or 0) * rating_counts.get(item.id, 0) for item in releases)
    release_items = [{
        "slug": item.slug, "title": item.title, "synopsis": item.synopsis,
        "genre": item.genre, "category": item.category, "format": item.format,
        "published_at": item.published_at.isoformat() if item.published_at else None,
        "poster_url": f"/api/public/releases/{item.slug}/poster" if (item.manifest_json or {}).get("poster") else None,
        "average_score": rating_averages.get(item.id), "rating_count": rating_counts.get(item.id, 0),
    } for item in releases]

    ideas = db.execute(select(ProjectShowcaseProfile, Project).join(
        Project, Project.id == ProjectShowcaseProfile.project_id,
    ).where(
        Project.owner_user_id == user.id,
        ProjectShowcaseProfile.visibility == "public",
    ).order_by(ProjectShowcaseProfile.updated_at.desc()).limit(100)).all()
    idea_items = [{
        "slug": showcase.slug, "title": project.title, "tagline": showcase.tagline,
        "synopsis": showcase.synopsis, "genre": project.genre,
        "category": project.category, "format": project.format,
        "profile_url": f"/projects/{showcase.slug}",
        "cover_image_url": (
            f"/api/public/projects/{showcase.slug}/screenshots/{showcase.hero_screenshot_index}"
            if showcase.hero_screenshot_index is not None else
            (f"/api/public/projects/{showcase.slug}/screenshots/0" if showcase.screenshots else None)
        ),
    } for showcase, project in ideas]

    return {
        **_profile_payload(profile, user),
        "published_works": len(release_items),
        "public_ideas": len(idea_items),
        "rating_count": total_ratings,
        "average_score": round(weighted_score / total_ratings, 2) if total_ratings else None,
        "releases": release_items,
        "ideas": idea_items,
    }
