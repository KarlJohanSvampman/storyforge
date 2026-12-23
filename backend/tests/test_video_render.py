import uuid
import json
import hashlib
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.models import EditExport, ProductionVideoAsset, SceneRenderJob, SceneRenderManifest, SceneRenderedAsset, SceneRun, VideoRenderJob
from app.video_render_worker import _captured_voice_audio_manifest, _probe_video, _render_scene_audio_mix, _render_final_cut_manifest, _run_ffmpeg, _run_frame_sequence, process_job
from app.video_quality_control import run_quality_control
from test_audio_pipeline import _production_sequence

client = TestClient(app)


def test_video_export_upload_queues_private_project_job(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    project_id, sequence = _production_sequence("Persistent video export")
    sequence = client.get(f"/api/projects/{project_id}/edit-sequences/{sequence['id']}").json()
    response = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/video-renders",
        data={
            "title": "Final cut",
            "sequence_revision": str(sequence["revision_number"]),
            "expected_duration_ms": "1400",
        },
        files={"file": ("final.webm", b"webm-test-data", "video/webm")},
    )
    assert response.status_code == 202, response.text
    job = response.json()
    assert job["status"] == "queued"
    assert job["input_size_bytes"] == len(b"webm-test-data")
    assert job["download_url"] is None
    incoming = tmp_path / "video-exports" / "incoming" / str(project_id) / f"{job['id']}.webm"
    assert incoming.read_bytes() == b"webm-test-data"

    listed = client.get(f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/video-renders")
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == job["id"]

    unavailable = client.get(f"/api/projects/{project_id}/video-renders/{job['id']}/download")
    assert unavailable.status_code == 409


def test_video_export_rejects_stale_revision_and_non_webm(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    project_id, sequence = _production_sequence("Stale video export")
    sequence = client.get(f"/api/projects/{project_id}/edit-sequences/{sequence['id']}").json()
    url = f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/video-renders"
    stale = client.post(
        url,
        data={"title": "Stale", "sequence_revision": "999", "expected_duration_ms": "1000"},
        files={"file": ("clip.webm", b"webm", "video/webm")},
    )
    assert stale.status_code == 409
    unsupported = client.post(
        url,
        data={
            "title": "Unsupported", "sequence_revision": str(sequence["revision_number"]),
            "expected_duration_ms": "1000",
        },
        files={"file": ("clip.mov", b"mov", "video/quicktime")},
    )
    assert unsupported.status_code == 415


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="FFmpeg tools unavailable")
def test_video_worker_transcodes_webm_to_h264_mp4(tmp_path):
    source = tmp_path / "source.webm"
    generated = subprocess.run(
        [
            shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=320x240:r=24:d=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:v", "libvpx-vp9", "-c:a", "libopus", "-shortest", str(source),
        ],
        capture_output=True, text=True, check=False,
    )
    assert generated.returncode == 0, generated.stderr
    output = tmp_path / "final.mp4"
    _run_ffmpeg(source, output)
    metadata = _probe_video(output)
    assert metadata["width"] == 320
    assert metadata["height"] == 240
    assert 900 <= metadata["duration_ms"] <= 1100
    probe = subprocess.run(
        [shutil.which("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,pix_fmt", "-of", "json", str(output)],
        capture_output=True, text=True, check=True,
    )
    stream = json.loads(probe.stdout)["streams"][0]
    assert stream["codec_name"] == "h264"
    assert stream["pix_fmt"] == "yuv420p"



@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="FFmpeg tools unavailable")
def test_video_render_worker_persists_mp4_asset_and_authenticated_download(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    source = tmp_path / "browser-capture.webm"
    generated = subprocess.run(
        [
            shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=320x240:r=24:d=1",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=1",
            "-c:v", "libvpx-vp9", "-c:a", "libopus", "-shortest", str(source),
        ],
        capture_output=True, text=True, check=False,
    )
    assert generated.returncode == 0, generated.stderr

    project_id, sequence = _production_sequence("Server MP4 delivery")
    with source.open("rb") as video_file:
        queued = client.post(
            f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/video-renders",
            data={
                "title": "Server rendered final",
                "sequence_revision": str(client.get(f"/api/projects/{project_id}/edit-sequences/{sequence['id']}").json()["revision_number"]),
                "expected_duration_ms": "1000",
            },
            files={"file": ("browser-capture.webm", video_file, "video/webm")},
        )
    assert queued.status_code == 202, queued.text
    job_data = queued.json()
    with SessionLocal() as db:
        job = db.get(VideoRenderJob, job_data["id"])
        snapshot = {
            "project_id": str(job.project_id), "sequence_id": str(job.sequence_id),
            "sequence_revision": job.sequence_revision, "title": job.title,
            "source_filename": job.source_filename, "input_storage_key": job.input_storage_key,
            "input_sha256": job.input_sha256, "created_by_user_id": str(job.created_by_user_id),
        }

    process_job(uuid.UUID(job_data["id"]), snapshot)

    jobs = client.get(f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/video-renders")
    assert jobs.status_code == 200
    completed = jobs.json()[0]
    assert completed["status"] == "completed", completed
    assert completed["output_sha256"]
    assert completed["output_size_bytes"] > 0
    assert completed["width"] == 320 and completed["height"] == 240
    assert completed["download_url"]

    downloaded = client.get(completed["download_url"])
    assert downloaded.status_code == 200
    assert downloaded.headers["content-type"].startswith("video/mp4")
    assert downloaded.content[4:8] == b"ftyp"

    assets = client.get(f"/api/projects/{project_id}/production/videos")
    assert assets.status_code == 200
    assert len(assets.json()) == 1
    assert assets.json()[0]["title"] == "Server rendered final"
    assert assets.json()[0]["sha256"] == completed["output_sha256"]
    source_preview = client.get(f"/api/projects/{project_id}/production/videos/{assets.json()[0]['id']}/preview")
    assert source_preview.status_code == 200
    assert source_preview.headers.get("content-disposition", "").startswith("inline")

    final_cut = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Rendered scenes final cut", "sequence_type": "final_cut"},
    )
    assert final_cut.status_code == 201, final_cut.text
    final_cut_id = final_cut.json()["id"]
    rejected_legacy_source = client.post(
        f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/items",
        json={"production_video_asset_id": assets.json()[0]["id"], "in_ms": 100, "out_ms": 900},
    )
    assert rejected_legacy_source.status_code == 422

    monkeypatch.setenv("STORYFORGE_RENDERED_SCENE_DIR", str(tmp_path))
    scene_master_path = tmp_path / "completed-scene-master.mp4"
    _run_ffmpeg(source, scene_master_path)
    with SessionLocal() as db:
        source_run = db.query(SceneRun).filter(SceneRun.project_id == uuid.UUID(project_id)).first()
        assert source_run is not None
        owner_id = uuid.UUID(sequence["created_by_user_id"])
        scene_export = EditExport(
            sequence_id=uuid.UUID(sequence["id"]), export_number=9001, sequence_revision=1,
            manifest={}, created_by_user_id=owner_id,
        )
        db.add(scene_export)
        db.flush()
        scene_manifest = SceneRenderManifest(
            project_id=uuid.UUID(project_id), scene_id=source_run.scene_id,
            sequence_id=uuid.UUID(sequence["id"]), edit_export_id=scene_export.id,
            sequence_revision=1, manifest_json={}, manifest_sha256="a" * 64,
            duration_ms=1000, target_duration_ms=None, created_by_user_id=owner_id,
        )
        db.add(scene_manifest)
        db.flush()
        render_job = SceneRenderJob(
            project_id=uuid.UUID(project_id), scene_id=source_run.scene_id,
            manifest_id=scene_manifest.id, status="completed", queue_position=1,
            submitted_by_user_id=owner_id, progress=100,
        )
        db.add(render_job)
        db.flush()
        scene_master = SceneRenderedAsset(
            project_id=uuid.UUID(project_id), scene_id=source_run.scene_id,
            render_job_id=render_job.id, manifest_id=scene_manifest.id,
            original_filename="Completed scene master.mp4", content_type="video/mp4",
            size_bytes=scene_master_path.stat().st_size,
            sha256=hashlib.sha256(scene_master_path.read_bytes()).hexdigest(),
            storage_key=scene_master_path.name, duration_ms=1000, width=320, height=240,
            metadata_json={"scene_title": "Completed scene master"},
        )
        db.add(scene_master)
        db.commit()
        scene_master_id = str(scene_master.id)

    add_rendered_scene = client.post(
        f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/items",
        json={"scene_rendered_asset_id": scene_master_id, "in_ms": 100, "out_ms": 900, "transition": "wipeleft"},
    )
    assert add_rendered_scene.status_code == 201, add_rendered_scene.text
    rendered_clip = add_rendered_scene.json()["items"][0]
    assert rendered_clip["scene_rendered_asset_id"] == scene_master_id
    assert rendered_clip["transition"] == "wipeleft"
    final_edl = client.post(f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/export")
    assert final_edl.status_code == 201, final_edl.text
    final_clip = final_edl.json()["manifest"]["clips"][0]
    assert final_clip["source_type"] == "completed_scene_master"
    assert final_clip["scene_rendered_asset_id"] == scene_master_id
    assert final_clip["source_in_ms"] == 100 and final_clip["source_out_ms"] == 900

    subtitle_response = client.post(
        f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/subtitles",
        json={"start_ms": 100, "end_ms": 700, "speaker": "Mara", "text": "We should get moving."},
    )
    assert subtitle_response.status_code == 201, subtitle_response.text
    subtitle_id = subtitle_response.json()["id"]
    subtitle_list = client.get(f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/subtitles")
    assert subtitle_list.status_code == 200
    assert subtitle_list.json()[0]["text"] == "We should get moving."
    subtitle_update = client.patch(
        f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/subtitles/{subtitle_id}",
        json={"end_ms": 800},
    )
    assert subtitle_update.status_code == 200
    assert subtitle_update.json()["end_ms"] == 800
    subtitle_import = client.post(
        f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/subtitles/import",
        json=[
            {"start_ms": 900, "end_ms": 1400, "speaker": "", "text": "The doors are closing."},
            {"start_ms": 1500, "end_ms": 2100, "speaker": "Mara", "text": "Then let's go."},
        ],
    )
    assert subtitle_import.status_code == 201, subtitle_import.text
    assert len(subtitle_import.json()) == 2
    final_edl_with_subtitles = client.post(f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/export")
    assert final_edl_with_subtitles.status_code == 201
    assert len(final_edl_with_subtitles.json()["manifest"]["subtitles"]) == 3

    title_card_url = f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/title-cards"
    title_card = client.post(title_card_url, json={
        "start_ms": 0, "end_ms": 700, "kind": "opening",
        "title": "The Story Begins", "subtitle": "A StoryForge Film",
        "style": "cinematic", "background_color": "#101820", "text_color": "#f0e6d2",
        "subtitle_color": "#c8d8e8", "font_family": "serif", "font_weight": "bold",
        "title_font_size": 76, "subtitle_font_size": 28, "alignment": "left",
        "vertical_position": "top",
    })
    assert title_card.status_code == 201, title_card.text
    card_id = title_card.json()["id"]
    invalid_card = client.post(title_card_url, json={
        "start_ms": 500, "end_ms": 400, "title": "Invalid timing",
    })
    assert invalid_card.status_code == 422
    card_update = client.patch(f"{title_card_url}/{card_id}", json={"subtitle": "An independent production"})
    assert card_update.status_code == 200
    assert card_update.json()["subtitle"] == "An independent production"
    assert card_update.json()["font_family"] == "serif"
    assert card_update.json()["title_font_size"] == 76
    invalid_font = client.patch(f"{title_card_url}/{card_id}", json={"font_family": "system"})
    assert invalid_font.status_code == 422
    cards = client.get(title_card_url)
    assert cards.status_code == 200 and len(cards.json()) == 1

    final_render = client.post(
        f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/final-cut-renders",
        json={
            "resolution": "720p", "frame_rate": 30, "subtitle_font_size": 42,
            "subtitle_position": "top", "subtitle_box_opacity": 0.55,
            "subtitle_text_color": "#ffeecc", "subtitle_font_family": "mono",
            "subtitle_font_weight": "bold", "subtitle_alignment": "left",
            "subtitle_outline_width": 4, "delivery_profile": "archive",
        },
    )
    assert final_render.status_code == 202, final_render.text
    final_job_data = final_render.json()
    assert final_job_data["render_source"] == "final_cut"
    with SessionLocal() as db:
        final_job = db.get(VideoRenderJob, final_job_data["id"])
        assert final_job.render_manifest["width"] == 1280
        assert final_job.render_manifest["height"] == 720
        assert final_job.render_manifest["fps"] == 30
        assert final_job.render_manifest["delivery_profile"] == "archive"
        assert final_job.render_manifest["title_cards"][0]["title"] == "The Story Begins"
        assert final_job.render_manifest["title_cards"][0]["subtitle"] == "An independent production"
        assert final_job.render_manifest["title_cards"][0]["font_family"] == "serif"
        assert final_job.render_manifest["title_cards"][0]["font_weight"] == "bold"
        assert final_job.render_manifest["title_cards"][0]["title_font_size"] == 76
        assert final_job.render_manifest["title_cards"][0]["alignment"] == "left"
        assert final_job.render_manifest["subtitle_style"] == {
            "font_size": 42, "position": "top", "box_opacity": 0.55, "text_color": "#ffeecc",
            "font_family": "mono", "font_weight": "bold", "alignment": "left", "outline_width": 4,
        }
        assert final_job.render_manifest["subtitles"][0]["text"] == "We should get moving."
        assert final_job.render_manifest["subtitles"][0]["end_ms"] == 800
        assert len(final_job.render_manifest["subtitles"]) == 3
        assert final_job.render_manifest["subtitles"][1]["text"] == "The doors are closing."
        final_snapshot = {
            "project_id": str(final_job.project_id), "sequence_id": str(final_job.sequence_id),
            "sequence_revision": final_job.sequence_revision, "title": final_job.title,
            "source_filename": final_job.source_filename, "render_source": final_job.render_source,
            "render_manifest": final_job.render_manifest, "input_storage_key": final_job.input_storage_key,
            "input_sha256": final_job.input_sha256, "created_by_user_id": str(final_job.created_by_user_id),
        }
    process_job(uuid.UUID(final_job_data["id"]), final_snapshot)
    finished = client.get(f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/video-renders")
    completed_final = next(row for row in finished.json() if row["id"] == final_job_data["id"])
    assert completed_final["status"] == "completed", completed_final
    assert completed_final["duration_ms"] is not None
    final_download = client.get(completed_final["download_url"])
    assert final_download.status_code == 200
    assert final_download.content[4:8] == b"ftyp"
    preview = client.get(completed_final["preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("video/mp4")
    assert preview.headers.get("content-disposition", "").startswith("inline")
    quality = client.get(f"/api/projects/{project_id}/video-renders/{final_job_data['id']}/quality-control")
    assert quality.status_code == 200, quality.text
    quality_report = quality.json()
    assert quality_report["status"] in ("passed", "review", "failed")
    quality_checks = {item["key"]: item for item in quality_report["checks"]}
    assert quality_checks["integrity"]["status"] == "pass"
    assert quality_checks["resolution"]["status"] == "pass"
    assert quality_checks["frame_rate"]["status"] == "pass"
    assert quality_checks["source_media"]["status"] == "pass"
    with SessionLocal() as db:
        final_master_asset = db.query(ProductionVideoAsset).filter_by(render_job_id=final_job_data["id"]).one()
        final_master_asset_id = str(final_master_asset.id)
    source_library = client.get(f"/api/projects/{project_id}/ai-production/editorial-sources")
    assert source_library.status_code == 200
    assert all(row["id"] != final_master_asset_id for row in source_library.json())
    second_final_cut = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Second final cut", "sequence_type": "final_cut"},
    )
    assert second_final_cut.status_code == 201
    recursive_source = client.post(
        f"/api/projects/{project_id}/edit-sequences/{second_final_cut.json()['id']}/items",
        json={"production_video_asset_id": final_master_asset_id, "in_ms": 0, "out_ms": 500},
    )
    assert recursive_source.status_code == 422


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="FFmpeg tools unavailable")
def test_final_cut_renderer_composes_transitions_titles_effects_and_audio(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    sources = []
    for index, color in enumerate(("red", "blue")):
        source = tmp_path / f"clip-{index}.mp4"
        generated = subprocess.run(
            [
                shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", f"color=c={color}:s=320x240:r=24:d=1",
                "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
            ],
            capture_output=True, text=True, check=False,
        )
        assert generated.returncode == 0, generated.stderr
        sources.append(source)

    music = tmp_path / "music.wav"
    generated_audio = subprocess.run(
        [
            shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-ar", "48000", "-ac", "2", str(music),
        ],
        capture_output=True, text=True, check=False,
    )
    assert generated_audio.returncode == 0, generated_audio.stderr

    manifest = {
        "format": "storyforge-final-cut-render", "format_version": 1,
        "project_id": str(uuid.uuid4()), "sequence_id": str(uuid.uuid4()),
        "sequence_revision": 3, "title": "Final film test",
        "width": 320, "height": 240, "fps": 24, "duration_ms": 1800,
        "delivery_profile": "social",
        "clips": [
            {
                "storage_key": sources[0].name, "sha256": hashlib.sha256(sources[0].read_bytes()).hexdigest(),
                "title": "Red scene", "source_in_ms": 0, "source_out_ms": 1000,
                "duration_ms": 1000, "timeline_start_ms": 0, "transition": "cut",
                "transition_duration_ms": 0, "title_overlay": "Opening", "effects": {"brightness": 0.05, "gamma": 1.08, "temperature": 0.25, "tint": -0.1, "sharpen": 0.5, "vignette": True},
            },
            {
                "storage_key": sources[1].name, "sha256": hashlib.sha256(sources[1].read_bytes()).hexdigest(),
                "title": "Blue scene", "source_in_ms": 0, "source_out_ms": 1000,
                "duration_ms": 1000, "timeline_start_ms": 800, "transition": "wipeleft",
                "transition_duration_ms": 200, "title_overlay": "", "effects": {"grayscale": True},
            },
        ],
        "subtitles": [
            {"start_ms": 200, "end_ms": 1300, "speaker": "Test", "text": "A subtitle overlay"},
        ],
        "subtitle_style": {"font_size": 40, "position": "middle", "box_opacity": 0.6, "text_color": "#eeddcc", "font_family": "serif", "font_weight": "bold", "alignment": "right", "outline_width": 3},
        "title_cards": [
            {"start_ms": 0, "end_ms": 700, "kind": "opening", "title": "The Beginning",
             "subtitle": "A short film", "style": "cinematic",
             "background_color": "#101820", "text_color": "#f0e6d2",
             "subtitle_color": "#c8d8e8", "font_family": "serif", "font_weight": "bold",
             "title_font_size": 72, "subtitle_font_size": 26, "alignment": "left", "vertical_position": "top"},
            {"start_ms": 1300, "end_ms": 1750, "kind": "closing", "title": "Directed by",
             "subtitle": "StoryForge", "style": "credits",
             "background_color": "#08090d", "text_color": "#ffffff"},
        ],
        "audio_tracks": [
            {
                "name": "Music", "gain": 0.8, "pan": 0.0,
                "clips": [
                    {
                        "media_asset_id": str(uuid.uuid4()), "storage_key": music.name,
                        "sha256": hashlib.sha256(music.read_bytes()).hexdigest(), "filename": music.name,
                        "source_in_ms": 0, "source_out_ms": 1800, "timeline_start_ms": 0,
                        "gain": 0.5, "fade_in_ms": 100, "fade_out_ms": 100,
                    }
                ],
            }
        ],
    }
    output = tmp_path / "assembled-final.mp4"
    _render_final_cut_manifest(manifest, tmp_path / "work", output)
    metadata = _probe_video(output)
    assert metadata["width"] == 320 and metadata["height"] == 240
    assert 1700 <= metadata["duration_ms"] <= 1900
    audio_probe = subprocess.run(
        [shutil.which("ffprobe"), "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "json", str(output)],
        capture_output=True, text=True, check=True,
    )
    assert json.loads(audio_probe.stdout)["streams"]



@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="FFmpeg tools unavailable")
def test_final_master_quality_control_checks_integrity_specs_subtitles_and_picture(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    output = tmp_path / "master.mp4"
    generated = subprocess.run(
        [
            shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24:duration=3",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
            "-filter:a", "volume=0.25", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-shortest", str(output),
        ],
        capture_output=True, text=True, check=False,
    )
    assert generated.returncode == 0, generated.stderr
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    manifest = {
        "width": 320, "height": 240, "fps": 24, "duration_ms": 3000,
        "delivery_profile": "web_streaming",
        "clips": [{"storage_key": output.name, "sha256": digest, "title": "Test clip"}],
        "subtitles": [{"start_ms": 400, "end_ms": 1400, "text": "A test subtitle"}],
    }

    report = run_quality_control(output, manifest, digest)
    checks = {item["key"]: item for item in report["checks"]}
    assert checks["integrity"]["status"] == "pass"
    assert checks["resolution"]["status"] == "pass"
    assert checks["frame_rate"]["status"] == "pass"
    assert checks["source_media"]["status"] == "pass"
    assert checks["subtitles"]["status"] == "pass"
    assert report["master"]["sha256"] == digest
    assert report["summary"]["failed"] == 0



@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="FFmpeg tools unavailable")
def test_headless_3d_voice_mix_respects_saved_offset_and_muxes_audio(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    voice = tmp_path / "actor-dialogue.wav"
    generated = subprocess.run(
        [
            shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=1.5",
            "-ar", "48000", "-ac", "2", str(voice),
        ],
        capture_output=True, text=True, check=False,
    )
    assert generated.returncode == 0, generated.stderr
    digest = hashlib.sha256(voice.read_bytes()).hexdigest()
    manifest = {
        "duration_ms": 1000, "fps": 2,
        "clips": [{
            "duration_ms": 1000, "transition_duration_ms": 0,
            "captured_performances": [{
                "composition_revision_id": str(uuid.uuid4()),
                "label": "Actor dialogue", "voice_offset_ms": -200,
                "voice_asset": {
                    "asset_id": str(uuid.uuid4()), "storage_key": voice.name,
                    "sha256": digest, "duration_ms": 1500,
                },
            }],
        }],
    }
    audio_manifest = _captured_voice_audio_manifest(manifest)
    assert audio_manifest is not None
    voice_clip = audio_manifest["tracks"][0]["clips"][0]
    assert voice_clip["source_in_ms"] == 200
    assert voice_clip["source_out_ms"] == 1200
    assert voice_clip["timeline_start_ms"] == 0

    music = tmp_path / "music-bed.wav"
    music_generated = subprocess.run(
        [
            shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=220:duration=1",
            "-ar", "48000", "-ac", "2", str(music),
        ],
        capture_output=True, text=True, check=False,
    )
    assert music_generated.returncode == 0, music_generated.stderr
    manifest["audio_tracks"] = [{
        "id": "music-track", "name": "Music", "role": "music", "gain": 0.6,
        "pan": 0, "clips": [{
            "media_asset_id": str(uuid.uuid4()), "storage_key": music.name,
            "sha256": hashlib.sha256(music.read_bytes()).hexdigest(),
            "filename": music.name, "source_in_ms": 0, "source_out_ms": 1000,
            "timeline_start_ms": 0, "gain": 0.8, "fade_in_ms": 0, "fade_out_ms": 0,
        }],
    }]
    mix_manifest = _captured_voice_audio_manifest(manifest)
    assert mix_manifest is not None
    mix_path = _render_scene_audio_mix(manifest, tmp_path / "scene-audio-mix.wav")
    assert mix_path is not None and mix_path.is_file()

    frames = tmp_path / "frames"
    frames.mkdir()
    generated_frames = subprocess.run(
        [
            shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=320x240:r=2:d=1",
            "-frames:v", "2", "-start_number", "1", str(frames / "frame-%06d.png"),
        ],
        capture_output=True, text=True, check=False,
    )
    assert generated_frames.returncode == 0, generated_frames.stderr

    output = tmp_path / "scene-with-voice.mp4"
    _run_frame_sequence(frames, output, 2, extension="png", audio_path=mix_path)
    probe = subprocess.run(
        [
            shutil.which("ffprobe"), "-v", "error", "-show_entries",
            "stream=codec_type,codec_name", "-of", "json", str(output),
        ],
        capture_output=True, text=True, check=True,
    )
    streams = json.loads(probe.stdout)["streams"]
    assert any(stream["codec_type"] == "video" for stream in streams)
    assert any(stream["codec_type"] == "audio" and stream["codec_name"] == "aac" for stream in streams)



def test_headless_3d_manifest_freezes_scene_run_locomotion_plan():
    project_id, sequence = _production_sequence("Immutable locomotion render snapshot")
    with SessionLocal() as db:
        run = db.query(SceneRun).filter_by(project_id=uuid.UUID(project_id)).one()
        plan = {
            "schema": "storyforge.locomotion-plan",
            "version": 1,
            "path": {
                "id": "blocking-path",
                "name": "Blocking path",
                "coordinateSpace": "environment-local-meters",
                "points": [{"x": 0, "z": 0}, {"x": 2.5, "z": 1.25}],
            },
            "profiles": [{
                "id": "walk",
                "name": "Walk",
                "gait": "walk",
                "animationClipId": "character:animation:1",
                "travelSpeedMps": 1.2,
                "playbackRate": 1,
                "strideScale": 1,
                "style": "natural",
            }],
            "initialProfileId": "walk",
            "events": [],
        }
        run.locomotion_plan_snapshot = plan
        run_id = str(run.id)
        db.commit()

    response = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence['id']}/scene-renders?renderer=3d"
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["id"]

    with SessionLocal() as db:
        job = db.get(VideoRenderJob, job_id)
        clip = job.render_manifest["clips"][0]
        assert clip["scene_run_id"] == run_id
        assert clip["locomotion_plan_snapshot"] == plan

        # A later edit to the source SceneRun must not mutate an already queued job.
        run = db.get(SceneRun, uuid.UUID(run_id))
        run.locomotion_plan_snapshot = {
            **plan,
            "path": {**plan["path"], "points": [{"x": 50, "z": 50}, {"x": 60, "z": 60}]},
        }
        db.commit()
        db.refresh(job)
        assert job.render_manifest["clips"][0]["locomotion_plan_snapshot"] == plan
