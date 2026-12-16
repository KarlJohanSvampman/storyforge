from __future__ import annotations

import json
import http.client
import mimetypes
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any


class ApiError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"StoryForge API {status}: {message}")
        self.status = status


class Client:
    def __init__(self, base_url: str, node_id: str | None = None, token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.node_id = node_id
        self.token = token

    def request(self, method: str, path: str, body: dict | None = None, *, enrollment: str | None = None, lease: str | None = None) -> Any:
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if enrollment:
            headers["X-Node-Enrollment-Token"] = enrollment
        if lease:
            headers["X-Job-Lease-Token"] = lease
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            raise ApiError(exc.code, detail) from exc

    def enroll(self, payload: dict, enrollment_token: str) -> dict:
        return self.request("POST", "/api/render-nodes/register", payload, enrollment=enrollment_token)

    def heartbeat(self, inventory: dict) -> dict:
        return self.request("POST", f"/api/render-nodes/{self.node_id}/heartbeat", inventory)

    def claim(self) -> dict | None:
        return self.request("POST", f"/api/render-nodes/{self.node_id}/claim", {})

    def job_action(self, job_id: str, action: str, lease: str, payload: dict | None = None) -> dict:
        return self.request("POST", f"/api/render-nodes/{self.node_id}/jobs/{job_id}/{action}", payload or {}, lease=lease)

    def download_character_reference(self, job_id: str, asset_id: str, lease: str, destination: str | Path) -> Path:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        endpoint = (
            f"/api/render-nodes/{self.node_id}/jobs/{job_id}/inputs/"
            f"character-references/{asset_id}"
        )
        headers = {"Authorization": f"Bearer {self.token}", "X-Job-Lease-Token": lease}
        request = urllib.request.Request(self.base_url + endpoint, headers=headers, method="GET")
        temporary = target.with_suffix(target.suffix + ".part")
        try:
            with urllib.request.urlopen(request, timeout=120) as response, temporary.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
            temporary.replace(target)
            return target
        except urllib.error.HTTPError as exc:
            temporary.unlink(missing_ok=True)
            detail = exc.read().decode("utf-8", "replace")
            raise ApiError(exc.code, detail) from exc
        except Exception:
            temporary.unlink(missing_ok=True)
            raise


    def _download_input(self, job_id: str, lease: str, endpoint: str, destination: str | Path) -> Path:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        headers = {"Authorization": f"Bearer {self.token}", "X-Job-Lease-Token": lease}
        request = urllib.request.Request(self.base_url + endpoint, headers=headers, method="GET")
        temporary = target.with_suffix(target.suffix + ".part")
        try:
            with urllib.request.urlopen(request, timeout=300) as response, temporary.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
            temporary.replace(target)
            return target
        except urllib.error.HTTPError as exc:
            temporary.unlink(missing_ok=True)
            detail = exc.read().decode("utf-8", "replace")
            raise ApiError(exc.code, detail) from exc
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

    def download_ai_production_output(self, job_id: str, source_job_id: str, lease: str, destination: str | Path) -> Path:
        endpoint = (
            f"/api/render-nodes/{self.node_id}/jobs/{job_id}/inputs/"
            f"ai-production-outputs/{source_job_id}"
        )
        return self._download_input(job_id, lease, endpoint, destination)

    def download_production_media(self, job_id: str, asset_id: str, lease: str, destination: str | Path) -> Path:
        endpoint = (
            f"/api/render-nodes/{self.node_id}/jobs/{job_id}/inputs/"
            f"production-media/{asset_id}"
        )
        return self._download_input(job_id, lease, endpoint, destination)

    def upload_artifact(self, job_id: str, lease: str, file_path: str | Path) -> dict:
        path = Path(file_path)
        boundary = "storyforge-" + uuid.uuid4().hex
        filename = path.name.replace('"', "")
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        prefix = (
            f"--{boundary}\\r\\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\\r\\n'
            f"Content-Type: {content_type}\\r\\n\\r\\n"
        ).encode()
        suffix = f"\\r\\n--{boundary}--\\r\\n".encode()
        parsed = urllib.parse.urlsplit(self.base_url)
        connection_type = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        connection = connection_type(parsed.hostname, parsed.port, timeout=120)
        endpoint = f"{parsed.path.rstrip('/')}/api/render-nodes/{self.node_id}/jobs/{job_id}/artifact"
        connection.putrequest("POST", endpoint)
        connection.putheader("Authorization", f"Bearer {self.token}")
        connection.putheader("X-Job-Lease-Token", lease)
        connection.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
        connection.putheader("Content-Length", str(len(prefix) + path.stat().st_size + len(suffix)))
        connection.endheaders()
        try:
            connection.send(prefix)
            with path.open("rb") as source:
                while chunk := source.read(1024 * 1024):
                    connection.send(chunk)
            connection.send(suffix)
            response = connection.getresponse()
            raw = response.read()
            if response.status >= 400:
                raise ApiError(response.status, raw.decode("utf-8", "replace"))
            return json.loads(raw) if raw else {}
        finally:
            connection.close()
