import copy
import hashlib
import os
import uuid
from typing import Literal
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .audio import _project_access, _safe_path, _sequence_or_404
from .scene_rendered_assets import _path as _scene_master_path
from .models import AIProductionJob, AudioClip, AudioTrack, CastMemberInstance, CharacterReferenceAsset, CharacterVisualProfileReference, CharacterVisualProfileRevision, EditSequence, EditSequenceItem, FacialPerformanceChunk, PerformanceCaptureChunk, PerformanceCompositionRevision, PerformanceEvent, PerformanceTake, ProductionAsset, ProductionAssetBinding, ProductionAssetFacialRigProfile, ProductionMediaAsset, ProductionVideoAsset, ProjectLocation, SceneRenderJob, SceneRenderManifest, SceneRenderedAsset, SceneRun, StoryboardScene, SubtitleCue, TitleCard, VideoRenderJob
from .projects import CurrentUser, DbSession, _membership, _project_or_404
from .schemas import FinalCutRenderCreate, ProductionVideoAssetRead, TitleCardCreate, TitleCardRead, TitleCardUpdate, VideoRenderJobRead
from .video_quality_control import run_quality_control

router = APIRouter(tags=["production video"])

MAX_VIDEO_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024
MAX_VIDEO_DURATION_MS = 8 * 60 * 60 * 1000
MAX_HEADLESS_DURATION_MS = 10 * 60 * 1000


def _job_or_404(db: Session, project_id: uuid.UUID, job_id: uuid.UUID) -> VideoRenderJob:
    job = db.scalar(select(VideoRenderJob).where(
        VideoRenderJob.id == job_id,
        VideoRenderJob.project_id == project_id,
    ))
    if job is None:
        raise HTTPException(status_code=404, detail="Video render job not found.")
    return job


def _asset_or_404(db: Session, project_id: uuid.UUID, asset_id: uuid.UUID) -> ProductionVideoAsset:
    asset = db.scalar(select(ProductionVideoAsset).where(
        ProductionVideoAsset.id == asset_id,
        ProductionVideoAsset.project_id == project_id,
    ))
    if asset is None:
        raise HTTPException(status_code=404, detail="Video asset not found in this project.")
    return asset


def _job_read(job: VideoRenderJob) -> VideoRenderJobRead:
    return VideoRenderJobRead(
        id=job.id, project_id=job.project_id, sequence_id=job.sequence_id,
        sequence_revision=job.sequence_revision, status=job.status,
        render_source=job.render_source, input_size_bytes=job.input_size_bytes, output_size_bytes=job.output_size_bytes,
        output_sha256=job.output_sha256, duration_ms=job.duration_ms,
        width=job.width, height=job.height, error_message=job.error_message,
        download_url=(
            f"/api/projects/{job.project_id}/video-renders/{job.id}/download"
            if job.status == "completed" and job.output_storage_key else None
        ),
        preview_url=(
            f"/api/projects/{job.project_id}/video-renders/{job.id}/preview"
            if job.status == "completed" and job.output_storage_key else None
        ),
        created_by_user_id=job.created_by_user_id, created_at=job.created_at,
        started_at=job.started_at, completed_at=job.completed_at,
    )


def _asset_read(asset: ProductionVideoAsset) -> ProductionVideoAssetRead:
    return ProductionVideoAssetRead(
        id=asset.id, project_id=asset.project_id, sequence_id=asset.sequence_id,
        render_job_id=asset.render_job_id, sequence_revision=asset.sequence_revision,
        title=asset.title, original_filename=asset.original_filename,
        content_type=asset.content_type, size_bytes=asset.size_bytes, sha256=asset.sha256,
        duration_ms=asset.duration_ms, width=asset.width, height=asset.height,
        status=asset.status,
        download_url=f"/api/projects/{asset.project_id}/production/videos/{asset.id}/download",
        created_by_user_id=asset.created_by_user_id, created_at=asset.created_at,
    )


@router.post(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/video-renders",
    response_model=VideoRenderJobRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_video_render(
    project_id: uuid.UUID,
    sequence_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=240),
    sequence_revision: int = Form(..., ge=1),
    expected_duration_ms: int = Form(..., gt=0, le=MAX_VIDEO_DURATION_MS),
):
    project = _project_access(db, project_id, user.id, write=True)
    sequence = db.scalar(select(EditSequence).where(
        EditSequence.id == sequence_id,
        EditSequence.project_id == project_id,
    ).with_for_update())
    if sequence is None:
        raise HTTPException(status_code=404, detail="Edit sequence not found.")
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft edit sequences can be exported.")
    if sequence.revision_number != sequence_revision:
        raise HTTPException(status_code=409, detail="The edit sequence changed during export. Reload the sequence and render again.")
    original = (file.filename or "").replace("\\", "/").split("/")[-1].strip()
    if not original or Path(original).suffix.lower() != ".webm":
        raise HTTPException(status_code=415, detail="Upload a browser-captured WebM video.")
    if not (file.content_type or "").lower().startswith("video/webm"):
        raise HTTPException(status_code=415, detail="The uploaded video must use the video/webm media type.")
    clean_title = title.strip()
    if not clean_title:
        raise HTTPException(status_code=422, detail="Video title cannot be blank.")

    job_id = uuid.uuid4()
    storage_key = f"video-exports/incoming/{project_id}/{job_id}.webm"
    target = _safe_path(storage_key)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".webm.part")
    digest = hashlib.sha256()
    size = 0
    try:
        with temporary.open("wb") as output:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_VIDEO_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Video uploads are limited to 2 GiB per export.")
                digest.update(chunk)
                output.write(chunk)
        if size == 0:
            raise HTTPException(status_code=422, detail="An empty video cannot be exported.")
        os.replace(temporary, target)
        job = VideoRenderJob(
            id=job_id, project_id=project.id, sequence_id=sequence.id,
            sequence_revision=sequence.revision_number, status="queued", render_source="webm_upload",
            title=clean_title, source_filename=original,
            input_storage_key=storage_key, input_size_bytes=size,
            input_sha256=digest.hexdigest(), input_content_type=file.content_type or "video/webm",
            expected_duration_ms=expected_duration_ms, created_by_user_id=user.id,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return _job_read(job)
    except Exception:
        db.rollback()
        temporary.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


def _snapshot_headless_audio_tracks(db: Session, project_id: uuid.UUID, sequence_id: uuid.UUID, duration_ms: int) -> list[dict]:
    """Freeze the audible Final Cut audio tracks into a headless scene render manifest."""
    tracks = db.scalars(select(AudioTrack).where(
        AudioTrack.sequence_id == sequence_id,
    ).order_by(AudioTrack.track_order, AudioTrack.created_at)).all()
    has_solo = any(track.solo for track in tracks)
    ducking_source_ids = {
        str((track.ducking or {}).get("source_track_id"))
        for track in tracks
        if track.role == "music" and track.ducking and track.ducking.get("enabled", True)
    }
    snapshot = []
    for track in tracks:
        sidechain_only = str(track.id) in ducking_source_ids and (track.muted or (has_solo and not track.solo))
        if (track.muted and not sidechain_only) or (has_solo and not track.solo and not sidechain_only):
            continue
        rows = db.execute(
            select(AudioClip, ProductionMediaAsset)
            .join(ProductionMediaAsset, ProductionMediaAsset.id == AudioClip.media_asset_id)
            .where(AudioClip.track_id == track.id)
            .order_by(AudioClip.clip_order, AudioClip.timeline_start_ms)
        ).all()
        clips = []
        for audio_clip, media_asset in rows:
            if media_asset.project_id != project_id or media_asset.status != "active":
                raise HTTPException(status_code=409, detail="Scene render audio must use active media from this project.")
            source_in = int(audio_clip.source_in_ms)
            source_out = int(audio_clip.source_out_ms)
            timeline_start = int(audio_clip.timeline_start_ms)
            if source_in < 0 or source_out <= source_in or timeline_start < 0:
                raise HTTPException(status_code=422, detail=f'Audio clip "{media_asset.title}" has invalid trim or timeline points.')
            if media_asset.duration_ms and source_out > media_asset.duration_ms:
                raise HTTPException(status_code=422, detail=f'Audio clip "{media_asset.title}" exceeds its source duration.')
            if timeline_start >= duration_ms:
                continue
            source_out = min(source_out, source_in + duration_ms - timeline_start)
            if source_out <= source_in:
                continue
            audio_path = _safe_path(media_asset.storage_key)
            if not audio_path.is_file():
                raise HTTPException(status_code=409, detail=f'Audio source "{media_asset.title}" is missing from storage.')
            clip_duration = source_out - source_in
            fade_in = min(int(audio_clip.fade_in_ms or 0), clip_duration)
            fade_out = min(int(audio_clip.fade_out_ms or 0), clip_duration - fade_in)
            clips.append({
                "media_asset_id": str(media_asset.id), "storage_key": media_asset.storage_key,
                "sha256": media_asset.sha256, "filename": media_asset.original_filename,
                "source_in_ms": source_in, "source_out_ms": source_out,
                "timeline_start_ms": timeline_start, "gain": audio_clip.gain,
                "fade_in_ms": fade_in, "fade_out_ms": fade_out,
            })
        if clips:
            snapshot.append({
                "id": str(track.id), "name": track.name, "role": track.role,
                "gain": track.gain, "pan": track.pan,
                "gain_automation": track.gain_automation or [],
                "ducking": track.ducking, "sidechain_only": sidechain_only,
                "clips": clips,
            })
    return snapshot


@router.post(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/scene-renders",
    response_model=VideoRenderJobRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_headless_scene_render(
    project_id: uuid.UUID,
    sequence_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    renderer: Literal["animatic", "3d"] = "animatic",
):
    project = _project_access(db, project_id, user.id, write=True)
    sequence = db.scalar(select(EditSequence).where(
        EditSequence.id == sequence_id,
        EditSequence.project_id == project_id,
    ).with_for_update())
    if sequence is None:
        raise HTTPException(status_code=404, detail="Edit sequence not found.")
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft edit sequences can be rendered.")
    items = db.scalars(select(EditSequenceItem).where(
        EditSequenceItem.sequence_id == sequence.id,
    ).order_by(EditSequenceItem.item_order)).all()
    if not items:
        raise HTTPException(status_code=422, detail="Add at least one selected take before rendering.")

    # Resolve current bindings while the sequence is locked. The resulting asset versions
    # and placement transforms are copied into the immutable render manifest.
    bindings = db.scalars(select(ProductionAssetBinding).where(
        ProductionAssetBinding.project_id == project.id,
    )).all()
    bound_assets = []
    for binding in bindings:
        asset = db.scalar(select(ProductionAsset).where(
            ProductionAsset.id == binding.asset_id,
            ProductionAsset.project_id == project.id,
            ProductionAsset.status == "active",
        ))
        if asset is None:
            continue
        facial_profile = None
        if asset.asset_kind == "character":
            facial_profile = db.scalar(
                select(ProductionAssetFacialRigProfile)
                .where(ProductionAssetFacialRigProfile.asset_id == asset.id)
                .order_by(ProductionAssetFacialRigProfile.revision.desc())
                .limit(1)
            )
        bound_assets.append({
            "asset_id": str(asset.id), "asset_kind": asset.asset_kind,
            "target_type": binding.target_type, "target_id": str(binding.target_id),
            "version": asset.version, "sha256": asset.sha256,
            "file_format": asset.file_format, "content_type": asset.content_type,
            "size_bytes": asset.size_bytes, "storage_key": asset.storage_key,
            "render_url": f"/__storyforge_assets__/{asset.id}.{asset.file_format}",
            "download_url": f"/api/projects/{project.id}/production-assets/{asset.id}/download",
            "facial_rig_profile": ({
                "revision": facial_profile.revision,
                "rig_signature": facial_profile.rig_signature,
                "profile": facial_profile.profile_json,
            } if facial_profile else None),
            "transform": binding.transform_json or {"position": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]},
        })

    clips = []
    for item in items:
        row = db.execute(
            select(PerformanceTake, SceneRun, StoryboardScene)
            .join(SceneRun, SceneRun.id == PerformanceTake.scene_run_id)
            .join(StoryboardScene, StoryboardScene.id == item.scene_id)
            .where(
                PerformanceTake.id == item.take_id,
                SceneRun.project_id == project.id,
                SceneRun.scene_id == item.scene_id,
                PerformanceTake.status == "selected",
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=409, detail="Every edit clip must reference a selected take from this project.")
        take, run, scene = row
        if take.duration_ms is None or item.in_ms < 0 or item.out_ms > take.duration_ms or item.in_ms >= item.out_ms:
            raise HTTPException(status_code=422, detail="An edit clip has invalid source trim points.")
        cast = db.scalars(select(CastMemberInstance).where(
            CastMemberInstance.scene_run_id == run.id,
            CastMemberInstance.instance_status == "ready",
        ).order_by(CastMemberInstance.created_at, CastMemberInstance.id)).all()
        events = db.scalars(select(PerformanceEvent).where(
            PerformanceEvent.take_id == take.id,
        ).order_by(PerformanceEvent.timestamp_ms, PerformanceEvent.sequence_number)).all()

        # Snapshot the latest immutable body/face alignment and visual identity for each
        # character in this run. References are content-addressed and retain their exact
        # profile revision, role, storage key and checksum for reproducible downstream AI renders.
        captured_performances = []
        character_identity_snapshots = []
        if renderer == "3d":
            for member in cast:
                profile = db.scalar(select(CharacterVisualProfileRevision).where(
                    CharacterVisualProfileRevision.project_id == project.id,
                    CharacterVisualProfileRevision.character_id == member.character_id,
                ).order_by(CharacterVisualProfileRevision.revision.desc()).limit(1))
                if profile is None:
                    continue
                reference_rows = db.execute(
                    select(CharacterVisualProfileReference, CharacterReferenceAsset)
                    .join(CharacterReferenceAsset, CharacterReferenceAsset.id == CharacterVisualProfileReference.asset_id)
                    .where(CharacterVisualProfileReference.revision_id == profile.id)
                    .order_by(CharacterVisualProfileReference.order_index, CharacterVisualProfileReference.id)
                ).all()
                character_identity_snapshots.append({
                    "character_id": str(member.character_id),
                    "character_name": member.character_name_snapshot,
                    "profile_revision_id": str(profile.id),
                    "profile_revision": profile.revision,
                    "appearance": profile.appearance_json or {},
                    "wardrobe": profile.wardrobe_json or {},
                    "voice": profile.voice_json or {},
                    "performance": profile.performance_json or {},
                    "prompt_guidance": profile.prompt_guidance,
                    "references": [{
                        "asset_id": str(asset.id), "label": asset.label,
                        "reference_role": asset.reference_role, "usage_role": link.usage_role,
                        "order_index": link.order_index, "notes": link.notes,
                        "media_type": asset.media_type, "file_format": asset.file_format,
                        "content_type": asset.content_type, "version": asset.version,
                        "size_bytes": asset.size_bytes, "sha256": asset.sha256,
                        "storage_key": asset.storage_key,
                    } for link, asset in reference_rows],
                })
        if renderer == "3d":
            for member in cast:
                composition = db.scalar(
                    select(PerformanceCompositionRevision).where(
                        PerformanceCompositionRevision.project_id == project.id,
                        PerformanceCompositionRevision.scene_run_id == run.id,
                        PerformanceCompositionRevision.cast_member_instance_id == member.id,
                    ).order_by(
                        PerformanceCompositionRevision.revision.desc(),
                        PerformanceCompositionRevision.created_at.desc(),
                    ).limit(1)
                )
                if composition is None:
                    continue
                body_chunks = db.scalars(
                    select(PerformanceCaptureChunk)
                    .where(PerformanceCaptureChunk.take_id == composition.body_take_id)
                    .order_by(PerformanceCaptureChunk.chunk_index)
                ).all()
                facial_chunks = db.scalars(
                    select(FacialPerformanceChunk)
                    .where(FacialPerformanceChunk.take_id == composition.facial_take_id)
                    .order_by(FacialPerformanceChunk.chunk_index)
                ).all()
                voice = db.get(ProductionMediaAsset, composition.voice_asset_id) if composition.voice_asset_id else None
                captured_performances.append({
                    "composition_id": str(composition.composition_id),
                    "composition_revision_id": str(composition.id),
                    "composition_revision": composition.revision,
                    "cast_member_instance_id": str(member.id),
                    "body_take_id": str(composition.body_take_id),
                    "facial_take_id": str(composition.facial_take_id),
                    "body_offset_ms": composition.body_offset_ms,
                    "facial_offset_ms": composition.facial_offset_ms,
                    "voice_offset_ms": composition.voice_offset_ms,
                    "dialogue_element_id": str(composition.dialogue_element_id) if composition.dialogue_element_id else None,
                    "label": composition.label,
                    "body_chunks": [{
                        "chunk_id": str(chunk.id), "chunk_index": chunk.chunk_index,
                        "storage_key": chunk.storage_key, "sha256": chunk.sha256,
                        "size_bytes": chunk.size_bytes, "sample_count": chunk.sample_count,
                        "start_timestamp_ms": chunk.start_timestamp_ms,
                        "end_timestamp_ms": chunk.end_timestamp_ms,
                    } for chunk in body_chunks],
                    "facial_chunks": [{
                        "chunk_id": str(chunk.id), "chunk_index": chunk.chunk_index,
                        "storage_key": chunk.storage_key, "sha256": chunk.sha256,
                        "size_bytes": chunk.size_bytes, "sample_count": chunk.sample_count,
                        "start_timestamp_ms": chunk.start_timestamp_ms,
                        "end_timestamp_ms": chunk.end_timestamp_ms,
                    } for chunk in facial_chunks],
                    "voice_asset": ({
                        "asset_id": str(voice.id), "storage_key": voice.storage_key,
                        "sha256": voice.sha256, "size_bytes": voice.size_bytes,
                        "content_type": voice.content_type, "duration_ms": voice.duration_ms,
                    } if voice is not None and voice.status == "active" else None),
                })
        location = db.scalar(select(ProjectLocation).where(
            ProjectLocation.id == scene.location_id,
            ProjectLocation.project_id == project.id,
        )) if scene.location_id else None
        environment_snapshot = ({
            "location_id": str(location.id), "name": location.name,
            "description": location.description, "environment_type": location.environment_type,
            "time_period": location.time_period, "visual_notes": location.visual_notes,
            "background_activity_profiles": location.background_activity_profiles or [],
            "condition_presets": location.condition_presets or [],
            "environment_elements": location.environment_elements or [],
            "layout_map": location.layout_map or {},
            "run_layout_snapshot": run.environment_layout_snapshot or {},
            "run_context_snapshot": run.environment_context_snapshot or {},
            "scene_conditions": scene.environment_conditions or {},
        } if location is not None else ({
            "location_id": str(scene.location_id),
            "scene_conditions": scene.environment_conditions or {},
        } if scene.location_id else {"scene_conditions": scene.environment_conditions or {}}))
        clips.append({
            "item_id": str(item.id), "take_id": str(take.id), "scene_id": str(scene.id),
            "scene_title": scene.title, "item_order": item.item_order,
            "scene_run_id": str(run.id),
            "locomotion_plan_snapshot": copy.deepcopy(run.locomotion_plan_snapshot or {}),
            "location_id": str(scene.location_id) if scene.location_id else None,
            "environment_snapshot": environment_snapshot,
            "character_identity": character_identity_snapshots,
            "in_ms": item.in_ms, "out_ms": item.out_ms,
            "duration_ms": item.out_ms - item.in_ms,
            "transition": item.transition, "title_overlay": item.title_overlay,
            "effects": item.effects or {}, "camera_snapshot": take.camera_snapshot or {},
            "state_snapshot": take.state_snapshot or {},
            "cast_members": [{
                "id": str(member.id), "character_id": str(member.character_id),
                "actor_name": member.actor_name_snapshot,
                "character_name": member.character_name_snapshot,
                "role_label": member.role_label_snapshot,
            } for member in cast],
            "production_assets": [
                asset for asset in bound_assets
                if renderer == "3d" and ((asset["target_type"] == "location" and asset["target_id"] == (str(scene.location_id) if scene.location_id else None))
                or (asset["target_type"] == "character" and asset["target_id"] in {str(member.character_id) for member in cast}))
            ],
            "events": [{
                "timestamp_ms": event.timestamp_ms, "sequence_number": event.sequence_number,
                "event_type": event.event_type,
                "cast_member_instance_id": str(event.cast_member_instance_id) if event.cast_member_instance_id else None,
                "payload": event.payload or {},
            } for event in events],
            "captured_performances": captured_performances,
        })

    transition_ms = 450
    total_duration = sum(clip["duration_ms"] for clip in clips)
    for index in range(1, len(clips)):
        if clips[index]["transition"] in ("fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright", "smoothleft", "smoothright", "circleopen", "circleclose", "fadeblack", "fadewhite", "pixelize"):
            overlap = min(transition_ms, clips[index - 1]["duration_ms"] // 3, clips[index]["duration_ms"] // 3)
            clips[index]["transition_duration_ms"] = max(0, overlap)
            total_duration -= max(0, overlap)
        else:
            clips[index]["transition_duration_ms"] = 0
    if total_duration <= 0 or total_duration > MAX_HEADLESS_DURATION_MS:
        raise HTTPException(status_code=422, detail="Headless scene renders are limited to 10 minutes per export.")

    audio_tracks = _snapshot_headless_audio_tracks(db, project.id, sequence.id, total_duration) if renderer == "3d" else []
    manifest = {
        "format_version": 4, "renderer": ("storyforge-headless-3d-v1" if renderer == "3d" else "storyforge-headless-animatic-v1"),
        "asset_snapshot_version": 2,
        "character_identity_snapshot_version": 1 if renderer == "3d" else None,
        "environment_snapshot_version": 1,
        "performance_snapshot_version": 1 if renderer == "3d" else None,
        "project_id": str(project.id), "sequence_id": str(sequence.id),
        "sequence_revision": sequence.revision_number, "width": 1280, "height": 720,
        "fps": 24, "duration_ms": total_duration, "clips": clips, "audio_tracks": audio_tracks,
        "capabilities": {
            "transform_reconstruction": True, "camera_preset_framing": True,
            "title_overlays": True, "cut": True, "fade_through_black": True,
            "cross_dissolve": True, "skeletal_animation": renderer == "3d", "facial_animation": renderer == "3d", "voice_performance_mix": renderer == "3d", "sequence_audio_mix": renderer == "3d", "full_3d_assets": renderer == "3d", "threejs_webgl_scene": renderer == "3d",
        },
    }
    job = VideoRenderJob(
        project_id=project.id, sequence_id=sequence.id,
        sequence_revision=sequence.revision_number, status="queued",
        render_source=("headless_3d" if renderer == "3d" else "headless_animatic"), render_manifest=manifest,
        title=sequence.name, source_filename=("storyforge-headless-3d" if renderer == "3d" else "storyforge-headless-animatic"),
        input_storage_key=None, input_size_bytes=None, input_sha256=None,
        input_content_type=None, expected_duration_ms=total_duration,
        created_by_user_id=user.id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return _job_read(job)


@router.get(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/title-cards",
    response_model=list[TitleCardRead],
)
def list_title_cards(project_id: uuid.UUID, sequence_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_access(db, project_id, user.id)
    sequence = _sequence_or_404(db, project_id, sequence_id)
    if sequence.sequence_type != "final_cut":
        raise HTTPException(status_code=409, detail="Title cards are available on Final Cut sequences.")
    rows = db.scalars(select(TitleCard).where(
        TitleCard.sequence_id == sequence.id,
    ).order_by(TitleCard.start_ms, TitleCard.created_at)).all()
    return rows


@router.post(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/title-cards",
    response_model=TitleCardRead,
    status_code=status.HTTP_201_CREATED,
)
def create_title_card(
    project_id: uuid.UUID, sequence_id: uuid.UUID, payload: TitleCardCreate,
    db: DbSession, user: CurrentUser,
):
    _project_access(db, project_id, user.id, write=True)
    sequence = _sequence_or_404(db, project_id, sequence_id)
    if sequence.sequence_type != "final_cut" or sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Title cards require a draft Final Cut sequence.")
    if payload.end_ms <= payload.start_ms:
        raise HTTPException(status_code=422, detail="Title card end must be after its start.")
    card = TitleCard(
        sequence_id=sequence.id, created_by_user_id=user.id,
        **payload.model_dump(),
    )
    db.add(card)
    sequence.revision_number += 1
    db.commit()
    db.refresh(card)
    return card


@router.patch(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/title-cards/{card_id}",
    response_model=TitleCardRead,
)
def update_title_card(
    project_id: uuid.UUID, sequence_id: uuid.UUID, card_id: uuid.UUID,
    payload: TitleCardUpdate, db: DbSession, user: CurrentUser,
):
    _project_access(db, project_id, user.id, write=True)
    sequence = _sequence_or_404(db, project_id, sequence_id)
    if sequence.sequence_type != "final_cut" or sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft Final Cut title cards can be edited.")
    card = db.scalar(select(TitleCard).where(
        TitleCard.id == card_id, TitleCard.sequence_id == sequence.id,
    ))
    if card is None:
        raise HTTPException(status_code=404, detail="Title card not found.")
    values = payload.model_dump(exclude_unset=True)
    start_ms = values.get("start_ms", card.start_ms)
    end_ms = values.get("end_ms", card.end_ms)
    if end_ms <= start_ms:
        raise HTTPException(status_code=422, detail="Title card end must be after its start.")
    for key, value in values.items():
        setattr(card, key, value)
    sequence.revision_number += 1
    db.commit()
    db.refresh(card)
    return card


@router.delete(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/title-cards/{card_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_title_card(
    project_id: uuid.UUID, sequence_id: uuid.UUID, card_id: uuid.UUID,
    db: DbSession, user: CurrentUser,
):
    _project_access(db, project_id, user.id, write=True)
    sequence = _sequence_or_404(db, project_id, sequence_id)
    if sequence.sequence_type != "final_cut" or sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft Final Cut title cards can be removed.")
    card = db.scalar(select(TitleCard).where(
        TitleCard.id == card_id, TitleCard.sequence_id == sequence.id,
    ))
    if card is None:
        raise HTTPException(status_code=404, detail="Title card not found.")
    db.delete(card)
    sequence.revision_number += 1
    db.commit()


@router.post(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/final-cut-renders",
    response_model=VideoRenderJobRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_final_cut_render(
    project_id: uuid.UUID,
    sequence_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    payload: FinalCutRenderCreate | None = None,
):
    project = _project_or_404(db, project_id)
    member = _membership(db, project_id, user.id)
    if member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can render a Final Cut.")
    if project.current_phase not in ("production", "published"):
        raise HTTPException(status_code=409, detail="Final Cut rendering requires a project in production.")
    sequence = db.scalar(select(EditSequence).where(
        EditSequence.id == sequence_id,
        EditSequence.project_id == project_id,
    ).with_for_update())
    if sequence is None:
        raise HTTPException(status_code=404, detail="Edit sequence not found.")
    if sequence.sequence_type != "final_cut":
        raise HTTPException(status_code=409, detail="The dedicated film renderer only accepts Final Cut sequences.")
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft Final Cut sequences can be rendered.")
    items = db.scalars(select(EditSequenceItem).where(
        EditSequenceItem.sequence_id == sequence.id,
    ).order_by(EditSequenceItem.item_order)).all()
    if not items:
        raise HTTPException(status_code=422, detail="Add at least one completed scene master before rendering the Final Cut.")

    clips = []
    cursor_ms = 0
    previous_duration_ms = 0
    for index, item in enumerate(items):
        source_key = source_hash = source_title = source_duration_ms = source_type = None
        if item.scene_rendered_asset_id is None:
            raise HTTPException(status_code=422, detail="Final Cut can contain completed scene masters only.")
        asset = db.scalar(select(SceneRenderedAsset).where(
            SceneRenderedAsset.id == item.scene_rendered_asset_id,
            SceneRenderedAsset.project_id == project_id,
        ))
        render_job = db.get(SceneRenderJob, asset.render_job_id) if asset else None
        if asset is None or render_job is None or render_job.status != "completed":
            raise HTTPException(status_code=409, detail="Every Final Cut clip must reference a completed scene master.")
        source_manifest = db.get(SceneRenderManifest, asset.manifest_id)
        if source_manifest is None or source_manifest.project_id != project_id:
            raise HTTPException(status_code=409, detail="The completed scene master has no valid project render manifest.")
        source_key, source_hash = asset.storage_key, asset.sha256
        source_title = asset.metadata_json.get("scene_title") or asset.original_filename
        source_duration_ms = asset.duration_ms
        source_type = "completed_scene_master"

        if source_duration_ms is None or item.in_ms < 0 or item.out_ms <= item.in_ms or item.out_ms > source_duration_ms:
            raise HTTPException(status_code=422, detail=f'Clip "{source_title}" has invalid source trim points.')
        source_path = _scene_master_path(source_key)
        if not source_path.is_file():
            raise HTTPException(status_code=409, detail=f'Rendered source "{source_title}" is missing from storage.')
        transition = item.transition if index > 0 else "cut"
        overlap_ms = 0
        if index > 0 and transition in ("fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright", "smoothleft", "smoothright", "circleopen", "circleclose", "fadeblack", "fadewhite", "pixelize"):
            overlap_ms = min(500, previous_duration_ms // 3, (item.out_ms - item.in_ms) // 3)
        clip_start_ms = max(0, cursor_ms - overlap_ms)
        duration_ms = item.out_ms - item.in_ms
        clips.append({
            "order": item.item_order, "source_type": source_type,
            "storage_key": source_key, "sha256": source_hash,
            "title": source_title, "source_in_ms": item.in_ms, "source_out_ms": item.out_ms,
            "duration_ms": duration_ms, "timeline_start_ms": clip_start_ms,
            "transition": transition, "transition_duration_ms": overlap_ms,
            "title_overlay": item.title_overlay or "", "effects": item.effects or {},
        })
        cursor_ms = clip_start_ms + duration_ms
        previous_duration_ms = duration_ms

    audio_tracks = []
    audio_duration_ms = 0
    track_rows = db.scalars(select(AudioTrack).where(
        AudioTrack.sequence_id == sequence.id,
    ).order_by(AudioTrack.track_order, AudioTrack.created_at)).all()
    has_solo = any(track.solo for track in track_rows)
    ducking_source_ids = {
        str((track.ducking or {}).get("source_track_id"))
        for track in track_rows
        if track.role == "music" and track.ducking and track.ducking.get("enabled", True)
    }
    for track in track_rows:
        sidechain_only = str(track.id) in ducking_source_ids and (track.muted or (has_solo and not track.solo))
        if (track.muted and not sidechain_only) or (has_solo and not track.solo and not sidechain_only):
            continue
        rows = db.execute(
            select(AudioClip, ProductionMediaAsset)
            .join(ProductionMediaAsset, ProductionMediaAsset.id == AudioClip.media_asset_id)
            .where(AudioClip.track_id == track.id)
            .order_by(AudioClip.clip_order, AudioClip.timeline_start_ms)
        ).all()
        audio_clips = []
        for audio_clip, media_asset in rows:
            if media_asset.project_id != project_id or media_asset.status != "active":
                raise HTTPException(status_code=409, detail="Final Cut audio must use active media from this project.")
            clip_duration = audio_clip.source_out_ms - audio_clip.source_in_ms
            if audio_clip.source_in_ms < 0 or clip_duration <= 0 or (media_asset.duration_ms and audio_clip.source_out_ms > media_asset.duration_ms):
                raise HTTPException(status_code=422, detail=f'Audio clip "{media_asset.title}" has invalid trim points.')
            audio_path = _safe_path(media_asset.storage_key)
            if not audio_path.is_file():
                raise HTTPException(status_code=409, detail=f'Audio source "{media_asset.title}" is missing from storage.')
            audio_duration_ms = max(audio_duration_ms, audio_clip.timeline_start_ms + clip_duration)
            audio_clips.append({
                "media_asset_id": str(media_asset.id), "storage_key": media_asset.storage_key, "sha256": media_asset.sha256,
                "filename": media_asset.original_filename, "source_in_ms": audio_clip.source_in_ms,
                "source_out_ms": audio_clip.source_out_ms, "timeline_start_ms": audio_clip.timeline_start_ms,
                "gain": audio_clip.gain, "fade_in_ms": audio_clip.fade_in_ms, "fade_out_ms": audio_clip.fade_out_ms,
            })
        if audio_clips:
            audio_tracks.append({
                "id": str(track.id), "name": track.name, "role": track.role,
                "gain": track.gain, "pan": track.pan,
                "gain_automation": track.gain_automation or [],
                "ducking": track.ducking, "sidechain_only": sidechain_only,
                "clips": audio_clips,
            })

    total_duration_ms = cursor_ms
    if total_duration_ms <= 0 or total_duration_ms > MAX_VIDEO_DURATION_MS:
        raise HTTPException(status_code=422, detail="Final Cut duration must be between 1 ms and 8 hours.")
    subtitle_rows = db.scalars(select(SubtitleCue).where(
        SubtitleCue.sequence_id == sequence.id,
    ).order_by(SubtitleCue.start_ms, SubtitleCue.cue_order)).all()
    subtitles = [
        {"start_ms": row.start_ms, "end_ms": row.end_ms, "speaker": row.speaker, "text": row.text}
        for row in subtitle_rows
    ]
    title_card_rows = db.scalars(select(TitleCard).where(
        TitleCard.sequence_id == sequence.id,
    ).order_by(TitleCard.start_ms, TitleCard.created_at)).all()
    title_cards = []
    for row in title_card_rows:
        if row.end_ms > total_duration_ms:
            raise HTTPException(status_code=422, detail=f'Title card "{row.title}" extends beyond the Final Cut duration.')
        title_cards.append({
            "start_ms": row.start_ms, "end_ms": row.end_ms, "kind": row.kind,
            "title": row.title, "subtitle": row.subtitle, "style": row.style,
            "background_color": row.background_color, "text_color": row.text_color,
            "subtitle_color": row.subtitle_color, "font_family": row.font_family,
            "font_weight": row.font_weight, "title_font_size": row.title_font_size,
            "subtitle_font_size": row.subtitle_font_size, "alignment": row.alignment,
            "vertical_position": row.vertical_position,
        })
    options = payload or FinalCutRenderCreate()
    dimensions = {
        "720p": (1280, 720), "1080p": (1920, 1080),
        "1440p": (2560, 1440), "4k": (3840, 2160),
    }
    width, height = dimensions[options.resolution]
    manifest = {
        "format": "storyforge-final-cut-render", "format_version": 1,
        "project_id": str(project.id), "sequence_id": str(sequence.id),
        "sequence_revision": sequence.revision_number, "title": sequence.name,
        "resolution": options.resolution, "width": width, "height": height, "fps": options.frame_rate,
        "duration_ms": total_duration_ms, "audio_duration_ms": audio_duration_ms,
        "clips": clips, "audio_tracks": audio_tracks, "subtitles": subtitles,
        "title_cards": title_cards,
        "subtitle_style": {
            "font_size": options.subtitle_font_size,
            "position": options.subtitle_position,
            "box_opacity": options.subtitle_box_opacity,
            "text_color": options.subtitle_text_color,
            "font_family": options.subtitle_font_family,
            "font_weight": options.subtitle_font_weight,
            "alignment": options.subtitle_alignment,
            "outline_width": options.subtitle_outline_width,
        },
        "delivery_profile": options.delivery_profile,
    }
    job = VideoRenderJob(
        project_id=project.id, sequence_id=sequence.id,
        sequence_revision=sequence.revision_number, status="queued",
        render_source="final_cut", render_manifest=manifest,
        title=sequence.name, source_filename="storyforge-final-cut",
        input_storage_key=None, input_size_bytes=None, input_sha256=None,
        input_content_type=None, expected_duration_ms=total_duration_ms,
        created_by_user_id=user.id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return _job_read(job)


@router.get(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/video-renders",
    response_model=list[VideoRenderJobRead],
)
def list_video_renders(project_id: uuid.UUID, sequence_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    _sequence_or_404(db, project_id, sequence_id)
    jobs = db.scalars(select(VideoRenderJob).where(
        VideoRenderJob.project_id == project_id,
        VideoRenderJob.sequence_id == sequence_id,
    ).order_by(VideoRenderJob.created_at.desc())).all()
    return [_job_read(job) for job in jobs]


@router.get("/api/projects/{project_id}/video-renders/{job_id}/quality-control")
def quality_control_video_render(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    job = _job_or_404(db, project_id, job_id)
    if job.render_source != "final_cut":
        raise HTTPException(status_code=409, detail="Quality control is currently available for Final Cut masters only.")
    if job.status != "completed" or not job.output_storage_key:
        raise HTTPException(status_code=409, detail="Quality control requires a completed Final Cut master.")
    manifest = job.render_manifest if isinstance(job.render_manifest, dict) else {}
    output_path = _safe_path(job.output_storage_key)
    return run_quality_control(output_path, manifest, job.output_sha256)


@router.get("/api/projects/{project_id}/production/videos", response_model=list[ProductionVideoAssetRead])
def list_production_videos(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    assets = db.scalars(select(ProductionVideoAsset).where(
        ProductionVideoAsset.project_id == project_id,
        ProductionVideoAsset.status == "active",
    ).order_by(ProductionVideoAsset.created_at.desc())).all()
    return [_asset_read(asset) for asset in assets]


@router.get("/api/projects/{project_id}/production/videos/{asset_id}/download")
def download_production_video(project_id: uuid.UUID, asset_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    asset = _asset_or_404(db, project_id, asset_id)
    if asset.status != "active":
        raise HTTPException(status_code=404, detail="Video asset is archived.")
    path = _safe_path(asset.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Video file is missing from storage.")
    return FileResponse(
        path, media_type=asset.content_type,
        filename=asset.original_filename, content_disposition_type="attachment",
    )


@router.get("/api/projects/{project_id}/production/videos/{asset_id}/preview")
def preview_production_video(project_id: uuid.UUID, asset_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    asset = _asset_or_404(db, project_id, asset_id)
    if asset.status != "active":
        raise HTTPException(status_code=404, detail="Video asset is archived.")
    path = _safe_path(asset.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Video file is missing from storage.")
    return FileResponse(path, media_type=asset.content_type, filename=asset.original_filename, content_disposition_type="inline")


@router.get("/api/projects/{project_id}/video-renders/{job_id}/download")
def download_video_render(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    job = _job_or_404(db, project_id, job_id)
    if job.status != "completed" or not job.output_storage_key:
        raise HTTPException(status_code=409, detail="The MP4 export is not ready for download.")
    path = _safe_path(job.output_storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Rendered MP4 file is missing from storage.")
    return FileResponse(
        path, media_type="video/mp4",
        filename=f"storyforge-{job.id}.mp4", content_disposition_type="attachment",
    )


@router.get("/api/projects/{project_id}/video-renders/{job_id}/preview")
def preview_video_render(project_id: uuid.UUID, job_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _project_or_404(db, project_id)
    _membership(db, project_id, user.id)
    job = _job_or_404(db, project_id, job_id)
    if job.status != "completed" or not job.output_storage_key:
        raise HTTPException(status_code=409, detail="The MP4 preview is not ready.")
    path = _safe_path(job.output_storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Rendered MP4 file is missing from storage.")
    return FileResponse(
        path, media_type="video/mp4",
        filename=f"storyforge-{job.id}.mp4", content_disposition_type="inline",
    )
