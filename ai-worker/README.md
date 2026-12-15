# StoryForge AI shot worker provider

This package contains the ComfyUI provider used by the standalone AI shot worker.
It consumes the provider-neutral `generation_request` returned by
`POST /api/ai-production/worker/claim` and generates **one shot per request**.
It does not render a whole scene sequence.

## Configuration

The worker host needs Python 3.11+ and FFmpeg/FFprobe installed.

- `STORYFORGE_COMFYUI_URL`: ComfyUI base URL, for example `http://127.0.0.1:8188`.
- `STORYFORGE_AI_COMFYUI_WORKFLOW`: path to an API-format ComfyUI workflow JSON file.
- `STORYFORGE_COMFYUI_TIMEOUT_SECONDS`: provider timeout (default 7200).
- `STORYFORGE_COMFYUI_NEGATIVE_PROMPT`: optional negative prompt.

The provider accepts the immutable generation request, a map of downloaded
resource IDs to local files, a work directory, and cancellation/progress
callbacks. The worker is responsible for downloading only the signed media
URLs returned in the claimed job, verifying their SHA-256 values against the
immutable manifest, and passing image references to the provider.

## Workflow placeholders

Use these placeholders in string inputs in the ComfyUI API prompt graph:

- `{{storyforge.prompt_text}}`: one-shot prompt assembled from the shot,
  director intent, camera, environment, character identity, performances,
  scene blocking, continuity, previs and production instructions.
- `{{storyforge.negative_prompt}}`: optional configured negative prompt.
- `{{storyforge.reference:<resource UUID>}}`: ComfyUI image name for a
  downloaded image reference pinned in the package (character identity,
  approved image or previous-shot still).

Only image references are uploaded to ComfyUI's image endpoint. Video, audio,
performance capture and other production resources remain available in the
generation request as structured context; this provider does not silently
reinterpret them as images. A workflow that needs video conditioning must
provide a model-specific video input path in a later provider extension.

The workflow must include a video output node that saves an MP4 in ComfyUI's
output directory. The provider downloads and probes that MP4 and returns its
duration and dimensions. StoryForge's worker then uploads the file to the
authenticated AI production output endpoint, where it enters human review.
Generation does not approve or publish a shot.

## Tests

Run the provider tests with:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```
