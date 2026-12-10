from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    server_url: str
    enrollment_token: str
    name: str
    state_file: Path
    models: tuple[str, ...]
    capabilities: tuple[str, ...]
    max_parallel_jobs: int
    poll_seconds: float
    adapter: str
    work_dir: Path

    @classmethod
    def from_env(cls) -> "Config":
        server = os.environ.get("STORYFORGE_SERVER_URL", "").rstrip("/")
        enrollment = os.environ.get("STORYFORGE_NODE_ENROLLMENT_TOKEN", "")
        if not server:
            raise ValueError("STORYFORGE_SERVER_URL is required")
        if not enrollment and not (Path(os.environ.get("STORYFORGE_NODE_STATE", "~/.storyforge-node/state.json")).expanduser().exists()):
            raise ValueError("STORYFORGE_NODE_ENROLLMENT_TOKEN is required for first enrollment")
        return cls(
            server_url=server,
            enrollment_token=enrollment,
            name=os.environ.get("STORYFORGE_NODE_NAME", os.uname().nodename if hasattr(os, "uname") else "storyforge-node"),
            state_file=Path(os.environ.get("STORYFORGE_NODE_STATE", "~/.storyforge-node/state.json")).expanduser(),
            models=tuple(x.strip() for x in os.environ.get("STORYFORGE_NODE_MODELS", "mock").split(",") if x.strip()),
            capabilities=tuple(x.strip() for x in os.environ.get("STORYFORGE_NODE_CAPABILITIES", "scene-render").split(",") if x.strip()),
            max_parallel_jobs=max(1, int(os.environ.get("STORYFORGE_NODE_MAX_PARALLEL_JOBS", "1"))),
            poll_seconds=max(1.0, float(os.environ.get("STORYFORGE_NODE_POLL_SECONDS", "5"))),
            adapter=os.environ.get("STORYFORGE_NODE_ADAPTER", "storyforge_node.adapters.mock:MockAdapter"),
            work_dir=Path(os.environ.get("STORYFORGE_NODE_WORK_DIR", "~/.storyforge-node/jobs")).expanduser(),
        )


def load_state(path: Path) -> dict | None:
    if not path.exists():
        return None
    if os.name == "posix" and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise PermissionError(f"Node credential file {path} is accessible by group/others; run chmod 600")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not data.get("node_id") or not data.get("token"):
        raise ValueError("Node state file is missing node_id or token")
    return data


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
    if os.name == "posix":
        temporary.chmod(0o600)
    temporary.replace(path)
    if os.name == "posix":
        path.chmod(0o600)
