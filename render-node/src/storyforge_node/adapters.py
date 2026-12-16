from __future__ import annotations

import copy
import hashlib
import importlib
import re
import json
import time
from pathlib import Path
from typing import Callable


class RenderContext:
    def __init__(self, job: dict, work_dir: Path, report_progress: Callable[[int], None], cancelled: Callable[[], bool], client=None):
        self.job = job
        self.work_dir = work_dir
        self.report_progress = report_progress
        self.cancelled = cancelled
        self.client = client


def prepare_character_reference_inputs(job: dict, client, work_dir: Path) -> dict:
    """Download immutable character references and expose verified local paths to adapters."""
    prepared = copy.deepcopy(job)
    manifest = prepared.get("manifest_json")
    if not isinstance(manifest, dict):
        raise ValueError("Render job has no immutable manifest.")
    cache: dict[tuple[str, str], str] = {}
    for clip in manifest.get("clips", []):
        for character in clip.get("character_identity", []):
            for reference in character.get("references", []):
                asset_id = str(reference.get("asset_id") or "")
                expected_sha = str(reference.get("sha256") or "").lower()
                if not asset_id or not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
                    raise ValueError("Character reference is missing a valid asset ID or SHA-256.")
                cache_key = (asset_id, expected_sha)
                local_path = cache.get(cache_key)
                if local_path is None:
                    destination = work_dir / "character-references" / f"{asset_id}.input"
                    client.download_character_reference(
                        str(prepared["id"]), asset_id, str(prepared["lease_token"]), destination,
                    )
                    actual_sha = hashlib.sha256(destination.read_bytes()).hexdigest()
                    if actual_sha != expected_sha:
                        destination.unlink(missing_ok=True)
                        raise ValueError(
                            f"Character reference {asset_id} failed SHA-256 verification: "
                            f"expected {expected_sha}, got {actual_sha}."
                        )
                    local_path = str(destination)
                    cache[cache_key] = local_path
                reference["local_path"] = local_path
    return prepared


class MockAdapter:
    """Protocol test adapter. It creates a local marker file, not a production video."""
    model_ids = ("mock",)

    def render(self, context: RenderContext) -> dict:
        context.work_dir.mkdir(parents=True, exist_ok=True)
        for progress in (10, 35, 65, 90):
            if context.cancelled():
                raise RuntimeError("Render lease was lost; abandoning output")
            context.report_progress(progress)
            time.sleep(0.15)
        marker = context.work_dir / "mock-render-result.json"
        marker.write_text(json.dumps({
            "job_id": context.job["id"],
            "scene_id": context.job["scene_id"],
            "manifest_sha256": context.job["manifest_sha256"],
            "note": "Mock adapter output; replace with a real renderer adapter.",
        }, indent=2), encoding="utf-8")
        digest = hashlib.sha256(marker.read_bytes()).hexdigest()
        return {
            "adapter": "mock",
            "artifact": {"kind": "mock-marker", "local_path": str(marker), "sha256": digest},
            "metadata": {"is_mock": True},
        }


def load_adapter(spec: str):
    module_name, separator, attribute = spec.partition(":")
    if not separator:
        raise ValueError("Adapter must be specified as python.module:Factory")
    factory = getattr(importlib.import_module(module_name), attribute)
    return factory()
