from __future__ import annotations

import hashlib
import importlib
import json
import time
from pathlib import Path
from typing import Callable


class RenderContext:
    def __init__(self, job: dict, work_dir: Path, report_progress: Callable[[int], None], cancelled: Callable[[], bool]):
        self.job = job
        self.work_dir = work_dir
        self.report_progress = report_progress
        self.cancelled = cancelled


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
