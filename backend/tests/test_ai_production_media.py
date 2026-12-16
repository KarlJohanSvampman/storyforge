from urllib.parse import urlsplit

from fastapi.testclient import TestClient

from app.main import app
from test_ai_production import _identity_and_asset, _production_run

client = TestClient(app)


def test_worker_gets_signed_pinned_media_and_can_upload_reviewable_video(monkeypatch, tmp_path):
    project_id, _, character_id, run_id = _production_run("AI production media handoff")
    _, portrait, _, character_asset = _identity_and_asset(project_id, character_id, monkeypatch, tmp_path)
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("STORYFORGE_ASSET_DIR", str(tmp_path / "assets"))
    monkeypatch.setenv("STORYFORGE_AI_WORKER_TOKEN", "test-worker-secret-token")
    monkeypatch.setenv("STORYFORGE_PUBLIC_BASE_URL", "https://storyforge.example.test")

    package_response = client.post(
        f"/api/projects/{project_id}/scene-runs/{run_id}/ai-shots",
        json={
            "shot_key": "shot-01",
            "shot_order": 1,
            "title": "Mara enters",
            "duration_ms": 2400,
        },
    )
    assert package_response.status_code == 201, package_response.text
    package = package_response.json()

    queued = client.post(
        f"/api/projects/{project_id}/ai-production/jobs",
        json={"package_id": package["id"], "idempotency_key": "media-test-attempt-01"},
    )
    assert queued.status_code == 201, queued.text
    job_id = queued.json()["id"]

    claim = client.post(
        "/api/ai-production/worker/claim",
        headers={"X-StoryForge-Worker-Token": "test-worker-secret-token"},
    )
    assert claim.status_code == 200, claim.text
    manifest = claim.json()["package"]["manifest"]
    assert claim.json()["media_base_url"] == "https://storyforge.example.test"

    reference = manifest["characters"][0]["visual_identity"]["references"][0]
    asset = manifest["characters"][0]["production_asset"]
    assert reference["download_url"].startswith("https://storyforge.example.test/api/ai-production/worker/")
    assert asset["download_url"].startswith("https://storyforge.example.test/api/ai-production/worker/")

    reference_path = urlsplit(reference["download_url"]).path + "?" + urlsplit(reference["download_url"]).query
    downloaded_reference = client.get(reference_path)
    assert downloaded_reference.status_code == 200
    assert downloaded_reference.content == b"mara-portrait-v1"

    asset_path = urlsplit(asset["download_url"]).path + "?" + urlsplit(asset["download_url"]).query
    downloaded_asset = client.get(asset_path)
    assert downloaded_asset.status_code == 200
    assert downloaded_asset.content.startswith(b"glTF")

    invalid = reference_path.rsplit("=", 1)[0] + "=invalid"
    assert client.get(invalid).status_code == 401

    processing = client.post(
        f"/api/ai-production/worker/jobs/{job_id}/update",
        headers={"X-StoryForge-Worker-Token": "test-worker-secret-token"},
        json={"status": "processing", "progress": 63, "provider_name": "generic-test"},
    )
    assert processing.status_code == 200, processing.text

    mp4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2"
    uploaded = client.post(
        f"/api/ai-production/worker/jobs/{job_id}/output",
        headers={"X-StoryForge-Worker-Token": "test-worker-secret-token"},
        data={"duration_ms": "2400", "width": "1920", "height": "1080", "model_name": "test-video-model"},
        files={"file": ("mara-shot.mp4", mp4, "video/mp4")},
    )
    assert uploaded.status_code == 201, uploaded.text
    output = uploaded.json()["output"]
    assert uploaded.json()["status"] == "review"
    assert output["size_bytes"] == len(mp4)
    assert output["width"] == 1920
    assert len(output["sha256"]) == 64

    preview = client.get(f"/api/projects/{project_id}/ai-production/jobs/{job_id}/output")
    assert preview.status_code == 200
    assert preview.content == mp4

    approved = client.post(
        f"/api/projects/{project_id}/ai-production/jobs/{job_id}/review",
        json={"decision": "approved", "notes": "Identity and motion continuity look good."},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    sources = client.get(f"/api/projects/{project_id}/ai-production/editorial-sources")
    assert sources.status_code == 200, sources.text
    assert any(item["id"] == job_id and item["shot_key"] == "shot-01" for item in sources.json())

    final_cut = client.post(
        f"/api/projects/{project_id}/edit-sequences",
        json={"name": "Final Cut", "sequence_type": "final_cut"},
    )
    assert final_cut.status_code == 201, final_cut.text
    assert final_cut.json()["sequence_type"] == "final_cut"
    final_cut_id = final_cut.json()["id"]
    blocked_take = client.post(
        f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/items",
        json={"take_id": "00000000-0000-0000-0000-000000000001", "in_ms": 0, "out_ms": 1000},
    )
    assert blocked_take.status_code == 422
    assert "completed scene masters only" in blocked_take.json()["detail"]
    final_clip = client.post(
        f"/api/projects/{project_id}/edit-sequences/{final_cut_id}/items",
        json={"ai_production_job_id": job_id, "in_ms": 0, "out_ms": 2400},
    )
    assert final_clip.status_code == 422, final_clip.text
    assert "completed scene masters only" in final_clip.json()["detail"]

    sequence = client.post(f"/api/projects/{project_id}/edit-sequences", json={"name": "AI assembly"})
    assert sequence.status_code == 201, sequence.text
    sequence_id = sequence.json()["id"]
    added = client.post(
        f"/api/projects/{project_id}/edit-sequences/{sequence_id}/items",
        json={"ai_production_job_id": job_id, "in_ms": 200, "out_ms": 2200},
    )
    assert added.status_code == 201, added.text
    clip = added.json()["items"][0]
    assert clip["take_id"] is None
    assert clip["ai_production_job_id"] == job_id
    invalid_trim = client.patch(
        f"/api/projects/{project_id}/edit-sequences/{sequence_id}/items/{clip['id']}",
        json={"out_ms": 3000},
    )
    assert invalid_trim.status_code == 422

    exported = client.post(f"/api/projects/{project_id}/edit-sequences/{sequence_id}/export")
    assert exported.status_code == 201, exported.text
    exported_clip = exported.json()["manifest"]["clips"][0]
    assert exported_clip["source_type"] == "ai_generated_video"
    assert exported_clip["ai_production_job_id"] == job_id
    assert exported_clip["shot_key"] == "shot-01"
    assert exported_clip["download_url"].endswith(f"/{job_id}/output")
    assert exported.json()["manifest"]["format_version"] == 5

    references = client.get(f"/api/projects/{project_id}/characters/{character_id}/references")
    assert references.status_code == 200, references.text
    generated = [
        item for item in references.json()
        if item["reference_role"] == "approved_render"
        and item["metadata_json"].get("ai_production_job_id") == job_id
    ]
    assert len(generated) == 1
    assert generated[0]["media_type"] == "video"
    assert generated[0]["sha256"] == output["sha256"]


def test_worker_status_endpoint_reports_owner_cancellation(monkeypatch):
    project_id, _, _, run_id = _production_run("AI worker cancellation status")
    monkeypatch.setenv("STORYFORGE_AI_WORKER_TOKEN", "test-worker-secret-token")
    package_response = client.post(
        f"/api/projects/{project_id}/scene-runs/{run_id}/ai-shots",
        json={"shot_key": "cancel-shot", "shot_order": 1, "title": "Cancellation test", "duration_ms": 1200},
    )
    assert package_response.status_code == 201, package_response.text
    queued = client.post(
        f"/api/projects/{project_id}/ai-production/jobs",
        json={"package_id": package_response.json()["id"], "idempotency_key": "worker-cancel-status-01"},
    )
    assert queued.status_code == 201, queued.text
    job_id = queued.json()["id"]
    headers = {"X-StoryForge-Worker-Token": "test-worker-secret-token"}
    claimed = client.post("/api/ai-production/worker/claim", headers=headers)
    assert claimed.status_code == 200, claimed.text
    status_url = f"/api/ai-production/worker/jobs/{job_id}/status"
    assert client.get(status_url, headers=headers).json()["status"] == "claimed"
    assert client.get(status_url).status_code == 401
    cancelled = client.post(f"/api/projects/{project_id}/ai-production/jobs/{job_id}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancel_requested"
    assert client.get(status_url, headers=headers).json()["status"] == "cancel_requested"



def test_ai_scene_assembly_orders_approved_shots_and_snapshots_continuity(monkeypatch, tmp_path):
    project_id, _, _, run_id = _production_run("AI scene assembly ordering")
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("STORYFORGE_AI_WORKER_TOKEN", "test-worker-secret-token")
    headers = {"X-StoryForge-Worker-Token": "test-worker-secret-token"}
    mp4 = bytes.fromhex("000000186674797069736f6d0000020069736f6d69736f32")

    # Deliberately create the later shot first; assembly order comes from shot_order,
    # not package creation time or approval time.
    approved_jobs = {}
    for shot_key, shot_order in (("shot-02", 2), ("shot-01", 1)):
        package_response = client.post(
            f"/api/projects/{project_id}/scene-runs/{run_id}/ai-shots",
            json={
                "shot_key": shot_key,
                "shot_order": shot_order,
                "title": f"Shot {shot_order}",
                "duration_ms": 1200,
            },
        )
        assert package_response.status_code == 201, package_response.text
        queued = client.post(
            f"/api/projects/{project_id}/ai-production/jobs",
            json={
                "package_id": package_response.json()["id"],
                "idempotency_key": f"assembly-{shot_key}-01",
            },
        )
        assert queued.status_code == 201, queued.text
        job_id = queued.json()["id"]
        claim = client.post("/api/ai-production/worker/claim", headers=headers)
        assert claim.status_code == 200 and claim.json()["job"]["id"] == job_id
        uploaded = client.post(
            f"/api/ai-production/worker/jobs/{job_id}/output",
            headers=headers,
            data={"duration_ms": "1200", "width": "1920", "height": "1080"},
            files={"file": (f"{shot_key}.mp4", mp4, "video/mp4")},
        )
        assert uploaded.status_code == 201, uploaded.text
        reviewed = client.post(
            f"/api/projects/{project_id}/ai-production/jobs/{job_id}/review",
            json={"decision": "approved", "notes": "Approved for scene assembly."},
        )
        assert reviewed.status_code == 200, reviewed.text
        approved_jobs[shot_key] = job_id

    assembly = client.post(
        f"/api/projects/{project_id}/scene-runs/{run_id}/ai-assembly",
    )
    assert assembly.status_code == 201, assembly.text
    result = assembly.json()
    assert [shot["shot_key"] for shot in result["shots"]] == ["shot-01", "shot-02"]
    assert [shot["item_order"] for shot in result["shots"]] == [1, 2]
    assert result["audio_policy"].startswith("Audio remains")

    manifest = client.post(
        f"/api/projects/{project_id}/edit-sequences/{result['sequence_id']}/scene-render-manifest",
    )
    assert manifest.status_code == 201, manifest.text
    scene_manifest = manifest.json()["manifest_json"]
    assert scene_manifest["shot_assembly"]["ai_shot_count"] == 2
    clips = scene_manifest["edl"]["clips"]
    assert [clip["shot_key"] for clip in clips] == ["shot-01", "shot-02"]
    assert clips[0]["continuity"]["previous_approved_shot"] is None
    previous = clips[1]["continuity"]["previous_approved_shot"]
    assert previous["ai_production_job_id"] == approved_jobs["shot-01"]
    assert previous["sha256"] == clips[0]["sha256"]
    assert previous["download_url"].endswith(f"/{approved_jobs['shot-01']}/output")
