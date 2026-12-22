import math
import uuid
from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    CastMemberInstance, ControllerAssignmentEvent, Project, ProjectCharacter, ProjectExtra, ProjectLocation, ProjectMembership, SceneCharacterAssignment,
    SceneRun, Storyboard, StoryboardScene,
)
from .projects import CurrentUser, DbSession, _membership, _project_or_404
from .schemas import CastMemberInstanceRead, ProjectExtraCreate, ProjectExtraRead, SceneLocomotionPlanUpdate, ScenePeopleMarkersUpdate, SceneRunCreate, SceneRunRead

router = APIRouter(tags=["scene runtime"])


def _scene_run_read(db: Session, run: SceneRun) -> SceneRunRead:
    scene = db.get(StoryboardScene, run.scene_id)
    members = db.scalars(
        select(CastMemberInstance).where(CastMemberInstance.scene_run_id == run.id)
        .order_by(CastMemberInstance.character_name_snapshot)
    ).all()
    participant_ids = set(db.scalars(
        select(SceneCharacterAssignment.character_id)
        .where(SceneCharacterAssignment.scene_id == run.scene_id)
    ).all())
    cast_ids = {item.character_id for item in members}
    return SceneRunRead(
        id=run.id, project_id=run.project_id, storyboard_id=run.storyboard_id,
        scene_id=run.scene_id, scene_title=scene.title, location_id=scene.location_id,
        narrative_version_id=run.narrative_version_id, status=run.status,
        authority_epoch=run.authority_epoch, created_by_user_id=run.created_by_user_id,
        created_at=run.created_at, started_at=run.started_at, ended_at=run.ended_at,
        cast_members=[CastMemberInstanceRead.model_validate(item, from_attributes=True) for item in members],
        uncast_character_ids=sorted(participant_ids - cast_ids, key=str),
        people_markers=run.people_markers or [],
        environment_layout_snapshot=run.environment_layout_snapshot or {},
        environment_context_snapshot=run.environment_context_snapshot or {},
        locomotion_plan_snapshot=run.locomotion_plan_snapshot or {},
    )


def _require_runtime_editor(db: Session, project_id: uuid.UUID, user_id: uuid.UUID) -> Project:
    project = _project_or_404(db, project_id)
    member = _membership(db, project_id, user_id)
    if member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can prepare scene runs.")
    if project.current_phase not in ("storyboard", "production"):
        raise HTTPException(status_code=409, detail="Scene runs require a storyboard or production phase.")
    return project


@router.post("/api/projects/{project_id}/scene-runs", response_model=SceneRunRead, status_code=status.HTTP_201_CREATED)
def create_scene_run(project_id: uuid.UUID, payload: SceneRunCreate, db: DbSession, user: CurrentUser):
    _require_runtime_editor(db, project_id, user.id)
    storyboard = db.scalar(
        select(Storyboard).where(Storyboard.project_id == project_id)
        .order_by(Storyboard.created_at.desc(), Storyboard.id.desc()).limit(1)
    )
    if storyboard is None:
        raise HTTPException(status_code=409, detail="Initialize a storyboard before preparing a scene run.")
    scene = db.scalar(select(StoryboardScene).where(
        StoryboardScene.id == payload.scene_id,
        StoryboardScene.storyboard_id == storyboard.id,
    ))
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found in the current storyboard.")

    scene_participants = db.scalars(
        select(SceneCharacterAssignment).where(SceneCharacterAssignment.scene_id == scene.id)
    ).all()
    participant_ids = [item.character_id for item in scene_participants]
    role_by_character = {item.character_id: item.role_label for item in scene_participants}
    location = db.get(ProjectLocation, scene.location_id) if scene.location_id else None
    run = SceneRun(
        project_id=project_id, storyboard_id=storyboard.id, scene_id=scene.id,
        narrative_version_id=storyboard.narrative_version_id,
        status="prepared", authority_epoch=1, created_by_user_id=user.id,
        environment_layout_snapshot=(location.layout_map or {}) if location else {},
        environment_context_snapshot=({
            "schema_version": 1,
            "location": {
                "id": str(location.id), "name": location.name,
                "description": location.description, "environment_type": location.environment_type,
                "time_period": location.time_period, "visual_notes": location.visual_notes,
            },
            "condition_presets": location.condition_presets or [],
            "selected_conditions": {key: value for key, value in (scene.environment_conditions or {}).items() if key != "background_activity_profile"},
            "selected_background_activity_profile": (scene.environment_conditions or {}).get("background_activity_profile"),
            "background_activity_profiles": location.background_activity_profiles or [],
            "environment_elements": location.environment_elements or [],
            "layout_map": location.layout_map or {},
        } if location else {
            "schema_version": 1, "location": None,
            "selected_conditions": scene.environment_conditions or {},
            "selected_background_activity_profile": (scene.environment_conditions or {}).get("background_activity_profile"),
            "condition_presets": [], "background_activity_profiles": [],
            "environment_elements": [], "layout_map": {},
        }),
    )
    db.add(run)
    db.flush()

    for character_id in participant_ids:
        character = db.get(ProjectCharacter, character_id)
        if character is None:
            continue
        controller_type = character.controller_type
        controller_user_id = character.controller_user_id
        if controller_type == "user":
            active_member = db.scalar(select(ProjectMembership.id).where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == controller_user_id,
                ProjectMembership.status == "active",
            )) if controller_user_id else None
            if not active_member:
                controller_type, controller_user_id = "ai_agent", None
        instance = CastMemberInstance(
            scene_run_id=run.id, casting_assignment_id=None, actor_id=None,
            character_id=character.id,
            actor_name_snapshot=character.name, character_name_snapshot=character.name,
            role_label_snapshot=role_by_character.get(character_id) or "Character",
            controller_type=controller_type,
            controller_user_id=controller_user_id,
            control_mode=character.control_mode,
            control_settings=character.control_settings or {},
            authority_epoch=1,
        )
        db.add(instance)
        db.flush()
        db.add(ControllerAssignmentEvent(
            scene_run_id=run.id, cast_member_instance_id=instance.id,
            authority_epoch=1, previous_controller_type=None,
            previous_controller_user_id=None, new_controller_type=controller_type,
            new_controller_user_id=controller_user_id,
            reason="scene_run_initialized", changed_by_user_id=user.id,
        ))
    db.commit()
    db.refresh(run)
    return _scene_run_read(db, run)


@router.get("/api/projects/{project_id}/scene-runs", response_model=list[SceneRunRead])
def list_scene_runs(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    runs = db.scalars(
        select(SceneRun).where(SceneRun.project_id == project_id)
        .order_by(SceneRun.created_at.desc(), SceneRun.id.desc())
    ).all()
    return [_scene_run_read(db, run) for run in runs]


@router.get("/api/projects/{project_id}/scene-runs/{run_id}", response_model=SceneRunRead)
def get_scene_run(project_id: uuid.UUID, run_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    run = db.scalar(select(SceneRun).where(SceneRun.id == run_id, SceneRun.project_id == project_id))
    if run is None:
        raise HTTPException(status_code=404, detail="Scene run not found.")
    return _scene_run_read(db, run)


@router.patch("/api/projects/{project_id}/scene-runs/{run_id}/people-markers", response_model=SceneRunRead)
def update_scene_people_markers(project_id: uuid.UUID, run_id: uuid.UUID, payload: ScenePeopleMarkersUpdate, db: DbSession, user: CurrentUser):
    _require_runtime_editor(db, project_id, user.id)
    run = db.scalar(select(SceneRun).where(SceneRun.id == run_id, SceneRun.project_id == project_id))
    if run is None:
        raise HTTPException(status_code=404, detail="Scene run not found.")
    if run.status != "prepared":
        raise HTTPException(status_code=409, detail="People markers are locked after a scene run starts. Prepare a new run to change the setup.")
    for marker in payload.people_markers:
        if marker.get("type") not in {"person", "crowd", "group"}:
            raise HTTPException(status_code=422, detail="Marker type must be person, crowd or group.")
        for axis in ("x", "y"):
            value = marker.get(axis, 50)
            if not isinstance(value, (int, float)) or not 0 <= value <= 100:
                raise HTTPException(status_code=422, detail="Marker positions must be between 0 and 100.")
    run.people_markers = payload.people_markers
    db.commit()
    db.refresh(run)
    return _scene_run_read(db, run)


@router.get("/api/projects/{project_id}/extras", response_model=list[ProjectExtraRead])
def list_project_extras(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    return db.scalars(select(ProjectExtra).where(ProjectExtra.project_id == project_id, ProjectExtra.status == "active").order_by(ProjectExtra.name)).all()


@router.post("/api/projects/{project_id}/extras", response_model=ProjectExtraRead, status_code=status.HTTP_201_CREATED)
def create_project_extra(project_id: uuid.UUID, payload: ProjectExtraCreate, db: DbSession, user: CurrentUser):
    _require_runtime_editor(db, project_id, user.id)
    extra = ProjectExtra(project_id=project_id, created_by_user_id=user.id, **payload.model_dump())
    db.add(extra)
    db.commit()
    db.refresh(extra)
    return extra


@router.put("/api/projects/{project_id}/scene-runs/{run_id}/locomotion-plan", response_model=SceneRunRead)
def update_scene_locomotion_plan(project_id: uuid.UUID, run_id: uuid.UUID, payload: SceneLocomotionPlanUpdate, db: DbSession, user: CurrentUser):
    _require_runtime_editor(db, project_id, user.id)
    run = db.scalar(select(SceneRun).where(SceneRun.id == run_id, SceneRun.project_id == project_id))
    if run is None:
        raise HTTPException(status_code=404, detail="Scene run not found.")
    if run.status != "prepared":
        raise HTTPException(status_code=409, detail="Locomotion plans are locked after a scene run starts. Prepare a new run to change the plan.")
    plan = payload.plan
    if plan:
        if plan.get("schema") != "storyforge.locomotion-plan" or plan.get("version") != 1:
            raise HTTPException(status_code=422, detail="Unsupported locomotion plan schema.")
        path = plan.get("path")
        points = path.get("points") if isinstance(path, dict) else None
        if not isinstance(points, list) or len(points) < 2 or len(points) > 500:
            raise HTTPException(status_code=422, detail="A locomotion path requires 2 to 500 points.")
        for point in points:
            if not isinstance(point, dict) or any(isinstance(point.get(axis), bool) or not isinstance(point.get(axis), (int, float)) or not math.isfinite(point[axis]) or abs(point[axis]) > 100000 for axis in ('x', 'z')):
                raise HTTPException(status_code=422, detail="Path points must contain finite environment-local x/z coordinates.")
        profiles, events = plan.get("profiles"), plan.get("events")
        if not isinstance(profiles, list) or not 1 <= len(profiles) <= 100 or not isinstance(events, list) or len(events) > 500:
            raise HTTPException(status_code=422, detail="A locomotion plan needs 1 to 100 profiles and no more than 500 events.")
        profile_ids = set()
        for profile in profiles:
            if not isinstance(profile, dict) or not isinstance(profile.get("id"), str) or not profile["id"].strip() or profile["id"] in profile_ids:
                raise HTTPException(status_code=422, detail="Locomotion profile IDs must be non-empty and unique.")
            profile_ids.add(profile["id"])
            gait = profile.get("gait")
            speed, rate, stride = profile.get("travelSpeedMps"), profile.get("playbackRate"), profile.get("strideScale")
            if gait not in {'idle', 'walk', 'jog', 'run', 'custom'} or any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in (speed, rate, stride)) or speed < 0 or (gait == 'idle' and speed != 0) or (gait != 'idle' and speed <= 0) or not 0.1 <= rate <= 3 or not 0.25 <= stride <= 3:
                raise HTTPException(status_code=422, detail="Locomotion profile settings are outside supported ranges.")
        if plan.get("initialProfileId") not in profile_ids:
            raise HTTPException(status_code=422, detail="The initial locomotion profile does not exist.")
        previous_end = -1
        event_ids = set()
        for event in events:
            if not isinstance(event, dict) or not isinstance(event.get("id"), str) or not event["id"].strip() or event["id"] in event_ids:
                raise HTTPException(status_code=422, detail="Locomotion event IDs must be non-empty and unique.")
            event_ids.add(event["id"])
            time_ms, transition_ms = event.get("timeMs"), event.get("transitionMs")
            if any(isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in (time_ms, transition_ms)) or event.get("profileId") not in profile_ids:
                raise HTTPException(status_code=422, detail="Locomotion events need valid times and an existing profile.")
            if time_ms < previous_end:
                raise HTTPException(status_code=422, detail="Locomotion profile transitions cannot overlap.")
            previous_end = time_ms + transition_ms
    run.locomotion_plan_snapshot = plan
    db.commit()
    db.refresh(run)
    return _scene_run_read(db, run)
