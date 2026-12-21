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

~~~bash
python -m pip install -e .
storyforge-ai-worker
~~~

Required environment:
- STORYFORGE_API_URL: public StoryForge API base URL.
- STORYFORGE_AI_WORKER_TOKEN: same long random secret configured on the StoryForge API.
- STORYFORGE_COMFYUI_URL: ComfyUI base URL.
- STORYFORGE_AI_COMFYUI_WORKFLOW: API-format workflow JSON path.

Optional worker settings:
- STORYFORGE_AI_WORKER_WORK_DIR: local job/media working directory (default /var/lib/storyforge-ai-worker).
- STORYFORGE_AI_WORKER_POLL_SECONDS: idle queue polling interval (default 5 seconds).
- STORYFORGE_AI_WORKER_METRICS_FILE: JSONL destination for per-generation resource measurements.
- STORYFORGE_COMFYUI_TIMEOUT_SECONDS: provider timeout (default 7200).
- STORYFORGE_COMFYUI_NEGATIVE_PROMPT: optional negative prompt.

The worker downloads the signed media URLs in the claimed immutable manifest,
verifies each file against its pinned SHA-256, and passes image references to
the provider. Other media remain available in the structured generation
request unless a workflow explicitly maps them through a supported adapter.

During each provider render, the worker samples nvidia-smi and Linux /proc once
per second. It appends a local JSONL record with elapsed generation time, GPU
model/peak VRAM/peak utilization, minimum available host RAM, worker RSS,
requested shot settings, output dimensions/duration and success/failure.
Missing GPU tools or resource counters never block generation. These
measurements are local diagnostics and are not uploaded to StoryForge.

The worker reports progress, polls the authenticated job-status endpoint for
cancellation, and uploads generated MP4s through the worker-only output API.
A successful upload moves the job to review; only a human approval makes it
an approved generated source. It never deletes original recordings or takes.

Cancellation prevents output ingestion. ComfyUI's standard interrupt endpoint
is global rather than per-prompt, so this worker deliberately does not call it
and risk interrupting another worker's generation. A cancelled remote prompt
may therefore continue consuming ComfyUI resources until it finishes.

## Workflow placeholders

Use these placeholders in string inputs in the ComfyUI API prompt graph:

- {{storyforge.prompt_text}}: one-shot prompt assembled from the shot,
  director intent, camera, environment, character identity, performances,
  scene blocking, continuity, previs and production instructions.
- {{storyforge.negative_prompt}}: optional configured negative prompt.
- {{storyforge.reference:<resource UUID>}}: ComfyUI image name for a
  downloaded image reference pinned in the package.
- {{storyforge.video_frame:<resource UUID>:0|1|2}}: ComfyUI image names for
  three still frames extracted from a pinned video reference at 10%, 50% and
  90%. These are visual anchors, not native temporal video conditioning.
- {{storyforge.performance:<composition UUID>:body}} and
  {{storyforge.performance:<composition UUID>:face}}: structured JSON
  envelopes decoded from immutable SHA-256-pinned gzip capture chunks.
  Envelopes preserve source timestamps, channel offsets, canonical body
  coordinates or normalized facial blendshape channels.

### Wan 2.2 Fun Control body-pose adapter

The repository includes an optional ComfyUI custom node at
comfyui-custom-nodes/storyforge_motion_conditioning. Its StoryForge Body Pose
Sequence node reads the body envelope and renders an interpolated RGB pose
frame batch. Connect that IMAGE batch to the pose control-video input in a
Wan 2.2 Fun Control workflow. The node accounts for the performance scene
offset and the shot's scene start time.

This is model-specific: it does not feed pose control into the existing Wan
2.2 TI2V-5B workflow. The Fun Control model/workflow must expose a pose
control-video input. The official Fun Control model family is 14B; do not
assume it fits an RTX 3060 12 GB. Keep the low-VRAM TI2V-5B workflow for
ordinary generation and use Fun Control only on a sufficiently capable worker
after benchmarking. Installation and workflow wiring are documented in the
custom-node README and deployment guide.

The same custom-node package now includes **StoryForge Facial Expression
Sequence**. It converts the 52-channel normalized facial envelope into a
timestamped 2D expression-guide IMAGE batch, applying the facial scene offset
and shot start time. Connect it to a workflow's explicit facial guide/control
input using {{storyforge.performance:COMPOSITION_UUID:face}}.

This is a visual control-guide sequence, not a 3D morph-target rig or native
ARKit conditioning for Wan TI2V/Fun Control. Those model workflows are not
claimed to consume it directly. Exact character-specific morph-target
deformation remains a separate adapter. Review generated shots for expression
shape, timing and identity; supplying guide frames does not guarantee faithful
retargeting.

Only image references are uploaded to ComfyUI's image endpoint. Video, audio
and performance resources are not silently reinterpreted as still images.
The workflow must include a video output node that saves an MP4 in ComfyUI's
output directory. The provider downloads and probes that MP4 and returns its
duration and dimensions. StoryForge's worker then uploads the file to the
authenticated AI production output endpoint, where it enters human review.

## Tests

Run the provider tests with:

~~~bash
PYTHONPATH=src python -m unittest discover -s tests -v
~~~

Run the ComfyUI node's dependency-light renderer and validation tests from the
repository root:

~~~bash
PYTHONPATH=comfyui-custom-nodes python -m unittest discover -s comfyui-custom-nodes/storyforge_motion_conditioning/tests -v
~~~

### Character-specific facial rig conditioning

For a character whose bound GLB has a saved facial rig profile, a workflow can
also use
`{{storyforge.performance:COMPOSITION_UUID:face_morphs}}`. This placeholder
contains the immutable facial capture plus that character asset's exact
facial-rig profile, rig signature, asset version and SHA-256. Connect it to
**StoryForge Facial Morph Target Sequence** to produce timestamped, scaled
morph-target weights keyed by the actual GLB target names. A compatible
character-animation stage must apply those weights to the same pinned GLB to
render the 3D facial guide that is then supplied to a video model. The JSON
sequence is not itself a rendered face or native conditioning for Wan TI2V /
Fun Control; those workflows need an explicit downstream adapter.
