# StoryForge Production Capture and Cinematic Rendering — Repository Fit

**Status:** Architecture mapping and implementation sequence  
**Updated:** 2026-12-04  
**Scope:** Map the end-to-end filming specification to the current StoryForge implementation and identify the next concrete increments.

## 1. Existing implementation to reuse

The end-to-end production specification is an extension of existing StoryForge systems, not a greenfield subsystem.

| Pipeline concern | Existing implementation | Remaining work |
|---|---|---|
| Production session | `SceneRun` isolates a scene execution/rehearsal and its cast instances | Add capture configuration and device/session metadata to this existing boundary where needed; do not create a competing top-level session |
| Body capture | `PerformanceTake`, compressed `PerformanceCaptureChunk` samples, Quest head/wrist capture, actor-zone calibration, canonical humanoid reconstruction | Add richer device metadata, clock/calibration snapshots and orientation-rich capture where supported |
| Retargeting | Canonical humanoid v1, rig detection/editor, versioned character rig profiles, root motion, foot contacts/locks, optional clavicle mapping in PR #55 | Extend canonical orientation data and torso/twist distribution after PR #55 is merged |
| Facial capture | Consent-gated `FacialPerformanceTake`, compressed chunks, ARKit-compatible channels, versioned facial rig profiles | Add higher-fidelity sources, face-camera reference media and stronger capture calibration |
| Body/face sync | Immutable `PerformanceCompositionRevision` with independent body and face offsets; Performance Composer and preview | Extend composition with voice and later camera/gaze/hand channels |
| Audio | Project-scoped audio assets, non-destructive sequence tracks/clips, browser mix preview and FFmpeg audio master | Connect actor dialogue recordings to their performance compositions; add in-app voice capture and word-level timing |
| Camera | Per-take camera snapshots and camera performance events; virtual camera presets and Three.js viewport | Create an independently editable, timestamped camera performance track with lens/focus data and physical-camera calibration |
| Scene assembly | Scene runs, cast-member instances, selected takes, scene state snapshots, performance composition and immutable edit sequence manifests | Assemble body/face/voice/camera tracks into one shot-level scene manifest |
| 3D/video output | Interactive and headless Three.js renderers, GLB/GLTF asset library, immutable asset snapshots, animatic and 3D MP4 jobs, FFmpeg video/audio export | Headless skeletal animation replay, full camera-track reconstruction and audio conform for 3D scene renders |
| Photorealistic AI | Provider-independent AI direction is an architectural goal, but no end-to-end photorealistic video provider is integrated | Define provider capability contract, conditioning package, render jobs/revisions, consistency checks and provider adapters |

## 2. Important existing boundaries

### SceneRun is the capture-session boundary

A `SceneRun` already represents one isolated execution or rehearsal of a storyboard scene. It owns cast-member instances and performance takes. The proposed `CaptureSession` should therefore not be introduced as a second competing scene session.

If additional capture setup is needed, model it as versioned capture configuration associated with a SceneRun or as a child capture-session record only when multiple independent device sessions must coexist within one run. Keep the scene-run identity authoritative.

### Actor performance remains model-independent

Body and facial takes belong to the cast-member instance for the production run, while retargeting profiles belong to immutable character asset versions. Preserve that separation. A Character model replacement must not rewrite source Actor performance data.

### Existing audio assets are not yet voice performances

The audio subsystem already stores source audio and edits it on sequence-level tracks. The current Performance Composer does not link a particular dialogue/voice asset to an Actor's body and face takes. The voice-channel increment adds that explicit link and a scene-clock offset while retaining the existing audio asset as the source of truth.

### Existing camera data is not yet a camera performance

A take can store a camera snapshot and event records can carry camera events, but that is not equivalent to a dedicated camera track with timestamped transform, lens, focus and calibration samples. Build the camera track as a separate channel rather than overloading the Actor's body take.

### Existing 3D export is not yet the final cinematic renderer

The current headless 3D path snapshots selected takes, cast and GLB asset versions into an immutable render manifest and renders a Three.js scene. The documented renderer capability flags still report skeletal animation as unsupported. It must first learn to evaluate canonical body/facial performance data and camera tracks deterministically. Photorealistic AI rendering then consumes that structural reference; it must not replace the source performance.

## 3. Current increment: M2.3.15 — Voice-linked performance composition

Extend the existing immutable body/face composition with an optional project-scoped audio asset and its own scene-clock offset.

Requirements:

- Keep the audio file in the existing production media library.
- Link it by immutable asset ID, never by copying audio bytes into a composition row.
- Validate that the selected asset belongs to the same project, is active and has an audio media type.
- Store a voice offset in milliseconds with the same bounded range as body/face offsets.
- Include voice duration in the composition's union timeline bounds.
- Preserve old compositions: the new voice asset is nullable and voice offset defaults to zero.
- Preview the linked voice asset against the composition playhead.
- Keep the source audio unchanged; alignment changes create a new composition revision.
- Test cross-project rejection, offset alignment, legacy compositions and revision behavior.

This increment does not yet claim to provide an in-browser voice booth, transcription, word-level alignment or camera tracking.

## 4. Recommended implementation sequence after M2.3.15

### M2.3.16 — Capture configuration and synchronization contract

- Snapshot actor-zone calibration and source-device capabilities on each body take.
- Define one SceneRun monotonic clock contract for body, face, voice and camera.
- Store source timestamps, scene offsets, clock quality and missing-data intervals.
- Add a synchronization report for drift and gaps.
- Preserve raw capture chunks and existing take APIs.

### M2.3.17 — Camera performance channel

- Add a timestamped camera track independent of Actor takes.
- Store transform, focal length/FOV, focus distance and supported exposure/lens metadata.
- Support VR virtual-camera recording first.
- Add camera track selection and offsets in the shot composition.
- Retain static camera snapshots as backward-compatible initial state.

### M2.3.18 — Voice booth and dialogue alignment

- Record microphone input in-browser using MediaRecorder with explicit user permission.
- Upload the resulting audio through the existing production-media endpoint.
- Associate each recording with the Actor/cast instance and SceneRun.
- Add waveform, trim and sync-offset controls.
- Add optional transcription and word-level timing as derived, revisable metadata.
- Do not infer or clone an Actor's voice without explicit authorization.

### M2.3.19 — Deterministic animated shot manifest

- Combine selected Actor body/face/voice compositions, camera tracks, Character/prop/location asset revisions and effects into an immutable shot manifest.
- Extend the headless Three.js renderer to evaluate canonical skeletal animation at arbitrary timestamps.
- Reconstruct camera movement and conform dialogue/audio to the shot clock.
- Add golden-frame and deterministic timing tests.
- Clearly identify unsupported physical interactions or inferred tracking data.

### M2.3.20 — AI render orchestration foundation

- Define a provider-neutral render request and capability schema.
- Snapshot all source asset IDs, versions, checksums, scene/camera/performance revisions and visual references.
- Add queued/running/failed/completed jobs, cancellation and immutable output revisions.
- Begin with a mock provider and deterministic conventional render fallback.
- Validate that output jobs cannot mutate the underlying production assets.

### M2.3.21 — Photorealistic rendering adapters

- Integrate one provider that supports the required reference/control inputs.
- Add character identity references, pose/depth/segmentation conditioning where available.
- Add shot-level generation and selective regeneration.
- Evaluate temporal consistency, actor identity, camera adherence and performance similarity.
- Preserve the original 3D render and every AI-rendered revision for comparison.

## 5. Acceptance principle

A successful production pipeline must be able to trace every rendered shot back to:

1. The exact SceneRun and selected take revisions.
2. The Actor's body, face and voice source assets.
3. The camera track and its calibration.
4. The Character, environment and prop asset versions.
5. The shot assembly and render configuration.
6. The AI provider/model version and output revision.

No AI-rendered video is authoritative over the recorded performance. The source performance remains editable and reusable even if the AI provider changes or the visual result is regenerated.
