from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from pathlib import Path

from .adapters import RenderContext, load_adapter
from .client import ApiError, Client
from .config import Config, load_state, save_state

log = logging.getLogger("storyforge_node")


def _manifest_digest(value: dict) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class NodeRunner:
    def __init__(self, config: Config):
        self.config = config
        self.adapter = load_adapter(config.adapter)
        self.client = Client(config.server_url)
        self._stop = threading.Event()
        self._inventory = {
            "supported_models": list(config.models),
            "capabilities": list(config.capabilities),
            "hardware_info": {"runtime": "storyforge-node", "version": "0.1.0"},
            "max_parallel_jobs": config.max_parallel_jobs,
        }

    def enroll_or_restore(self) -> None:
        state = load_state(self.config.state_file)
        if state:
            self.client.node_id, self.client.token = state["node_id"], state["token"]
            self.client.heartbeat(self._inventory)
            log.info("Reconnected as Node %s", self.client.node_id)
            return
        response = self.client.enroll({
            "name": self.config.name,
            **self._inventory,
        }, self.config.enrollment_token)
        node = response["node"]
        self.client.node_id, self.client.token = str(node["id"]), response["token"]
        save_state(self.config.state_file, {"node_id": self.client.node_id, "token": self.client.token})
        log.info("Enrolled Node %s; credentials saved to %s", self.client.node_id, self.config.state_file)

    def _execute(self, job: dict) -> None:
        job_id, lease = job["id"], job["lease_token"]
        work_dir = self.config.work_dir / str(job_id) / str(uuid.uuid4())
        lost = threading.Event()
        finished = threading.Event()

        def renew() -> None:
            while not finished.wait(35):
                try:
                    self.client.job_action(job_id, "heartbeat", lease, {"progress": progress[0]})
                except Exception:
                    log.exception("Lease renewal failed for job %s; stopping adapter", job_id)
                    lost.set()
                    return

        progress = [0]
        def report(value: int) -> None:
            progress[0] = max(0, min(99, int(value)))
        try:
            manifest = job["manifest_json"]
            actual = _manifest_digest(manifest)
            if actual != job["manifest_sha256"]:
                raise ValueError(f"Manifest checksum mismatch: expected {job['manifest_sha256']}, got {actual}")
            self.client.job_action(job_id, "start", lease)
            renewer = threading.Thread(target=renew, daemon=True)
            renewer.start()
            context = RenderContext(job, work_dir, report, lost.is_set)
            result = self.adapter.render(context)
            if lost.is_set():
                raise RuntimeError("Lease lost during rendering; output will not be submitted")
            self.client.job_action(job_id, "complete", lease, {"result": result})
            log.info("Completed scene job %s", job_id)
        except Exception as exc:
            log.exception("Scene job %s failed", job_id)
            if not lost.is_set():
                try:
                    self.client.job_action(job_id, "fail", lease, {"error_message": str(exc)[:3900]})
                except Exception:
                    log.exception("Could not report failure for job %s", job_id)
        finally:
            finished.set()

    def run(self) -> None:
        self.enroll_or_restore()
        last_heartbeat = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now - last_heartbeat >= 30:
                try:
                    self.client.heartbeat(self._inventory)
                    last_heartbeat = now
                except Exception:
                    log.exception("Node heartbeat failed")
                    self._stop.wait(5)
                    continue
            try:
                job = self.client.claim()
                if job:
                    self._execute(job)
                else:
                    self._stop.wait(self.config.poll_seconds)
            except ApiError as exc:
                log.error("Claim failed: %s", exc)
                self._stop.wait(self.config.poll_seconds)
            except Exception:
                log.exception("Node polling failed")
                self._stop.wait(self.config.poll_seconds)

    def stop(self) -> None:
        self._stop.set()
