import uuid

from fastapi.testclient import TestClient

from app import video_render_worker
from app.database import SessionLocal
from app.main import app
from app.models import SceneRun, VideoRenderJob
from test_audio_pipeline import _production_sequence


client = TestClient(app)


def _locomotion_plan():
    return {
        "schema": "storyforge.locomotion-plan",
        "version": 1,
        "path": {
            "id": "handoff-path",
            "name": "Handoff path",
            "coordinateSpace": "environment-local-meters",
            "points": [{"x": 0, "z": 0}, {"x": 3, "z": 1}],
        },
        "profiles": [{
            "id": "walk",
            "name": "Walk",
            "gait": "walk",
            "animationClipId": "character:animation:1",
            "travelSpeedMps": 1.25,
            "playbackRate": 1,
            "strideScale": 1,
            "style": "natural",
        }],
        "initialProfileId": "walk",
        "events": [],
    }


def test_queued_3d_worker_passes_immutable_locomotion_snapshot_to_renderer(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    project_id, sequence = _production_sequence("Queued locomotion render handoff")
    plan = _locomotion_plan()
    with SessionLocal() as db:
        run = db.query(SceneRun).filter_by(project_id=uuid.UUID(project_id)).one()
        run.locomotion_plan_snapshot = plan
        run_id = str(run.id)
        db.commit()

    queued = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/scene-renders?renderer=3d"
    )
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["id"]

    with SessionLocal() as db:
        job = db.get(VideoRenderJob, job_id)
        assert job.render_source == "headless_3d"
        assert job.render_manifest["clips"][0]["scene_run_id"] == run_id
        assert job.render_manifest["clips"][0]["locomotion_plan_snapshot"] == plan
        snapshot = {
            "project_id": str(job.project_id),
            "sequence_id": str(job.sequence_id),
            "sequence_revision": job.sequence_revision,
            "title": job.title,
            "render_source": job.render_source,
            "render_manifest": job.render_manifest,
            "created_by_user_id": str(job.created_by_user_id),
        }

    received = {}

    def fake_headless_renderer(manifest, output_dir):
        output_dir.mkdir(parents=True, exist_ok=True)
        received["manifest"] = manifest
        received["plan"] = manifest["clips"][0]["locomotion_plan_snapshot"]
        return 3

    def fake_encode(_frames_dir, output_path, _fps, extension="jpg", audio_path=None):
        assert extension == "png"
        assert audio_path is None
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"test-mp4-output")

    monkeypatch.setattr(video_render_worker, "render_headless_3d_frames", fake_headless_renderer)
    monkeypatch.setattr(video_render_worker, "_render_scene_audio_mix", lambda *_args: None)
    monkeypatch.setattr(video_render_worker, "_run_frame_sequence", fake_encode)
    monkeypatch.setattr(
        video_render_worker, "_probe_video",
        lambda _path: {"duration_ms": 250, "width": 640, "height": 360},
    )

    # The worker must pass the queued immutable manifest, not reload the mutable scene run.
    with SessionLocal() as db:
        run = db.get(SceneRun, uuid.UUID(run_id))
        run.locomotion_plan_snapshot = {
            **plan,
            "path": {**plan["path"], "points": [{"x": 100, "z": 100}, {"x": 200, "z": 200}]},
        }
        db.commit()

    video_render_worker.process_job(uuid.UUID(job_id), snapshot)

    assert received["plan"] == plan
    with SessionLocal() as db:
        completed = db.get(VideoRenderJob, job_id)
        assert completed.status == "completed", completed.error_message
        assert completed.output_sha256
        assert completed.output_size_bytes == len(b"test-mp4-output")
        assert completed.render_manifest["clips"][0]["locomotion_plan_snapshot"] == plan
