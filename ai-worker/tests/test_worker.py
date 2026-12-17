import hashlib
import tempfile
import unittest
from pathlib import Path

from storyforge_ai_worker.worker import StoryForgeAIWorker, _walk_resources, _without_signed_urls


class FakeProvider:
    name = "test-provider"

    def __init__(self, output):
        self.output = output
        self.called = False

    def render(self, request, reference_files, work_dir, cancelled, progress):
        self.called = True
        self.asserted_request = request
        self.asserted_references = reference_files
        progress(50)
        return self.output


class WorkerTests(unittest.TestCase):
    def test_signed_media_urls_are_removed_from_provider_context(self):
        request = {"character": {"references": [{
            "id": "portrait", "download_url": "https://api.test/signed?token=secret",
            "sha256": "a" * 64, "content_type": "image/png",
        }]}}
        sanitized = _without_signed_urls(request)
        self.assertNotIn("download_url", sanitized["character"]["references"][0])
        self.assertEqual(sanitized["character"]["references"][0]["id"], "portrait")
        self.assertIn("download_url", request["character"]["references"][0])

    def test_walk_resources_deduplicates_and_rejects_conflicting_pins(self):
        manifest = {
            "characters": [{"references": [
                {"id": "portrait", "download_url": "/signed/a", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "content_type": "image/png"},
                {"id": "portrait", "download_url": "/signed/a", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "content_type": "image/png"},
            ]}],
        }
        self.assertEqual(len(_walk_resources(manifest)), 1)
        manifest["other"] = {"id": "portrait", "download_url": "/signed/b", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
        with self.assertRaisesRegex(ValueError, "Conflicting immutable"):
            _walk_resources(manifest)


    def test_signed_media_download_is_sha256_verified_and_host_restricted(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def raise_for_status(self):
                return None
            def iter_content(self, chunk_size):
                yield b"pinned-image"

        class Session:
            headers = {}
            def get(self, url, **kwargs):
                self.requested_url = url
                return Response()

        with tempfile.TemporaryDirectory() as folder:
            session = Session()
            worker = StoryForgeAIWorker(
                "https://api.storyforge.test", "secret", provider=object(),
                work_dir=folder, session=session,
            )
            worker._is_active_job = lambda job_id: True
            payload = b"pinned-image"
            manifest = {"references": [{
                "id": "image-1", "download_url": "https://api.storyforge.test/signed/image",
                "sha256": hashlib.sha256(payload).hexdigest(), "content_type": "image/png",
                "media_type": "image",
            }]}
            files = worker._download_resources(manifest, "https://api.storyforge.test", Path(folder) / "job-1")
            self.assertEqual(files["image-1"].read_bytes(), payload)
            self.assertEqual(session.requested_url, "https://api.storyforge.test/signed/image")

            manifest["references"][0]["download_url"] = "https://evil.example/steal"
            with self.assertRaisesRegex(ValueError, "untrusted media host"):
                worker._download_resources(manifest, "https://api.storyforge.test", Path(folder) / "job-1")

    def test_worker_profile_heartbeat_sends_only_provider_catalog(self):
        class ProfileProvider:
            def profile_catalog(self):
                return {"default_profile_id": "wan-low", "profiles": [{
                    "profile_id": "wan-low", "name": "Wan low", "model_name": "Wan",
                    "default_parameters": {"width": 480},
                }]}

        with tempfile.TemporaryDirectory() as folder:
            worker = StoryForgeAIWorker(
                "https://storyforge.test", "secret", provider=ProfileProvider(), work_dir=folder,
                session=type("Session", (), {"headers": {}})(),
            )
            sent = []
            worker._post_json = lambda path, payload: sent.append((path, payload)) or {"status": "ok"}
            worker._sync_profiles(force=True)
            self.assertEqual(sent[0][0], "/api/ai-production/worker/profiles/heartbeat")
            self.assertEqual(sent[0][1]["profiles"][0]["profile_id"], "wan-low")
            self.assertNotIn("workflow_path", str(sent[0][1]))

    def test_worker_uploads_provider_output_and_leaves_job_in_review(self):
        with tempfile.TemporaryDirectory() as folder:
            output_path = Path(folder) / "shot.mp4"
            output_path.write_bytes(b"mp4-data")
            provider = FakeProvider({
                "provider_name": "test-provider", "model_name": "fixture",
                "remote_job_id": "remote-123", "path": output_path,
                "duration_ms": 2400, "width": 1920, "height": 1080,
            })
            worker = StoryForgeAIWorker(
                "https://storyforge.test", "secret", provider=provider, work_dir=folder,
                session=type("Session", (), {"headers": {}})(),
            )
            updates = []
            worker._update = lambda job_id, status, progress=0, **extra: updates.append((status, progress, extra)) or {}
            worker._cancelled = lambda job_id: False
            worker._download_resources = lambda manifest, base_url, job_dir: {}
            uploaded = []
            worker._upload_output = lambda job_id, result: uploaded.append((job_id, result)) or {
                "status": "review", "output": {"sha256": "verified-by-api"},
            }
            result = worker.process_claim({
                "job": {"id": "job-1", "progress": 0},
                "package": {"manifest": {}, "generation_request": {"prompt_text": "one shot"}},
            })
            self.assertTrue(provider.called)
            self.assertEqual(provider.asserted_request["prompt_text"], "one shot")
            self.assertEqual(result["status"], "review")
            self.assertEqual(uploaded[0][0], "job-1")
            self.assertEqual(updates[-1][0], "processing")

    def test_worker_does_not_upload_when_cancellation_arrives_after_generation(self):
        with tempfile.TemporaryDirectory() as folder:
            output_path = Path(folder) / "shot.mp4"
            output_path.write_bytes(b"mp4-data")
            provider = FakeProvider({
                "provider_name": "test-provider", "remote_job_id": "remote-123",
                "path": output_path, "duration_ms": 1000, "width": 640, "height": 360,
            })
            worker = StoryForgeAIWorker(
                "https://storyforge.test", "secret", provider=provider, work_dir=folder,
                session=type("Session", (), {"headers": {}})(),
            )
            updates = []
            worker._update = lambda job_id, status, progress=0, **extra: updates.append((status, extra)) or {}
            worker._cancelled = lambda job_id: len(updates) >= 3
            worker._download_resources = lambda manifest, base_url, job_dir: {}
            uploaded = []
            worker._upload_output = lambda *args: uploaded.append(args)
            result = worker.process_claim({
                "job": {"id": "job-2", "progress": 0},
                "package": {"manifest": {}, "generation_request": {}},
            })
            self.assertEqual(result["status"], "cancelled")
            self.assertEqual(uploaded, [])
            self.assertEqual(updates[-1][0], "cancelled")


if __name__ == "__main__":
    unittest.main()
