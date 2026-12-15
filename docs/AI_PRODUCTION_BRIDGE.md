# AI Production Bridge

**Status:** AI production bridge and Final Cut workflow implemented; professional audio automation in progress  
**Current increment:** M2.4.9 — Professional audio automation and dialogue ducking

StoryForge is the production controller. A separate AI video server will generate photorealistic footage from immutable shot packages, then return generated revisions for review and editorial use. StoryForge's 3D scene, manikins, animation, camera and audio remain production guides and editable source material.

## Character identity is persistent

A character is a story identity (`ProjectCharacter`), not the actor currently performing it. Actor casting and recorded performances remain separate. The character visual profile is the stable visual/voice/performance specification used to condition AI generation.

Each profile revision stores:

- **Appearance:** age appearance, skin, face, hair, eyes, body proportions and distinguishing features.
- **Wardrobe:** default outfit and explicit continuity rules.
- **Voice:** language, voice quality, accent and notes.
- **Performance identity:** posture, gestures, expressions and mannerisms.
- **Prompt guidance:** invariants that should remain true across shots.
- **Reference selection:** ordered references with an explicit use, such as identity portrait, turnaround, expression, wardrobe, movement, approved render, previous shot or voice sample.

Profile revisions are append-only. A new revision never overwrites an earlier one. This matters because a generated shot must be reproducible against the exact character identity definition that was current when the shot was prepared.

## Reference asset library

Each character can own versioned reference assets:

| Media | Intended use |
|---|---|
| Images | Master portraits, turnarounds, expressions, wardrobe, approved stills |
| Video | Movement, performance, approved shots and previous-shot continuity |
| Audio | Voice samples |

Re-uploading a reference with the same label creates a new asset version. The old file remains available and retains its SHA-256 checksum. Archiving hides a reference from the active library but does not break historical profile revisions that already reference it.

Reference assets are project- and character-scoped. The API rejects attempts to attach another project's or another character's asset to a profile.

## API

Base path: `/api/projects/{project_id}/characters/{character_id}`

| Method | Path | Purpose |
|---|---|---|
| GET | `/visual-profile` | Read the current profile revision, or null if none exists |
| GET | `/visual-profile/versions` | Read immutable profile history |
| POST | `/visual-profile` | Create a new profile revision |
| GET | `/references` | List active reference assets |
| POST | `/references` | Upload an image, video or voice reference |
| GET | `/references/{asset_id}/download` | Download a reference |
| PATCH | `/references/{asset_id}/archive` | Archive a reference without deleting history |

Profile writes use `expected_revision` for optimistic concurrency. Send 0 when creating the first revision; otherwise send the revision currently being edited. A stale write returns HTTP 409 instead of silently overwriting another contributor's work.

Example profile payload:

~~~json
{
  "expected_revision": 0,
  "appearance_json": {
    "age_appearance": "early thirties",
    "hair_colour": "dark brown",
    "hair_style": "shoulder length",
    "eyes": "green",
    "distinguishing_features": "small scar over the left eyebrow"
  },
  "wardrobe_json": {
    "default_outfit": "dark wool coat",
    "continuity_rules": ["silver ring on right hand"]
  },
  "voice_json": {
    "language": "English",
    "quality": "low, warm, slightly breathy"
  },
  "performance_json": {
    "posture": "guarded",
    "gestures": ["small precise hand movements"]
  },
  "prompt_guidance": "Preserve the exact facial identity and eyebrow scar.",
  "references": [
    {
      "asset_id": "00000000-0000-0000-0000-000000000000",
      "usage_role": "identity_portrait",
      "order_index": 0
    }
  ]
}
~~~

The example UUID is illustrative; profile references must use an uploaded asset ID belonging to the same character and project.

## Next increment: M2.4.2 — Versioned shot production package

The next step is a per-shot immutable package that joins the existing StoryForge production systems with these persistent identity references.

It should snapshot:

1. Storyboard scene, screenplay/dialogue and shot intent.
2. SceneRun and selected cast-member instances.
3. Character visual profile revision IDs and reference asset IDs, versions and checksums.
4. Location, prop and character GLB asset versions from the existing production asset library.
5. Selected body, facial and voice performance composition revisions.
6. Camera track revision, lens/framing/movement and shot timing.
7. Previs video and storyboard reference images.
8. Audio/dialogue timing and intended effects.
9. Continuity links to adjacent shots, including approved previous-shot footage and the relevant final frame.
10. Prompt instructions and provider-neutral generation constraints.

The exporter must preserve the exact reference selection used for each shot. The AI server adapter can later translate the provider-neutral package into the model-specific image, video, pose, depth, segmentation or audio conditioning inputs supported by the selected model.

**Non-negotiable continuity rule:** a shot package must never point only to a mutable "latest character profile". It must pin the exact profile revision and exact reference asset versions/checksums used to create it.


## Implemented increment: M2.4.2 — Immutable AI shot packages

The first provider-neutral shot package API and production-studio panel are now implemented.

### Shot package lifecycle

A shot is identified within a `SceneRun` by a stable `shot_key` (for example `scene-01-shot-03`). Creating the same key again creates a new immutable package revision. Existing package JSON and its checksum never change when character profiles, references, 3D assets or performances are subsequently revised.

API:

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/projects/{project_id}/scene-runs/{run_id}/ai-shots` | Snapshot and create a shot package |
| GET | `/api/projects/{project_id}/scene-runs/{run_id}/ai-shots` | List the latest revision of each shot |
| GET | `/api/projects/{project_id}/ai-shots/{package_id}` | Retrieve an exact immutable package |
| GET | `/api/projects/{project_id}/ai-shots/{package_id}/versions` | Retrieve all revisions for that shot |

The create payload includes the stable shot key/order, title and duration, director intent, generation prompt, camera specification, generation constraints, selected performance composition revisions, continuity reference asset IDs, extra production asset IDs, previs video IDs and audio source IDs.

### What the package snapshots

The manifest schema is `storyforge.ai-shot-package`, version 1. It currently collects:

- Project, storyboard scene, scene-run status and latest screenplay revision, including typed dialogue/action elements.
- Each cast member's story-character description and exact visual identity profile revision.
- Every profile reference's role, asset version, filename, media type, byte size, SHA-256 checksum and authenticated download endpoint.
- Bound character and location GLB assets, transforms, immutable asset versions, rig profile revisions and facial rig profile revisions.
- Selected extra project assets such as props.
- Available finalized body and facial takes, including compressed capture chunk metadata and authenticated chunk download endpoints.
- The latest camera track revision for each body take.
- Latest synchronized body/facial/voice composition revisions (or explicitly selected composition revision IDs), including channel offsets, voice source and linked dialogue.
- Selected previs video guides and separately selected audio source assets.
- Explicit approved-render/previous-shot references, with checksums.
- Provider-neutral generation intent: photorealistic live-action output, replace previs manikins with realistic people, preserve camera blocking/timing, and no model-specific provider lock-in.

### Readiness warnings

The package is created even when some production material is missing, but it reports warnings for missing character identity profiles, character/environment models, finalized performance channels, synchronized performance compositions, previs video and camera guidance. This lets a director prepare the shot early without silently claiming it is ready to render.

### Frontend

The Production Studio now has a **Prepare AI-generated shot** panel for the selected SceneRun. It can prepare revisions, choose approved/previous-shot references, previs video, props and audio sources, inspect the readiness warnings, view the full manifest and export the JSON package for inspection or transfer.

### Important boundary

This increment creates and exports the production package. It does **not** yet submit work to a standalone AI server, generate footage, or mark a result approved. The next increment is the generic AI server bridge: provider-neutral submit/status/cancel/result API, durable queue state, callback/polling, generated-video asset registration, and review/approval that can feed approved outputs back into later shot continuity references.


## Implemented increment: M2.4.3 — Durable AI generation queue

StoryForge now has a provider-neutral durable queue between shot packages and a standalone generation worker.

### Job lifecycle

A generation attempt references one exact immutable shot-package revision. Re-enqueueing the same idempotency key returns the existing job; a new attempt must use a new key. The job state machine is:

`queued → claimed → processing → review → approved/rejected`

Failure and cancellation states are tracked separately. Jobs retain progress, remote job ID, provider/model labels, result metadata, error details and review audit fields.

### User API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/projects/{project_id}/ai-production/jobs` | Queue a package revision |
| GET | `/api/projects/{project_id}/ai-production/jobs` | List recent jobs |
| GET | `/api/projects/{project_id}/ai-production/jobs/{job_id}` | Read job status |
| POST | `/api/projects/{project_id}/ai-production/jobs/{job_id}/cancel` | Cancel or request cancellation |
| POST | `/api/projects/{project_id}/ai-production/jobs/{job_id}/review` | Approve or reject a completed result |

### Standalone worker contract

Set `STORYFORGE_AI_WORKER_TOKEN` to a long random secret on the StoryForge API and the worker. The worker sends it in `X-StoryForge-Worker-Token`.

- `POST /api/ai-production/worker/claim` atomically claims the oldest queued job and returns its immutable manifest and checksum.
- `POST /api/ai-production/worker/jobs/{job_id}/update` reports claimed/processing/failed/cancelled state, progress, remote job ID and provider/model metadata. Completed footage is uploaded through the dedicated output endpoint.
- A completed result enters `review`; only a project owner/editor can approve or reject it.
- Cancellation of an active job sets `cancel_requested`; the worker must stop its remote task and report `cancelled`.

The queue is durable and workers pull work, so StoryForge does not need to hold an HTTP request open while a GPU server renders. Multiple workers can safely claim jobs concurrently.

### Current boundary

This increment establishes the queue, worker authentication, manifest hand-off and review state. It does not yet transfer binary reference media to the worker or ingest generated video into StoryForge's editorial asset library. The current `result` field stores result metadata only; do not treat an external URL as an imported or approved editorial asset. The next increment should add short-lived signed media access and secure generated-video upload/registration before connecting a real generation server.

## Implemented increment: M2.4.5 — Editorial timeline integration

Approved AI-generated video is now a first-class, non-destructive source in StoryForge editorial sequences.

### Editorial source discovery

`GET /api/projects/{project_id}/ai-production/editorial-sources` lists only outputs that have passed owner/editor review and belong to the requested project. Each source includes its job/package identity, shot key/title, filename, duration, dimensions, provider/model labels and authenticated project download endpoint. Pending-review, rejected, failed and cross-project outputs are not offered as editorial sources.

### Timeline clips

`POST /api/projects/{project_id}/edit-sequences/{sequence_id}/items` now accepts exactly one of:

- `take_id`: an existing selected performance take.
- `ai_production_job_id`: an approved AI production job with an ingested video output.

Both source types use the same non-destructive source in/out trim, clip order, transition, title overlay, effects and audio cue fields. Source ranges are validated against the immutable take or generated-video duration. The original previs and source performance remain untouched.

The database now permits either source type while enforcing that each clip references exactly one. The job foreign key uses `RESTRICT` so a generated source cannot be deleted while an edit sequence references it.

### Edit decision list

EDL format version 3 identifies each clip's `source_type`. AI-generated clips include the exact AI job and shot-package IDs, shot key, provider/model metadata, source filename/content type/checksum, source duration and project output download endpoint. This keeps the edit manifest reproducible and makes the footage available to downstream assembly tooling.

### Frontend

The Production Studio timeline now lists approved AI-generated footage alongside selected performance takes. Editors can add an approved shot, trim its source range, reorder it, apply the existing transition/title/effect/audio-cue instructions, remove it from the sequence, and export an EDL. Removing a clip never deletes the generated master or the original previs.

### Current boundary

This increment integrates generated footage into the editorial sequence and EDL. The existing EDL export remains a manifest export; final video assembly/rendering must still be extended to resolve `source_type: "ai_generated_video"` and fetch the referenced generated master. This is deliberately separate from the AI generation server and from the 3D previs renderer.

## M2.4.6 — Separate rendered-only Final Cut

StoryForge now distinguishes between two editorial sequence types:

- **Production Edit** — the working edit may use selected performance takes and approved AI-rendered shots. This is useful while directing, comparing performances and assembling a rough cut.
- **Final Cut** — a separate, rendered-only editorial sequence. It accepts approved AI-generated video outputs, never raw performance takes, unrendered previs, or unapproved generations.

The sequence type is persisted and included in the edit decision list. The API enforces the restriction server-side, so a client cannot bypass the Final Cut source policy by submitting a performance take ID directly. Existing sequences default to Production Edit for backwards compatibility.

Final Cut has its own source list, clip trims, ordering, transitions, title/effect instructions and independent audio tracks/mix. It does not invoke the old Three.js take-replay renderer: that renderer is only appropriate for previs/performance takes. The Final Cut workspace will be rendered by the dedicated media assembly pipeline, which must decode the approved video sources and compose the final master.

The separation is intentional: changing the final edit must never alter a shot's generated master, production takes, storyboard, or previs. A generated shot can be reused in multiple cuts, and the same approved clip can be trimmed differently in each sequence.


Final Cut's rendered source pool includes both:
- approved AI-generated shot outputs; and
- active finalized MP4 video assets produced by StoryForge's server-side render pipeline (for example, a rendered scene or previously assembled scene master).

Both are immutable source files with project-scoped download endpoints and duration/dimension/checksum metadata. A Final Cut clip stores a reference to the source asset plus its own trim range. It never edits or overwrites the rendered master.


## M2.4.7 — Rendered-only Final Cut assembly

A Final Cut sequence can now be rendered as an actual MP4 by the server-side FFmpeg worker. The render request snapshots the exact sequence revision and resolves every clip to an immutable approved AI output or active rendered scene video. It rejects takes, previs and unapproved generations.

The worker:
- verifies each source file against its SHA-256 checksum;
- trims each clip to its source in/out points;
- normalizes picture dimensions, frame rate and pixel format;
- applies cut, fade and dissolve transitions;
- applies supported brightness, contrast, saturation, blur and grayscale effects;
- renders title overlays;
- mixes the original audio streams from video clips with the sequence's separate audio tracks, including track gain/pan and clip fades;
- encodes an H.264/AAC MP4 and records its checksum, duration, dimensions and file size.

Each completed master is stored as a new immutable production video asset and linked to its exact Final Cut revision. The master is available in render history and can be downloaded or previewed. Final Cut masters are deliberately excluded from the ordinary rendered-scene source pool to prevent accidentally adding a sequence's own output back into itself.

The browser UI queues the server render, polls its status, previews the finished master and offers an MP4 download. A later edit revision and render creates another master without replacing earlier exports. The server worker must be running with FFmpeg and FFprobe installed, and must share the configured production media storage with the API.


### Final Cut editing monitor and export settings

The Final Cut workspace includes a visual timeline with source-frame thumbnails, clip duration blocks, a global playhead, scrubbing, and a single-source playback monitor. The monitor previews the selected rendered source clip at the corresponding source time. It is an editorial preview rather than a real-time composite: titles, effects and transitions are applied by the server when the final master is rendered.

Final master export settings can be selected per render:
- 720p (1280×720)
- 1080p (1920×1080)
- 1440p (2560×1440)
- 4K UHD (3840×2160)
- 24, 25, 30, 48, 50 or 60 FPS

The selected resolution and frame rate are captured in the immutable render manifest, so changing export settings or editing the sequence does not alter previous masters.


### Final Cut subtitle track

Final Cut sequences now have a separate, editable subtitle track. Editors can create, revise and remove timed cues, add an optional speaker label, or import an `.srt` file in one bulk request. Subtitle cue changes increment the edit-sequence revision.

The final-cut render request snapshots the complete subtitle cue list alongside the clips and audio mix. The FFmpeg worker burns the captions into the finished MP4 at their timeline timestamps. The original source footage remains untouched, and previous masters retain their original subtitle snapshot.


## M2.4.9 — Professional audio automation

The production audio timeline now supports two additional mix controls, stored on the audio track and captured into immutable render snapshots:

- **Gain automation:** up to 200 ordered timeline keyframes per track, with linear interpolation between keyframes. Keyframes use absolute sequence time in milliseconds and linear gain from 0 to 2. Browser preview schedules the automation against the sequence clock; offline WAV rendering applies the same curve in FFmpeg.
- **Dialogue-triggered music ducking:** a music track can use a dialogue or voiceover track as its sidechain source. Threshold, compression ratio, attack and release are configurable. The audio renderer applies sidechain compression to the music while retaining the dialogue track in the final mix. When a music track is soloed, its configured dialogue sidechain is retained as a sidechain-only input and is not mixed into the output a second time.

API track reads and updates expose `gain_automation` and `ducking`. Validation requires strictly increasing keyframe times, bounded gains, and a dialogue/voiceover sidechain source from the same sequence. EDL exports and audio-render manifests snapshot both settings so later edits do not change previous renders.


## M2.4.10 — Title cards, credits and subtitle typography

Final Cut sequences now support independent full-frame title cards, separate from the video clip list:

- Create, edit and remove opening titles, intertitles and closing credit cards.
- Place each card at an absolute timeline start/end in milliseconds without trimming or modifying the underlying video.
- Choose cinematic, minimal or credits typography presets, plus background and text colours.
- Title cards are stored as sequence data and snapshotted into each immutable Final Cut render manifest.
- The FFmpeg renderer applies full-frame colour backgrounds and centered title/subtitle typography only during each card's time range.
- Final Cut export now supports subtitle font size, top/middle/bottom positioning, background-box opacity and text colour. These settings are captured in the render manifest and burned into the output MP4.

API routes:
- `GET /api/projects/{project_id}/edit-sequences/{sequence_id}/title-cards`
- `POST /api/projects/{project_id}/edit-sequences/{sequence_id}/title-cards`
- `PATCH /api/projects/{project_id}/edit-sequences/{sequence_id}/title-cards/{card_id}`
- `DELETE /api/projects/{project_id}/edit-sequences/{sequence_id}/title-cards/{card_id}`

Title-card edits increment the sequence revision. Render jobs retain the exact title-card and subtitle-style snapshot used to create each master.

## M2.4.11 — Professional finishing

Final Cut render jobs now snapshot a delivery profile (`web_streaming`, `broadcast`, `archive`, or `social`) alongside the exact sequence revision. Profiles select a conservative H.264 quality target and an integrated loudness target for the final audio mix:

- Web streaming: −16 LUFS integrated.
- Broadcast: −23 LUFS integrated.
- Archive: −18 LUFS integrated, with a higher-quality video CRF target.
- Social: −14 LUFS integrated.

The final audio bus receives an FFmpeg EBU-style `loudnorm` pass after summing and peak limiting, with a −1.5 dBTP ceiling. The renderer retains 48 kHz stereo AAC delivery and applies the mastering pass only to the assembled master, never to source audio assets.

Per-clip effect metadata supports bounded grading controls for brightness, contrast, saturation, gamma, temperature, tint, sharpening and vignette, in addition to the existing blur and monochrome options. Values are clamped in the renderer before becoming FFmpeg filter arguments. The existing independent opening/intertitle/closing cards remain revision-snapshotted. Final Cut now supports native FFmpeg xfade transitions including wipe, slide, smooth, circle, fade-through-black/white and pixelize variants in addition to cuts, fades and dissolves; transition overlaps are reflected in the timeline duration.

The delivery profile is part of the immutable render manifest, so changing a later export choice cannot alter an already queued or completed master.


## M2.4.12 — Final master preview & quality control

Completed Final Cut masters can be inspected through an authenticated on-demand quality-control endpoint. The report is computed from the immutable render manifest and the stored MP4; it does not rewrite the render job, manifest, or master file. It includes:

- MP4/container readability and SHA-256 integrity.
- Encoded resolution, frame rate and runtime compared with the render snapshot.
- Audio stream presence and profile-target integrated loudness/peak measurements.
- Availability and checksum verification for every referenced source clip.
- FFmpeg black-segment and frozen-frame detection. These are review flags, not automatic failures, because intentional fades and still shots may be creative choices.
- Subtitle cue range and overlap validation.

The Final Cut review panel provides the in-browser master preview, a technical report with pass/warning/fail states, and a browser-local pre-publication checklist for full playback, picture flags, subtitles, audio balance, rights/credits, and delivery settings. A failed technical report blocks the UI's review-complete indication; warnings require human review. The checklist is a local review aid, not a server-side publication permission or approval record.


## M2.4.13 — Standalone AI shot worker

The standalone `ai-worker` package now includes an executable queue worker that connects the durable shot queue to the configured ComfyUI provider.

- Polls `POST /api/ai-production/worker/claim` and processes one immutable shot-package revision at a time.
- Downloads the signed media records pinned in the manifest, verifies every downloaded file against its SHA-256 digest, and refuses media URLs outside the configured StoryForge API/public-base hosts.
- Passes verified image references to the ComfyUI provider and retains non-image production media as structured generation context.
- Reports progress and provider metadata through the worker update endpoint.
- Polls the authenticated worker status endpoint so owner/editor cancellation is observed before and after generation and while media is being downloaded.
- Uploads generated MP4 footage through the authenticated output endpoint. StoryForge validates the container signature and stores its own SHA-256 before moving the job into human review.
- A generated shot remains a review item; this worker does not approve it, add it to Final Cut, assemble a scene, or delete original takes.

Run `python -m pip install -e ai-worker` and then `storyforge-ai-worker` on a worker host. Configure `STORYFORGE_API_URL`, `STORYFORGE_AI_WORKER_TOKEN`, `STORYFORGE_COMFYUI_URL` and `STORYFORGE_AI_COMFYUI_WORKFLOW`. The API and worker must share the same random worker token.

The ComfyUI API exposes a global interrupt rather than a safe per-prompt cancellation primitive. To avoid interrupting unrelated jobs on a shared ComfyUI server, cancellation prevents StoryForge output ingestion but may leave the remote ComfyUI prompt running until it finishes. A later provider-specific cancellation integration can address this if the installed server offers isolated job cancellation.
