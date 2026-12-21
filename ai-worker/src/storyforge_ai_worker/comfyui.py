from __future__ import annotations

import gzip
import json
import mimetypes
import re
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable


def build_shot_prompt(request: dict) -> str:
    """Build one-shot conditioning text from StoryForge's provider-neutral request."""
    shot = request.get("shot") or {}
    sections = request.get("sections") or {}
    instructions = request.get("instructions") or []
    lines = [
        "Generate exactly one photorealistic live-action shot.",
        f"Shot: {shot.get('title') or shot.get('key') or 'Untitled shot'}",
        f"Duration target: {shot.get('duration_ms', 'unspecified')} milliseconds",
    ]
    for label, value in (
        ("Director intent", shot.get("intent")),
        ("Shot prompt", request.get("prompt_text") or shot.get("prompt")),
        ("Camera specification", shot.get("camera")),
        ("Generation constraints", shot.get("generation_constraints")),
        ("Scene and story context", sections),
        ("Environment", request.get("environment")),
        ("Character identity and performance", request.get("characters")),
        ("Scene blocking", request.get("scene_blocking")),
        ("Continuity references and policy", request.get("continuity")),
        ("Performance guidance", request.get("performances")),
        ("Production assets", request.get("production_assets")),
        ("Previsualization guidance", request.get("previs")),
        ("Audio references (editorial guidance only)", request.get("audio")),
    ):
        if value not in (None, "", [], {}):
            rendered = json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else str(value)
            lines.append(f"{label}: {rendered}")
    lines.extend(f"Production instruction: {item}" for item in instructions if item)
    lines.append(
        "Maintain the exact identity, facial structure, hairstyle, wardrobe and props in the supplied "
        "approved character and previous-shot references. Respect the supplied environment and blocking. "
        "Do not add titles, subtitles, watermarks, or unrelated characters."
    )
    return "\n".join(lines)


def _replace(value: Any, replacements: dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: _replace(item, replacements) for key, item in value.items()}
    if isinstance(value, list):
        return [_replace(item, replacements) for item in value]
    if isinstance(value, str):
        for token, replacement in replacements.items():
            value = value.replace(token, replacement)
        if "{{storyforge." in value:
            raise ValueError(f"Unresolved StoryForge workflow placeholder: {value[:160]}")
    return value


def _strings(value: Any):
    if isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)
    elif isinstance(value, str):
        yield value


def validate_workflow_template(workflow: Any, available_reference_ids: set[str] | None = None,
                               available_video_ids: set[str] | None = None) -> None:
    """Fail fast unless an API prompt graph can accept this shot's inputs."""
    if not isinstance(workflow, dict) or not workflow:
        raise ValueError("ComfyUI workflow must be a non-empty API-format prompt graph.")
    if not all(isinstance(node, dict) and isinstance(node.get("inputs"), dict)
               for node in workflow.values()):
        raise ValueError("ComfyUI workflow must use API-format nodes with inputs objects.")
    values = list(_strings(workflow))
    prompt_slots = sum(value.count("{{storyforge.prompt_text}}") for value in values)
    if prompt_slots != 1:
        raise ValueError(
            "ComfyUI workflow must contain {{storyforge.prompt_text}} exactly once "
            "in its positive text-conditioning input."
        )
    reference_ids: set[str] = set()
    for value in values:
        if "{{storyforge." not in value:
            continue
        tokens = re.findall(r"{{storyforge\.[^}]*}}", value)
        for token in tokens:
            if token in {"{{storyforge.prompt_text}}", "{{storyforge.negative_prompt}}",
                         "{{storyforge.width}}", "{{storyforge.height}}",
                         "{{storyforge.frames}}", "{{storyforge.seed}}", "{{storyforge.fps}}"}:
                continue
            match = re.fullmatch(r"{{storyforge\.reference:([^{}]+)}}", token)
            if match:
                reference_ids.add(match.group(1))
                continue
            video_match = re.fullmatch(r"{{storyforge\.video_frame:([^{}:]+):(0|1|2)}}", token)
            performance_match = re.fullmatch(r"{{storyforge\.performance:([^{}:]+):(body|face|face_morphs)}}", token)
            if performance_match:
                continue
            if video_match:
                reference_ids.add(video_match.group(1))
                continue
            raise ValueError(f"Unsupported or malformed StoryForge workflow placeholder: {token}")
    requested_videos = {
        match.group(1)
        for value in values
        for match in re.finditer(r"{{storyforge\.video_frame:([^{}:]+):(0|1|2)}}", value)
    }
    if available_reference_ids is not None:
        missing = sorted(reference_ids - requested_videos - available_reference_ids)
        if missing:
            raise ValueError(
                "ComfyUI workflow references are not present in the immutable shot package: "
                + ", ".join(missing)
            )
    if available_video_ids is not None:
        missing_videos = sorted(requested_videos - available_video_ids)
        if missing_videos:
            raise ValueError(
                "ComfyUI video references are not present in the immutable shot package: "
                + ", ".join(missing_videos)
            )
    return None



def _performance_slots(request: dict) -> dict[str, set[str]]:
    slots: dict[str, set[str]] = {}
    characters_by_cast = {
        str((item.get("cast_member_instance") or {}).get("id") or ""): item
        for item in request.get("characters") or []
    }
    for performance in request.get("performances") or []:
        composition_id = str(performance.get("composition_id") or "")
        if not composition_id:
            continue
        channels = set()
        if (performance.get("body") or {}).get("capture_chunks"):
            channels.add("body")
        if (performance.get("facial") or {}).get("capture_chunks"):
            channels.add("face")
            character = characters_by_cast.get(str(performance.get("cast_member_instance_id") or "")) or {}
            asset = character.get("production_asset") or {}
            if (asset.get("facial_rig_profile") or {}).get("profile"):
                channels.add("face_morphs")
        if channels:
            slots[composition_id] = channels
    return slots


def _build_performance_conditioning(request: dict, media_files: dict[str, Path]) -> dict[str, str]:
    """Decode pinned gzip capture chunks into provider-neutral JSON workflow inputs."""
    replacements: dict[str, str] = {}
    total_bytes = 0
    characters_by_cast = {
        str((item.get("cast_member_instance") or {}).get("id") or ""): item
        for item in request.get("characters") or []
    }

    def samples_for(take: dict, label: str) -> list[dict]:
        nonlocal total_bytes
        samples = []
        previous = -1
        for chunk in sorted(take.get("capture_chunks") or [], key=lambda item: int(item.get("index", 0))):
            resource_id = str(chunk.get("id") or "")
            path = media_files.get(resource_id)
            if not resource_id or path is None or not path.is_file():
                raise ValueError(f"Pinned {label} performance chunk {resource_id or '(missing id)'} was not downloaded.")
            try:
                raw = gzip.decompress(path.read_bytes())
                total_bytes += len(raw)
                if total_bytes > 8 * 1024 * 1024:
                    raise ValueError("Combined motion-conditioning data exceeds the 8 MiB safety limit.")
                decoded = json.loads(raw.decode("utf-8"))
            except (OSError, EOFError, gzip.BadGzipFile, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(f"Pinned {label} performance chunk {resource_id} is not valid gzip JSON.") from exc
            if not isinstance(decoded, list):
                raise ValueError(f"Pinned {label} performance chunk {resource_id} must contain a sample array.")
            for sample in decoded:
                timestamp = sample.get("timestamp_ms") if isinstance(sample, dict) else None
                if not isinstance(timestamp, int) or timestamp < previous:
                    raise ValueError(f"{label} performance samples must have monotonic integer timestamps.")
                previous = timestamp
                samples.append(sample)
        return samples

    for performance in request.get("performances") or []:
        composition_id = str(performance.get("composition_id") or "")
        if not composition_id:
            continue
        body, face = performance.get("body") or {}, performance.get("facial") or {}
        if body.get("capture_chunks"):
            envelope = {
                "schema": "storyforge.motion-conditioning", "version": 1, "channel": "body",
                "composition_id": composition_id,
                "offset_ms": int(performance.get("body_offset_ms") or 0),
                "duration_ms": body.get("duration_ms"),
                "coordinate_space": "actor-local-meters",
                "samples": samples_for(body, "body"),
            }
            replacements[f"{{{{storyforge.performance:{composition_id}:body}}}}"] = json.dumps(
                envelope, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if face.get("capture_chunks"):
            metadata = face.get("metadata") or {}
            envelope = {
                "schema": "storyforge.motion-conditioning", "version": 1, "channel": "face",
                "composition_id": composition_id,
                "offset_ms": int(performance.get("facial_offset_ms") or 0),
                "duration_ms": face.get("duration_ms"),
                "coordinate_space": metadata.get("coordinate_space") or "normalized_blendshape_intensity",
                "channel_schema": metadata.get("channel_schema") or "arkit-52",
                "samples": samples_for(face, "facial"),
            }
            replacements[f"{{{{storyforge.performance:{composition_id}:face}}}}"] = json.dumps(
                envelope, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            character = characters_by_cast.get(str(performance.get("cast_member_instance_id") or "")) or {}
            asset = character.get("production_asset") or {}
            rig_record = asset.get("facial_rig_profile") or {}
            rig_profile = rig_record.get("profile")
            if rig_profile:
                rig_envelope = {
                    **envelope,
                    "facial_rig": {
                        "asset_id": asset.get("id"),
                        "asset_version": asset.get("version"),
                        "asset_sha256": asset.get("sha256"),
                        "rig_signature": rig_record.get("rig_signature"),
                        "profile_revision": rig_record.get("revision"),
                        "profile": rig_profile,
                    },
                }
                replacements[f"{{{{storyforge.performance:{composition_id}:face_morphs}}}}"] = json.dumps(
                    rig_envelope, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return replacements

def _render_parameters(generation_request: dict, defaults: dict | None = None) -> dict[str, int]:
    """Read bounded, deterministic render controls from the immutable shot brief."""
    shot = generation_request.get("shot") or {}
    constraints = shot.get("generation_constraints") or {}
    defaults = defaults or {}
    if not isinstance(constraints, dict):
        raise ValueError("Shot generation_constraints must be an object.")

    def integer(name: str, default: int, minimum: int, maximum: int) -> int:
        value = constraints.get(name, defaults.get(name, default))
        if isinstance(value, bool):
            raise ValueError(f"Shot render parameter '{name}' must be an integer.")
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"Shot render parameter '{name}' must be an integer.")
        if isinstance(value, float) and value != parsed:
            raise ValueError(f"Shot render parameter '{name}' must be an integer.")
        if isinstance(value, str) and value.strip() != str(parsed):
            raise ValueError(f"Shot render parameter '{name}' must be an integer.")
        if parsed < minimum or parsed > maximum:
            raise ValueError(f"Shot render parameter '{name}' must be between {minimum} and {maximum}.")
        return parsed

    width = integer("width", 480, 64, 2048)
    height = integer("height", 272, 64, 2048)
    if width % 8 or height % 8:
        raise ValueError("Shot width and height must be multiples of 8 for the configured video workflow.")
    frames = integer("frame_count", 33, 1, 241)
    seed = integer("seed", 0, 0, 2**64 - 1)
    fps = integer("frame_rate", 24, 1, 60)
    return {"width": width, "height": height, "frames": frames, "seed": seed, "fps": fps}



def _video_reference_ids(value: Any):
    """Yield IDs for pinned video reference records."""
    if isinstance(value, dict):
        content_type = str(value.get("content_type") or "").lower()
        media_type = str(value.get("media_type") or "").lower()
        if value.get("id") and (content_type.startswith("video/") or media_type == "video"):
            yield str(value["id"])
        for child in value.values():
            yield from _video_reference_ids(child)
    elif isinstance(value, list):
        for child in value:
            yield from _video_reference_ids(child)


def _extract_video_keyframes(video_path: Path, work_dir: Path, count: int = 3) -> list[Path]:
    """Extract representative stills for image-conditioned workflows.

    These are visual anchors, not temporal/video-model conditioning. The
    workflow receives three independently addressable images at 10%, 50%
    and 90% of the source clip.
    """
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Video-reference conditioning requires FFprobe (install FFmpeg).") from exc
    if probe.returncode:
        raise RuntimeError(f"FFprobe could not inspect video reference: {probe.stderr[-1500:]}")
    try:
        duration = float(probe.stdout.strip())
    except ValueError as exc:
        raise ValueError(f"Video reference has an invalid duration: {video_path.name}") from exc
    if duration <= 0:
        raise ValueError(f"Video reference has no positive duration: {video_path.name}")
    work_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    fractions = (0.1, 0.5, 0.9)[:count]
    for index, fraction in enumerate(fractions):
        timestamp = min(duration * fraction, max(0, duration - 0.04))
        target = work_dir / f"video-reference-frame-{index}.png"
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
             "-ss", f"{timestamp:.3f}", "-i", str(video_path),
             "-frames:v", "1", "-update", "1", str(target)],
            capture_output=True, text=True, timeout=60, check=False,
        )
        if result.returncode or not target.is_file() or target.stat().st_size == 0:
            target.unlink(missing_ok=True)
            raise RuntimeError(f"Could not extract video reference frame {index}: {result.stderr[-1500:]}")
        frames.append(target)
    return frames

def _reference_ids(value: Any):
    """Yield IDs for pinned character and continuity reference records."""
    if isinstance(value, dict):
        content_type = str(value.get("content_type") or "").lower()
        media_type = str(value.get("media_type") or "").lower()
        if value.get("id") and (content_type.startswith("image/") or media_type == "image"):
            yield str(value["id"])
        for child in value.values():
            yield from _reference_ids(child)
    elif isinstance(value, list):
        for child in value:
            yield from _reference_ids(child)


class ComfyUIShotProvider:
    """Generate a single StoryForge AI shot using a user-configured ComfyUI API workflow.

    Workflow input placeholders:
      {{storyforge.prompt_text}}
      {{storyforge.negative_prompt}}
      {{storyforge.reference:<resource UUID>}}\n      {{storyforge.video_frame:<resource UUID>:0|1|2}}\n      {{storyforge.performance:<composition UUID>:body|face|face_morphs}}
    """

    name = "ComfyUI"

    def __init__(self, base_url: str | None = None, workflow_path: str | None = None,
                 timeout_seconds: int | None = None, negative_prompt: str | None = None,
                 profiles_path: str | None = None):
        self.base_url = (base_url or os.environ.get("STORYFORGE_COMFYUI_URL", "")).rstrip("/")
        path = workflow_path or os.environ.get("STORYFORGE_AI_COMFYUI_WORKFLOW", "")
        self.workflow_path = Path(path).expanduser() if path else None
        config_path = profiles_path or os.environ.get("STORYFORGE_AI_COMFYUI_PROFILES", "")
        self.profiles: dict[str, dict] = {}
        self.default_profile_id = ""
        if config_path:
            profile_file = Path(config_path).expanduser()
            if not profile_file.is_file():
                raise ValueError("STORYFORGE_AI_COMFYUI_PROFILES must point to a readable profile JSON file.")
            config = json.loads(profile_file.read_text(encoding="utf-8"))
            entries = config.get("profiles") if isinstance(config, dict) else None
            if not isinstance(entries, list) or not entries:
                raise ValueError("ComfyUI profile config must contain a non-empty profiles array.")
            for entry in entries:
                if not isinstance(entry, dict):
                    raise ValueError("Each ComfyUI profile must be an object.")
                profile_id = str(entry.get("id") or "").strip()
                workflow = str(entry.get("workflow_path") or "").strip()
                if not profile_id or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,63}", profile_id):
                    raise ValueError(f"Invalid ComfyUI profile id: {profile_id!r}.")
                if profile_id in self.profiles:
                    raise ValueError(f"Duplicate ComfyUI profile id: {profile_id}.")
                if not workflow:
                    raise ValueError(f"ComfyUI profile {profile_id} has no workflow_path.")
                workflow_file = Path(workflow).expanduser()
                if not workflow_file.is_file():
                    raise ValueError(f"Workflow for ComfyUI profile {profile_id} does not exist: {workflow_file}.")
                defaults = entry.get("default_parameters") or {}
                if not isinstance(defaults, dict):
                    raise ValueError(f"Default parameters for ComfyUI profile {profile_id} must be an object.")
                self.profiles[profile_id] = {
                    "name": str(entry.get("name") or profile_id),
                    "model_name": str(entry.get("model_name") or profile_id),
                    "workflow_path": workflow_file,
                    "default_parameters": defaults,
                }
            self.default_profile_id = str(config.get("default_profile_id") or "").strip()
            if self.default_profile_id not in self.profiles:
                raise ValueError("ComfyUI default_profile_id must identify one configured profile.")
        self.timeout = max(60, int(timeout_seconds or os.environ.get("STORYFORGE_COMFYUI_TIMEOUT_SECONDS", "7200")))
        self.negative_prompt = negative_prompt if negative_prompt is not None else os.environ.get("STORYFORGE_COMFYUI_NEGATIVE_PROMPT", "")
        if not self.base_url:
            raise ValueError("STORYFORGE_COMFYUI_URL is required.")
        if not self.profiles and (self.workflow_path is None or not self.workflow_path.is_file()):
            raise ValueError("Configure STORYFORGE_AI_COMFYUI_PROFILES or a valid STORYFORGE_AI_COMFYUI_WORKFLOW.")

    def profile_catalog(self) -> dict:
        """Expose display-safe metadata only; never disclose the local workflow path."""
        if self.profiles:
            profiles = [{
                "profile_id": profile_id,
                "name": profile["name"],
                "model_name": profile["model_name"],
                "default_parameters": {
                    key: value for key, value in (profile.get("default_parameters") or {}).items()
                    if key in {"width", "height", "frame_count", "frame_rate"}
                    and isinstance(value, int) and not isinstance(value, bool)
                },
            } for profile_id, profile in sorted(self.profiles.items())]
            return {"default_profile_id": self.default_profile_id, "profiles": profiles}
        return {
            "default_profile_id": "custom-comfyui-workflow",
            "profiles": [{
                "profile_id": "custom-comfyui-workflow",
                "name": "Custom ComfyUI workflow",
                "model_name": "configured-workflow",
                "default_parameters": {},
            }],
        }

    def _select_profile(self, generation_request: dict) -> tuple[str, dict]:
        constraints = ((generation_request.get("shot") or {}).get("generation_constraints") or {})
        requested_id = str(constraints.get("profile_id") or self.default_profile_id or "").strip()
        if self.profiles:
            profile = self.profiles.get(requested_id)
            if profile is None:
                raise ValueError(f"Unknown AI generation profile '{requested_id}'. Configure it on the worker.")
            return requested_id, profile
        if requested_id and requested_id not in {"legacy", "custom-comfyui-workflow"}:
            raise ValueError(f"AI generation profile '{requested_id}' requires a worker profile configuration.")
        return "custom-comfyui-workflow", {
            "name": "Custom ComfyUI workflow", "model_name": "configured-workflow",
            "workflow_path": self.workflow_path, "default_parameters": {},
        }

    def _request(self, path: str, data: bytes | None = None, content_type: str | None = None) -> bytes:
        headers = {"Content-Type": content_type} if content_type else {}
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base_url + path, data=data, headers=headers), timeout=min(self.timeout, 120)) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            raise RuntimeError(f"ComfyUI returned HTTP {exc.code}: {detail[:2000]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Could not reach ComfyUI at {self.base_url}: {exc}") from exc

    def _upload_reference(self, resource_id: str, path: Path) -> str:
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        extension = mimetypes.guess_extension(content_type) or path.suffix or ".bin"
        filename = f"storyforge-{resource_id}{extension}"
        boundary = "----StoryForge" + uuid.uuid4().hex
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        response = json.loads(self._request("/upload/image", body, f"multipart/form-data; boundary={boundary}"))
        name = str(response.get("name") or "")
        if not name:
            raise RuntimeError(f"ComfyUI did not accept reference image {resource_id}.")
        subfolder = str(response.get("subfolder") or "").strip("/")
        return f"{subfolder}/{name}" if subfolder else name

    def _wait_for_video(self, prompt_id: str, cancelled: Callable[[], bool], progress: Callable[[int], None]) -> dict:
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if cancelled():
                raise RuntimeError("StoryForge job cancellation was requested.")
            payload = json.loads(self._request(f"/history/{urllib.parse.quote(prompt_id)}"))
            record = payload.get(prompt_id)
            if record:
                status = record.get("status") or {}
                if status.get("status_str") == "error" or (status.get("completed") is False and status.get("messages")):
                    raise RuntimeError(f"ComfyUI shot generation failed: {json.dumps(status.get('messages', []))[-3000:]}")
                if status.get("completed") or record.get("outputs"):
                    for node in (record.get("outputs") or {}).values():
                        for kind in ("videos", "gifs", "images"):
                            for item in node.get(kind, []):
                                if str(item.get("filename") or "").lower().endswith(".mp4"):
                                    return item
            progress(70)
            time.sleep(1.5)
        raise TimeoutError(f"ComfyUI did not finish shot {prompt_id} within {self.timeout} seconds.")

    @staticmethod
    def _probe(path: Path) -> tuple[int, int, int]:
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                 "stream=width,height:format=duration", "-of", "json", str(path)],
                capture_output=True, text=True, timeout=30, check=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("The AI worker requires FFprobe (install FFmpeg).") from exc
        if result.returncode:
            raise RuntimeError(f"FFprobe could not inspect generated shot: {result.stderr[-2000:]}")
        data = json.loads(result.stdout or "{}")
        streams = data.get("streams") or []
        duration = float((data.get("format") or {}).get("duration") or 0)
        if not streams or duration <= 0:
            raise RuntimeError("Generated output has no valid video stream or duration.")
        width, height = int(streams[0].get("width") or 0), int(streams[0].get("height") or 0)
        if width <= 0 or height <= 0:
            raise RuntimeError("Generated output has invalid dimensions.")
        return round(duration * 1000), width, height

    def render(self, generation_request: dict, reference_files: dict[str, Path], work_dir: Path,
               cancelled: Callable[[], bool] = lambda: False,
               progress: Callable[[int], None] = lambda value: None) -> dict:
        profile_id, profile = self._select_profile(generation_request)
        workflow_path = profile["workflow_path"]
        workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
        ids = list(dict.fromkeys(_reference_ids(generation_request)))
        video_ids = list(dict.fromkeys(_video_reference_ids(generation_request)))
        performance_slots = _performance_slots(generation_request)
        validate_workflow_template(workflow, set(ids), set(video_ids))
        requested_performance = {
            (match.group(1), match.group(2))
            for value in _strings(workflow)
            for match in re.finditer(r"{{storyforge\.performance:([^{}:]+):(body|face|face_morphs)}}", value)
        }
        available_performance = {(composition_id, channel)
                                 for composition_id, channels in performance_slots.items()
                                 for channel in channels}
        missing_performance = sorted(requested_performance - available_performance)
        if missing_performance:
            raise ValueError("ComfyUI workflow performance inputs are not present in the immutable shot package: "
                             + ", ".join(f"{composition}:{channel}" for composition, channel in missing_performance))
        parameters = _render_parameters(generation_request, profile.get("default_parameters"))
        replacements = {
            "{{storyforge.prompt_text}}": build_shot_prompt(generation_request),
            "{{storyforge.negative_prompt}}": self.negative_prompt,
            **{f"{{{{storyforge.{key}}}}}": str(value) for key, value in parameters.items()},
            **_build_performance_conditioning(generation_request, reference_files),
        }
        total_assets = max(1, len(ids) + len(video_ids))
        completed_assets = 0
        for resource_id in ids:
            if cancelled():
                raise RuntimeError("StoryForge job cancellation was requested.")
            path = reference_files.get(resource_id)
            if path is None or not path.is_file():
                raise ValueError(f"Pinned shot reference {resource_id} was not downloaded by the worker.")
            replacements[f"{{{{storyforge.reference:{resource_id}}}}}"] = self._upload_reference(resource_id, path)
            completed_assets += 1
            progress(min(25, 5 + round(completed_assets / total_assets * 20)))
        for resource_id in video_ids:
            if cancelled():
                raise RuntimeError("StoryForge job cancellation was requested.")
            video_path = reference_files.get(resource_id)
            if video_path is None or not video_path.is_file():
                raise ValueError(f"Pinned video reference {resource_id} was not downloaded by the worker.")
            frame_dir = work_dir / "video-reference-frames" / resource_id
            frames = _extract_video_keyframes(video_path, frame_dir)
            for frame_index, frame_path in enumerate(frames):
                if cancelled():
                    raise RuntimeError("StoryForge job cancellation was requested.")
                upload_id = f"{resource_id}-frame-{frame_index}"
                replacements[f"{{{{storyforge.video_frame:{resource_id}:{frame_index}}}}}"] = self._upload_reference(upload_id, frame_path)
            completed_assets += 1
            progress(min(25, 5 + round(completed_assets / total_assets * 20)))
        prepared = _replace(workflow, replacements)
        queued = json.loads(self._request("/prompt", json.dumps({"prompt": prepared}).encode(), "application/json"))
        prompt_id = str(queued.get("prompt_id") or "")
        if not prompt_id:
            raise RuntimeError(f"ComfyUI rejected the shot workflow: {json.dumps(queued)[:2000]}")
        progress(30)
        output = self._wait_for_video(prompt_id, cancelled, progress)
        query = urllib.parse.urlencode({
            "filename": output["filename"], "subfolder": output.get("subfolder") or "",
            "type": output.get("type") or "output",
        })
        work_dir.mkdir(parents=True, exist_ok=True)
        target = work_dir / "generated-shot.mp4"
        temporary = target.with_suffix(".mp4.part")
        try:
            with urllib.request.urlopen(self.base_url + f"/view?{query}", timeout=min(self.timeout, 120)) as response, temporary.open("wb") as stream:
                while chunk := response.read(1024 * 1024):
                    stream.write(chunk)
            if not temporary.is_file() or temporary.stat().st_size == 0:
                raise RuntimeError("ComfyUI returned an empty shot video.")
            temporary.replace(target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        duration_ms, width, height = self._probe(target)
        progress(95)
        return {
            "provider_name": self.name, "model_name": str(profile.get("model_name") or (generation_request.get("generation") or {}).get("model") or "configured-workflow"),
            "remote_job_id": prompt_id, "path": target,
            "duration_ms": duration_ms, "width": width, "height": height,
            "metadata": {"profile_id": profile_id, "profile_name": profile.get("name"), "workflow": workflow_path.name, "reference_count": len(ids), **parameters},
        }
