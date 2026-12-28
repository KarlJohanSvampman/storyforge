"""Collaborative, revisioned actor-zone calibration profiles."""

import math
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .models import ActorZoneCalibrationProfile, CastMemberInstance, SceneRun
from .production_assets import _project_access
from .projects import CurrentUser, DbSession

router = APIRouter(prefix="/api/projects/{project_id}/cast-members", tags=["actor-zone calibration"])


class ActorZoneCalibrationSave(BaseModel):
    expected_revision: int = Field(ge=0)
    profile: dict[str, Any]


def _cast_member_or_404(db: DbSession, project_id: uuid.UUID, cast_member_id: uuid.UUID):
    member = db.scalar(
        select(CastMemberInstance)
        .join(SceneRun, SceneRun.id == CastMemberInstance.scene_run_id)
        .where(CastMemberInstance.id == cast_member_id, SceneRun.project_id == project_id)
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Cast member not found in this project.")
    return member


def _validate_profile(profile: dict[str, Any], project_id: uuid.UUID, cast_member_id: uuid.UUID) -> None:
    if profile.get("version") != 1:
        raise HTTPException(status_code=422, detail="Unsupported actor-zone calibration profile version.")
    if profile.get("projectId") != str(project_id) or profile.get("castMemberId") != str(cast_member_id):
        raise HTTPException(status_code=422, detail="Calibration profile scope does not match the requested project and cast member.")
    calibration = profile.get("calibration")
    origin = calibration.get("origin") if isinstance(calibration, dict) else None
    dimensions = profile.get("dimensions")
    if not isinstance(origin, dict) or not isinstance(dimensions, dict):
        raise HTTPException(status_code=422, detail="Calibration coordinates and zone dimensions are required.")
    numeric_values = [origin.get(axis) for axis in ("x", "y", "z")] + [calibration.get("yaw")]
    numeric_values += [dimensions.get(key) for key in ("physicalWidth", "physicalDepth", "virtualWidth", "virtualDepth")]
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in numeric_values):
        raise HTTPException(status_code=422, detail="Calibration coordinates and dimensions must be finite numbers.")
    if any(value <= 0 for value in numeric_values[4:]):
        raise HTTPException(status_code=422, detail="Zone dimensions must be greater than zero.")
    if not isinstance(profile.get("updatedAt"), str):
        raise HTTPException(status_code=422, detail="Calibration timestamp is required.")


def _read(row: ActorZoneCalibrationProfile) -> dict[str, Any]:
    return {
        "revision": row.revision,
        "profile": row.profile_json,
        "updated_by_user_id": str(row.updated_by_user_id),
        "updated_at": row.updated_at,
    }


@router.get("/{cast_member_id}/actor-zone-calibration")
def get_actor_zone_calibration(project_id: uuid.UUID, cast_member_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    _cast_member_or_404(db, project_id, cast_member_id)
    row = db.scalar(select(ActorZoneCalibrationProfile).where(
        ActorZoneCalibrationProfile.project_id == project_id,
        ActorZoneCalibrationProfile.cast_member_instance_id == cast_member_id,
    ))
    return _read(row) if row else None


@router.put("/{cast_member_id}/actor-zone-calibration")
def save_actor_zone_calibration(
    project_id: uuid.UUID,
    cast_member_id: uuid.UUID,
    payload: ActorZoneCalibrationSave,
    db: DbSession,
    user: CurrentUser,
):
    _project_access(db, project_id, user.id, write=True)
    _cast_member_or_404(db, project_id, cast_member_id)
    _validate_profile(payload.profile, project_id, cast_member_id)

    row = db.scalar(select(ActorZoneCalibrationProfile).where(
        ActorZoneCalibrationProfile.project_id == project_id,
        ActorZoneCalibrationProfile.cast_member_instance_id == cast_member_id,
    ))
    if row is None:
        if payload.expected_revision != 0:
            raise HTTPException(status_code=409, detail={"message": "Calibration profile does not exist at the expected revision.", "current_revision": 0})
        row = ActorZoneCalibrationProfile(
            project_id=project_id,
            cast_member_instance_id=cast_member_id,
            revision=1,
            profile_json=payload.profile,
            updated_by_user_id=user.id,
        )
        db.add(row)
        try:
            db.commit()
            db.refresh(row)
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail={"message": "Another collaborator created this calibration. Reload before saving.", "current_revision": 1})
        return _read(row)

    if row.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail={
            "message": "Calibration changed since it was loaded. Reload the latest revision before saving.",
            "current_revision": row.revision,
        })
    result = db.execute(
        update(ActorZoneCalibrationProfile)
        .where(
            ActorZoneCalibrationProfile.id == row.id,
            ActorZoneCalibrationProfile.revision == payload.expected_revision,
        )
        .values(
            revision=payload.expected_revision + 1,
            profile_json=payload.profile,
            updated_by_user_id=user.id,
            updated_at=datetime.now(timezone.utc),
        )
    )
    if result.rowcount != 1:
        db.rollback()
        latest = db.scalar(select(ActorZoneCalibrationProfile.revision).where(ActorZoneCalibrationProfile.id == row.id)) or 0
        raise HTTPException(status_code=409, detail={"message": "Calibration changed while saving. Reload before saving.", "current_revision": latest})
    db.commit()
    db.refresh(row)
    return _read(row)


@router.delete("/{cast_member_id}/actor-zone-calibration", status_code=204)
def delete_actor_zone_calibration(project_id: uuid.UUID, cast_member_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id, write=True)
    _cast_member_or_404(db, project_id, cast_member_id)
    row = db.scalar(select(ActorZoneCalibrationProfile).where(
        ActorZoneCalibrationProfile.project_id == project_id,
        ActorZoneCalibrationProfile.cast_member_instance_id == cast_member_id,
    ))
    if row is not None:
        db.delete(row)
        db.commit()
    return None
