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
metadata. Before the adapter is invoked, the Node downloads every character
reference pinned in the immutable manifest through the active job lease, verifies
its SHA-256, and adds a `local_path` to that reference entry in the adapter's
working manifest copy. Adapters can use these local files alongside the profile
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
