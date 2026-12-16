# StoryForge Render Node

A standalone, provider-independent worker runtime. It is intentionally separate from the StoryForge API and from the internal FFmpeg final-cut renderer.

## Install

Requires Python 3.11+.

```bash
cd render-node
python -m pip install .
```

## Configure

Set the API URL and enrollment secret for the first run:

```bash
export STORYFORGE_SERVER_URL=http://localhost:8000
export STORYFORGE_NODE_ENROLLMENT_TOKEN='the-server-configured-secret'
export STORYFORGE_NODE_NAME='gpu-workstation-01'
export STORYFORGE_NODE_MODELS='mock,my-video-model'
export STORYFORGE_NODE_CAPABILITIES='scene-render,video-generation'
export STORYFORGE_NODE_MAX_PARALLEL_JOBS=1
export STORYFORGE_NODE_ADAPTER='storyforge_node.adapters:MockAdapter'
storyforge-node
```

The first successful enrollment writes the one-time Node bearer credential to
`~/.storyforge-node/state.json` with owner-only permissions on POSIX systems.
Subsequent restarts reuse that credential and heartbeat the existing Node; the
enrollment secret is no longer needed. Back up this file securely. If it is lost,
an administrator must revoke/re-enroll the Node (credential rotation is a
follow-up backend feature).

## Adapter contract

Configure `STORYFORGE_NODE_ADAPTER=python.module:Factory`. The factory returns
an object exposing:

```python
def render(context: RenderContext) -> dict:
    ...
```

The context contains the claimed job (including immutable manifest JSON and
checksum), a unique per-attempt work directory, `report_progress(0..100)`, and
`cancelled()`. Adapters should stop promptly when cancelled, verify/download
all referenced inputs they consume, and return JSON-serializable result
metadata. The context also exposes the authenticated API client as `context.client`.
Before the adapter is invoked, the Node downloads every character reference pinned
in the immutable manifest through the active job lease, verifies its SHA-256, and
adds a `local_path` to that reference entry in the adapter's working manifest copy. Adapters can use these local files alongside the profile
appearance, wardrobe, performance and prompt guidance; the original server
manifest and its checksum remain unchanged. Model/provider SDKs belong in
adapter packages, not this runtime.

A production adapter returns an `artifact.local_path` pointing to its finished
MP4, plus positive `duration_ms`, `width`, and `height` values. The Node
streams that file to StoryForge under its active lease. StoryForge computes the
authoritative SHA-256 and promotes the upload into the immutable rendered-scene
asset library when the job completes. The upload endpoint currently accepts MP4
only. The built-in MockAdapter produces a local protocol marker, not a playable
scene, and is intentionally not promoted.

## ComfyUI video adapter

A production ComfyUI adapter is included for self-hosted ComfyUI servers. It
submits an API-format workflow JSON file, uploads the exact verified character
reference images from the manifest, waits for the workflow to finish, downloads
its MP4 output and probes the result with FFprobe before submitting it to
StoryForge.

Install FFmpeg (including `ffprobe`) on the Render Node, then configure:

```bash
export STORYFORGE_NODE_MODELS='comfyui-video'
export STORYFORGE_NODE_CAPABILITIES='scene-render,video-generation,character-reference-conditioning'
export STORYFORGE_NODE_ADAPTER='storyforge_node.comfyui_adapter:create_adapter'
export STORYFORGE_COMFYUI_URL='http://127.0.0.1:8188'
export STORYFORGE_COMFYUI_WORKFLOW='/opt/storyforge/workflows/scene-video-api.json'
export STORYFORGE_COMFYUI_TIMEOUT_SECONDS=7200
# Optional:
export STORYFORGE_COMFYUI_NEGATIVE_PROMPT='low quality, flicker, distorted anatomy'
storyforge-node
```

The workflow file must be a ComfyUI API-format prompt graph (exported using
the API format), not the browser UI workflow format. Put the following
placeholders in the relevant node input strings:

- `{{storyforge.prompt}}` — generated scene, environment and character
  conditioning assembled from the immutable StoryForge manifest.
- `{{storyforge.negative_prompt}}` — optional negative prompt from the
  Render Node environment.
- `{{storyforge.reference:<asset UUID>}}` — the uploaded ComfyUI image name
  for that exact manifest-pinned character reference. Use the UUID from the
  reference's `asset_id`.

For example, a text-encoder node's positive text input can contain
`{{storyforge.prompt}}`, while a Load Image node's image input can contain
`{{storyforge.reference:00000000-0000-0000-0000-000000000000}}`.
The workflow must include a video output node that saves an MP4 in ComfyUI's
output directory. The adapter deliberately fails if the workflow leaves a
placeholder unresolved or does not produce an MP4. Provider/model-specific
node graphs remain configurable in the workflow file; StoryForge does not
assume a particular checkpoint or custom-node pack.

The adapter currently submits one complete scene-sequence prompt and the
manifest's character references to the configured workflow. Shot-specific
prompt controls and multi-shot temporal stitching remain follow-on work; this
initial integration is intended to establish the end-to-end provider path and
produce a real rendered MP4 rather than a mock marker.


## FFmpeg AI scene assembly adapter

The standalone `FFmpegSceneAssemblyAdapter` assembles an immutable production EDL
containing approved AI-generated shots into one H.264/AAC MP4 scene master. It
downloads only shot outputs and audio assets explicitly pinned by the scene
manifest, using the active Render Node lease. The API verifies project ownership,
approval state, manifest membership and source SHA-256; the Node verifies each
download again before rendering.

Install FFmpeg and FFprobe on the Render Node, then configure:

```bash
export STORYFORGE_NODE_MODELS='ffmpeg-scene-assembly'
export STORYFORGE_NODE_CAPABILITIES='scene-render,ffmpeg,video-assembly'
export STORYFORGE_NODE_ADAPTER='storyforge_node.ffmpeg_scene_assembly:FFmpegSceneAssemblyAdapter'
storyforge-node
```

Submit the immutable scene manifest to the render queue with the adapter's
model and capabilities so only a matching Node claims the job:

```json
{
  "manifest_id": "<scene-render-manifest-uuid>",
  "requested_model": "ffmpeg-scene-assembly",
  "required_capabilities": ["scene-render", "ffmpeg", "video-assembly"]
}
```

The adapter normalizes shots to the first shot's dimensions, trims each source
range and concatenates clips in immutable EDL order. It mixes non-muted editorial
audio clips at their saved timeline offsets, applying clip/track gain, pan and
fade settings. Embedded audio from generated shots is also retained and aligned.
The output is probed for a valid video stream, dimensions and expected duration;
the Render Node then uploads it under the job lease. StoryForge records the
uploaded checksum and media metadata before marking the render job complete.

This initial assembly adapter intentionally accepts approved AI-generated video
clips with hard cuts. Other source types and transitions fail explicitly rather
than being silently omitted. Original takes and generated shot files remain
untouched. A completed scene master becomes eligible for Final Cut only through
the existing completed-render asset gate.

## Runtime guarantees and current boundaries

- Node credentials are persisted locally and never logged.
- Existing credentials are reused after process restarts.
- Manifest JSON is checked against the SHA-256 supplied by the server before execution.
- A job lease is renewed every 35 seconds against the server's 120-second lease.
- If renewal fails, the adapter is told the lease is lost and the result is not submitted.
- The backend remains authoritative for model/capability matching and per-Node parallel capacity.
- The runner uses a bounded worker pool and honors `STORYFORGE_NODE_MAX_PARALLEL_JOBS`; the default is one. The backend independently enforces the registered capacity.
- A production adapter's MP4 output is streamed to the server before job completion; a lost lease prevents promotion.
- Graceful SIGINT/SIGTERM stops new polling and waits for active adapters to finish.

Do not expose a Node to untrusted projects without sandboxing adapters and restricting storage/network access. A model adapter executes with the Node process's OS permissions.
