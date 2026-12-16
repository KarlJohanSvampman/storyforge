from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from storyforge_node.adapters import RenderContext
from storyforge_node.ffmpeg_scene_assembly import FFmpegSceneAssemblyAdapter


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools unavailable")
class FFmpegSceneAssemblyTests(unittest.TestCase):
    def test_assembles_ordered_approved_shots_and_mixes_timeline_audio(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sources = {}
            for name, colour in (("shot-a", "red"), ("shot-b", "blue")):
                path = root / f"{name}.mp4"
                result = subprocess.run(
                    [
                        shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", f"color=c={colour}:s=320x240:r=24:d=1",
                        "-t", "1", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path),
                    ],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                sources[name] = path

            audio = root / "music.wav"
            result = subprocess.run(
                [
                    shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.8",
                    "-c:a", "pcm_s16le", str(audio),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

            class FakeClient:
                def download_ai_production_output(self, job_id, source_job_id, lease, destination):
                    target = Path(destination)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(sources[source_job_id], target)
                    return target

                def download_production_media(self, job_id, asset_id, lease, destination):
                    target = Path(destination)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(audio, target)
                    return target

            clips = []
            for order, name in enumerate(("shot-a", "shot-b"), start=1):
                clips.append({
                    "order": order,
                    "source_type": "ai_generated_video",
                    "ai_production_job_id": name,
                    "sha256": sha(sources[name]),
                    "filename": f"{name}.mp4",
                    "source_in_ms": 0,
                    "source_out_ms": 1000,
                    "duration_ms": 1000,
                    "timeline_start_ms": (order - 1) * 1000,
                    "transition": "cut",
                })
            manifest = {
                "edl": {
                    "sequence_type": "production",
                    "clips": clips,
                    "audio_tracks": [{
                        "muted": False, "solo": False, "gain": 0.8, "pan": 0.0,
                        "clips": [{
                            "media_asset_id": "music-asset",
                            "sha256": sha(audio),
                            "filename": "music.wav",
                            "source_in_ms": 0,
                            "source_out_ms": 1800,
                            "duration_ms": 1800,
                            "timeline_start_ms": 100,
                            "gain": 0.5,
                            "fade_in_ms": 100,
                            "fade_out_ms": 200,
                        }],
                    }],
                },
            }
            job = {"id": "render-job", "lease_token": "lease-token", "manifest_json": manifest}
            context = RenderContext(job, root / "work", lambda _: None, lambda: False, client=FakeClient())
            result = FFmpegSceneAssemblyAdapter().render(context)

            output = Path(result["artifact"]["local_path"])
            self.assertTrue(output.is_file())
            self.assertEqual(result["adapter"], "ffmpeg-scene-assembly")
            self.assertEqual(result["metadata"]["shot_count"], 2)
            self.assertEqual(result["metadata"]["audio_clip_count"], 1)
            self.assertTrue(result["metadata"]["source_checksums_verified"])
            self.assertGreaterEqual(result["duration_ms"], 1900)
            self.assertEqual((result["width"], result["height"]), (320, 240))

            probe = subprocess.run(
                [
                    shutil.which("ffprobe"), "-v", "error", "-show_entries",
                    "stream=codec_type", "-of", "csv=p=0", str(output),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(probe.returncode, 0, probe.stderr)
            self.assertIn("video", probe.stdout)
            self.assertIn("audio", probe.stdout)

    def test_rejects_non_ai_sources_and_unverified_media(self):
        class NoDownloadClient:
            def download_ai_production_output(self, *args):
                raise AssertionError("Should reject before downloading.")

        job = {
            "id": "job",
            "lease_token": "lease",
            "manifest_json": {
                "edl": {
                    "sequence_type": "production",
                    "clips": [{"order": 1, "source_type": "performance_take"}],
                    "audio_tracks": [],
                },
            },
        }
        with tempfile.TemporaryDirectory() as temporary:
            context = RenderContext(job, Path(temporary), lambda _: None, lambda: False, client=NoDownloadClient())
            with self.assertRaisesRegex(RuntimeError, "approved AI-generated video"):
                FFmpegSceneAssemblyAdapter().render(context)


if __name__ == "__main__":
    unittest.main()
