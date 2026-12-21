from __future__ import annotations

import copy
import hashlib
import logging
import mimetypes
import os
import socket
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

from .comfyui import ComfyUIShotProvider
from .metrics import GenerationMetrics

LOG = logging.getLogger("storyforge_ai_worker")
TERMINAL_STATES = {"cancelled", "failed", "review", "approved", "rejected"}
IMAGE_TYPES = {"image"}


def _walk_resources(value: Any):
    """Yield signed media records once, keyed by their immutable resource ID."""
    found: dict[str, dict] = {}

    def visit(item):
        if isinstance(item, dict):
            resource_id = item.get("id")
            url = item.get("download_url")
            digest = item.get("sha256")
            if resource_id and url:
                if not digest:
                    raise ValueError(f"Pinned media resource {resource_id} has no SHA-256 checksum.")
                normalized_digest = str(digest).lower()
                if len(normalized_digest) != 64 or any(char not in "0123456789abcdef" for char in normalized_digest):
                    raise ValueError(f"Pinned media resource {resource_id} has an invalid SHA-256 checksum.")
                key = str(resource_id)
                record = {
                    "id": key, "download_url": str(url), "sha256": normalized_digest,
                    "content_type": str(item.get("content_type") or ""),
                    "media_type": str(item.get("media_type") or ""),
                    "filename": str(item.get("filename") or item.get("original_filename") or ""),
                }
                previous = found.get(key)
                if previous:
                    previous_url = urlparse(previous["download_url"])
                    current_url = urlparse(record["download_url"])
                    same_resource_path = (
                        previous_url.netloc.lower() == current_url.netloc.lower()
                        and previous_url.path == current_url.path
                    )
                    if not same_resource_path or previous["sha256"] != record["sha256"]:
                        raise ValueError(f"Conflicting immutable media records for resource {key}.")
                else:
                    found[key] = record
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return list(found.values())


def _is_image(record: dict) -> bool:
    return record.get("content_type", "").lower().startswith("image/") or record.get("media_type", "").lower() in IMAGE_TYPES


def _without_signed_urls(value: Any):
    """Remove short-lived media credentials before provider prompt construction."""
    if isinstance(value, dict):
        return {key: _without_signed_urls(item) for key, item in value.items() if key != "download_url"}
    if isinstance(value, list):
        return [_without_signed_urls(item) for item in value]
    return copy.deepcopy(value)


def _safe_extension(record: dict) -> str:
    suffix = Path(urlparse(record.get("filename") or "").path).suffix.lower()
    if suffix and len(suffix) <= 10 and suffix[1:].isalnum():
        return suffix
    content_type = record.get("content_type") or mimetypes.guess_type(record.get("filename") or "")[0] or ""
    return mimetypes.guess_extension(content_type) or ".bin"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class StoryForgeAIWorker:
    def __init__(
        self,
        api_url: str,
        token: str,
        provider=None,
        work_dir: str | Path = "/var/lib/storyforge-ai-worker",
        poll_seconds: float = 5,
        request_timeout: float = 60,
        session=None,
    ):
        self.api_url = api_url.rstrip("/") + "/"
        self.token = token
        self.provider = provider or ComfyUIShotProvider()
        self.work_dir = Path(work_dir)
        self.poll_seconds = max(1.0, float(poll_seconds))
        self.request_timeout = max(5.0, float(request_timeout))
        self.session = session or requests.Session()
        self.session.headers.update({"X-StoryForge-Worker-Token": token})
        self.worker_id = os.environ.get("STORYFORGE_AI_WORKER_ID", socket.gethostname())[:120]
        self.worker_name = os.environ.get("STORYFORGE_AI_WORKER_NAME", self.worker_id)[:120]
        self._last_profile_sync = 0.0

    @classmethod
    def from_env(cls):
        api_url = os.environ.get("STORYFORGE_API_URL", "").strip()
        token = os.environ.get("STORYFORGE_AI_WORKER_TOKEN", "").strip()
        if not api_url or not token:
            raise ValueError("STORYFORGE_API_URL and STORYFORGE_AI_WORKER_TOKEN are required.")
        return cls(
            api_url=api_url,
            token=token,
            work_dir=os.environ.get("STORYFORGE_AI_WORKER_WORK_DIR", "/var/lib/storyforge-ai-worker"),
            poll_seconds=float(os.environ.get("STORYFORGE_AI_WORKER_POLL_SECONDS", "5")),
        )

    def _url(self, path: str) -> str:
        return urljoin(self.api_url, path.lstrip("/"))

    def _post_json(self, path: str, payload: dict):
        response = self.session.post(self._url(path), json=payload, timeout=self.request_timeout)
        response.raise_for_status()
        return response.json()

    def _get_json(self, path: str):
        response = self.session.get(self._url(path), timeout=self.request_timeout)
        response.raise_for_status()
        return response.json()

    def _sync_profiles(self, force: bool = False):
        """Heartbeat safe local profile metadata without blocking job execution on API outages."""
        now = time.monotonic()
        if not force and now - self._last_profile_sync < 30:
            return
        catalog_fn = getattr(self.provider, "profile_catalog", None)
        if not callable(catalog_fn):
            return
        try:
            catalog = catalog_fn()
            self._post_json("/api/ai-production/worker/profiles/heartbeat", {
                "worker_id": self.worker_id,
                "worker_name": self.worker_name,
                "default_profile_id": catalog["default_profile_id"],
                "profiles": catalog["profiles"],
            })
            self._last_profile_sync = now
        except Exception:
            LOG.exception("Could not publish AI generation profiles; will retry.")

    def _update(self, job_id: str, status: str, progress: int = 0, **extra):
        payload = {"status": status, "progress": max(0, min(100, int(progress))), **extra}
        return self._post_json(f"/api/ai-production/worker/jobs/{job_id}/update", payload)

    def _job_status(self, job_id: str) -> str:
        return self._get_json(f"/api/ai-production/worker/jobs/{job_id}/status")["status"]

    def _cancelled(self, job_id: str) -> bool:
        return self._job_status(job_id) in {"cancel_requested", "cancelled"}

    def _download_resources(self, manifest: dict, base_url: str | None, job_dir: Path) -> dict[str, Path]:
        media_dir = job_dir / "media"
        media_dir.mkdir(parents=True, exist_ok=True)
        resources = _walk_resources(manifest)
        files: dict[str, Path] = {}
        allowed_hosts = {urlparse(self.api_url).netloc.lower()}
        if base_url:
            allowed_hosts.add(urlparse(base_url).netloc.lower())
        for record in resources:
            if not self._is_active_job(job_dir.name):
                raise RuntimeError("AI job is no longer active.")
            url = record["download_url"]
            if not url.startswith(("https://", "http://")):
                if not base_url:
                    raise ValueError("Relative signed media URLs require media_base_url or STORYFORGE_API_URL.")
                url = urljoin(base_url.rstrip("/") + "/", url.lstrip("/"))
            media_host = urlparse(url).netloc.lower()
            if media_host not in allowed_hosts:
                raise ValueError(f"Refusing to send worker credentials to an untrusted media host: {media_host}.")
            destination = media_dir / f"{record['id']}{_safe_extension(record)}"
            if destination.is_file() and _sha256(destination) == record["sha256"]:
                files[record["id"]] = destination
                continue
            digest = hashlib.sha256()
            temporary = destination.with_suffix(destination.suffix + ".part")
            try:
                with self.session.get(url, stream=True, timeout=self.request_timeout) as response:
                    response.raise_for_status()
                    with temporary.open("wb") as target:
                        for chunk in response.iter_content(chunk_size=1024 * 1024):
                            if not chunk:
                                continue
                            target.write(chunk)
                            digest.update(chunk)
                if digest.hexdigest() != record["sha256"]:
                    raise ValueError(f"SHA-256 mismatch for pinned media resource {record['id']}.")
                temporary.replace(destination)
            except Exception:
                temporary.unlink(missing_ok=True)
                raise
            files[record["id"]] = destination
        return files

    def _is_active_job(self, job_id: str) -> bool:
        return self._job_status(job_id) in {"claimed", "processing"}

    def _upload_output(self, job_id: str, output: dict):
        path = Path(output["path"])
        data = {
            "duration_ms": str(int(output["duration_ms"])),
            "width": str(int(output["width"])),
            "height": str(int(output["height"])),
            "provider_name": str(output.get("provider_name") or ""),
            "model_name": str(output.get("model_name") or ""),
        }
        with path.open("rb") as stream:
            response = self.session.post(
                self._url(f"/api/ai-production/worker/jobs/{job_id}/output"),
                data=data, files={"file": (path.name, stream, "video/mp4")},
                timeout=self.request_timeout,
            )
        response.raise_for_status()
        return response.json()

    def process_claim(self, claim: dict) -> dict:
        job = claim["job"]
        package = claim["package"]
        job_id = str(job["id"])
        job_dir = self.work_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        remote_job_id = None
        last_progress = {"value": -1, "time": 0.0}

        def report_progress(value: int):
            value = max(1, min(94, int(value)))
            now = time.monotonic()
            self._sync_profiles()
            if value != last_progress["value"] and (value >= last_progress["value"] or now - last_progress["time"] >= 5):
                self._update(job_id, "processing", value, remote_job_id=remote_job_id,
                             provider_name=getattr(self.provider, "name", "ComfyUI"))
                last_progress.update(value=value, time=now)

        try:
            self._update(job_id, "claimed", 0)
            if self._cancelled(job_id):
                self._update(job_id, "cancelled", 0, error_message="Cancelled before generation started.")
                return {"status": "cancelled", "job_id": job_id}
            self._update(job_id, "processing", 1)
            manifest = package.get("manifest") or {}
            media_files = self._download_resources(manifest, claim.get("media_base_url"), job_dir)
            if self._cancelled(job_id):
                self._update(job_id, "cancelled", 1, error_message="Cancelled while downloading pinned media.")
                return {"status": "cancelled", "job_id": job_id}
            # Keep all checksum-verified media available to provider-specific
            # conditioning adapters; each adapter selects supported media types.
            provider_media_files = media_files
            generation_request = _without_signed_urls(package["generation_request"])
            shot = generation_request.get("shot") or {}
            constraints = shot.get("generation_constraints") or {}
            metrics_path = os.environ.get(
                "STORYFORGE_AI_WORKER_METRICS_FILE",
                str(self.work_dir / "metrics" / "generation-metrics.jsonl"),
            )
            metric_metadata = {
                "worker_id": self.worker_id,
                "provider": getattr(self.provider, "name", "unknown"),
                "profile_id": constraints.get("profile_id"),
                "requested_model": (generation_request.get("generation") or {}).get("model"),
                "shot_key": shot.get("key"),
                "width": constraints.get("width"),
                "height": constraints.get("height"),
                "frame_count": constraints.get("frame_count"),
                "frame_rate": constraints.get("frame_rate"),
                "reference_image_count": sum(1 for record in _walk_resources(manifest) if _is_image(record)),
                "job_id": job_id,
            }
            with GenerationMetrics(metrics_path, metric_metadata) as metrics:
                output = self.provider.render(
                    generation_request, provider_media_files, job_dir / "output",
                    cancelled=lambda: self._cancelled(job_id),
                    progress=report_progress,
                )
                metrics.set_output({
                    "provider_name": output.get("provider_name"),
                    "model_name": output.get("model_name"),
                    "duration_ms": output.get("duration_ms"),
                    "width": output.get("width"),
                    "height": output.get("height"),
                    "file_size_bytes": Path(output["path"]).stat().st_size if output.get("path") else None,
                })
            remote_job_id = output.get("remote_job_id")
            if self._cancelled(job_id):
                self._update(job_id, "cancelled", 94, remote_job_id=remote_job_id,
                             provider_name=output.get("provider_name"), model_name=output.get("model_name"),
                             error_message="Cancelled after provider generation; output was not ingested.")
                return {"status": "cancelled", "job_id": job_id}
            self._update(job_id, "processing", 96, remote_job_id=remote_job_id,
                         provider_name=output.get("provider_name"), model_name=output.get("model_name"))
            uploaded = self._upload_output(job_id, output)
            return {"status": uploaded.get("status", "review"), "job_id": job_id, "output": uploaded.get("output")}
        except Exception as exc:
            try:
                current_status = self._job_status(job_id)
            except Exception:
                current_status = "unknown"
            if current_status in TERMINAL_STATES:
                LOG.exception("AI production job %s encountered an error after reaching %s", job_id, current_status)
                return {"status": current_status, "job_id": job_id, "error": str(exc)}
            final_status = "cancelled" if current_status == "cancel_requested" else "failed"
            LOG.exception("AI production job %s failed", job_id)
            try:
                self._update(job_id, final_status, int(job.get("progress") or 0),
                             remote_job_id=remote_job_id, provider_name=getattr(self.provider, "name", "ComfyUI"),
                             error_message=str(exc)[:10000])
            except Exception:
                LOG.exception("Could not report failure for AI production job %s", job_id)
            return {"status": final_status, "job_id": job_id, "error": str(exc)}

    def run_once(self):
        self._sync_profiles()
        claim = self._post_json("/api/ai-production/worker/claim", {})
        if not claim.get("job"):
            return None
        return self.process_claim(claim)

    def run_forever(self):
        LOG.info("StoryForge AI worker started; API=%s", self.api_url)
        while True:
            try:
                result = self.run_once()
                if result is None:
                    time.sleep(self.poll_seconds)
            except KeyboardInterrupt:
                raise
            except Exception:
                LOG.exception("AI worker poll failed; retrying in %.1f seconds", self.poll_seconds)
                time.sleep(self.poll_seconds)


def main():
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    StoryForgeAIWorker.from_env().run_forever()


if __name__ == "__main__":
    main()
