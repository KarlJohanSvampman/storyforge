# StoryForge local AI video node — RTX 3060 12 GB

**Initial target:** one dedicated Linux GPU host, one active generation, one
shot per StoryForge job.

StoryForge already owns immutable shot packages, the durable AI production
queue, the authenticated worker contract, generated-video ingestion and
human review. The local GPU host should reuse those services rather than add a
second queue or asset lifecycle.

## Selected execution path

StoryForge API → ai-worker → ComfyUI → Wan 2.2 TI2V-5B → MP4 → StoryForge review

- **StoryForge API:** source of truth for jobs, package revisions, references,
  checksums, cancellation and approval.
- **ai-worker:** claims one shot job, verifies/downloads pinned media, builds
  prompt context, invokes ComfyUI, probes MP4 and uploads the output.
- **ComfyUI:** private local inference runtime. The model and graph are selected
  by its configured API-format workflow.
- **Wan 2.2 TI2V-5B:** first local model to benchmark on the 12 GB RTX 3060.
- **Existing editorial pipeline:** only approved generated outputs become
  available for editing and final scene assembly.

The repository also contains a generic Render Node runtime and ComfyUI scene
adapter. Do not run that scene-level adapter alongside the AI shot worker for
the same generation queue: the AI worker is the correct path for the existing
per-shot package/review lifecycle.

## Why this model and operating point

The 5B TI2V variant is the practical first experiment for a 12 GB GPU. It is
not a guarantee that every workflow fits in VRAM: model quantization,
ComfyUI/PyTorch versions, text encoder, VAE, resolution and frame count all
affect peak memory. Use low-VRAM mode and the model workflow's supported
offloading options. Start with short 480p-class tests and move toward 720p only
after repeatable success. Keep one job active.

Do not begin with Wan 2.2 A14B or other high-memory models. Do not assume that
a job's model label changes the checkpoint in ComfyUI; the API workflow
contains the actual checkpoint and graph.

## Deployment

The host-specific installation and service units are in
[ai-worker/deploy/README.md](../ai-worker/deploy/README.md). That guide
covers ComfyUI installation, Wan workflow/model placement, API workflow
placeholders, systemd services, worker secrets, loopback-only ComfyUI access
and the first-shot acceptance test.

The deployment files are:

- ai-worker/deploy/storyforge-comfyui.service
- ai-worker/deploy/storyforge-ai-worker.service
- ai-worker/deploy/worker.env.example

## Model/provider evolution

Keep the StoryForge worker contract provider-neutral. Future model support
should be added as separate, tested ComfyUI workflows or provider adapters;
do not couple database job state or shot-package schema to Wan-specific node
names. When a more powerful GPU becomes available, add another rendering
node with its own advertised model/capability identity rather than changing
the current node's concurrency assumptions.

## Measuring real RTX 3060 performance

The worker writes one JSON object per generation to
`/var/lib/storyforge-ai-worker/metrics/generation-metrics.jsonl` by default.
Override the location with `STORYFORGE_AI_WORKER_METRICS_FILE` in the worker
environment. Each record includes the selected profile/model and requested
resolution, frame count and frame rate; wall-clock provider time; output
duration, dimensions and file size; GPU identity, peak sampled VRAM and
utilization; minimum available host RAM; worker process RSS; and success or
failure. GPU sampling uses `nvidia-smi` and host memory sampling uses Linux
`/proc`, so no CUDA Python package is required. Sampling is once per second;
very short peaks between samples may be missed.

For a useful baseline, run the same short shot three times at each intended
profile/resolution, keep concurrency at one, and compare median generation
time, peak VRAM, minimum available RAM and failure rate. Keep the shot package,
seed, model/workflow revision and settings fixed when comparing runs. Copy the
JSONL file off the node before changing workflows or model versions. Do not
treat a profile as production-ready until repeat runs succeed and the resulting
shots pass human quality review.

The metrics are diagnostic only: they are not yet sent to the StoryForge API
or used for automatic scheduling. They do not constitute benchmark results;
actual numbers must be collected on the target RTX 3060 host.

## Acceptance criteria

- The ComfyUI API is reachable only from the GPU host's loopback interface.
- A worker claims one immutable shot package and verifies every downloaded
  reference checksum.
- The configured workflow consumes the StoryForge prompt and selected image
  references, then emits one MP4.
- The worker probes the MP4 and uploads it using the authenticated output API.
- The generated output enters pending review; it is not automatically approved.
- An approved shot is available to the existing editorial/scene assembly path.
- A repeatable benchmark records GPU VRAM, system RAM, resolution, frames,
  duration and elapsed generation time.
