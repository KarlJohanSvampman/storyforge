# StoryForge AI shot worker provider

This package contains the standalone StoryForge AI shot worker and its ComfyUI
provider. The worker claims one immutable shot-package revision at a time,
downloads and SHA-256 verifies its signed media, generates **one shot per
request**, and uploads the validated MP4 to StoryForge's review queue. It does
not render or assemble a whole scene sequence.

For a dedicated Linux host with an RTX 3060 12 GB, see the
[local AI video node deployment guide](deploy/README.md), including systemd
units, environment configuration and the Wan 2.2 TI2V-5B setup.

## Run the worker

The worker host needs Python 3.11+ and FFmpeg/FFprobe installed.

```bash
python -m pip install -e .
storyforge-ai-worker
```

Required environment:
- `STORYFORGE_API_URL`: public StoryForge API base URL.
- `STORYFORGE_AI_WORKER_TOKEN`: same long random secret configured on the StoryForge API.
- `STORYFORGE_COMFYUI_URL`: ComfyUI base URL.
- `STORYFORGE_AI_COMFYUI_WORKFLOW`: API-format workflow JSON path.

Optional worker settings:
- `STORYFORGE_AI_WORKER_WORK_DIR`: local job/media working directory (default `/var/lib/storyforge-ai-worker`).
- `STORYFORGE_AI_WORKER_POLL_SECONDS`: idle queue polling interval (default 5 seconds).
- `STORYFORGE_AI_WORKER_METRICS_FILE`: JSONL destination for per-generation resource measurements (default `<work-dir>/metrics/generation-metrics.jsonl`).

- `STORYFORGE_COMFYUI_URL`: ComfyUI base URL, for example `http://127.0.0.1:8188`.
- `STORYFORGE_AI_COMFYUI_WORKFLOW`: path to an API-format ComfyUI workflow JSON file.
- `STORYFORGE_COMFYUI_TIMEOUT_SECONDS`: provider timeout (default 7200).
- `STORYFORGE_COMFYUI_NEGATIVE_PROMPT`: optional negative prompt.

The worker downloads the signed media URLs in the claimed immutable manifest,
verifies each file against its pinned SHA-256, and passes image references to
the provider. Other media (such as performance capture and audio references)
are retained in the structured generation request; this ComfyUI adapter does
not yet map those formats into model-specific conditioning inputs.

During each provider render, the worker samples `nvidia-smi` and Linux `/proc` once per second. It appends a local JSONL record with elapsed generation time, GPU model/peak VRAM/peak utilization, minimum available host RAM, worker RSS, requested shot settings, output dimensions/duration and success/failure. Missing GPU tools or resource counters never block generation. These measurements are local diagnostics and are not uploaded to StoryForge.

The worker reports progress, polls the authenticated job-status endpoint for
cancellation, and uploads generated MP4s through the worker-only output API.
A successful upload moves the job to `review`; only a human approval makes it
an approved generated source. It never deletes original recordings or takes.

Cancellation prevents output ingestion. ComfyUI's standard interrupt endpoint
is global rather than per-prompt, so this worker deliberately does not call it
and risk interrupting another worker's generation. A cancelled remote prompt
may therefore continue consuming ComfyUI resources until it finishes.

## Workflow placeholders

Use these placeholders in string inputs in the ComfyUI API prompt graph:

- `{{storyforge.prompt_text}}`: one-shot prompt assembled from the shot,
  director intent, camera, environment, character identity, performances,
  scene blocking, continuity, previs and production instructions.
- `{{storyforge.negative_prompt}}`: optional configured negative prompt.
- `{{storyforge.reference:<resource UUID>}}`: ComfyUI image name for a
  downloaded image reference pinned in the package (character identity,
  approved image or previous-shot still).

- `{{storyforge.video_frame:<resource UUID>:0}}`,
  `{{storyforge.video_frame:<resource UUID>:1}}` and
  `{{storyforge.video_frame:<resource UUID>:2}}`: ComfyUI image names for
  three still frames extracted from a pinned video reference (10%, 50% and
  90% through the source clip). Connect these to image-conditioning inputs in
  the workflow. They provide visual start/middle/end anchors, not native
  temporal video conditioning; motion between frames is not preserved.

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


### Motion and facial performance conditioning

ComfyUI workflows may expose selected synchronized performance channels with
`{{storyforge.performance:<composition UUID>:body}}` and
`{{storyforge.performance:<composition UUID>:face}}`. The worker downloads the immutable,
SHA-256-pinned gzip capture chunks, validates and decodes their JSON samples, then substitutes a
compact JSON envelope into the matching workflow input. Envelopes use
`storyforge.motion-conditioning` v1 and preserve source timestamps, per-channel scene offsets,
body actor-local metre coordinates, or normalized facial blendshape channels.

These are structured provider-neutral inputs, not a built-in pose/depth renderer. A ComfyUI
workflow needs a compatible custom node or model-specific adapter to consume the JSON string and
convert it into pose/face control signals. Existing workflows can omit these slots.
