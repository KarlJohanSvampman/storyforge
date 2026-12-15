from __future__ import annotations

import json
import mimetypes
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from storyforge_node.adapters import RenderContext


def build_conditioning_prompt(manifest: dict) -> str:
    """Turn immutable StoryForge scene snapshots into a readable provider prompt."""
    sections: list[str] = []
    for index, clip in enumerate(manifest.get("clips", []), start=1):
        lines = [f"SHOT {index}: {clip.get('scene_title') or 'Untitled scene'}"]
        environment = clip.get("environment_snapshot") or {}
        for label, key in (
            ("Location", "name"), ("Environment", "description"),
            ("Visual direction", "visual_notes"), ("Era", "time_period"),
            ("Weather and conditions", "scene_conditions"),
            ("Environment elements", "environment_elements"),
            ("Spatial layout", "layout_map"),
        ):
            value = environment.get(key)
            if value not in (None, "", [], {}):
                lines.append(f"{label}: {json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value}")
        for character in clip.get("character_identity", []):
            name = character.get("character_name") or character.get("character_id") or "Unnamed character"
            lines.append(f"Character: {name}")
            for label, key in (
                ("Appearance", "appearance"), ("Wardrobe", "wardrobe"),
                ("Performance direction", "performance"),
            ):
                value = character.get(key)
                if value not in (None, "", [], {}):
                    lines.append(f"{label}: {json.dumps(value, ensure_ascii=False)}")
            guidance = character.get("prompt_guidance")
            if guidance:
                lines.append(f"Character-specific guidance: {guidance}")
        camera = clip.get("camera_snapshot")
        if camera:
            lines.append(f"Camera direction: {json.dumps(camera, ensure_ascii=False)}")
        effects = clip.get("effects")
        if effects:
            lines.append(f"Visual effects: {json.dumps(effects, ensure_ascii=False)}")
        sections.append("\n".join(lines))
    if not sections:
        raise ValueError("The render manifest contains no scene clips to condition.")
    return (
        "Create a coherent cinematic scene sequence. Preserve character identity, "
        "facial features, wardrobe and visual continuity across shots. Follow the "
        "environment, camera and performance directions below.\n\n"
        + "\n\n".join(sections)
    )


class ComfyUIAdapter:
    """ComfyUI API adapter driven by a user-supplied API-format workflow template.

    Template placeholders:
      {{storyforge.prompt}}
      {{storyforge.negative_prompt}}
      {{storyforge.reference:<asset UUID>}}
    """

    model_ids = ("comfyui-video",)

    def __init__(self):
        self.base_url = os.environ.get("STORYFORGE_COMFYUI_URL", "").rstrip("/")
        workflow_path = os.environ.get("STORYFORGE_COMFYUI_WORKFLOW", "")
        self.timeout = max(60, int(os.environ.get("STORYFORGE_COMFYUI_TIMEOUT_SECONDS", "7200")))
        self.negative_prompt = os.environ.get("STORYFORGE_COMFYUI_NEGATIVE_PROMPT", "")
        if not self.base_url:
            raise ValueError("STORYFORGE_COMFYUI_URL is required for the ComfyUI adapter.")
        if not workflow_path:
            raise ValueError("STORYFORGE_COMFYUI_WORKFLOW must point to an API-format workflow JSON file.")
        self.workflow_path = Path(workflow_path).expanduser()
        if not self.workflow_path.is_file():
            raise ValueError(f"ComfyUI workflow file does not exist: {self.workflow_path}")

    def _request(self, path: str, data: bytes | None = None, content_type: str | None = None) -> bytes:
        headers = {}
        if content_type:
            headers["Content-Type"] = content_type
        request = urllib.request.Request(self.base_url + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=min(self.timeout, 120)) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            raise RuntimeError(f"ComfyUI API returned HTTP {exc.code}: {detail[:2000]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Could not reach ComfyUI at {self.base_url}: {exc}") from exc

    def _download_output(self, path: str, destination: Path) -> None:
        request = urllib.request.Request(self.base_url + path)
        temporary = destination.with_suffix(destination.suffix + ".part")
        try:
            with urllib.request.urlopen(request, timeout=min(self.timeout, 120)) as response, temporary.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
            if temporary.stat().st_size == 0:
                raise RuntimeError("ComfyUI returned an empty MP4 output.")
            temporary.replace(destination)
        except urllib.error.HTTPError as exc:
            temporary.unlink(missing_ok=True)
            detail = exc.read().decode("utf-8", "replace")
            raise RuntimeError(f"ComfyUI output download failed with HTTP {exc.code}: {detail[:2000]}") from exc
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

    def _upload_reference(self, reference: dict) -> str:
        source = Path(reference["local_path"])
        content_type = str(reference.get("content_type") or mimetypes.guess_type(source.name)[0] or "application/octet-stream")
        extension = mimetypes.guess_extension(content_type) or ".bin"
        filename = f"storyforge-{reference['asset_id']}{extension}"
        boundary = "----StoryForge" + uuid.uuid4().hex
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8") + source.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
        result = json.loads(self._request(
            "/upload/image", body, f"multipart/form-data; boundary={boundary}",
        ))
        name = str(result.get("name") or "")
        if not name:
            raise RuntimeError("ComfyUI did not return an uploaded reference image name.")
        subfolder = str(result.get("subfolder") or "").strip("/")
        return f"{subfolder}/{name}" if subfolder else name

    @staticmethod
    def _replace_placeholders(value: Any, replacements: dict[str, str]) -> Any:
        if isinstance(value, dict):
            return {key: ComfyUIAdapter._replace_placeholders(item, replacements) for key, item in value.items()}
        if isinstance(value, list):
            return [ComfyUIAdapter._replace_placeholders(item, replacements) for item in value]
        if isinstance(value, str):
            for token, replacement in replacements.items():
                value = value.replace(token, replacement)
            if "{{storyforge." in value:
                raise ValueError(f"Unresolved StoryForge workflow placeholder: {value[:160]}")
            return value
        return value

    def _wait_for_video(self, prompt_id: str, context: RenderContext) -> dict:
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if context.cancelled():
                raise RuntimeError("Render lease was lost while waiting for ComfyUI.")
            payload = json.loads(self._request(f"/history/{urllib.parse.quote(prompt_id)}"))
            record = payload.get(prompt_id)
            if record:
                status = record.get("status") or {}
                if status.get("status_str") == "error" or status.get("completed") is False and status.get("messages"):
                    raise RuntimeError(f"ComfyUI workflow failed: {json.dumps(status.get('messages', []))[-3000:]}")
                if status.get("completed") or record.get("outputs"):
                    for node_output in (record.get("outputs") or {}).values():
                        for output_type in ("videos", "gifs", "images"):
                            for item in node_output.get(output_type, []):
                                filename = str(item.get("filename") or "")
                                if filename.lower().endswith(".mp4"):
                                    return item
            context.report_progress(70)
            time.sleep(1.5)
        raise TimeoutError(f"ComfyUI did not finish render {prompt_id} within {self.timeout} seconds.")

    @staticmethod
    def _probe_video(path: Path) -> tuple[int, int, int]:
        try:
            result = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=width,height:format=duration",
                    "-of", "json", str(path),
                ],
                capture_output=True, text=True, check=False, timeout=30,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("ComfyUI adapter requires ffprobe (install FFmpeg on the Render Node).") from exc
        if result.returncode != 0:
            raise RuntimeError(f"Could not inspect ComfyUI MP4 output: {result.stderr[-2000:]}")
        metadata = json.loads(result.stdout or "{}")
        streams = metadata.get("streams") or []
        duration = float((metadata.get("format") or {}).get("duration") or 0)
        if not streams or duration <= 0:
            raise RuntimeError("ComfyUI output has no valid video stream or duration.")
        width, height = int(streams[0].get("width") or 0), int(streams[0].get("height") or 0)
        if width <= 0 or height <= 0:
            raise RuntimeError("ComfyUI output has invalid video dimensions.")
        return round(duration * 1000), width, height

    def render(self, context: RenderContext) -> dict:
        manifest = context.job.get("manifest_json") or {}
        context.report_progress(5)
        workflow = json.loads(self.workflow_path.read_text(encoding="utf-8"))
        if not isinstance(workflow, dict) or not workflow:
            raise ValueError("ComfyUI workflow must be a non-empty API-format object.")
        replacements = {
            "{{storyforge.prompt}}": build_conditioning_prompt(manifest),
            "{{storyforge.negative_prompt}}": self.negative_prompt,
        }
        references: dict[str, dict] = {}
        for clip in manifest.get("clips", []):
            for character in clip.get("character_identity", []):
                for reference in character.get("references", []):
                    references[str(reference["asset_id"])] = reference
        for index, reference in enumerate(references.values(), start=1):
            if context.cancelled():
                raise RuntimeError("Render lease was lost while preparing ComfyUI inputs.")
            uploaded_name = self._upload_reference(reference)
            replacements[f"{{{{storyforge.reference:{reference['asset_id']}}}}}"] = uploaded_name
            context.report_progress(min(25, 5 + index * 2))
        workflow = self._replace_placeholders(workflow, replacements)
        queued = json.loads(self._request(
            "/prompt", json.dumps({"prompt": workflow}).encode("utf-8"), "application/json",
        ))
        prompt_id = str(queued.get("prompt_id") or "")
        if not prompt_id:
            raise RuntimeError(f"ComfyUI did not accept the workflow: {json.dumps(queued)[:2000]}")
        context.report_progress(30)
        output = self._wait_for_video(prompt_id, context)
        query = urllib.parse.urlencode({
            "filename": output["filename"],
            "subfolder": output.get("subfolder") or "",
            "type": output.get("type") or "output",
        })
        context.work_dir.mkdir(parents=True, exist_ok=True)
        target = context.work_dir / "comfyui-scene-render.mp4"
        self._download_output(f"/view?{query}", target)
        duration_ms, width, height = self._probe_video(target)
        context.report_progress(95)
        return {
            "adapter": "comfyui-video",
            "provider_job_id": prompt_id,
            "artifact": {"kind": "video/mp4", "local_path": str(target)},
            "duration_ms": duration_ms,
            "width": width,
            "height": height,
            "metadata": {
                "provider": "ComfyUI",
                "workflow": self.workflow_path.name,
                "reference_count": len(references),
                "manifest_sha256": context.job.get("manifest_sha256"),
            },
        }


def create_adapter():
    return ComfyUIAdapter()
