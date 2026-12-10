# Scene-centred production contract (foundation)

StoryForge keeps `StoryboardScene` as the canonical production unit. A `SceneRun` is a filming session for that scene, not the scene itself; one scene can have many runs and many takes across those runs.

## Editing scopes

- A production `EditSequence` may be scene-scoped by `scene_id`. New scene-edit workflows should always set it.
- A project-level production sequence with a null `scene_id` remains supported for backwards compatibility with existing timelines.
- A `final_cut` sequence is project-level and cannot have a `scene_id` or a scene target duration.
- Scene-scoped production edits accept only selected takes or approved generated footage whose source scene matches the sequence scene. A project-level video asset cannot be silently pulled into a scene edit.
- `target_duration_ms` is an editorial target, not a capture limit. Captured material may be longer; the non-destructive edit decides the final scene duration.

## Preservation and provenance

Edit sequence items are references to source media with in/out points. Editing never mutates the source take. Existing recordings remain available unless a user explicitly deletes them through a future recording-library workflow.

The scene edit is distinct from the final cut. Final-cut eligibility will be tightened around completed rendered scene masters as the scene-render job and asset contracts are introduced. Existing project-level production and final-cut sequences remain readable.

## Compatibility

Migration 0056 adds nullable columns only. Existing edit sequences are not reclassified or rewritten. Existing scene runs and performance takes remain unchanged.


## Immutable scene render submission

A scene-scoped production edit can be frozen into a `SceneRenderManifest`. The manifest wraps the immutable EDL export and pins the scene/storyboard/narrative identifiers, filming-session IDs, edit revision, target duration, and edited duration. Its canonical JSON is SHA-256 checksummed.

Creating a manifest does not submit a render job. It is a stable, reproducible input contract for the persistent scene queue and standalone render Nodes introduced in later increments. Subsequent edit changes create a different export/manifest; existing manifests are never rewritten. The target duration remains advisory and separate from the actual edited timeline duration.


## Persistent scene render queue

Submitting a frozen scene render manifest creates a durable logical job. The queue is ordered by a monotonically increasing position and survives API restarts. A queued submission for the same scene is coalesced in place: its manifest and revision advance while its queue position is retained. If that scene is already rendering, its running job is left untouched and the newest submission is held as one queued successor. Repeated submissions replace that successor's manifest and increment its revision.

Every submission revision is retained in an append-only audit table. The queue currently records submission, queued, and terminal lifecycle data; Node registration, assignment, execution leases, and rendered-result ingestion are subsequent increments. No claim is made that a queued job is already rendering.


## Render Nodes and scheduling

Render Nodes are independent worker applications, not the internal FFmpeg final-cut renderer. A server operator configures `STORYFORGE_NODE_ENROLLMENT_TOKEN`; a Node enrolls with that secret and receives a one-time bearer credential. StoryForge stores only the SHA-256 hash of the credential. The credential is used for subsequent heartbeat, claim, progress, completion, and failure requests.

Each Node advertises supported model identifiers, capability labels, hardware metadata, and `max_parallel_jobs` (default 1). A scene submission may optionally specify `requested_model` and required capability labels. A Node can claim only compatible jobs and only while it has available capacity. The scheduler preserves queue order, prevents two active renders for the same scene, and assigns a 120-second renewable lease. Nodes should heartbeat active jobs well within that interval. Expired leases are returned to the queue for another compatible Node; the old lease token is invalidated.

Node API:
- `POST /api/render-nodes/register` — enrollment using `X-Node-Enrollment-Token`.
- `POST /api/render-nodes/{node_id}/heartbeat` — refresh inventory, capacity, and liveness.
- `POST /api/render-nodes/{node_id}/claim` — claim one compatible queued job.
- `POST /api/render-nodes/{node_id}/jobs/{job_id}/start` — acknowledge execution.
- `POST /api/render-nodes/{node_id}/jobs/{job_id}/heartbeat` — report progress and renew lease.
- `POST /api/render-nodes/{node_id}/jobs/{job_id}/complete` or `/fail` — report terminal outcome.

All Node requests after enrollment use `Authorization: Bearer <node-token>`; job lifecycle requests also use `X-Job-Lease-Token`. The claim response includes the immutable manifest JSON and checksum. Completion currently stores result metadata on the logical scene job; promotion into a first-class rendered scene asset and notification delivery are follow-up increments.


## Rendered scene masters and asset promotion

A production Node uploads its completed MP4 through the lease-protected artifact endpoint before reporting job completion. StoryForge streams the file into the dedicated `STORYFORGE_RENDERED_SCENE_DIR` storage root, computes its SHA-256 and records the exact size and filename. The completion report must include positive `duration_ms`, `width`, and `height` values. The server then creates one immutable `SceneRenderedAsset` linked to the completed logical job, exact scene and immutable manifest. The database enforces one promoted asset per render job.

Node artifact upload:
- `POST /api/render-nodes/{node_id}/jobs/{job_id}/artifact` — multipart MP4 upload, authenticated with the Node bearer token and active job lease.
- `POST /api/render-nodes/{node_id}/jobs/{job_id}/complete` — validates media metadata and promotes the uploaded file into the rendered-scene asset registry.

Project members can list masters at `GET /api/projects/{project_id}/rendered-scenes` and download them through the corresponding authenticated download endpoint. The original source recordings and scene edit remain unchanged. The mock adapter is explicitly exempt from media promotion because its output is only a protocol marker, not a playable video.

The asset registry is now the durable boundary between scene rendering and the final cut. Wiring Final Cut to accept only these completed scene masters, and rejecting raw takes, individual AI shot jobs and unpromoted files, is the next increment.
