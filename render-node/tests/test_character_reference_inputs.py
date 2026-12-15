import hashlib
import tempfile
import unittest
from pathlib import Path

from storyforge_node.adapters import prepare_character_reference_inputs


class FakeClient:
    def __init__(self, content: bytes):
        self.content = content
        self.calls = []

    def download_character_reference(self, job_id, asset_id, lease, destination):
        self.calls.append((job_id, asset_id, lease))
        path = Path(destination)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.content)
        return path


def sample_job(content: bytes) -> dict:
    reference = {
        "asset_id": "asset-123",
        "sha256": hashlib.sha256(content).hexdigest(),
        "storage_key": "character-references/project/asset-123.png",
        "usage_role": "identity_portrait",
    }
    return {
        "id": "job-1",
        "lease_token": "lease-1",
        "manifest_json": {"clips": [
            {"character_identity": [{"references": [dict(reference)]}]},
            {"character_identity": [{"references": [dict(reference)]}]},
        ]},
    }


class CharacterReferenceInputTests(unittest.TestCase):
    def test_downloads_verifies_and_reuses_snapshotted_reference(self):
        content = b"immutable approved portrait"
        client = FakeClient(content)
        with tempfile.TemporaryDirectory() as directory:
            prepared = prepare_character_reference_inputs(sample_job(content), client, Path(directory))
            refs = [
                clip["character_identity"][0]["references"][0]
                for clip in prepared["manifest_json"]["clips"]
            ]
            self.assertEqual(len(client.calls), 1)
            self.assertEqual(refs[0]["local_path"], refs[1]["local_path"])
            self.assertEqual(Path(refs[0]["local_path"]).read_bytes(), content)
            self.assertNotIn("local_path", sample_job(content)["manifest_json"]["clips"][0]["character_identity"][0]["references"][0])

    def test_rejects_reference_checksum_mismatch(self):
        client = FakeClient(b"changed content")
        job = sample_job(b"expected content")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "failed SHA-256 verification"):
                prepare_character_reference_inputs(job, client, Path(directory))

    def test_rejects_invalid_reference_checksum(self):
        job = sample_job(b"content")
        job["manifest_json"]["clips"][0]["character_identity"][0]["references"][0]["sha256"] = "not-a-checksum"
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "valid asset ID or SHA-256"):
                prepare_character_reference_inputs(job, FakeClient(b"content"), Path(directory))


if __name__ == "__main__":
    unittest.main()
