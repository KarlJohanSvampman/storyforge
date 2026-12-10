from __future__ import annotations

import json
import urllib.error
import urllib.request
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
