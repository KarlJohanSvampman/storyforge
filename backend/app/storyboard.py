import os
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    CharacterReferenceAsset, CharacterVisualProfileReference, CharacterVisualProfileRevision,
    NarrativeApprovalDecision, NarrativeDraftVersion, ProductionAsset, ProductionAssetBinding,
    ProductionAssetFacialRigProfile, ProductionAssetRigProfile, Project, ProjectCharacter,
    ProjectLocation, ProjectMembership, ProjectPhaseTransition, SceneCharacterAssignment, ScenePassageReference,
    SceneScriptElement, SceneScriptVersion, Storyboard, StoryboardEpisode, StoryboardSeason,
    StoryboardScene, User,
)
from .projects import CurrentUser, DbSession, _membership, _project_or_404
from .schemas import (
    CharacterCreate, CharacterImportCreate, CharacterRead, CharacterUpdate, LocationCreate, LocationRead,
    LocationUpdate, SceneCharacterRead, ScenePassageCreate, ScenePassageRead,
    SceneReorder, SceneScriptElementRead, SceneScriptVersionCreate, SceneScriptVersionRead,
    StoryboardDetail, StoryboardEpisodeCreate, StoryboardEpisodeRead, StoryboardEpisodeUpdate,
    StoryboardSeasonCreate, StoryboardSeasonRead, StoryboardSeasonUpdate,
    StoryboardSceneCreate, StoryboardSceneRead, StoryboardSceneUpdate,
)

router = APIRouter(prefix="/api/projects/{project_id}/storyboard", tags=["storyboard"])


def _require_project(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, *, write: bool = False) -> Project:
    project = _project_or_404(db, project_id)
    member = _membership(db, project_id, user_id)
    if write:
        if member.role == "viewer":
            raise HTTPException(status_code=403, detail="Viewers cannot edit the storyboard or creative assets.")
        if project.current_phase != "storyboard":
            raise HTTPException(status_code=409, detail="Storyboard changes are only available while the project is in the storyboard phase.")
    return project


def _storyboard_or_404(db: Session, project_id: uuid.UUID) -> Storyboard:
    # Return the latest storyboard interpretation for the project. Older versions
    # remain available in storage and retain their own scenes and source links.
    storyboard = db.scalar(
        select(Storyboard).where(Storyboard.project_id == project_id)
        .order_by(Storyboard.created_at.desc(), Storyboard.id.desc())
        .limit(1)
    )
    if storyboard is None:
        raise HTTPException(status_code=404, detail="Storyboard has not been initialized for this project.")
    return storyboard


def _scene_or_404(db: Session, storyboard_id: uuid.UUID, scene_id: uuid.UUID) -> StoryboardScene:
    scene = db.scalar(select(StoryboardScene).where(
        StoryboardScene.id == scene_id,
        StoryboardScene.storyboard_id == storyboard_id,
    ))
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found in this storyboard.")
    return scene


def _validate_location(db: Session, project_id: uuid.UUID, location_id: uuid.UUID | None) -> None:
    if location_id is None:
        return
    location = db.scalar(select(ProjectLocation).where(
        ProjectLocation.id == location_id,
        ProjectLocation.project_id == project_id,
        ProjectLocation.status == "active",
    ))
    if location is None:
        raise HTTPException(status_code=422, detail="The selected location is missing, archived, or belongs to another project.")


def _validate_characters(db: Session, project_id: uuid.UUID, character_ids: list[uuid.UUID]) -> list[ProjectCharacter]:
    if len(set(character_ids)) != len(character_ids):
        raise HTTPException(status_code=422, detail="A character can only be assigned to a scene once.")
    if not character_ids:
        return []
    characters = db.scalars(select(ProjectCharacter).where(
        ProjectCharacter.id.in_(character_ids),
        ProjectCharacter.project_id == project_id,
        ProjectCharacter.status == "active",
    )).all()
    by_id = {item.id: item for item in characters}
    if len(by_id) != len(character_ids):
        raise HTTPException(status_code=422, detail="One or more selected characters are missing, archived, or belong to another project.")
    return [by_id[item_id] for item_id in character_ids]

def _validate_scene_character_update(
    db: Session,
    project_id: uuid.UUID,
    scene_id: uuid.UUID,
    character_ids: list[uuid.UUID],
) -> list[ProjectCharacter]:
    """Retain existing archived participants, but never add an archived one."""
    if len(set(character_ids)) != len(character_ids):
        raise HTTPException(status_code=422, detail="A character can only be assigned to a scene once.")
    existing_ids = set(db.scalars(
        select(SceneCharacterAssignment.character_id)
        .where(SceneCharacterAssignment.scene_id == scene_id)
    ).all())
    if not character_ids:
        return []
    characters = db.scalars(select(ProjectCharacter).where(
        ProjectCharacter.id.in_(character_ids),
        ProjectCharacter.project_id == project_id,
    )).all()
    by_id = {item.id: item for item in characters}
    if len(by_id) != len(character_ids):
        raise HTTPException(status_code=422, detail="One or more selected characters are missing or belong to another project.")
    for item_id in character_ids:
        character = by_id[item_id]
        if character.status != "active" and item_id not in existing_ids:
            raise HTTPException(status_code=422, detail="Archived characters cannot be newly assigned to a scene.")
    return [by_id[item_id] for item_id in character_ids]


def _storyboard_detail(db: Session, storyboard: Storyboard) -> StoryboardDetail:
    narrative = db.get(NarrativeDraftVersion, storyboard.narrative_version_id)
    if narrative is None:
        raise HTTPException(status_code=409, detail="The storyboard's approved narrative version is unavailable.")

    character_rows = db.scalars(
        select(ProjectCharacter).where(ProjectCharacter.project_id == storyboard.project_id)
        .order_by(ProjectCharacter.name)
    ).all()
    location_rows = db.scalars(
        select(ProjectLocation).where(ProjectLocation.project_id == storyboard.project_id)
        .order_by(ProjectLocation.name)
    ).all()
    scene_rows = db.scalars(
        select(StoryboardScene)
        .outerjoin(StoryboardEpisode, StoryboardEpisode.id == StoryboardScene.episode_id)
        .outerjoin(StoryboardSeason, StoryboardSeason.id == StoryboardEpisode.season_id)
        .where(StoryboardScene.storyboard_id == storyboard.id)
        .order_by(
            StoryboardSeason.season_number,
            StoryboardEpisode.episode_number,
            StoryboardScene.scene_order,
        )
    ).all()

    scenes: list[StoryboardSceneRead] = []
    for scene in scene_rows:
        assignments = db.scalars(
            select(SceneCharacterAssignment).where(SceneCharacterAssignment.scene_id == scene.id)
        ).all()
        scene_characters = []
        for assignment in assignments:
            character = db.get(ProjectCharacter, assignment.character_id)
            if character:
                scene_characters.append(SceneCharacterRead(
                    id=character.id, name=character.name,
                    role_label=assignment.role_label, notes=assignment.notes,
                ))

        passages = db.scalars(
            select(ScenePassageReference).where(ScenePassageReference.scene_id == scene.id)
            .order_by(ScenePassageReference.reference_order)
        ).all()
        scripts = db.scalars(
            select(SceneScriptVersion).where(SceneScriptVersion.scene_id == scene.id)
            .order_by(SceneScriptVersion.revision_number)
        ).all()
        script_reads = []
        for script in scripts:
            author = db.get(User, script.author_user_id)
            element_rows = db.scalars(
                select(SceneScriptElement)
                .where(SceneScriptElement.script_version_id == script.id)
                .order_by(SceneScriptElement.element_order)
            ).all()
            element_reads = [
                SceneScriptElementRead(
                    id=element.id,
                    element_order=element.element_order,
                    element_type=element.element_type,
                    content=element.content,
                    character_id=element.character_id,
                    character_name=element.character_name_snapshot,
                    created_at=element.created_at,
                )
                for element in element_rows
            ]
            script_reads.append(SceneScriptVersionRead(
                id=script.id, revision_number=script.revision_number,
                content=script.content, parent_version_id=script.parent_version_id,
                author_user_id=script.author_user_id,
                author_display_name=author.display_name if author else "Unknown participant",
                created_at=script.created_at, elements=element_reads,
            ))
        location = db.get(ProjectLocation, scene.location_id) if scene.location_id else None
        episode = db.get(StoryboardEpisode, scene.episode_id) if scene.episode_id else None
        season = db.get(StoryboardSeason, episode.season_id) if episode else None
        scenes.append(StoryboardSceneRead(
            id=scene.id, scene_order=scene.scene_order, title=scene.title,
            summary=scene.summary, requirements=scene.requirements,
            estimated_duration_seconds=scene.estimated_duration_seconds,
            location_id=scene.location_id, environment_conditions=scene.environment_conditions or {}, location_name=location.name if location else None,
            episode_id=scene.episode_id, episode_title=episode.title if episode else None,
            season_number=season.season_number if season else None,
            episode_number=episode.episode_number if episode else None,
            characters=scene_characters,
            passages=[ScenePassageRead.model_validate(item, from_attributes=True) for item in passages],
            script_versions=script_reads, created_by_user_id=scene.created_by_user_id,
            created_at=scene.created_at, updated_at=scene.updated_at,
        ))

    season_rows = db.scalars(
        select(StoryboardSeason).where(StoryboardSeason.storyboard_id == storyboard.id)
        .order_by(StoryboardSeason.season_number)
    ).all()
    season_reads = []
    for season in season_rows:
        episode_rows = db.scalars(
            select(StoryboardEpisode).where(StoryboardEpisode.season_id == season.id)
            .order_by(StoryboardEpisode.episode_number)
        ).all()
        season_reads.append(StoryboardSeasonRead(
            id=season.id, storyboard_id=season.storyboard_id,
            season_number=season.season_number, title=season.title,
            description=season.description, story_arc=season.story_arc,
            status=season.status, created_by_user_id=season.created_by_user_id,
            created_at=season.created_at, updated_at=season.updated_at,
            episodes=[StoryboardEpisodeRead.model_validate(item, from_attributes=True) for item in episode_rows],
        ))

    return StoryboardDetail(
        id=storyboard.id, project_id=storyboard.project_id, title=storyboard.title,
        narrative_version_id=narrative.id, narrative_version_number=narrative.version_number,
        narrative_title=narrative.title, narrative_content=narrative.content,
        created_by_user_id=storyboard.created_by_user_id, created_at=storyboard.created_at,
        scenes=scenes, seasons=season_reads,
        characters=[CharacterRead.model_validate(item, from_attributes=True) for item in character_rows],
        locations=[LocationRead.model_validate(item, from_attributes=True) for item in location_rows],
    )


@router.get("", response_model=StoryboardDetail | None)
def get_storyboard(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _require_project(db, project_id, user.id)
    storyboard = db.scalar(
        select(Storyboard).where(Storyboard.project_id == project_id)
        .order_by(Storyboard.created_at.desc(), Storyboard.id.desc())
        .limit(1)
    )
    return _storyboard_detail(db, storyboard) if storyboard else None


@router.post("", response_model=StoryboardDetail, status_code=status.HTTP_201_CREATED)
def initialize_storyboard(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    project = _require_project(db, project_id, user.id, write=True)
    # The project row lock serializes first-time initialization.
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project.current_phase != "storyboard":
        raise HTTPException(status_code=409, detail="Storyboard initialization requires the project to be in the storyboard phase.")
    transition = db.scalar(
        select(ProjectPhaseTransition)
        .where(
            ProjectPhaseTransition.project_id == project_id,
            ProjectPhaseTransition.to_phase == "storyboard",
        )
        .order_by(ProjectPhaseTransition.created_at.desc(), ProjectPhaseTransition.id.desc())
        .limit(1)
    )
    if transition is None or transition.narrative_version_id is None:
        raise HTTPException(status_code=409, detail="No approved narrative transition is recorded for this project.")
    decision = db.scalar(select(NarrativeApprovalDecision).where(
        NarrativeApprovalDecision.version_id == transition.narrative_version_id,
        NarrativeApprovalDecision.outcome == "approved",
    ))
    narrative = db.get(NarrativeDraftVersion, transition.narrative_version_id)
    if decision is None or narrative is None:
        raise HTTPException(status_code=409, detail="The storyboard can only be initialized from the approved narrative version.")

    existing = db.scalar(select(Storyboard).where(
        Storyboard.project_id == project_id,
        Storyboard.narrative_version_id == narrative.id,
    ))
    if existing:
        return _storyboard_detail(db, existing)
    storyboard = Storyboard(
        project_id=project_id, narrative_version_id=narrative.id,
        title=narrative.title, created_by_user_id=user.id,
    )
    db.add(storyboard)
    db.commit()
    db.refresh(storyboard)
    return _storyboard_detail(db, storyboard)


@router.post("/characters", response_model=CharacterRead, status_code=status.HTTP_201_CREATED)
def create_character(project_id: uuid.UUID, payload: CharacterCreate, db: DbSession, user: CurrentUser):
    _require_project(db, project_id, user.id, write=True)
    _storyboard_or_404(db, project_id)
    controller_user_id = payload.controller_user_id
    if payload.controller_type == "user":
        controller_user_id = controller_user_id or user.id
        active_member = db.scalar(select(ProjectMembership.id).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == controller_user_id,
            ProjectMembership.status == "active",
        ))
        if not active_member:
            raise HTTPException(status_code=422, detail="The selected character controller must be an active project member.")
    elif controller_user_id is not None:
        raise HTTPException(status_code=422, detail="controller_user_id is only valid for user-controlled characters.")
    character = ProjectCharacter(
        project_id=project_id, name=payload.name, description=payload.description,
        visual_description=payload.visual_description, personality_notes=payload.personality_notes,
        controller_type=payload.controller_type, controller_user_id=controller_user_id,
        control_mode=payload.control_mode, control_settings=payload.control_settings,
        created_by_user_id=user.id,
    )
    db.add(character)
    db.commit()
    db.refresh(character)
    return CharacterRead.model_validate(character, from_attributes=True)


def _copy_character_asset_file(root: Path, source_key: str, target_key: str, copied_paths: list[Path]) -> None:
    source = (root / source_key).resolve()
    destination = (root / target_key).resolve()
    if root not in source.parents or root not in destination.parents:
        raise HTTPException(status_code=409, detail="A character reference points outside the managed asset store.")
    if not source.is_file():
        raise HTTPException(status_code=409, detail="A source character asset is missing from storage; the character cannot be imported completely.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    copied_paths.append(destination)


@router.post("/characters/import", response_model=CharacterRead, status_code=status.HTTP_201_CREATED)
def import_character(project_id: uuid.UUID, payload: CharacterImportCreate, db: DbSession, user: CurrentUser):
    _require_project(db, project_id, user.id, write=True)
    _storyboard_or_404(db, project_id)
    if payload.source_project_id == project_id:
        raise HTTPException(status_code=422, detail="Choose a character from a different project to import.")
    _project_or_404(db, payload.source_project_id)
    _membership(db, payload.source_project_id, user.id)
    source_character = db.scalar(select(ProjectCharacter).where(
        ProjectCharacter.id == payload.source_character_id,
        ProjectCharacter.project_id == payload.source_project_id,
        ProjectCharacter.status == "active",
    ))
    if source_character is None:
        raise HTTPException(status_code=404, detail="The source character was not found or is archived.")
    already_imported = db.scalar(select(ProjectCharacter.id).where(
        ProjectCharacter.project_id == project_id,
        ProjectCharacter.source_project_id == payload.source_project_id,
        ProjectCharacter.source_character_id == payload.source_character_id,
    ).limit(1))
    if already_imported:
        raise HTTPException(status_code=409, detail="This character has already been imported into the project.")

    controller_type = source_character.controller_type
    controller_user_id = source_character.controller_user_id
    if controller_type == "user":
        active_member = db.scalar(select(ProjectMembership.id).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == controller_user_id,
            ProjectMembership.status == "active",
        )) if controller_user_id else None
        if not active_member:
            controller_type, controller_user_id = "ai_agent", None

    character = ProjectCharacter(
        project_id=project_id,
        name=source_character.name,
        description=source_character.description,
        visual_description=source_character.visual_description,
        personality_notes=source_character.personality_notes,
        controller_type=controller_type,
        controller_user_id=controller_user_id,
        control_mode=source_character.control_mode if controller_type == source_character.controller_type else "autonomous",
        control_settings=source_character.control_settings or {},
        source_project_id=payload.source_project_id,
        source_character_id=payload.source_character_id,
        status="active",
        created_by_user_id=user.id,
    )
    root = Path(os.getenv("STORYFORGE_ASSET_DIR", "/app/storage/assets")).resolve()
    copied_paths: list[Path] = []
    try:
        db.add(character)
        db.flush()

        source_references = db.scalars(select(CharacterReferenceAsset).where(
            CharacterReferenceAsset.character_id == source_character.id,
            CharacterReferenceAsset.status == "active",
        ).order_by(CharacterReferenceAsset.label, CharacterReferenceAsset.version)).all()
        copied_reference_ids: dict[uuid.UUID, uuid.UUID] = {}
        for reference in source_references:
            new_id = uuid.uuid4()
            storage_key = f"{project_id}/{new_id}.{reference.file_format}"
            _copy_character_asset_file(root, reference.storage_key, storage_key, copied_paths)
            clone = CharacterReferenceAsset(
                id=new_id, project_id=project_id, character_id=character.id,
                label=reference.label, reference_role=reference.reference_role,
                media_type=reference.media_type, original_filename=reference.original_filename,
                file_format=reference.file_format, content_type=reference.content_type,
                size_bytes=reference.size_bytes, sha256=reference.sha256, storage_key=storage_key,
                version=reference.version, metadata_json=reference.metadata_json or {},
                status="active", created_by_user_id=user.id,
            )
            db.add(clone)
            copied_reference_ids[reference.id] = new_id

        latest_profile = db.scalar(select(CharacterVisualProfileRevision).where(
            CharacterVisualProfileRevision.character_id == source_character.id,
        ).order_by(CharacterVisualProfileRevision.revision.desc()).limit(1))
        if latest_profile is not None:
            profile_clone = CharacterVisualProfileRevision(
                project_id=project_id, character_id=character.id, revision=1,
                appearance_json=latest_profile.appearance_json or {},
                wardrobe_json=latest_profile.wardrobe_json or {},
                voice_json=latest_profile.voice_json or {},
                performance_json=latest_profile.performance_json or {},
                prompt_guidance=latest_profile.prompt_guidance or "",
                created_by_user_id=user.id,
            )
            db.add(profile_clone)
            db.flush()
            source_links = db.scalars(select(CharacterVisualProfileReference).where(
                CharacterVisualProfileReference.revision_id == latest_profile.id,
            ).order_by(CharacterVisualProfileReference.order_index)).all()
            for link in source_links:
                copied_id = copied_reference_ids.get(link.asset_id)
                if copied_id is not None:
                    db.add(CharacterVisualProfileReference(
                        revision_id=profile_clone.id, asset_id=copied_id,
                        usage_role=link.usage_role, order_index=link.order_index, notes=link.notes,
                    ))

        source_binding = db.scalar(select(ProductionAssetBinding).where(
            ProductionAssetBinding.project_id == payload.source_project_id,
            ProductionAssetBinding.target_type == "character",
            ProductionAssetBinding.target_id == source_character.id,
        ))
        if source_binding is not None:
            source_asset = db.scalar(select(ProductionAsset).where(
                ProductionAsset.id == source_binding.asset_id,
                ProductionAsset.project_id == payload.source_project_id,
                ProductionAsset.status == "active",
            ))
            if source_asset is not None:
                new_asset_id = uuid.uuid4()
                storage_key = f"{project_id}/{new_asset_id}.{source_asset.file_format}"
                _copy_character_asset_file(root, source_asset.storage_key, storage_key, copied_paths)
                current_version = db.scalar(select(func.max(ProductionAsset.version)).where(
                    ProductionAsset.project_id == project_id,
                    ProductionAsset.asset_kind == "character",
                    ProductionAsset.name == source_asset.name,
                )) or 0
                asset_clone = ProductionAsset(
                    id=new_asset_id, project_id=project_id, asset_kind="character",
                    name=source_asset.name, description=source_asset.description,
                    original_filename=source_asset.original_filename, file_format=source_asset.file_format,
                    content_type=source_asset.content_type, size_bytes=source_asset.size_bytes,
                    sha256=source_asset.sha256, storage_key=storage_key,
                    version=current_version + 1, gltf_version=source_asset.gltf_version,
                    metadata_json=source_asset.metadata_json or {}, status="active",
                    created_by_user_id=user.id,
                )
                db.add(asset_clone)
                db.flush()
                db.add(ProductionAssetBinding(
                    project_id=project_id, asset_id=asset_clone.id, target_type="character",
                    target_id=character.id, transform_json=source_binding.transform_json or {},
                    updated_by_user_id=user.id,
                ))
                rig = db.scalar(select(ProductionAssetRigProfile).where(
                    ProductionAssetRigProfile.asset_id == source_asset.id,
                ).order_by(ProductionAssetRigProfile.revision.desc()).limit(1))
                if rig is not None:
                    db.add(ProductionAssetRigProfile(
                        asset_id=asset_clone.id, revision=1, rig_signature=rig.rig_signature,
                        profile_json=rig.profile_json, updated_by_user_id=user.id,
                    ))
                facial_rig = db.scalar(select(ProductionAssetFacialRigProfile).where(
                    ProductionAssetFacialRigProfile.asset_id == source_asset.id,
                ).order_by(ProductionAssetFacialRigProfile.revision.desc()).limit(1))
                if facial_rig is not None:
                    db.add(ProductionAssetFacialRigProfile(
                        asset_id=asset_clone.id, revision=1, rig_signature=facial_rig.rig_signature,
                        profile_json=facial_rig.profile_json, updated_by_user_id=user.id,
                    ))

        db.commit()
        db.refresh(character)
        return CharacterRead.model_validate(character, from_attributes=True)
    except Exception:
        db.rollback()
        for path in copied_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


@router.patch("/characters/{character_id}", response_model=CharacterRead)
def update_character(project_id: uuid.UUID, character_id: uuid.UUID, payload: CharacterUpdate, db: DbSession, user: CurrentUser):
    _require_project(db, project_id, user.id, write=True)
    _storyboard_or_404(db, project_id)
    character = db.scalar(select(ProjectCharacter).where(
        ProjectCharacter.id == character_id, ProjectCharacter.project_id == project_id,
    ))
    if character is None:
        raise HTTPException(status_code=404, detail="Character not found.")
    values = payload.model_dump(exclude_unset=True)
    controller_type = values.get("controller_type", character.controller_type)
    controller_user_id = values.get("controller_user_id", character.controller_user_id)
    if controller_type == "user":
        controller_user_id = controller_user_id or user.id
        active_member = db.scalar(select(ProjectMembership.id).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == controller_user_id,
            ProjectMembership.status == "active",
        ))
        if not active_member:
            raise HTTPException(status_code=422, detail="The selected character controller must be an active project member.")
    else:
        if values.get("controller_user_id") is not None:
            raise HTTPException(status_code=422, detail="controller_user_id is only valid for user-controlled characters.")
        controller_user_id = None
    for key, value in values.items():
        if key == "controller_user_id":
            continue
        if value is not None:
            setattr(character, key, value)
    character.controller_user_id = controller_user_id
    db.commit()
    db.refresh(character)
    return CharacterRead.model_validate(character, from_attributes=True)


@router.post("/locations", response_model=LocationRead, status_code=status.HTTP_201_CREATED)
def create_location(project_id: uuid.UUID, payload: LocationCreate, db: DbSession, user: CurrentUser):
    _require_project(db, project_id, user.id, write=True)
    _storyboard_or_404(db, project_id)
    location = ProjectLocation(
        project_id=project_id, name=payload.name, description=payload.description,
        environment_type=payload.environment_type, time_period=payload.time_period,
        visual_notes=payload.visual_notes, background_activity_profiles=payload.background_activity_profiles,
        condition_presets=payload.condition_presets, environment_elements=payload.environment_elements,
        layout_map=payload.layout_map, created_by_user_id=user.id,
    )
    db.add(location)
    db.commit()
    db.refresh(location)
    return LocationRead.model_validate(location, from_attributes=True)


@router.patch("/locations/{location_id}", response_model=LocationRead)
def update_location(project_id: uuid.UUID, location_id: uuid.UUID, payload: LocationUpdate, db: DbSession, user: CurrentUser):
    _require_project(db, project_id, user.id, write=True)
    _storyboard_or_404(db, project_id)
    location = db.scalar(select(ProjectLocation).where(
        ProjectLocation.id == location_id, ProjectLocation.project_id == project_id,
    ))
    if location is None:
        raise HTTPException(status_code=404, detail="Location not found.")
    for key, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(location, key, value)
    db.commit()
    db.refresh(location)
    return LocationRead.model_validate(location, from_attributes=True)


def _episode_or_404(db: Session, storyboard_id: uuid.UUID, episode_id: uuid.UUID) -> StoryboardEpisode:
    episode = db.scalar(
        select(StoryboardEpisode)
        .join(StoryboardSeason, StoryboardSeason.id == StoryboardEpisode.season_id)
        .where(
            StoryboardEpisode.id == episode_id,
            StoryboardSeason.storyboard_id == storyboard_id,
        )
    )
    if episode is None:
        raise HTTPException(status_code=404, detail="Episode not found in this storyboard.")
    return episode


def _validate_scene_episode(
    db: Session,
    project: Project,
    storyboard: Storyboard,
    episode_id: uuid.UUID | None,
    *,
    require_active: bool = True,
) -> StoryboardEpisode | None:
    if project.format == "movie":
        if episode_id is not None:
            raise HTTPException(status_code=422, detail="Movie scenes cannot be assigned to a TV episode.")
        return None
    if episode_id is None:
        raise HTTPException(status_code=422, detail="Every TV-series scene must belong to an episode.")
    episode = _episode_or_404(db, storyboard.id, episode_id)
    season = db.get(StoryboardSeason, episode.season_id)
    if require_active and (episode.status != "active" or season is None or season.status != "active"):
        raise HTTPException(status_code=422, detail="New scenes can only be assigned to an active episode in an active season.")
    return episode


@router.post("/seasons", response_model=StoryboardDetail, status_code=status.HTTP_201_CREATED)
def create_season(project_id: uuid.UUID, payload: StoryboardSeasonCreate, db: DbSession, user: CurrentUser):
    project = _require_project(db, project_id, user.id, write=True)
    if project.format != "tv_series":
        raise HTTPException(status_code=409, detail="Seasons are only available for TV-series projects.")
    storyboard = db.scalar(select(Storyboard).where(Storyboard.project_id == project_id)
                            .order_by(Storyboard.created_at.desc()).limit(1).with_for_update())
    if storyboard is None:
        raise HTTPException(status_code=409, detail="Initialize the storyboard before creating seasons.")
    if db.scalar(select(StoryboardSeason.id).where(
        StoryboardSeason.storyboard_id == storyboard.id,
        StoryboardSeason.season_number == payload.season_number,
    )):
        raise HTTPException(status_code=409, detail="That season number already exists in this series.")
    season = StoryboardSeason(
        storyboard_id=storyboard.id, season_number=payload.season_number,
        title=payload.title, description=payload.description, story_arc=payload.story_arc,
        created_by_user_id=user.id,
    )
    db.add(season)
    db.commit()
    return _storyboard_detail(db, storyboard)


@router.patch("/seasons/{season_id}", response_model=StoryboardDetail)
def update_season(project_id: uuid.UUID, season_id: uuid.UUID, payload: StoryboardSeasonUpdate, db: DbSession, user: CurrentUser):
    project = _require_project(db, project_id, user.id, write=True)
    if project.format != "tv_series":
        raise HTTPException(status_code=409, detail="Seasons are only available for TV-series projects.")
    storyboard = _storyboard_or_404(db, project_id)
    season = db.scalar(select(StoryboardSeason).where(
        StoryboardSeason.id == season_id, StoryboardSeason.storyboard_id == storyboard.id,
    ).with_for_update())
    if season is None:
        raise HTTPException(status_code=404, detail="Season not found in this storyboard.")
    values = payload.model_dump(exclude_unset=True)
    if "season_number" in values and values["season_number"] != season.season_number:
        if db.scalar(select(StoryboardSeason.id).where(
            StoryboardSeason.storyboard_id == storyboard.id,
            StoryboardSeason.season_number == values["season_number"],
            StoryboardSeason.id != season.id,
        )):
            raise HTTPException(status_code=409, detail="That season number already exists in this series.")
    for key, value in values.items():
        if value is not None:
            setattr(season, key, value)
    db.commit()
    return _storyboard_detail(db, storyboard)


@router.post("/seasons/{season_id}/episodes", response_model=StoryboardDetail, status_code=status.HTTP_201_CREATED)
def create_episode(project_id: uuid.UUID, season_id: uuid.UUID, payload: StoryboardEpisodeCreate, db: DbSession, user: CurrentUser):
    project = _require_project(db, project_id, user.id, write=True)
    if project.format != "tv_series":
        raise HTTPException(status_code=409, detail="Episodes are only available for TV-series projects.")
    storyboard = _storyboard_or_404(db, project_id)
    season = db.scalar(select(StoryboardSeason).where(
        StoryboardSeason.id == season_id, StoryboardSeason.storyboard_id == storyboard.id,
    ).with_for_update())
    if season is None:
        raise HTTPException(status_code=404, detail="Season not found in this storyboard.")
    if season.status != "active":
        raise HTTPException(status_code=409, detail="Episodes cannot be added to an archived season.")
    if db.scalar(select(StoryboardEpisode.id).where(
        StoryboardEpisode.season_id == season.id,
        StoryboardEpisode.episode_number == payload.episode_number,
    )):
        raise HTTPException(status_code=409, detail="That episode number already exists in this season.")
    episode = StoryboardEpisode(
        season_id=season.id, episode_number=payload.episode_number,
        title=payload.title, logline=payload.logline, synopsis=payload.synopsis,
        estimated_duration_seconds=payload.estimated_duration_seconds,
        created_by_user_id=user.id,
    )
    db.add(episode)
    db.commit()
    return _storyboard_detail(db, storyboard)


@router.patch("/episodes/{episode_id}", response_model=StoryboardDetail)
def update_episode(project_id: uuid.UUID, episode_id: uuid.UUID, payload: StoryboardEpisodeUpdate, db: DbSession, user: CurrentUser):
    project = _require_project(db, project_id, user.id, write=True)
    if project.format != "tv_series":
        raise HTTPException(status_code=409, detail="Episodes are only available for TV-series projects.")
    storyboard = _storyboard_or_404(db, project_id)
    episode = _episode_or_404(db, storyboard.id, episode_id)
    values = payload.model_dump(exclude_unset=True)
    if "episode_number" in values and values["episode_number"] != episode.episode_number:
        if db.scalar(select(StoryboardEpisode.id).where(
            StoryboardEpisode.season_id == episode.season_id,
            StoryboardEpisode.episode_number == values["episode_number"],
            StoryboardEpisode.id != episode.id,
        )):
            raise HTTPException(status_code=409, detail="That episode number already exists in this season.")
    for key, value in values.items():
        if value is not None:
            setattr(episode, key, value)
    db.commit()
    return _storyboard_detail(db, storyboard)


@router.post("/scenes", response_model=StoryboardDetail, status_code=status.HTTP_201_CREATED)
def create_scene(project_id: uuid.UUID, payload: StoryboardSceneCreate, db: DbSession, user: CurrentUser):
    project = _require_project(db, project_id, user.id, write=True)
    storyboard = _storyboard_or_404(db, project_id)
    # Serialize scene-order allocation against other scene creates/reorders.
    storyboard = db.scalar(select(Storyboard).where(Storyboard.id == storyboard.id).with_for_update())
    _validate_location(db, project_id, payload.location_id)
    episode = _validate_scene_episode(db, project, storyboard, payload.episode_id)
    characters = _validate_characters(db, project_id, payload.character_ids)
    order_query = select(func.max(StoryboardScene.scene_order)).where(
        StoryboardScene.storyboard_id == storyboard.id,
    )
    if episode is None:
        order_query = order_query.where(StoryboardScene.episode_id.is_(None))
    else:
        order_query = order_query.where(StoryboardScene.episode_id == episode.id)
    next_order = (db.scalar(order_query) or 0) + 1
    scene = StoryboardScene(
        storyboard_id=storyboard.id, episode_id=episode.id if episode else None,
        scene_order=next_order, title=payload.title,
        summary=payload.summary, requirements=payload.requirements,
        estimated_duration_seconds=payload.estimated_duration_seconds,
        location_id=payload.location_id, environment_conditions=payload.environment_conditions, created_by_user_id=user.id,
    )
    db.add(scene)
    db.flush()
    for character in characters:
        db.add(SceneCharacterAssignment(
            scene_id=scene.id, character_id=character.id, assigned_by_user_id=user.id,
        ))
    db.commit()
    return _storyboard_detail(db, storyboard)


@router.patch("/scenes/{scene_id}", response_model=StoryboardDetail)
def update_scene(project_id: uuid.UUID, scene_id: uuid.UUID, payload: StoryboardSceneUpdate, db: DbSession, user: CurrentUser):
    project = _require_project(db, project_id, user.id, write=True)
    storyboard = _storyboard_or_404(db, project_id)
    # The storyboard lock serializes moves into an episode with scene creation.
    storyboard = db.scalar(select(Storyboard).where(Storyboard.id == storyboard.id).with_for_update())
    scene = db.scalar(select(StoryboardScene).where(
        StoryboardScene.id == scene_id,
        StoryboardScene.storyboard_id == storyboard.id,
    ).with_for_update())
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found in this storyboard.")

    values = payload.model_dump(exclude_unset=True)
    character_ids = values.pop("character_ids", None)
    if "location_id" in values and values["location_id"] != scene.location_id:
        _validate_location(db, project_id, values["location_id"])
    elif "location_id" in values and values["location_id"] is not None:
        # Keep an existing archived location reference intact while editing
        # other scene fields; only new assignments require an active location.
        existing_location = db.get(ProjectLocation, values["location_id"])
        if existing_location is None or existing_location.project_id != project_id:
            raise HTTPException(status_code=422, detail="The selected location does not belong to this project.")
    if "episode_id" in values:
        requested_episode_id = values["episode_id"]
        if requested_episode_id != scene.episode_id:
            episode = _validate_scene_episode(db, project, storyboard, requested_episode_id)
            values["episode_id"] = episode.id if episode else None
            destination_order = select(func.max(StoryboardScene.scene_order)).where(
                StoryboardScene.storyboard_id == storyboard.id,
            )
            if episode is None:
                destination_order = destination_order.where(StoryboardScene.episode_id.is_(None))
            else:
                destination_order = destination_order.where(StoryboardScene.episode_id == episode.id)
            values["scene_order"] = (db.scalar(destination_order) or 0) + 1
    if character_ids is not None:
        characters = _validate_scene_character_update(db, project_id, scene.id, character_ids)
        db.query(SceneCharacterAssignment).filter(
            SceneCharacterAssignment.scene_id == scene.id,
        ).delete(synchronize_session=False)
        for character in characters:
            db.add(SceneCharacterAssignment(
                scene_id=scene.id, character_id=character.id, assigned_by_user_id=user.id,
            ))
    for key, value in values.items():
        setattr(scene, key, value)
    db.commit()
    return _storyboard_detail(db, storyboard)


@router.put("/scenes/reorder", response_model=StoryboardDetail)
def reorder_scenes(project_id: uuid.UUID, payload: SceneReorder, db: DbSession, user: CurrentUser):
    project = _require_project(db, project_id, user.id, write=True)
    storyboard = _storyboard_or_404(db, project_id)
    # Share the same ordering lock used by scene creation and reassignment.
    storyboard = db.scalar(select(Storyboard).where(Storyboard.id == storyboard.id).with_for_update())
    episode = _validate_scene_episode(
        db, project, storyboard, payload.episode_id, require_active=False,
    )
    scenes_query = select(StoryboardScene).where(StoryboardScene.storyboard_id == storyboard.id)
    if episode is None:
        scenes_query = scenes_query.where(StoryboardScene.episode_id.is_(None))
    else:
        scenes_query = scenes_query.where(StoryboardScene.episode_id == episode.id)
    scenes = db.scalars(scenes_query.with_for_update()).all()
    by_id = {scene.id: scene for scene in scenes}
    if len(payload.scene_ids) != len(scenes) or set(payload.scene_ids) != set(by_id):
        raise HTTPException(status_code=422, detail="Reorder must include every scene in the selected movie sequence or episode exactly once.")
    offset = max((scene.scene_order for scene in scenes), default=0) + len(scenes) + 1
    for scene in scenes:
        scene.scene_order += offset
    db.flush()
    for index, scene_id in enumerate(payload.scene_ids, start=1):
        by_id[scene_id].scene_order = index
    db.commit()
    return _storyboard_detail(db, storyboard)


@router.post("/scenes/{scene_id}/passages", response_model=StoryboardDetail, status_code=status.HTTP_201_CREATED)
def add_scene_passage(project_id: uuid.UUID, scene_id: uuid.UUID, payload: ScenePassageCreate, db: DbSession, user: CurrentUser):
    _require_project(db, project_id, user.id, write=True)
    storyboard = _storyboard_or_404(db, project_id)
    scene = db.scalar(select(StoryboardScene).where(
        StoryboardScene.id == scene_id,
        StoryboardScene.storyboard_id == storyboard.id,
    ).with_for_update())
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found in this storyboard.")
    narrative = db.get(NarrativeDraftVersion, storyboard.narrative_version_id)
    if narrative is None:
        raise HTTPException(status_code=409, detail="The approved narrative source is unavailable.")
    if not payload.passage_text.strip():
        raise HTTPException(status_code=422, detail="The selected narrative passage cannot be blank.")
    # Find the requested occurrence using Python code-point offsets. The browser
    # never supplies offsets, avoiding JavaScript UTF-16 / Python Unicode drift.
    start_offset = -1
    search_from = 0
    for _ in range(payload.occurrence):
        start_offset = narrative.content.find(payload.passage_text, search_from)
        if start_offset < 0:
            break
        search_from = start_offset + 1
    if start_offset < 0:
        raise HTTPException(status_code=422, detail="The exact passage text was not found in the approved narrative. Copy it from the source panel and try again.")
    end_offset = start_offset + len(payload.passage_text)
    snapshot = narrative.content[start_offset:end_offset]
    next_order = (db.scalar(select(func.max(ScenePassageReference.reference_order)).where(
        ScenePassageReference.scene_id == scene.id,
    )) or 0) + 1
    db.add(ScenePassageReference(
        scene_id=scene.id, reference_order=next_order,
        start_offset=start_offset, end_offset=end_offset,
        passage_snapshot=snapshot, created_by_user_id=user.id,
    ))
    db.commit()
    return _storyboard_detail(db, storyboard)


@router.post("/scenes/{scene_id}/script", response_model=StoryboardDetail, status_code=status.HTTP_201_CREATED)
def add_scene_script_version(project_id: uuid.UUID, scene_id: uuid.UUID, payload: SceneScriptVersionCreate, db: DbSession, user: CurrentUser):
    _require_project(db, project_id, user.id, write=True)
    storyboard = _storyboard_or_404(db, project_id)
    scene = db.scalar(select(StoryboardScene).where(
        StoryboardScene.id == scene_id, StoryboardScene.storyboard_id == storyboard.id,
    ).with_for_update())
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found in this storyboard.")
    latest = db.scalar(select(SceneScriptVersion).where(
        SceneScriptVersion.scene_id == scene.id,
    ).order_by(SceneScriptVersion.revision_number.desc()).limit(1).with_for_update())
    if latest is None and payload.base_version_id is not None:
        raise HTTPException(status_code=409, detail="This scene has no earlier script version.")
    if latest is not None and payload.base_version_id != latest.id:
        raise HTTPException(status_code=409, detail="The scene script has changed. Reload the latest version before saving.")

    element_characters: dict[uuid.UUID, ProjectCharacter] = {}
    if payload.elements:
        character_ids = [
            item.character_id for item in payload.elements
            if item.character_id is not None
        ]
        # A character may speak multiple times; validate each distinct speaker
        # once and require that they are already assigned to this scene.
        character_ids = list(set(character_ids))
        if character_ids:
            rows = db.scalars(
                select(ProjectCharacter)
                .join(SceneCharacterAssignment, SceneCharacterAssignment.character_id == ProjectCharacter.id)
                .where(
                    ProjectCharacter.id.in_(character_ids),
                    ProjectCharacter.project_id == project_id,
                    ProjectCharacter.status == "active",
                    SceneCharacterAssignment.scene_id == scene.id,
                )
            ).all()
            element_characters = {row.id: row for row in rows}
            if len(element_characters) != len(character_ids):
                raise HTTPException(
                    status_code=422,
                    detail="Every dialogue or parenthetical character must be active and assigned to this scene.",
                )

    def render_elements() -> str:
        rendered: list[str] = []
        for item in payload.elements or []:
            if item.element_type == "action":
                rendered.append(item.content)
            elif item.element_type == "dialogue":
                character = element_characters[item.character_id]
                rendered.append(f"{character.name.upper()}\n{item.content}")
            elif item.element_type == "parenthetical":
                rendered.append(f"({item.content})")
            elif item.element_type == "transition":
                rendered.append(item.content.upper())
            else:
                rendered.append(f"[PRODUCTION NOTE: {item.content}]")
        return "\n\n".join(rendered)

    script_content = payload.content if payload.content is not None else render_elements()
    if not script_content.strip():
        raise HTTPException(status_code=422, detail="Script content cannot be blank.")
    if len(script_content) > 50000:
        raise HTTPException(status_code=422, detail="The rendered screenplay exceeds the 50,000-character limit.")

    version = SceneScriptVersion(
        scene_id=scene.id, revision_number=(latest.revision_number + 1 if latest else 1),
        content=script_content, parent_version_id=latest.id if latest else None,
        author_user_id=user.id,
    )
    db.add(version)
    db.flush()
    for element_order, item in enumerate(payload.elements or [], start=1):
        character = element_characters.get(item.character_id) if item.character_id else None
        db.add(SceneScriptElement(
            script_version_id=version.id,
            element_order=element_order,
            element_type=item.element_type,
            content=item.content,
            character_id=character.id if character else None,
            character_name_snapshot=character.name if character else None,
        ))
    db.commit()
    return _storyboard_detail(db, storyboard)
