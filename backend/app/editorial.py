import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import AIProductionJob, AIProductionShotPackage, AudioClip, AudioTrack, CastMemberInstance, EditExport, EditSequence, EditSequenceItem, SceneRenderJob, SceneRenderManifest, SceneRenderedAsset, PerformanceTake, ProductionMediaAsset, ProductionVideoAsset, Project, SceneRun, Storyboard, StoryboardScene, SubtitleCue
from .projects import CurrentUser, DbSession, _membership, _project_or_404
from .schemas import (
    EditExportRead, EditSequenceCreate, EditSequenceItemCreate, EditSequenceItemRead,
    EditSequenceItemUpdate, EditSequenceRead, EditSequenceReorder, SceneRenderManifestRead, SubtitleCueCreate, SubtitleCueRead, SubtitleCueUpdate,
)

router = APIRouter(tags=["editorial assembly"])


def _editor(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, write: bool = False) -> Project:
    project = _project_or_404(db, project_id)
    member = _membership(db, project_id, user_id)
    if write and member.role not in ("owner", "editor"):
        raise HTTPException(status_code=403, detail="Only project owners and editors can change edit sequences.")
    if write and project.current_phase not in ("production", "published"):
        raise HTTPException(status_code=409, detail="Editorial assembly requires a project in production.")
    return project


def _sequence(db: Session, project_id: uuid.UUID, sequence_id: uuid.UUID) -> EditSequence:
    sequence = db.scalar(select(EditSequence).where(
        EditSequence.id == sequence_id, EditSequence.project_id == project_id,
    ))
    if sequence is None:
        raise HTTPException(status_code=404, detail="Edit sequence not found.")
    return sequence


def _read_sequence(db: Session, sequence: EditSequence) -> EditSequenceRead:
    items = db.scalars(select(EditSequenceItem).where(
        EditSequenceItem.sequence_id == sequence.id,
    ).order_by(EditSequenceItem.item_order)).all()
    return EditSequenceRead(
        id=sequence.id, project_id=sequence.project_id, name=sequence.name,
        sequence_type=sequence.sequence_type, scene_id=sequence.scene_id,
        target_duration_ms=sequence.target_duration_ms, status=sequence.status, revision_number=sequence.revision_number,
        created_by_user_id=sequence.created_by_user_id, created_at=sequence.created_at,
        updated_at=sequence.updated_at,
        items=[EditSequenceItemRead.model_validate(item, from_attributes=True) for item in items],
    )


@router.get("/api/projects/{project_id}/ai-production/editorial-sources")
def list_approved_ai_editorial_sources(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id)
    rows = db.scalars(select(AIProductionJob).where(
        AIProductionJob.project_id == project_id,
        AIProductionJob.status == "approved",
        AIProductionJob.output_storage_key.is_not(None),
    ).order_by(AIProductionJob.reviewed_at.desc(), AIProductionJob.created_at.desc())).all()
    result = []
    for row in rows:
        package = db.get(AIProductionShotPackage, row.package_id)
        manifest = package.manifest_json if package else {}
        shot = manifest.get("shot", {}) if isinstance(manifest, dict) else {}
        result.append({
            "id": str(row.id), "source_type": "ai_generated_video", "package_id": str(row.package_id),
            "shot_key": shot.get("key") or "AI-generated shot",
            "title": shot.get("title") or row.output_filename or "Generated shot",
            "filename": row.output_filename, "duration_ms": row.output_duration_ms,
            "width": row.output_width, "height": row.output_height,
            "provider_name": row.provider_name, "model_name": row.model_name,
            "download_url": f"/api/projects/{project_id}/ai-production/jobs/{row.id}/output",
            "preview_url": f"/api/projects/{project_id}/ai-production/jobs/{row.id}/preview",
        })
    assets = db.scalars(select(ProductionVideoAsset).join(
        EditSequence, EditSequence.id == ProductionVideoAsset.sequence_id,
    ).where(
        ProductionVideoAsset.project_id == project_id,
        ProductionVideoAsset.status == "active",
        EditSequence.sequence_type != "final_cut",
    ).order_by(ProductionVideoAsset.created_at.desc())).all()
    for asset in assets:
        result.append({
            "id": str(asset.id), "source_type": "production_video_asset",
            "title": asset.title, "filename": asset.original_filename,
            "duration_ms": asset.duration_ms, "width": asset.width, "height": asset.height,
            "provider_name": None, "model_name": None,
            "download_url": f"/api/projects/{project_id}/production/videos/{asset.id}/download",
            "preview_url": f"/api/projects/{project_id}/production/videos/{asset.id}/preview",
        })
    return result


@router.post("/api/projects/{project_id}/edit-sequences", response_model=EditSequenceRead, status_code=status.HTTP_201_CREATED)
def create_sequence(project_id: uuid.UUID, payload: EditSequenceCreate, db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id)
    if payload.sequence_type == "final_cut" and payload.scene_id is not None:
        raise HTTPException(status_code=422, detail="Final Cut sequences are project-level and cannot be scoped to one scene.")
    if payload.scene_id is not None:
        scene = db.scalar(select(StoryboardScene).join(
            Storyboard, StoryboardScene.storyboard_id == Storyboard.id,
        ).where(
            StoryboardScene.id == payload.scene_id,
            Storyboard.project_id == project_id,
        ))
        if scene is None:
            raise HTTPException(status_code=404, detail="Scene not found in this project.")
    if payload.target_duration_ms is not None and (payload.sequence_type != "production" or payload.scene_id is None):
        raise HTTPException(status_code=422, detail="Target duration is only available for scene-scoped production edits.")
    _editor(db, project_id, user.id, write=True)
    sequence = EditSequence(
        project_id=project_id, name=payload.name, sequence_type=payload.sequence_type,
        scene_id=payload.scene_id, target_duration_ms=payload.target_duration_ms,
        created_by_user_id=user.id,
    )
    db.add(sequence)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="An edit sequence with that name already exists.")
    db.refresh(sequence)
    return _read_sequence(db, sequence)


@router.get("/api/projects/{project_id}/edit-sequences", response_model=list[EditSequenceRead])
def list_sequences(project_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id)
    rows = db.scalars(select(EditSequence).where(
        EditSequence.project_id == project_id,
    ).order_by(EditSequence.updated_at.desc())).all()
    return [_read_sequence(db, row) for row in rows]


@router.get("/api/projects/{project_id}/edit-sequences/{sequence_id}", response_model=EditSequenceRead)
def get_sequence(project_id: uuid.UUID, sequence_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id)
    return _read_sequence(db, _sequence(db, project_id, sequence_id))


@router.post("/api/projects/{project_id}/edit-sequences/{sequence_id}/items", response_model=EditSequenceRead, status_code=status.HTTP_201_CREATED)
def add_item(project_id: uuid.UUID, sequence_id: uuid.UUID, payload: EditSequenceItemCreate,
             db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft sequences can be edited.")
    if sequence.sequence_type != "final_cut" and payload.transition not in ("cut", "fade", "dissolve"):
        raise HTTPException(status_code=422, detail="Advanced transitions are available only in Final Cut sequences.")
    if sum(bool(value) for value in (payload.take_id, payload.ai_production_job_id, payload.production_video_asset_id, payload.scene_rendered_asset_id)) != 1:
        raise HTTPException(status_code=422, detail="A clip must reference exactly one selected take or rendered video source.")
    if sequence.sequence_type == "final_cut" and payload.scene_rendered_asset_id is None:
        raise HTTPException(status_code=422, detail="Final Cut sequences accept completed scene masters only.")
    if sequence.sequence_type != "final_cut" and payload.scene_rendered_asset_id is not None:
        raise HTTPException(status_code=422, detail="Completed scene masters can only be added to Final Cut sequences.")
    take = None
    ai_job = None
    video_asset = None
    scene_rendered_asset = None
    scene_id = None
    source_duration_ms = None
    if payload.take_id:
        take = db.scalar(select(PerformanceTake).join(
            SceneRun, SceneRun.id == PerformanceTake.scene_run_id,
        ).where(PerformanceTake.id == payload.take_id, SceneRun.project_id == project_id))
        if take is None or take.status != "selected":
            raise HTTPException(status_code=422, detail="A clip must reference a selected take from this project.")
        source_duration_ms = take.duration_ms
        run = db.get(SceneRun, take.scene_run_id)
        scene_id = run.scene_id if run else None
        if sequence.scene_id is not None and scene_id != sequence.scene_id:
            raise HTTPException(status_code=422, detail="Scene edit sequences can only contain recordings from their own scene.")
    elif payload.ai_production_job_id:
        ai_job = db.scalar(select(AIProductionJob).where(
            AIProductionJob.id == payload.ai_production_job_id,
            AIProductionJob.project_id == project_id,
        ))
        if ai_job is None or ai_job.status != "approved" or not ai_job.output_storage_key:
            raise HTTPException(status_code=422, detail="Only approved AI-generated footage from this project can be added.")
        source_duration_ms = ai_job.output_duration_ms
        package = db.get(AIProductionShotPackage, ai_job.package_id)
        manifest = package.manifest_json if package else {}
        scene_value = (manifest.get("scene") or {}).get("id") if isinstance(manifest, dict) else None
        try:
            scene_id = uuid.UUID(str(scene_value)) if scene_value else None
        except ValueError:
            scene_id = None
        if sequence.scene_id is not None and scene_id != sequence.scene_id:
            raise HTTPException(status_code=422, detail="Scene edit sequences can only contain AI footage from their own scene.")
    elif payload.production_video_asset_id:
        video_asset = db.scalar(select(ProductionVideoAsset).where(
            ProductionVideoAsset.id == payload.production_video_asset_id,
            ProductionVideoAsset.project_id == project_id,
            ProductionVideoAsset.status == "active",
        ))
        if video_asset is None:
            raise HTTPException(status_code=422, detail="Only active rendered video assets from this project can be added.")
        source_sequence = db.get(EditSequence, video_asset.sequence_id)
        if source_sequence is None or source_sequence.sequence_type == "final_cut":
            raise HTTPException(status_code=422, detail="A Final Cut master cannot be re-imported as a scene source.")
        source_duration_ms = video_asset.duration_ms
        if sequence.scene_id is not None:
            raise HTTPException(status_code=422, detail="A scene edit must use source recordings or generated footage from that scene, not a project-level video asset.")
    else:
        scene_rendered_asset = db.scalar(select(SceneRenderedAsset).where(
            SceneRenderedAsset.id == payload.scene_rendered_asset_id,
            SceneRenderedAsset.project_id == project_id,
        ))
        if scene_rendered_asset is None:
            raise HTTPException(status_code=422, detail="Only completed scene masters from this project can be added to Final Cut.")
        render_job = db.get(SceneRenderJob, scene_rendered_asset.render_job_id)
        source_manifest = db.get(SceneRenderManifest, scene_rendered_asset.manifest_id)
        if render_job is None or render_job.status != "completed" or source_manifest is None or source_manifest.project_id != project_id:
            raise HTTPException(status_code=422, detail="Final Cut sources must be completed scene renders with a valid project manifest.")
        scene_id = scene_rendered_asset.scene_id
        source_duration_ms = scene_rendered_asset.duration_ms
    if source_duration_ms is None or payload.in_ms >= payload.out_ms or payload.out_ms > source_duration_ms:
        raise HTTPException(status_code=422, detail="Clip source in/out points must be within the source video duration.")
    order = (db.scalar(select(func.max(EditSequenceItem.item_order)).where(EditSequenceItem.sequence_id == sequence.id)) or 0) + 1
    db.add(EditSequenceItem(
        sequence_id=sequence.id, take_id=take.id if take else None, ai_production_job_id=ai_job.id if ai_job else None, production_video_asset_id=video_asset.id if video_asset else None, scene_rendered_asset_id=scene_rendered_asset.id if scene_rendered_asset else None, scene_id=scene_id,
        item_order=order, in_ms=payload.in_ms, out_ms=payload.out_ms,
        transition=payload.transition, title_overlay=payload.title_overlay,
        effects=payload.effects, audio_cue=payload.audio_cue,
    ))
    sequence.revision_number += 1
    db.commit(); db.refresh(sequence)
    return _read_sequence(db, sequence)


@router.patch("/api/projects/{project_id}/edit-sequences/{sequence_id}/items/{item_id}", response_model=EditSequenceRead)
def update_item(project_id: uuid.UUID, sequence_id: uuid.UUID, item_id: uuid.UUID,
                payload: EditSequenceItemUpdate, db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft sequences can be edited.")
    item = db.scalar(select(EditSequenceItem).where(
        EditSequenceItem.id == item_id, EditSequenceItem.sequence_id == sequence.id,
    ))
    if item is None:
        raise HTTPException(status_code=404, detail="Edit clip not found.")
    values = payload.model_dump(exclude_unset=True)
    if sequence.sequence_type != "final_cut" and values.get("transition", item.transition) not in ("cut", "fade", "dissolve"):
        raise HTTPException(status_code=422, detail="Advanced transitions are available only in Final Cut sequences.")
    in_ms, out_ms = values.get("in_ms", item.in_ms), values.get("out_ms", item.out_ms)
    if item.take_id:
        take = db.get(PerformanceTake, item.take_id)
        source_duration_ms = take.duration_ms if take else None
        if take is None or take.status != "selected":
            raise HTTPException(status_code=409, detail="The selected source take is no longer available.")
    elif item.ai_production_job_id:
        ai_job = db.get(AIProductionJob, item.ai_production_job_id)
        source_duration_ms = ai_job.output_duration_ms if ai_job and ai_job.status == "approved" else None
        if ai_job is None or not ai_job.output_storage_key:
            raise HTTPException(status_code=409, detail="The approved AI video source is no longer available.")
    elif item.scene_rendered_asset_id:
        scene_asset = db.scalar(select(SceneRenderedAsset).where(
            SceneRenderedAsset.id == item.scene_rendered_asset_id,
            SceneRenderedAsset.project_id == project_id,
        ))
        render_job = db.get(SceneRenderJob, scene_asset.render_job_id) if scene_asset else None
        source_manifest = db.get(SceneRenderManifest, scene_asset.manifest_id) if scene_asset else None
        source_duration_ms = scene_asset.duration_ms if scene_asset and render_job and render_job.status == "completed" and source_manifest and source_manifest.project_id == project_id else None
        if source_duration_ms is None or sequence.sequence_type != "final_cut":
            raise HTTPException(status_code=409, detail="The completed scene master is no longer available as a Final Cut source.")
    else:
        video_asset = db.get(ProductionVideoAsset, item.production_video_asset_id) if item.production_video_asset_id else None
        source_duration_ms = video_asset.duration_ms if video_asset and video_asset.status == "active" and video_asset.project_id == project_id else None
        source_sequence = db.get(EditSequence, video_asset.sequence_id) if video_asset else None
        if source_duration_ms is None or source_sequence is None or source_sequence.sequence_type == "final_cut":
            raise HTTPException(status_code=409, detail="The rendered video asset is no longer available as a scene source.")
    if source_duration_ms is None or in_ms >= out_ms or out_ms > source_duration_ms:
        raise HTTPException(status_code=422, detail="Clip source in/out points must be within the source duration.")
    for key, value in values.items():
        if value is not None:
            setattr(item, key, value)
    sequence.revision_number += 1
    db.commit(); db.refresh(sequence)
    return _read_sequence(db, sequence)


@router.delete("/api/projects/{project_id}/edit-sequences/{sequence_id}/items/{item_id}", response_model=EditSequenceRead)
def delete_item(project_id: uuid.UUID, sequence_id: uuid.UUID, item_id: uuid.UUID,
                db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft sequences can be edited.")
    item = db.scalar(select(EditSequenceItem).where(
        EditSequenceItem.id == item_id, EditSequenceItem.sequence_id == sequence.id,
    ))
    if item is None:
        raise HTTPException(status_code=404, detail="Edit clip not found.")
    db.delete(item); db.flush()
    remaining = db.scalars(select(EditSequenceItem).where(
        EditSequenceItem.sequence_id == sequence.id,
    ).order_by(EditSequenceItem.item_order)).all()
    for index, row in enumerate(remaining, start=1):
        row.item_order = index
    sequence.revision_number += 1
    db.commit(); db.refresh(sequence)
    return _read_sequence(db, sequence)


@router.put("/api/projects/{project_id}/edit-sequences/{sequence_id}/reorder", response_model=EditSequenceRead)
def reorder_items(project_id: uuid.UUID, sequence_id: uuid.UUID, payload: EditSequenceReorder,
                  db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft sequences can be edited.")
    rows = db.scalars(select(EditSequenceItem).where(
        EditSequenceItem.sequence_id == sequence.id,
    ).with_for_update()).all()
    by_id = {row.id: row for row in rows}
    if len(payload.item_ids) != len(rows) or set(payload.item_ids) != set(by_id):
        raise HTTPException(status_code=422, detail="Reorder must include every clip exactly once.")
    offset = len(rows) + max((row.item_order for row in rows), default=0) + 1
    for row in rows:
        row.item_order += offset
    db.flush()
    for index, item_id in enumerate(payload.item_ids, start=1):
        by_id[item_id].item_order = index
    sequence.revision_number += 1
    db.commit(); db.refresh(sequence)
    return _read_sequence(db, sequence)


@router.post(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/subtitles/import",
    response_model=list[SubtitleCueRead],
    status_code=status.HTTP_201_CREATED,
)
def import_subtitle_cues(
    project_id: uuid.UUID, sequence_id: uuid.UUID, payload: list[SubtitleCueCreate],
    db: DbSession, user: CurrentUser,
):
    _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft sequences can be edited.")
    if not payload or len(payload) > 10000:
        raise HTTPException(status_code=422, detail="Import between 1 and 10,000 subtitle cues.")
    if any(cue.end_ms <= cue.start_ms or not cue.text.strip() for cue in payload):
        raise HTTPException(status_code=422, detail="Every subtitle needs text and an end time after its start time.")
    next_order = (db.scalar(select(func.max(SubtitleCue.cue_order)).where(
        SubtitleCue.sequence_id == sequence.id,
    )) or 0) + 1
    rows = [
        SubtitleCue(
            sequence_id=sequence.id, cue_order=next_order + index,
            start_ms=cue.start_ms, end_ms=cue.end_ms,
            speaker=cue.speaker, text=cue.text,
            created_by_user_id=user.id,
        )
        for index, cue in enumerate(payload)
    ]
    db.add_all(rows)
    sequence.revision_number += 1
    db.commit()
    for row in rows:
        db.refresh(row)
    return [SubtitleCueRead.model_validate(row, from_attributes=True) for row in rows]


@router.get(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/subtitles",
    response_model=list[SubtitleCueRead],
)
def list_subtitle_cues(project_id: uuid.UUID, sequence_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id)
    sequence = _sequence(db, project_id, sequence_id)
    rows = db.scalars(select(SubtitleCue).where(
        SubtitleCue.sequence_id == sequence.id,
    ).order_by(SubtitleCue.start_ms, SubtitleCue.cue_order)).all()
    return [SubtitleCueRead.model_validate(row, from_attributes=True) for row in rows]


@router.post(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/subtitles",
    response_model=SubtitleCueRead,
    status_code=status.HTTP_201_CREATED,
)
def create_subtitle_cue(
    project_id: uuid.UUID, sequence_id: uuid.UUID, payload: SubtitleCueCreate,
    db: DbSession, user: CurrentUser,
):
    _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft sequences can be edited.")
    if payload.end_ms <= payload.start_ms or not payload.text.strip():
        raise HTTPException(status_code=422, detail="Subtitle text is required and end time must be after start time.")
    cue_order = (db.scalar(select(func.max(SubtitleCue.cue_order)).where(
        SubtitleCue.sequence_id == sequence.id,
    )) or 0) + 1
    cue = SubtitleCue(
        sequence_id=sequence.id, cue_order=cue_order,
        start_ms=payload.start_ms, end_ms=payload.end_ms,
        speaker=payload.speaker, text=payload.text,
        created_by_user_id=user.id,
    )
    db.add(cue)
    sequence.revision_number += 1
    db.commit(); db.refresh(cue)
    return SubtitleCueRead.model_validate(cue, from_attributes=True)


@router.patch(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/subtitles/{cue_id}",
    response_model=SubtitleCueRead,
)
def update_subtitle_cue(
    project_id: uuid.UUID, sequence_id: uuid.UUID, cue_id: uuid.UUID,
    payload: SubtitleCueUpdate, db: DbSession, user: CurrentUser,
):
    _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft sequences can be edited.")
    cue = db.scalar(select(SubtitleCue).where(
        SubtitleCue.id == cue_id, SubtitleCue.sequence_id == sequence.id,
    ))
    if cue is None:
        raise HTTPException(status_code=404, detail="Subtitle cue not found.")
    values = payload.model_dump(exclude_unset=True)
    start_ms = values.get("start_ms", cue.start_ms)
    end_ms = values.get("end_ms", cue.end_ms)
    if end_ms <= start_ms or ("text" in values and not values["text"]):
        raise HTTPException(status_code=422, detail="Subtitle text is required and end time must be after start time.")
    for key, value in values.items():
        if value is not None:
            setattr(cue, key, value)
    sequence.revision_number += 1
    db.commit(); db.refresh(cue)
    return SubtitleCueRead.model_validate(cue, from_attributes=True)


@router.delete(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/subtitles/{cue_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_subtitle_cue(
    project_id: uuid.UUID, sequence_id: uuid.UUID, cue_id: uuid.UUID,
    db: DbSession, user: CurrentUser,
):
    _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    if sequence.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft sequences can be edited.")
    cue = db.scalar(select(SubtitleCue).where(
        SubtitleCue.id == cue_id, SubtitleCue.sequence_id == sequence.id,
    ))
    if cue is None:
        raise HTTPException(status_code=404, detail="Subtitle cue not found.")
    db.delete(cue)
    sequence.revision_number += 1
    db.commit()
    return None


@router.post("/api/projects/{project_id}/edit-sequences/{sequence_id}/export", response_model=EditExportRead, status_code=status.HTTP_201_CREATED)
def export_sequence(project_id: uuid.UUID, sequence_id: uuid.UUID, db: DbSession, user: CurrentUser):
    project = _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    items = db.scalars(select(EditSequenceItem).where(
        EditSequenceItem.sequence_id == sequence.id,
    ).order_by(EditSequenceItem.item_order)).all()
    if not items:
        detail = "Add at least one completed scene master before exporting Final Cut." if sequence.sequence_type == "final_cut" else "Add at least one selected take or approved AI-generated shot before exporting."
        raise HTTPException(status_code=409, detail=detail)
    cursor = 0
    clips = []
    for item in items:
        duration = item.out_ms - item.in_ms
        if sequence.sequence_type == "final_cut" and item.scene_rendered_asset_id is None:
            raise HTTPException(status_code=409, detail="Final Cut exports may contain completed scene masters only.")
        if item.scene_rendered_asset_id:
            asset = db.scalar(select(SceneRenderedAsset).where(
                SceneRenderedAsset.id == item.scene_rendered_asset_id,
                SceneRenderedAsset.project_id == project_id,
            ))
            render_job = db.get(SceneRenderJob, asset.render_job_id) if asset else None
            manifest = db.get(SceneRenderManifest, asset.manifest_id) if asset else None
            if asset is None or render_job is None or render_job.status != "completed" or manifest is None or manifest.project_id != project_id:
                raise HTTPException(status_code=409, detail="Every Final Cut clip must reference a completed scene master with a valid project manifest.")
            scene_snapshot = manifest.manifest_json.get("scene", {}) if isinstance(manifest.manifest_json, dict) else {}
            source = {
                "source_type": "completed_scene_master", "scene_rendered_asset_id": str(asset.id),
                "render_job_id": str(asset.render_job_id), "scene_id": str(asset.scene_id),
                "scene_title": scene_snapshot.get("title") or asset.metadata_json.get("scene_title") or "Scene",
                "filename": asset.original_filename, "content_type": asset.content_type,
                "sha256": asset.sha256,
                "download_url": f"/api/projects/{project_id}/rendered-scenes/{asset.id}/download",
                "source_duration_ms": asset.duration_ms, "width": asset.width, "height": asset.height,
            }
        elif item.take_id:
            take = db.get(PerformanceTake, item.take_id)
            run = db.get(SceneRun, take.scene_run_id) if take else None
            scene = db.get(StoryboardScene, item.scene_id) if item.scene_id else None
            if take is None or take.status != "selected" or run is None:
                raise HTTPException(status_code=409, detail="Every performance clip must reference a valid selected take.")
            source = {
                "source_type": "performance_take", "scene_id": str(scene.id) if scene else None,
                "scene_title": scene.title if scene else "Scene", "scene_run_id": str(run.id),
                "take_id": str(take.id), "take_number": take.take_number, "take_title": take.title,
            }
        elif item.ai_production_job_id:
            ai_job = db.get(AIProductionJob, item.ai_production_job_id)
            if ai_job is None or ai_job.project_id != project_id or ai_job.status != "approved" or not ai_job.output_storage_key:
                raise HTTPException(status_code=409, detail="Every generated-video clip must reference an approved output in this project.")
            package = db.get(AIProductionShotPackage, ai_job.package_id)
            manifest_data = package.manifest_json if package else {}
            shot = manifest_data.get("shot", {}) if isinstance(manifest_data, dict) else {}
            source_run = db.get(SceneRun, package.scene_run_id) if package else None
            source = {
                "source_type": "ai_generated_video", "ai_production_job_id": str(ai_job.id),
                "shot_package_id": str(ai_job.package_id), "shot_key": shot.get("key"),
                "scene_run_id": str(source_run.id) if source_run else None,
                "scene_id": str(source_run.scene_id) if source_run else None,
                "provider_name": ai_job.provider_name, "model_name": ai_job.model_name,
                "filename": ai_job.output_filename, "content_type": ai_job.output_content_type,
                "sha256": ai_job.output_sha256, "storage_key": ai_job.output_storage_key,
                "download_url": f"/api/projects/{project_id}/ai-production/jobs/{ai_job.id}/output",
                "source_duration_ms": ai_job.output_duration_ms,
            }
        else:
            video_asset = db.get(ProductionVideoAsset, item.production_video_asset_id) if item.production_video_asset_id else None
            if video_asset is None or video_asset.project_id != project_id or video_asset.status != "active":
                raise HTTPException(status_code=409, detail="Every rendered-scene clip must reference an active video asset in this project.")
            source = {
                "source_type": "rendered_scene_video", "production_video_asset_id": str(video_asset.id),
                "source_sequence_id": str(video_asset.sequence_id),
                "source_sequence_revision": video_asset.sequence_revision,
                "filename": video_asset.original_filename, "title": video_asset.title,
                "content_type": video_asset.content_type, "sha256": video_asset.sha256,
                "download_url": f"/api/projects/{project_id}/production/videos/{video_asset.id}/download",
                "source_duration_ms": video_asset.duration_ms,
                "width": video_asset.width, "height": video_asset.height,
            }
        clips.append({
            "order": item.item_order, **source,
            "source_in_ms": item.in_ms, "source_out_ms": item.out_ms,
            "timeline_start_ms": cursor, "timeline_end_ms": cursor + duration,
            "duration_ms": duration, "transition": item.transition,
            "title_overlay": item.title_overlay, "effects": item.effects, "audio_cue": item.audio_cue,
        })
        cursor += duration
    audio_tracks = []
    audio_duration_ms = 0
    track_rows = db.scalars(
        select(AudioTrack).where(AudioTrack.sequence_id == sequence.id)
        .order_by(AudioTrack.track_order, AudioTrack.created_at)
    ).all()
    for track in track_rows:
        audio_clips = []
        clip_rows = db.execute(
            select(AudioClip, ProductionMediaAsset)
            .join(ProductionMediaAsset, ProductionMediaAsset.id == AudioClip.media_asset_id)
            .where(AudioClip.track_id == track.id)
            .order_by(AudioClip.clip_order, AudioClip.timeline_start_ms)
        ).all()
        for audio_clip, asset in clip_rows:
            if asset.project_id != project_id:
                raise HTTPException(status_code=409, detail="An audio clip references media outside this project.")
            clip_duration = audio_clip.source_out_ms - audio_clip.source_in_ms
            timeline_end = audio_clip.timeline_start_ms + clip_duration
            audio_duration_ms = max(audio_duration_ms, timeline_end)
            audio_clips.append({
                "id": str(audio_clip.id), "media_asset_id": str(asset.id),
                "title": asset.title, "filename": asset.original_filename,
                "content_type": asset.content_type, "sha256": asset.sha256, "storage_key": asset.storage_key,
                "download_url": f"/api/projects/{project_id}/production/media/{asset.id}/download",
                "asset_duration_ms": asset.duration_ms,
                "source_in_ms": audio_clip.source_in_ms, "source_out_ms": audio_clip.source_out_ms,
                "timeline_start_ms": audio_clip.timeline_start_ms, "timeline_end_ms": timeline_end,
                "duration_ms": clip_duration, "gain": audio_clip.gain,
                "fade_in_ms": audio_clip.fade_in_ms, "fade_out_ms": audio_clip.fade_out_ms,
                "clip_order": audio_clip.clip_order,
            })
        audio_tracks.append({
            "id": str(track.id), "name": track.name, "role": track.role,
            "track_order": track.track_order, "gain": track.gain, "pan": track.pan,
            "muted": track.muted, "solo": track.solo,
            "gain_automation": track.gain_automation or [], "ducking": track.ducking,
            "clips": audio_clips,
        })
    subtitle_rows = db.scalars(select(SubtitleCue).where(
        SubtitleCue.sequence_id == sequence.id,
    ).order_by(SubtitleCue.start_ms, SubtitleCue.cue_order)).all()
    subtitles = [
        {"start_ms": row.start_ms, "end_ms": row.end_ms, "speaker": row.speaker, "text": row.text}
        for row in subtitle_rows
    ]
    number = (db.scalar(select(func.max(EditExport.export_number)).where(EditExport.sequence_id == sequence.id)) or 0) + 1
    manifest = {
         "format": "storyforge-edit-decision-list", "format_version": 5,
        "sequence_type": sequence.sequence_type,
        "project": {"id": str(project.id), "title": project.title, "format": project.format, "category": project.category},
        "sequence": {"id": str(sequence.id), "name": sequence.name, "revision": sequence.revision_number},
        "timebase": {"unit": "milliseconds", "frame_rate": None},
        "duration_ms": max(cursor, audio_duration_ms), "video_duration_ms": cursor,
        "audio_duration_ms": audio_duration_ms, "clips": clips, "audio_tracks": audio_tracks, "subtitles": subtitles,
        "audio_mix": {"sample_peak_normalization": False, "rendered": False, "note": "Audio sources and mix automation are referenced by this EDL; a final mixed audio file is not rendered."},
        "rendering": {"status": "manifest_only", "note": "This is an immutable edit decision list, not a rendered video file."},
        "exported_at": datetime.now(timezone.utc).isoformat(),
    }
    export = EditExport(
        sequence_id=sequence.id, export_number=number, sequence_revision=sequence.revision_number,
        manifest=manifest, created_by_user_id=user.id,
    )
    db.add(export)
    db.commit(); db.refresh(export)
    return EditExportRead.model_validate(export, from_attributes=True)


@router.post(
    "/api/projects/{project_id}/edit-sequences/{sequence_id}/scene-render-manifest",
    response_model=SceneRenderManifestRead,
    status_code=status.HTTP_201_CREATED,
)
def create_scene_render_manifest(
    project_id: uuid.UUID, sequence_id: uuid.UUID, db: DbSession, user: CurrentUser,
):
    _editor(db, project_id, user.id, write=True)
    sequence = _sequence(db, project_id, sequence_id)
    if sequence.sequence_type != "production" or sequence.scene_id is None:
        raise HTTPException(status_code=409, detail="A scene render manifest requires a scene-scoped production edit sequence.")

    # Exporting first freezes the exact EDL revision. Later timeline edits cannot mutate it.
    exported = export_sequence(project_id, sequence_id, db, user)
    scene = db.get(StoryboardScene, sequence.scene_id)
    if scene is None:
        raise HTTPException(status_code=409, detail="The storyboard scene no longer exists.")
    storyboard = db.get(Storyboard, scene.storyboard_id)
    if storyboard is None:
        raise HTTPException(status_code=409, detail="The storyboard for this scene no longer exists.")

    edl = exported.manifest

    # Freeze shot-to-shot continuity provenance into the immutable scene manifest.
    # This is a review/render reference chain; it never mutates the approved source clips.
    previous_ai_shot = None
    ai_shot_count = 0
    for clip in edl.get("clips", []):
        if clip.get("source_type") != "ai_generated_video":
            previous_ai_shot = None
            continue
        ai_shot_count += 1
        clip["assembly_order"] = ai_shot_count
        clip["continuity"] = {
            "policy": "Preserve the previous approved shot's character, wardrobe, props, lighting and environment continuity.",
            "previous_approved_shot": previous_ai_shot,
        }
        previous_ai_shot = {
            "ai_production_job_id": clip.get("ai_production_job_id"),
            "shot_package_id": clip.get("shot_package_id"),
            "shot_key": clip.get("shot_key"),
            "sha256": clip.get("sha256"),
            "download_url": clip.get("download_url"),
            "source_duration_ms": clip.get("source_duration_ms"),
        }
    run_ids = sorted({
        clip["scene_run_id"] for clip in edl.get("clips", [])
        if clip.get("scene_run_id")
    })
    filming_sessions = []
    for run_id in run_ids:
        run = db.get(SceneRun, uuid.UUID(run_id))
        if run is None or run.project_id != project_id or run.scene_id != scene.id:
            raise HTTPException(status_code=409, detail="A scene edit references a filming session outside its scene.")
        cast = db.scalars(
            select(CastMemberInstance).where(CastMemberInstance.scene_run_id == run.id)
            .order_by(CastMemberInstance.character_name_snapshot)
        ).all()
        filming_sessions.append({
            "scene_run_id": str(run.id),
            "narrative_version_id": str(run.narrative_version_id),
            "authority_epoch": run.authority_epoch,
            "cast_snapshot": [{
                "cast_member_instance_id": str(member.id),
                "character_id": str(member.character_id),
                "character_name": member.character_name_snapshot,
                "actor_id": str(member.actor_id),
                "actor_name": member.actor_name_snapshot,
                "role": member.role_label_snapshot,
                "controller_type": member.controller_type,
                "control_mode": member.control_mode,
                "control_settings": member.control_settings or {},
            } for member in cast],
        })
    manifest = {
        "format": "storyforge-scene-render-manifest",
        "format_version": 1,
        "project": {
            "id": str(project_id),
            "title": edl["project"]["title"],
        },
        "scene": {
            "id": str(scene.id),
            "title": scene.title,
            "summary": scene.summary,
            "requirements": scene.requirements,
            "location_id": str(scene.location_id) if scene.location_id else None,
            "episode_id": str(scene.episode_id) if scene.episode_id else None,
            "storyboard_id": str(storyboard.id),
            "narrative_version_id": str(storyboard.narrative_version_id),
        },
        "edit": {
            "sequence_id": str(sequence.id),
            "sequence_revision": exported.sequence_revision,
            "edit_export_id": str(exported.id),
            "target_duration_ms": sequence.target_duration_ms,
            "edited_duration_ms": edl["duration_ms"],
            "video_duration_ms": edl["video_duration_ms"],
            "audio_duration_ms": edl["audio_duration_ms"],
        },
        "filming_sessions": filming_sessions,
        "shot_assembly": {
            "schema": "storyforge.ai-scene-assembly",
            "schema_version": 1,
            "ai_shot_count": ai_shot_count,
            "order_source": "immutable edit sequence item_order",
            "continuity_source": "previous approved AI shot output SHA-256 and source reference",
        },
        "edl": edl,
        "provenance": {
            "created_by_user_id": str(user.id),
            "source_export_id": str(exported.id),
            "source_export_revision": exported.sequence_revision,
        },
    }
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    row = SceneRenderManifest(
        project_id=project_id, scene_id=scene.id, sequence_id=sequence.id,
        edit_export_id=exported.id, sequence_revision=exported.sequence_revision,
        manifest_json=manifest, manifest_sha256=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        duration_ms=edl["duration_ms"], target_duration_ms=sequence.target_duration_ms,
        created_by_user_id=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return SceneRenderManifestRead.model_validate(row, from_attributes=True)


@router.get(
    "/api/projects/{project_id}/scene-render-manifests/{manifest_id}",
    response_model=SceneRenderManifestRead,
)
def get_scene_render_manifest(
    project_id: uuid.UUID, manifest_id: uuid.UUID, db: DbSession, user: CurrentUser,
):
    _editor(db, project_id, user.id)
    row = db.scalar(select(SceneRenderManifest).where(
        SceneRenderManifest.id == manifest_id,
        SceneRenderManifest.project_id == project_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Scene render manifest not found.")
    return SceneRenderManifestRead.model_validate(row, from_attributes=True)



@router.get("/api/projects/{project_id}/edit-exports/{export_id}", response_model=EditExportRead)
def get_export(project_id: uuid.UUID, export_id: uuid.UUID, db: DbSession, user: CurrentUser):
    _editor(db, project_id, user.id)
    export = db.scalar(select(EditExport).join(
        EditSequence, EditSequence.id == EditExport.sequence_id,
    ).where(EditExport.id == export_id, EditSequence.project_id == project_id))
    if export is None:
        raise HTTPException(status_code=404, detail="Edit export not found.")
    return EditExportRead.model_validate(export, from_attributes=True)
