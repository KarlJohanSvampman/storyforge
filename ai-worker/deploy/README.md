# RTX 3060 local AI video node

This deployment runs ComfyUI and the existing StoryForge single-shot worker as
separate systemd services on a dedicated Linux GPU host. The recommended first
model is the Wan 2.2 TI2V-5B workflow in ComfyUI's API format.

The StoryForge worker remains the queue client and owns media verification,
cancellation checks, MP4 probing, upload and review hand-off. ComfyUI is a
private model execution service; it is not exposed to the public internet.

## Host assumptions

- NVIDIA RTX 3060 with 12 GB VRAM and a working NVIDIA driver.
- 64 GB system RAM recommended; NVMe storage with room for model weights,
  temporary generations and the worker's job directory.
- Ubuntu or another systemd-based Linux distribution.
- Python 3.11+ for the StoryForge worker.
- FFmpeg/FFprobe installed and available on PATH.
- A StoryForge API URL reachable from this host and a worker token configured
  on the API.

Keep the GPU worker concurrency at one. Queue additional jobs in StoryForge;
do not start multiple ComfyUI generation processes on this card.

## 1. Create a dedicated service account and directories

Create a non-login storyforge-ai user and group, then prepare:

- /opt/ComfyUI — ComfyUI checkout and virtual environment.
- /opt/storyforge/ai-worker — this repository's ai-worker package.
- /etc/storyforge/workflows — exported ComfyUI API workflows.
- /etc/storyforge/ai-generation-profiles.json — worker-owned allowlist of named profiles and workflow paths.
- /etc/storyforge/ai-worker.env — worker secrets and runtime configuration.
- /var/lib/storyforge-ai-worker — temporary job media and generated outputs.

Ensure the service account can read model/workflow files and write to the job
directory. Keep /etc/storyforge/ai-worker.env readable only by root and the
service account (mode 0640).

## 2. Install ComfyUI and its Wan workflow

Install ComfyUI using its official installation instructions and the PyTorch
build compatible with the host's NVIDIA driver. Use a dedicated Python
virtual environment at /opt/ComfyUI/.venv.

Follow the official ComfyUI Wan 2.2 TI2V-5B example workflow and download its
required model components from the official model sources linked by that
workflow. Place each component in the model directory specified by the
workflow/ComfyUI documentation. Model files are intentionally not committed to
this repository.

Start with the 5B TI2V workflow, not the 14B A14B workflow. On a 12 GB card,
use ComfyUI's low-VRAM mode and the workflow's supported memory-saving
settings. Start with short, low-resolution clips; benchmark before enabling
720p or longer durations. System RAM offloading can make a workflow fit but
will increase generation time substantially.

Do not install arbitrary custom nodes on a production host. If a workflow
requires custom nodes, pin their repository and commit, review the code, and
install them explicitly. Export a ComfyUI API-format workflow (not the
browser/editor workflow JSON) to:

/etc/storyforge/workflows/wan22-ti2v-5b-api.json

The workflow must:
- Generate one video shot per invocation and save an MP4.
- Include the StoryForge prompt placeholder
  {{storyforge.prompt_text}} in its positive text-conditioning input.
- Include {{storyforge.negative_prompt}} in its negative text-conditioning
  input if the workflow has one.
- Include a Load Image input containing
  {{storyforge.reference:RESOURCE_UUID}} for each reference image slot
  the workflow uses. The UUID is replaced with the exact image uploaded from
  the immutable StoryForge package.
- Optional video-reference image slots can use
  {{storyforge.video_frame:VIDEO_RESOURCE_UUID:0}},
  {{storyforge.video_frame:VIDEO_RESOURCE_UUID:1}} and
  {{storyforge.video_frame:VIDEO_RESOURCE_UUID:2}}. The worker extracts
  stills at 10%, 50% and 90% of the pinned source video and uploads them as
  images. Connect these to separate image-conditioning inputs when the model
  workflow supports multiple reference images. This supplies visual anchors,
  not native temporal video conditioning.
- Map {{storyforge.width}}, {{storyforge.height}}, {{storyforge.frames}},
  {{storyforge.seed}} and {{storyforge.fps}} to the workflow width, height,
  frame-count, seed and output-frame-rate inputs.
  Defaults are 480×272, 33 frames and seed 0.
- Use an MP4-capable video output node that writes to ComfyUI's output folder.

The provider rejects unresolved StoryForge placeholders, references outside the
shot package, and invalid render parameters. It rejects a run that does not
return a valid MP4. A reference placeholder must match an image resource
included in the immutable package.

The workflow defines the actual model/checkpoint. The generation.model value
on a StoryForge job is provenance metadata; it does not dynamically replace
the checkpoint selected inside the ComfyUI workflow. Keep the configured model
name and workflow filename aligned when queueing jobs.

### Optional: Wan 2.2 Fun Control pose workflow

The repository also includes the StoryForge Body Pose Sequence custom node.
It converts the body performance JSON envelope into a timestamped IMAGE batch
for a Wan 2.2 Fun Control pose-control workflow:

~~~bash
cd /opt/ComfyUI/custom_nodes
git clone https://github.com/KarlJohanSvampman/storyforge.git storyforge-repo
ln -s /opt/ComfyUI/custom_nodes/storyforge-repo/comfyui-custom-nodes/storyforge_motion_conditioning \
  /opt/ComfyUI/custom_nodes/storyforge_motion_conditioning
~~~

Restart ComfyUI after installing the node. In an API-format Fun Control
workflow, connect StoryForge Body Pose Sequence's pose_frames output to the
Wan sampler's pose control-video input. Set its conditioning_json input to
{{storyforge.performance:COMPOSITION_UUID:body}} and wire the shot's scene
start time, duration, resolution and FPS. The node applies the composition's
body scene offset when sampling the capture. See
comfyui-custom-nodes/storyforge_motion_conditioning/README.md for the complete
node contract and limits.

This is a distinct 14B Fun Control model family and workflow, not a feature
that can be added to the existing TI2V-5B graph by inserting the JSON string.
Do not assume it will run on the RTX 3060 12 GB. Use a separate worker with
sufficient VRAM, keep its concurrency at one, and benchmark the actual
checkpoint/workflow before making it available for production jobs. The
existing 5B profile remains the recommended RTX 3060 starting point.

The custom-node pack also provides StoryForge Facial Expression Sequence. In
a compatible workflow, set its conditioning_json to
{{storyforge.performance:COMPOSITION_UUID:face}}, wire the shot's scene start,
duration and FPS, and connect its IMAGE batch to an explicit facial guide or
control-video input. It interpolates the 52 normalized ARKit-style channels
and applies the facial performance scene offset.

This is a 2D expression-guide sequence, not a character-specific 3D morph
target animation or native Wan TI2V/Fun Control conditioning. The existing Wan
workflows are not claimed to consume this guide directly. Use it only with a
workflow that explicitly supports facial guide/control video; exact morph
retargeting remains future work.

## Named generation profiles

Copy ai-worker/deploy/ai-generation-profiles.example.json to
/etc/storyforge/ai-generation-profiles.json and edit the workflow paths to
match files installed on the GPU host. Set
STORYFORGE_AI_COMFYUI_PROFILES=/etc/storyforge/ai-generation-profiles.json
in the worker environment. Profile IDs are pinned in immutable shot packages;
the worker resolves them only against this local allowlist. A shot cannot
supply a filesystem path or arbitrary workflow. Unknown IDs fail before
ComfyUI is called.

The first curated profile is wan22-ti2v-5b-lowvram. Its default parameters
are 480×272, 33 frames and 24 fps. Per-shot pinned settings override profile
defaults. Add a profile only after its API workflow and model components have
been installed and validated. Legacy single-workflow configuration remains
supported.

The worker periodically publishes this catalog to StoryForge using its existing
worker token. Only profile IDs, display names, model names and safe default
parameters are sent; local workflow paths stay on the GPU host. The editor marks
a profile offline after two minutes without a heartbeat. Set
STORYFORGE_AI_WORKER_ID and STORYFORGE_AI_WORKER_NAME in the worker
environment for a stable, human-readable node identity; otherwise the machine
hostname is used. Apply backend migration 0069_ai_worker_profiles before
starting the updated worker.

Official resources:
- ComfyUI: https://github.com/comfyanonymous/ComfyUI
- Wan 2.2: https://github.com/Wan-Video/Wan2.2
- ComfyUI Wan examples: https://comfyanonymous.github.io/ComfyUI_examples/wan/

## 3. Install the StoryForge worker

From the repository checkout:

~~~bash
cd /opt/storyforge/ai-worker
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install .
~~~

Copy ai-worker/deploy/worker.env.example to
/etc/storyforge/ai-worker.env, then set the real API URL and the same long,
random STORYFORGE_AI_WORKER_TOKEN configured on the StoryForge backend. Do
not commit the populated environment file.

The worker needs FFmpeg/FFprobe on PATH. It downloads only media pinned in the
claimed immutable package, verifies SHA-256, sends image references to
ComfyUI, probes the resulting MP4 and uploads it through the worker-only API.
Successful generations enter the human review queue; generation does not
approve or publish a shot.

## 4. Install and start the services

Copy the two unit files from this directory into /etc/systemd/system/:
- storyforge-comfyui.service
- storyforge-ai-worker.service

Then run:

~~~bash
sudo systemctl daemon-reload
sudo systemctl enable --now storyforge-comfyui
curl --fail http://127.0.0.1:8188/system_stats
sudo systemctl enable --now storyforge-ai-worker
sudo systemctl status storyforge-comfyui storyforge-ai-worker
~~~

Inspect logs with:

~~~bash
journalctl -u storyforge-comfyui -f
journalctl -u storyforge-ai-worker -f
~~~

The ComfyUI unit binds to loopback only. Do not change it to 0.0.0.0 or
forward port 8188 through a router: the ComfyUI API is not the authenticated
StoryForge API and should remain private to the worker host.

## 5. First-shot acceptance test

1. Confirm nvidia-smi reports the RTX 3060 and the expected driver.
2. Confirm curl http://127.0.0.1:8188/system_stats succeeds.
3. Queue one short image-to-video shot in StoryForge using the exact model
   identifier configured in the workflow.
4. Confirm the worker claims it and ComfyUI receives one prompt.
5. Confirm the worker downloads the MP4, FFprobe reports positive duration
   and dimensions, and the upload appears as pending review in StoryForge.
6. Approve the shot in StoryForge and verify it becomes available to the
   existing editorial/scene-assembly workflow.
7. Record generation time, peak VRAM, system RAM, resolution, frame count and
   any retries. Increase resolution/duration only after repeatable successful
   runs.

If the host runs out of memory, lower the workflow resolution/frame count and
use its supported offload settings before attempting a larger checkpoint.
Never work around an out-of-memory failure by increasing worker concurrency.

## Operational boundaries

- One active generation at a time on the RTX 3060.
- The worker's poll interval controls queue latency, not GPU concurrency.
- Keep generated source files and original recordings immutable; review is an
  explicit StoryForge action.
- Back up the worker token securely and rotate it if the host is compromised.
- ComfyUI custom nodes and model files are executable/supply-chain inputs;
  pin and review them before production use.
- This deployment does not install model weights automatically and does not
  claim a particular generation speed. Benchmark the actual host.
