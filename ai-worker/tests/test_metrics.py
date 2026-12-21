import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from storyforge_ai_worker.metrics import GenerationMetrics


class GenerationMetricsTests(unittest.TestCase):
    def test_records_successful_generation_and_peak_resources(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "metrics" / "runs.jsonl"
            gpu = [{
                "name": "NVIDIA GeForce RTX 3060",
                "memory_used_mb": 9200,
                "memory_total_mb": 12288,
                "utilization_percent": 97,
            }]
            with patch("storyforge_ai_worker.metrics._gpu_snapshot", return_value=gpu), \
                 patch("storyforge_ai_worker.metrics._system_memory", return_value={
                     "total_mb": 65536, "available_mb": 12000,
                 }), \
                 patch("storyforge_ai_worker.metrics._process_rss_mb", return_value=4096):
                with GenerationMetrics(target, {
                    "job_id": "job-123", "profile_id": "wan22-ti2v-5b-lowvram",
                    "width": 480, "height": 272, "frame_count": 33,
                }, interval_seconds=10) as metrics:
                    metrics.set_output({
                        "model_name": "Wan 2.2 TI2V-5B",
                        "duration_ms": 2400, "width": 480, "height": 272,
                        "file_size_bytes": 123456,
                    })

            record = json.loads(target.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["status"], "succeeded")
            self.assertEqual(record["job_id"], "job-123")
            self.assertEqual(record["metadata"]["frame_count"], 33)
            self.assertEqual(record["resources"]["gpu_devices"][0]["name"], "NVIDIA GeForce RTX 3060")
            self.assertEqual(record["resources"]["gpu_devices"][0]["peak_memory_used_mb"], 9200)
            self.assertEqual(record["resources"]["minimum_system_available_mb"], 12000)
            self.assertEqual(record["resources"]["peak_worker_rss_mb"], 4096)
            self.assertEqual(record["output"]["file_size_bytes"], 123456)

    def test_records_failed_generation_without_raising_from_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "runs.jsonl"
            with patch("storyforge_ai_worker.metrics._gpu_snapshot", return_value=[]), \
                 patch("storyforge_ai_worker.metrics._system_memory", return_value={
                     "total_mb": None, "available_mb": None,
                 }), \
                 patch("storyforge_ai_worker.metrics._process_rss_mb", return_value=None):
                with self.assertRaisesRegex(RuntimeError, "generation failed"):
                    with GenerationMetrics(target, {"job_id": "job-failed"}, interval_seconds=10):
                        raise RuntimeError("generation failed")
            record = json.loads(target.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["status"], "failed")
            self.assertEqual(record["error_type"], "RuntimeError")
            self.assertEqual(record["resources"]["gpu_devices"], [])
            self.assertIsNone(record["resources"]["minimum_system_available_mb"])


if __name__ == "__main__":
    unittest.main()
