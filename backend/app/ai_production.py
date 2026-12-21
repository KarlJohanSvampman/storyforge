"""Immutable, provider-neutral production packages for AI-generated shots."""
import hashlib
import json
import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import (
    AIProductionJob,
    AIProductionShotPackage,
    EditSequence,
    EditSequenceItem,
    CameraTrackRevision,
    CastMemberInstance,
    CharacterReferenceAsset,
    CharacterVisualProfileReference,
    CharacterVisualProfileRevision,
    FacialPerformanceChunk,
    FacialPerformanceTake,
    PerformanceCaptureChunk,
    PerformanceCompositionRevision,
    PerformanceTake,
    ProductionAsset,
    ProductionAssetBinding,
    ProductionAssetFacialRigProfile,
    ProductionAssetRigProfile,
    ProductionMediaAsset,
    ProductionVideoAsset,
    Project,
    ProjectCharacter,
    ProjectExtra,
    ProjectLocation,
    SceneRun,
    SceneScriptElement,
    SceneScriptVersion,
    Storyboard,
    StoryboardScene,
)
from .projects import CurrentUser, DbSession, _membership, _project_or_404
from .schemas import AIProductionShotCreate, AIProductionShotPackageRead

router = APIRouter(tags=["AI production bridge"])


def _access(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, *, write: bool = False) -> Project:
    project = _project_or_404(db, project_id)
    member = _membership(db, project_id, user_id)
    if write and member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can prepare AI production shots.")
    if write and project.current_phase != "production":
        raise HTTPException(status_code=409, detail="AI production shots require a project in production.")
    return project


def _run_or_404(db: Session, project_id: uuid.UUID, run_id: uuid.UUID) -> SceneRun:
    run = db.scalar(select(SceneRun).where(
        SceneRun.id == run_id,
        SceneRun.project_id == project_id,
    ))
    if run is None:
        raise HTTPException(status_code=404, detail="Scene run not found in this project.")
    return run


def _package_read(row: AIProductionShotPackage) -> AIProductionShotPackageRead:
    return AIProductionShotPackageRead.model_validate(row, from_attributes=True)


def _json_hash(value: dict) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _reference_snapshot(asset: CharacterReferenceAsset, usage_role: str, order_index: int, notes: str = "") -> dict:
    return {
        "id": str(asset.id),
        "label": asset.label,
        "role": usage_role,
        "asset_role": asset.reference_role,
        "media_type": asset.media_type,
        "filename": asset.original_filename,
        "format": asset.file_format,
        "content_type": asset.content_type,
        "version": asset.version,
        "size_bytes": asset.size_bytes,
        "sha256": asset.sha256,
        "status_at_package_time": asset.status,
        "download_url": f"/api/projects/{asset.project_id}/characters/{asset.character_id}/references/{asset.id}/download",
        "order_index": order_index,
        "notes": notes,
    }


def _body_take_snapshot(db: Session, project_id: uuid.UUID, take: PerformanceTake) -> dict:
    chunks = db.scalars(select(PerformanceCaptureChunk).where(
        PerformanceCaptureChunk.take_id == take.id,
    ).order_by(PerformanceCaptureChunk.chunk_index)).all()
    camera = db.scalars(select(CameraTrackRevision).where(
        CameraTrackRevision.take_id == take.id,
    ).order_by(CameraTrackRevision.revision.desc()).limit(1)).first()
    return {
        "id": str(take.id),
        "title": take.title,
        "take_number": take.take_number,
        "status": take.status,
        "duration_ms": take.duration_ms,
        "camera_snapshot": take.camera_snapshot or {},
        "state_snapshot": take.state_snapshot or {},
        "capture_metadata": take.capture_metadata or {},
        "capture_chunks": [{
            "id": str(chunk.id), "index": chunk.chunk_index,
            "sample_count": chunk.sample_count, "start_timestamp_ms": chunk.start_timestamp_ms,
            "end_timestamp_ms": chunk.end_timestamp_ms, "size_bytes": chunk.size_bytes,
            "sha256": chunk.sha256,
            "download_url": f"/api/projects/{project_id}/takes/{take.id}/capture-chunks/{chunk.id}/download",
            "content_type": "application/gzip", "filename": f"body-chunk-{chunk.chunk_index}.json.gz",
        } for chunk in chunks],
        "camera_track": ({
            "id": str(camera.id), "revision": camera.revision,
            "keyframes": camera.keyframes, "created_at": camera.created_at.isoformat() if camera.created_at else None,
        } if camera else None),
    }


def _face_take_snapshot(db: Session, project_id: uuid.UUID, take: FacialPerformanceTake) -> dict:
    chunks = db.scalars(select(FacialPerformanceChunk).where(
        FacialPerformanceChunk.take_id == take.id,
    ).order_by(FacialPerformanceChunk.chunk_index)).all()
    return {
        "id": str(take.id), "title": take.title, "status": take.status,
        "duration_ms": take.duration_ms, "sample_count": take.sample_count,
        "metadata": take.metadata_json or {},
        "capture_chunks": [{
            "id": str(chunk.id), "index": chunk.chunk_index,
            "sample_count": chunk.sample_count, "start_timestamp_ms": chunk.start_timestamp_ms,
            "end_timestamp_ms": chunk.end_timestamp_ms, "size_bytes": chunk.size_bytes,
            "sha256": chunk.sha256,
            "download_url": f"/api/projects/{project_id}/facial-takes/{take.id}/chunks/{chunk.id}",
            "content_type": "application/gzip", "filename": f"facial-chunk-{chunk.chunk_index}.json.gz",
        } for chunk in chunks],
    }


def _generation_brief(shot: dict, scene: dict, environment: dict, characters: list[dict], blocking: dict, audio: dict) -> dict:
    """Create a deterministic, provider-neutral instruction layer from pinned shot data."""
    context = environment.get("context_snapshot") or {}
    location = context.get("location") or environment.get("location") or {}
    conditions = context.get("selected_conditions") or {}
    activity = context.get("selected_background_activity_profile")
    markers = blocking.get("people_markers") or []

    def compact(value) -> str:
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        return ""

    environment_text = " | ".join(item for item in [
        compact(location.get("name")), compact(location.get("description")),
        compact(location.get("environment_type")), compact(location.get("time_period")),
        compact(location.get("visual_notes")),
    ] if item)
    sections = {
        "shot_and_story": compact({
            "title": shot.get("title"), "intent": shot.get("intent"),
            "prompt": shot.get("prompt"), "camera": shot.get("camera"),
            "duration_ms": shot.get("duration_ms"),
            "generation_constraints": shot.get("generation_constraints"),
            "scene_title": scene.get("title"), "scene_summary": scene.get("summary"),
            "script": scene.get("script"),
        }),
        "permanent_environment": environment_text,
        "environment_conditions": compact(conditions),
        "selected_background_activity": compact(activity),
        "scene_specific_blocking": compact(markers),
        "principal_character_identity": compact([
            {
                "name": (item.get("cast_member_instance") or {}).get("character_name"),
                "identity": item.get("visual_identity"),
                "story_description": item.get("story_character"),
            } for item in characters
        ]),
        "sound_and_audio_references": compact(audio.get("reference_assets") or []),
    }
    instructions = [
        "Generate only the requested shot; preserve its specified duration, framing, camera movement and timing.",
        "Treat the permanent environment, selected environmental conditions, background activity and scene blocking as separate layers.",
        "Use the selected background activity to guide what background people are doing, why they are present, how they move and interact, and the ambient atmosphere; do not reduce it to crowd density.",
        "Use scene-specific people markers for exact placement and action. Reusable extras provide identity only.",
        "Keep principal story characters visually distinct from background extras and preserve their pinned visual identities and continuity references.",
        "Respect the sound references as ambience/audio guidance; do not invent dialogue that conflicts with the script.",
    ]
    newline = chr(10)
    prompt_text = (newline * 2).join(
        ["PRODUCTION INSTRUCTIONS", *instructions]
        + [f"{label.replace('_', ' ').upper()}{newline}{value}" for label, value in sections.items() if value]
    )
    return {
        "schema": "storyforge.provider-generation-brief",
        "schema_version": 1,
        "sections": sections,
        "instructions": instructions,
        "prompt_text": prompt_text,
    }



def _build_manifest(
    db: Session,
    project: Project,
    run: SceneRun,
    payload: AIProductionShotCreate,
) -> dict:
    scene = db.get(StoryboardScene, run.scene_id)
    storyboard = db.get(Storyboard, run.storyboard_id)
    if scene is None or storyboard is None:
        raise HTTPException(status_code=409, detail="The scene run no longer has its storyboard source.")

    script = db.scalars(select(SceneScriptVersion).where(
        SceneScriptVersion.scene_id == scene.id,
    ).order_by(SceneScriptVersion.revision_number.desc()).limit(1)).first()
    script_elements = []
    if script:
        elements = db.scalars(select(SceneScriptElement).where(
            SceneScriptElement.script_version_id == script.id,
        ).order_by(SceneScriptElement.element_order)).all()
        script_elements = [{
            "id": str(item.id), "order": item.element_order, "type": item.element_type,
            "content": item.content,
            "character_id": str(item.character_id) if item.character_id else None,
            "character_name": item.character_name_snapshot,
        } for item in elements]

    cast_rows = db.scalars(select(CastMemberInstance).where(
        CastMemberInstance.scene_run_id == run.id,
        CastMemberInstance.instance_status == "ready",
    ).order_by(CastMemberInstance.character_name_snapshot, CastMemberInstance.id)).all()
    character_ids = [item.character_id for item in cast_rows]
    location = db.get(ProjectLocation, scene.location_id) if scene.location_id else None

    bindings = db.scalars(select(ProductionAssetBinding).where(
        ProductionAssetBinding.project_id == project.id,
        ProductionAssetBinding.target_type.in_(["character", "location"]),
        ProductionAssetBinding.target_id.in_(character_ids + ([location.id] if location else [])),
    )).all() if (character_ids or location) else []
    binding_by_target = {(item.target_type, item.target_id): item for item in bindings}

    selected_asset_ids = set(payload.production_asset_ids)
    selected_assets = {}
    if selected_asset_ids:
        rows = db.scalars(select(ProductionAsset).where(
            ProductionAsset.id.in_(selected_asset_ids),
            ProductionAsset.project_id == project.id,
            ProductionAsset.status == "active",
        )).all()
        selected_assets = {item.id: item for item in rows}
        if len(selected_assets) != len(selected_asset_ids):
            raise HTTPException(status_code=422, detail="Every selected production asset must be active and belong to this project.")

    def asset_snapshot(asset: ProductionAsset, transform: dict | None = None) -> dict:
        rig = db.scalars(select(ProductionAssetRigProfile).where(
            ProductionAssetRigProfile.asset_id == asset.id,
        ).order_by(ProductionAssetRigProfile.revision.desc()).limit(1)).first()
        facial_rig = db.scalars(select(ProductionAssetFacialRigProfile).where(
            ProductionAssetFacialRigProfile.asset_id == asset.id,
        ).order_by(ProductionAssetFacialRigProfile.revision.desc()).limit(1)).first()
        return {
            "id": str(asset.id), "kind": asset.asset_kind, "name": asset.name,
            "description": asset.description, "filename": asset.original_filename,
            "format": asset.file_format, "content_type": asset.content_type,
            "version": asset.version, "size_bytes": asset.size_bytes,
            "sha256": asset.sha256, "metadata": asset.metadata_json or {},
            "download_url": f"/api/projects/{project.id}/production-assets/{asset.id}/download",
            "transform": transform or {"position": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]},
            "rig_profile": ({
                "revision": rig.revision, "rig_signature": rig.rig_signature,
                "profile": rig.profile_json,
            } if rig else None),
            "facial_rig_profile": ({
                "revision": facial_rig.revision, "rig_signature": facial_rig.rig_signature,
                "profile": facial_rig.profile_json,
            } if facial_rig else None),
        }

    characters = []
    readiness_warnings = []
    for cast in cast_rows:
        character = db.get(ProjectCharacter, cast.character_id)
        profile = db.scalars(select(CharacterVisualProfileRevision).where(
            CharacterVisualProfileRevision.character_id == cast.character_id,
        ).order_by(CharacterVisualProfileRevision.revision.desc()).limit(1)).first()
        references = []
        if profile:
            links = db.scalars(select(CharacterVisualProfileReference).where(
                CharacterVisualProfileReference.revision_id == profile.id,
            ).order_by(CharacterVisualProfileReference.order_index, CharacterVisualProfileReference.id)).all()
            for link in links:
                reference = db.get(CharacterReferenceAsset, link.asset_id)
                if reference:
                    references.append(_reference_snapshot(reference, link.usage_role, link.order_index, link.notes))
        binding = binding_by_target.get(("character", cast.character_id))
        character_asset = db.get(ProductionAsset, binding.asset_id) if binding else None
        if not profile:
            readiness_warnings.append(f"Character '{cast.character_name_snapshot}' has no saved visual identity profile.")
        if character_asset is None or character_asset.status != "active":
            readiness_warnings.append(f"Character '{cast.character_name_snapshot}' has no assigned active 3D character asset.")

        body_takes = db.scalars(select(PerformanceTake).where(
            PerformanceTake.scene_run_id == run.id,
            PerformanceTake.cast_member_instance_id == cast.id,
            PerformanceTake.status.in_(["finalized", "selected"]),
        ).order_by(PerformanceTake.take_number)).all()
        face_takes = db.scalars(select(FacialPerformanceTake).where(
            FacialPerformanceTake.scene_run_id == run.id,
            FacialPerformanceTake.cast_member_instance_id == cast.id,
            FacialPerformanceTake.status == "finalized",
        ).order_by(FacialPerformanceTake.created_at)).all()
        characters.append({
            "cast_member_instance": {
                "id": str(cast.id), "actor_id": str(cast.actor_id),
                "actor_name": cast.actor_name_snapshot,
                "character_id": str(cast.character_id),
                "character_name": cast.character_name_snapshot,
                "role": cast.role_label_snapshot,
                "controller_type": cast.controller_type,
                "control_mode": cast.control_mode,
                "control_settings": cast.control_settings or {},
            },
            "story_character": {
                "id": str(character.id) if character else str(cast.character_id),
                "description": character.description if character else "",
                "visual_description": character.visual_description if character else "",
                "personality_notes": character.personality_notes if character else "",
            },
            "visual_identity": ({
                "profile_id": str(profile.id), "revision": profile.revision,
                "appearance": profile.appearance_json or {},
                "wardrobe": profile.wardrobe_json or {},
                "voice": profile.voice_json or {},
                "performance_identity": profile.performance_json or {},
                "prompt_guidance": profile.prompt_guidance,
                "references": references,
            } if profile else None),
            "production_asset": asset_snapshot(character_asset, binding.transform_json) if character_asset and character_asset.status == "active" else None,
            "available_body_takes": [_body_take_snapshot(db, project.id, take) for take in body_takes],
            "available_facial_takes": [_face_take_snapshot(db, project.id, take) for take in face_takes],
        })
        if not body_takes or not face_takes:
            readiness_warnings.append(f"Character '{cast.character_name_snapshot}' is missing a finalized body or facial performance take.")

    location_asset = None
    if location:
        location_binding = binding_by_target.get(("location", location.id))
        bound_asset = db.get(ProductionAsset, location_binding.asset_id) if location_binding else None
        location_asset = asset_snapshot(bound_asset, location_binding.transform_json) if bound_asset and bound_asset.status == "active" else None
    environment_snapshot = run.environment_context_snapshot or {}
    # The scene-run snapshot is authoritative for authored environment data. Fall back
    # to live records only for runs created before environment snapshots were introduced.
    if not environment_snapshot and location:
        environment_snapshot = {
            "schema_version": 1,
            "location": {
                "id": str(location.id), "name": location.name, "description": location.description,
                "environment_type": location.environment_type, "time_period": location.time_period,
                "visual_notes": location.visual_notes,
            },
            "condition_presets": location.condition_presets or [],
            "selected_conditions": {key: value for key, value in (scene.environment_conditions or {}).items() if key != "background_activity_profile"},
            "selected_background_activity_profile": (scene.environment_conditions or {}).get("background_activity_profile"),
            "background_activity_profiles": location.background_activity_profiles or [],
            "environment_elements": location.environment_elements or [],
            "layout_map": run.environment_layout_snapshot or location.layout_map or {},
        }
    environment = {
        "location": ({
            "id": str(location.id), "name": location.name, "description": location.description,
            "environment_type": location.environment_type, "time_period": location.time_period,
            "visual_notes": location.visual_notes,
        } if location else None),
        "location_asset": location_asset,
        "context_snapshot": environment_snapshot,
        "layout_snapshot": run.environment_layout_snapshot or environment_snapshot.get("layout_map", {}),
    }
    if location and not location_asset:
        readiness_warnings.append(f"Location '{location.name}' has no assigned active 3D environment asset.")

    people_markers = run.people_markers or []
    extra_ids = {
        marker.get("reusable_extra_id")
        for marker in people_markers
        if isinstance(marker, dict) and marker.get("reusable_extra_id")
    }
    reusable_extras = {}
    if extra_ids:
        try:
            parsed_extra_ids = {uuid.UUID(str(value)) for value in extra_ids}
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(status_code=422, detail="A scene marker contains an invalid reusable extra ID.")
        extra_rows = db.scalars(select(ProjectExtra).where(
            ProjectExtra.id.in_(parsed_extra_ids),
            ProjectExtra.project_id == project.id,
            ProjectExtra.status == "active",
        )).all()
        reusable_extras = {str(item.id): item for item in extra_rows}
        if len(reusable_extras) != len(parsed_extra_ids):
            raise HTTPException(status_code=422, detail="Every reusable extra marker must reference an active extra in this project.")
    blocking_markers = []
    for marker in people_markers:
        marker_snapshot = dict(marker)
        extra = reusable_extras.get(str(marker.get("reusable_extra_id"))) if marker.get("reusable_extra_id") else None
        if extra:
            marker_snapshot["reusable_identity"] = {
                "id": str(extra.id), "name": extra.name,
                "description": extra.description,
                "visual_description": extra.visual_description,
                "behavior_notes": extra.behavior_notes,
            }
        blocking_markers.append(marker_snapshot)

    composition_rows = db.scalars(select(PerformanceCompositionRevision).where(
        PerformanceCompositionRevision.project_id == project.id,
        PerformanceCompositionRevision.scene_run_id == run.id,
    ).order_by(PerformanceCompositionRevision.created_at.desc(), PerformanceCompositionRevision.revision.desc())).all()
    if payload.performance_composition_revision_ids:
        selected_ids = set(payload.performance_composition_revision_ids)
        selected_compositions = [item for item in composition_rows if item.id in selected_ids]
        if len(selected_compositions) != len(selected_ids):
            raise HTTPException(status_code=422, detail="Selected performance composition revisions must belong to this scene run.")
    else:
        latest_by_composition = {}
        for item in composition_rows:
            latest_by_composition.setdefault(item.composition_id, item)
        selected_compositions = list(latest_by_composition.values())

    performances = []
    for composition in selected_compositions:
        cast = next((item for item in cast_rows if item.id == composition.cast_member_instance_id), None)
        if cast is None:
            continue
        body = db.get(PerformanceTake, composition.body_take_id)
        face = db.get(FacialPerformanceTake, composition.facial_take_id)
        voice = db.get(ProductionMediaAsset, composition.voice_asset_id) if composition.voice_asset_id else None
        dialogue = db.get(SceneScriptElement, composition.dialogue_element_id) if composition.dialogue_element_id else None
        performances.append({
            "composition_id": str(composition.composition_id),
            "revision_id": str(composition.id), "revision": composition.revision,
            "label": composition.label,
            "cast_member_instance_id": str(composition.cast_member_instance_id),
            "body_offset_ms": composition.body_offset_ms,
            "facial_offset_ms": composition.facial_offset_ms,
            "voice_offset_ms": composition.voice_offset_ms,
            "body": _body_take_snapshot(db, project.id, body) if body else None,
            "facial": _face_take_snapshot(db, project.id, face) if face else None,
            "voice": ({
                "id": str(voice.id), "title": voice.title,
                "filename": voice.original_filename, "content_type": voice.content_type,
                "duration_ms": voice.duration_ms, "size_bytes": voice.size_bytes,
                "sha256": voice.sha256,
                "download_url": f"/api/projects/{project.id}/production/media/{voice.id}/download",
            } if voice else None),
            "dialogue": ({
                "id": str(dialogue.id), "text": dialogue.content,
                "character_name": dialogue.character_name_snapshot,
                "element_type": dialogue.element_type,
            } if dialogue else None),
        })
    if not performances and cast_rows:
        readiness_warnings.append("No synchronized body/facial/voice performance composition has been selected or recorded.")

    continuity_ids = set(payload.continuity_reference_asset_ids)
    continuity_assets = {}
    if continuity_ids:
        allowed_character_ids = set(character_ids)
        rows = db.scalars(select(CharacterReferenceAsset).where(
            CharacterReferenceAsset.id.in_(continuity_ids),
            CharacterReferenceAsset.project_id == project.id,
            CharacterReferenceAsset.character_id.in_(allowed_character_ids),
            CharacterReferenceAsset.reference_role.in_(["approved_render", "previous_shot"]),
        )).all() if allowed_character_ids else []
        continuity_assets = {item.id: item for item in rows}
        if len(continuity_assets) != len(continuity_ids):
            raise HTTPException(status_code=422, detail="Continuity references must be approved-render or previous-shot assets belonging to a character in this scene.")
    continuity = []
    for asset in continuity_assets.values():
        continuity.append(_reference_snapshot(asset, asset.reference_role, len(continuity)))

    # Include explicitly selected production assets (usually props) as well as character/location bindings.
    production_asset_snapshots = {}
    for binding in bindings:
        asset = db.get(ProductionAsset, binding.asset_id)
        if asset and asset.status == "active":
            production_asset_snapshots[asset.id] = asset_snapshot(asset, binding.transform_json)
    for asset in selected_assets.values():
        production_asset_snapshots[asset.id] = asset_snapshot(asset)

    previs = []
    if payload.previs_video_asset_ids:
        video_rows = db.scalars(select(ProductionVideoAsset).where(
            ProductionVideoAsset.id.in_(payload.previs_video_asset_ids),
            ProductionVideoAsset.project_id == project.id,
            ProductionVideoAsset.status == "active",
        )).all()
        if len(video_rows) != len(set(payload.previs_video_asset_ids)):
            raise HTTPException(status_code=422, detail="Every previs video must be an active video asset belonging to this project.")
        previs = [{
            "id": str(item.id), "title": item.title, "filename": item.original_filename,
            "content_type": item.content_type, "size_bytes": item.size_bytes,
            "duration_ms": item.duration_ms, "width": item.width, "height": item.height,
            "sha256": item.sha256, "sequence_revision": item.sequence_revision,
            "download_url": f"/api/projects/{project.id}/production/videos/{item.id}/download",
        } for item in video_rows]
    if not previs:
        readiness_warnings.append("No previs video has been attached; camera and performance tracks will be the motion guide.")

    audio_ids = set(payload.audio_reference_asset_ids)
    audio_assets = {}
    if audio_ids:
        rows = db.scalars(select(ProductionMediaAsset).where(
            ProductionMediaAsset.id.in_(audio_ids),
            ProductionMediaAsset.project_id == project.id,
            ProductionMediaAsset.status == "active",
        )).all()
        audio_assets = {item.id: item for item in rows}
        if len(audio_assets) != len(audio_ids):
            raise HTTPException(status_code=422, detail="Every audio reference must be an active audio asset belonging to this project.")
        if any(not item.content_type.startswith("audio/") for item in audio_assets.values()):
            raise HTTPException(status_code=422, detail="Shot audio references must be audio media assets.")
    audio_references = [{
        "id": str(item.id), "title": item.title, "filename": item.original_filename,
        "content_type": item.content_type, "duration_ms": item.duration_ms,
        "size_bytes": item.size_bytes, "sha256": item.sha256,
        "download_url": f"/api/projects/{project.id}/production/media/{item.id}/download",
    } for item in audio_assets.values()]
    if not audio_references:
        readiness_warnings.append("No separate ambience, music or sound-effect references have been attached; dialogue audio can still be supplied through performance compositions.")

    if payload.continuity_reference_asset_ids:
        pass
    elif any(
        ref["role"] in ("approved_render", "previous_shot")
        for character in characters
        for ref in (character.get("visual_identity") or {}).get("references", [])
    ):
        continuity = [
            ref for character in characters
            for ref in (character.get("visual_identity") or {}).get("references", [])
            if ref["role"] in ("approved_render", "previous_shot")
        ]

    if not payload.camera_spec and not any(
        take.get("camera_track") for character in characters for take in character["available_body_takes"]
    ):
        readiness_warnings.append("No camera track or explicit camera specification has been supplied.")

    return {
        "schema": "storyforge.ai-shot-package",
        "schema_version": 1,
        "package_purpose": "provider-neutral photorealistic AI video generation brief",
        "production_model": {
            "storyforge_role": "production_controller_and_editor",
            "ai_server_role": "photorealistic_video_generation",
            "previs_is_final_footage": False,
        },
        "shot": {
            "key": payload.shot_key, "order": payload.shot_order,
            "title": payload.title, "duration_ms": payload.duration_ms,
            "intent": payload.shot_intent, "prompt": payload.prompt,
            "camera": payload.camera_spec,
            "generation_constraints": payload.generation_constraints,
        },
        "project": {
            "id": str(project.id), "title": project.title,
            "format": project.format, "category": project.category,
        },
        "scene": {
            "run_id": str(run.id), "run_status": run.status,
            "storyboard_id": str(storyboard.id), "scene_id": str(scene.id),
            "scene_order": scene.scene_order, "title": scene.title,
            "summary": scene.summary, "requirements": scene.requirements,
            "estimated_duration_seconds": scene.estimated_duration_seconds,
            "script": ({
                "version_id": str(script.id), "revision": script.revision_number,
                "content": script.content, "elements": script_elements,
            } if script else None),
        },
        "characters": characters,
        "environment": environment,
        "scene_blocking": {
            "people_markers": blocking_markers,
            "marker_policy": "Scene-specific markers define shot placement and action. Reusable extras provide identity only; their identity must not overwrite principal character identities.",
        },
        "generation_brief": _generation_brief(
            {
                "title": payload.title, "intent": payload.shot_intent,
                "prompt": payload.prompt, "camera": payload.camera_spec,
                "duration_ms": payload.duration_ms,
                "generation_constraints": payload.generation_constraints,
            },
            {
                "title": scene.title, "summary": scene.summary,
                "script": ({"content": script.content, "elements": script_elements} if script else None),
            },
            environment, characters, {"people_markers": blocking_markers},
            {"reference_assets": audio_references},
        ),
        "production_assets": list(production_asset_snapshots.values()),
        "performances": performances,
        "previs": previs,
        "audio": {
            "reference_assets": audio_references,
            "mixing_note": "Audio assets are reference/source material. Final timing, gain, fades and mix decisions remain in StoryForge editorial.",
        },
        "continuity": {
            "previous_shot_references": continuity,
            "continuity_policy": "Use the same identity, facial structure, hair, wardrobe, props and environment as the pinned references. Do not redesign returning characters between shots.",
        },
        "generation": {
            "requested_output": "photorealistic_live_action_video",
            "replace_previs_manikins_with_realistic_people": True,
            "preserve_camera_blocking_and_timing": True,
            "provider": None,
            "model": None,
            "provider_adapter": "generic",
        },
        "readiness": {
            "ready_for_generation": len(readiness_warnings) == 0,
            "warnings": readiness_warnings,
        },
    }


@router.post(
    "/api/projects/{project_id}/scene-runs/{run_id}/ai-shots",
    response_model=AIProductionShotPackageRead,
    status_code=status.HTTP_201_CREATED,
)
def create_ai_shot_package(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    payload: AIProductionShotCreate,
    db: DbSession,
    user: CurrentUser,
):
    project = _access(db, project_id, user.id, write=True)
    run = _run_or_404(db, project_id, run_id)
    manifest = _build_manifest(db, project, run, payload)
    current_revision = db.scalar(select(func.max(AIProductionShotPackage.revision)).where(
        AIProductionShotPackage.scene_run_id == run.id,
        AIProductionShotPackage.shot_key == payload.shot_key,
    )) or 0
    row = AIProductionShotPackage(
        project_id=project.id,
        scene_run_id=run.id,
        shot_key=payload.shot_key,
        shot_order=payload.shot_order,
        revision=current_revision + 1,
        title=payload.title,
        duration_ms=payload.duration_ms,
        status="prepared",
        manifest_json=manifest,
        manifest_sha256=_json_hash(manifest),
        created_by_user_id=user.id,
    )
    db.add(row)
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Another collaborator created a newer package revision. Retry after refreshing.")
    return _package_read(row)


@router.get(
    "/api/projects/{project_id}/scene-runs/{run_id}/ai-shots",
    response_model=list[AIProductionShotPackageRead],
)
def list_ai_shot_packages(project_id: uuid.UUID, run_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    run = _run_or_404(db, project_id, run_id)
    rows = db.scalars(select(AIProductionShotPackage).where(
        AIProductionShotPackage.scene_run_id == run.id,
    ).order_by(AIProductionShotPackage.shot_order, AIProductionShotPackage.shot_key, AIProductionShotPackage.revision.desc())).all()
    latest = {}
    for row in rows:
        latest.setdefault(row.shot_key, row)
    return [_package_read(row) for row in latest.values()]


@router.get(
    "/api/projects/{project_id}/ai-shots/{package_id}",
    response_model=AIProductionShotPackageRead,
)
def get_ai_shot_package(project_id: uuid.UUID, package_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    row = db.scalar(select(AIProductionShotPackage).where(
        AIProductionShotPackage.id == package_id,
        AIProductionShotPackage.project_id == project_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="AI production shot package not found.")
    return _package_read(row)


@router.get(
    "/api/projects/{project_id}/ai-shots/{package_id}/versions",
    response_model=list[AIProductionShotPackageRead],
)
def list_ai_shot_package_versions(project_id: uuid.UUID, package_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _access(db, project_id, user.id)
    selected = db.scalar(select(AIProductionShotPackage).where(
        AIProductionShotPackage.id == package_id,
        AIProductionShotPackage.project_id == project_id,
    ))
    if selected is None:
        raise HTTPException(status_code=404, detail="AI production shot package not found.")
    rows = db.scalars(select(AIProductionShotPackage).where(
        AIProductionShotPackage.scene_run_id == selected.scene_run_id,
        AIProductionShotPackage.shot_key == selected.shot_key,
    ).order_by(AIProductionShotPackage.revision.desc())).all()
    return [_package_read(row) for row in rows]


@router.post(
    "/api/projects/{project_id}/scene-runs/{run_id}/ai-assembly",
    status_code=status.HTTP_201_CREATED,
)
def create_ai_scene_assembly(
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
):
    """Create a non-destructive scene edit from the latest approved output for each shot."""
    project = _access(db, project_id, user.id, write=True)
    run = _run_or_404(db, project_id, run_id)
    scene = db.get(StoryboardScene, run.scene_id)
    if scene is None:
        raise HTTPException(status_code=409, detail="The scene run no longer has a storyboard scene.")

    rows = db.execute(
        select(AIProductionJob, AIProductionShotPackage)
        .join(AIProductionShotPackage, AIProductionShotPackage.id == AIProductionJob.package_id)
        .where(
            AIProductionJob.project_id == project.id,
            AIProductionJob.status == "approved",
            AIProductionJob.output_storage_key.is_not(None),
            AIProductionShotPackage.scene_run_id == run.id,
        )
        .order_by(
            AIProductionShotPackage.shot_order,
            AIProductionShotPackage.shot_key,
            AIProductionShotPackage.revision.desc(),
            AIProductionJob.reviewed_at.desc(),
            AIProductionJob.created_at.desc(),
        )
    ).all()

    latest_by_shot = {}
    for job, package in rows:
        latest_by_shot.setdefault(package.shot_key, (job, package))
    selected = sorted(
        latest_by_shot.values(),
        key=lambda pair: (pair[1].shot_order, pair[1].shot_key),
    )
    if not selected:
        raise HTTPException(
            status_code=409,
            detail="Approve at least one generated shot for this scene before creating an assembly.",
        )

    name = f"{scene.title[:130]} — AI Assembly"
    if db.scalar(select(EditSequence.id).where(
        EditSequence.project_id == project.id,
        EditSequence.name == name,
    )):
        raise HTTPException(
            status_code=409,
            detail="An AI assembly sequence already exists for this scene. Open that sequence to continue editing it.",
        )

    sequence = EditSequence(
        project_id=project.id,
        name=name,
        sequence_type="production",
        scene_id=scene.id,
        created_by_user_id=user.id,
    )
    db.add(sequence)
    db.flush()

    shots = []
    for order, (job, package) in enumerate(selected, start=1):
        duration_ms = job.output_duration_ms
        if not duration_ms or duration_ms <= 0:
            raise HTTPException(
                status_code=409,
                detail=f"Approved output for shot '{package.shot_key}' has no valid duration.",
            )
        db.add(EditSequenceItem(
            sequence_id=sequence.id,
            ai_production_job_id=job.id,
            scene_id=scene.id,
            item_order=order,
            in_ms=0,
            out_ms=duration_ms,
            transition="cut",
        ))
        shots.append({
            "item_order": order,
            "shot_key": package.shot_key,
            "shot_order": package.shot_order,
            "title": package.title,
            "package_id": str(package.id),
            "package_revision": package.revision,
            "job_id": str(job.id),
            "duration_ms": duration_ms,
            "sha256": job.output_sha256,
        })

    sequence.revision_number = 1
    db.commit()
    db.refresh(sequence)
    return {
        "sequence_id": str(sequence.id),
        "project_id": str(project.id),
        "scene_id": str(scene.id),
        "scene_run_id": str(run.id),
        "name": sequence.name,
        "sequence_type": sequence.sequence_type,
        "revision_number": sequence.revision_number,
        "shots": shots,
        "audio_policy": "Audio remains on the scene edit's independent timeline and is not baked into shot clips.",
    }
