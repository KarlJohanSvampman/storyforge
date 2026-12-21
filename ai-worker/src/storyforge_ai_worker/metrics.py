from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LOG = logging.getLogger("storyforge_ai_worker.metrics")


def _system_memory() -> dict[str, int | None]:
    """Return host memory totals in MiB on Linux, when /proc is available."""
    values: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            key, raw, *_ = line.split()
            if key in {"MemTotal:", "MemAvailable:"}:
                values[key[:-1]] = int(raw) // 1024
    except (OSError, ValueError):
        return {"total_mb": None, "available_mb": None}
    return {
        "total_mb": values.get("MemTotal"),
        "available_mb": values.get("MemAvailable"),
    }


def _process_rss_mb() -> int | None:
    try:
        for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def _gpu_snapshot() -> list[dict[str, Any]]:
    """Read GPU identity, utilization and memory without requiring Python CUDA bindings."""
    command = [
        "nvidia-smi",
        "--query-gpu=name,memory.used,memory.total,utilization.gpu",
        "--format=csv,noheader,nounits",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=3, check=True)
    except (OSError, subprocess.SubprocessError):
        return []
    devices = []
    for line in result.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 4:
            continue
        try:
            devices.append({
                "name": parts[0],
                "memory_used_mb": int(parts[1]),
                "memory_total_mb": int(parts[2]),
                "utilization_percent": int(parts[3]),
            })
        except ValueError:
            continue
    return devices


class GenerationMetrics:
    """Sample host/GPU resources during one generation and append a JSONL record.

    Metrics are local diagnostics only. A missing nvidia-smi or /proc does not
    prevent a generation from running.
    """

    def __init__(self, path: str | Path, metadata: dict[str, Any], interval_seconds: float = 1.0):
        self.path = Path(path)
        self.metadata = metadata
        self.interval_seconds = max(0.25, float(interval_seconds))
        self.started_at = datetime.now(timezone.utc)
        self.started = time.monotonic()
        self.samples: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.output: dict[str, Any] = {}

    def _sample(self):
        memory = _system_memory()
        sample = {
            "elapsed_seconds": round(time.monotonic() - self.started, 3),
            "gpu": _gpu_snapshot(),
            "system_memory": memory,
            "process_rss_mb": _process_rss_mb(),
        }
        self.samples.append(sample)

    def __enter__(self):
        self._sample()
        self._thread = threading.Thread(target=self._run, name="storyforge-gpu-metrics", daemon=True)
        self._thread.start()
        return self

    def _run(self):
        while not self._stop.wait(self.interval_seconds):
            try:
                self._sample()
            except Exception:
                LOG.debug("Could not sample generation resources", exc_info=True)

    def set_output(self, output: dict[str, Any]):
        self.output = output

    def _summary(self) -> dict[str, Any]:
        gpu_devices: dict[str, dict[str, Any]] = {}
        for sample in self.samples:
            for device in sample["gpu"]:
                current = gpu_devices.setdefault(device["name"], {
                    "name": device["name"],
                    "memory_total_mb": device["memory_total_mb"],
                    "peak_memory_used_mb": 0,
                    "peak_utilization_percent": 0,
                })
                current["peak_memory_used_mb"] = max(current["peak_memory_used_mb"], device["memory_used_mb"])
                current["peak_utilization_percent"] = max(current["peak_utilization_percent"], device["utilization_percent"])
        available = [sample["system_memory"]["available_mb"] for sample in self.samples
                     if sample["system_memory"]["available_mb"] is not None]
        rss = [sample["process_rss_mb"] for sample in self.samples if sample["process_rss_mb"] is not None]
        return {
            "gpu_devices": list(gpu_devices.values()),
            "minimum_system_available_mb": min(available) if available else None,
            "peak_worker_rss_mb": max(rss) if rss else None,
            "sample_count": len(self.samples),
        }

    def __exit__(self, exc_type, exc, traceback):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=max(2.0, self.interval_seconds + 1))
        try:
            self._sample()
            finished = datetime.now(timezone.utc)
            record = {
                "schema_version": 1,
                "job_id": str(self.metadata.get("job_id") or ""),
                "started_at": self.started_at.isoformat(),
                "finished_at": finished.isoformat(),
                "elapsed_seconds": round(time.monotonic() - self.started, 3),
                "status": "failed" if exc is not None else "succeeded",
                "error_type": type(exc).__name__ if exc is not None else None,
                "metadata": self.metadata,
                "output": self.output,
                "resources": self._summary(),
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True, default=str) + "\n")
        except Exception:
            # Telemetry must never turn a valid render into a failed production job.
            LOG.exception("Could not persist AI generation metrics to %s", self.path)
        return False
