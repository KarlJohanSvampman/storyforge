# Motion Capture and Avateering

> Status: implementation specification and incremental delivery plan. The initial M2.3 UI verifies Quest WebXR tracking and actor-zone calibration; it does not yet record skeletal animation or facial capture.

## Product goal

A director selects a prepared scene, assigns a player to a character, calls Action, and the player performs that character. StoryForge captures a reusable performance that can be refined and replayed independently of the final rendered video.

Body and face are separate animation layers. A body take can be recorded first; a facial performance can be captured later against that body take and synchronized on the same scene-time clock.

## 1. Capture pipeline

1. **Scene preparation:** Scene Builder supplies the environment, cast, props, lights, cameras and scene blocking.
2. **Actor-zone calibration:** Each performer receives a marked physical floor area with a local origin, forward direction, dimensions and tracking profile.
3. **Live body capture:** Quest tracking or another supported tracking source streams timestamped head, hand and (when available) body-joint poses.
4. **Retargeting:** Tracking samples are mapped into a canonical performer skeleton, then retargeted to the cast character's rig.
5. **Body take:** Raw tracking source, calibration snapshot and reconstructed body animation are stored separately.
6. **Facial pass:** A face camera records a close view; face tracking estimates expression channels and maps them to the character's facial rig.
7. **Performance composition:** Body, face, gaze, voice and dialogue tracks are aligned on one timebase and reviewed together.
8. **Refinement:** Directors/animators edit curves, poses, paths, timing, expression keys and transitions without overwriting source captures.

## 2. Actor capture zones

An ActorCaptureZone is a calibrated local coordinate frame on the physical floor. It records:

- physical width and depth in metres
- physical origin on the floor
- actor-facing yaw at calibration
- tracking reference-space identifier and calibration version
- virtual performance width and depth
- root-translation scale on X and Z
- safety inset from the physical boundary
- performer height calibration and optional rig-height ratio
- source device and tracking capabilities

The first setup UI allows physical and virtual dimensions to be entered and captures the current headset position/facing as the zone origin. It shows head and wrist telemetry in a top-down zone diagram.

### Scaling rules

- Default mapping is 1:1.
- Width and depth can have independent root-translation scales when the virtual set requires a different footprint.
- Translation scaling applies to character root travel only. It must not scale bone lengths, hand reach, head size or facial geometry.
- Do not silently warp the actor's skeleton to fit the virtual scene.
- When the planned path exceeds the physical area, use explicit locomotion strategies (walk-in-place, recenter/segment, root-motion, or an approved scale change) and preview the result before recording.
- Boundary warnings are director-visible. Safety margins should stop or warn before the actor reaches the real room boundary.

A zone belongs to a performer/capture session, not to a character permanently. The same performer can be mapped to different character rigs.

## 3. Body capture

### Initial Quest input

The first hardware target is Meta Quest WebXR immersive VR with `local-floor` and optional `hand-tracking` features. Capture:
- viewer/head position and orientation
- left/right wrist pose
- available hand joint poses (initially wrist and index tip for telemetry; expand to full hand joints)
- monotonic sample timestamps
- tracking validity / missing-joint state
- source device and runtime metadata

Quest headset + hand tracking does not provide accurate full-body or leg tracking by itself. Lower-body motion must be explicitly marked as estimated unless a supported additional tracker is connected. Never label inferred legs as captured motion.

### Canonical body representation

Use a rig-independent performer skeleton and normalized local joint transforms where possible. Store source samples and retargeted animation separately. A BodyCaptureSession references the actor zone and device; a BodyAnimationTake references the source session, skeleton definition, calibration snapshot and retargeter version.

### Retargeting and refinement

The runtime preview should initially map head and hand poses to a procedural humanoid rig using inverse kinematics. Shoulder and elbow placement may be inferred and must be identified as inferred. Later passes can add full-body trackers, skeletal reconstruction, foot locking, contact constraints, smoothing and curve editing.

## 4. Facial capture and composition

Facial animation is independent of body animation.

A FaceCaptureSession records a close-up external camera stream and calibration metadata. A face-tracking adapter estimates facial channels. The initial facial rig target should support:
- left/right brow raise and lower
- blink and eye openness
- eye gaze
- cheek raise
- smile/frown
- jaw open
- lip shapes / visemes
- mouth corner and lip compression

An ordinary webcam does not guarantee high-quality facial capture. Camera quality, lighting, frame rate, face visibility, tracking software and calibration affect results. Store the source video privately with explicit access controls; store extracted facial curves as a separate animation asset. Face capture requires clear performer consent and must not imply identity or voice cloning.

### Performance Composer

A composition contains independently editable tracks:
- body animation
- facial expression animation
- eye gaze
- dialogue / voice
- optional gesture or prop interaction tracks

The facial pass can be recorded after the body pass by playing back the body take as a reference. Both use a shared scene-time clock and explicit sync offset. The webcam prototype tracks a canonical 52-channel ARKit-compatible expression set and previews live retargeting on a facially rigged GLB. M2.3.13 persists consent-confirmed facial takes as compressed, checksummed chunks and stores facial rig profile revisions against immutable character asset versions. Source camera video remains local and is not uploaded. Body/face synchronization remains follow-on work. A replacement facial take must not alter the body take. A replacement body take must not delete facial work; the composer should flag alignment for review.

## 5. Recording and provenance

High-frequency samples must not be written as one relational-database row per frame. Use chunked capture payloads or object storage for raw streams and animation curves; relational records hold session metadata, checksums, versions and references.

Every take records:
- scene run and cast-member instance
- actor/capture-zone snapshot
- source device and tracking capabilities
- start/end timestamps and timebase
- raw capture asset reference and checksum
- reconstructed body/face asset references and checksums
- skeleton and facial-rig versions
- retargeter / tracker version
- missing tracking intervals and inferred channels
- editor revisions and provenance links

Raw captures are immutable. Corrections create new animation revisions. Final performance composition is non-destructive and remains distinct from the camera footage and editorial EDL.

## 6. Delivery milestones

### M2.3.1 — Capture setup and calibration
- [x] Add a director-side Quest WebXR connection and tracking telemetry panel.
- [x] Configure physical and virtual actor-zone dimensions.
- [x] Calibrate actor-zone origin and facing direction from the current headset pose.
- [x] Display head/wrist positions in a top-down zone view and warn when the mapped head leaves the virtual boundary.
- [ ] Persist calibration profiles and snapshots to the backend.
- [ ] Test on a physical Quest headset/browser.

### M2.3.2 — Live avateering
- [ ] Add a humanoid skeletal preview rig.
- [ ] Map headset pose and hand joints to the rig using inverse kinematics.
- [ ] Apply actor-zone root mapping without changing limb proportions.
- [ ] Show missing tracking and inferred joints explicitly.
- [ ] Add calibration/recenter and safe boundary feedback.

### M2.3.3 — Body take capture
- [ ] Add a timestamped high-frequency input stream and chunked storage.
- [ ] Record raw samples and retargeted body animation as separate assets.
- [ ] Add Action/Cut controls and take finalization.
- [ ] Replay skeletal animation and preserve source provenance.

### M2.3.4 — Body refinement
- [ ] Edit body actions, poses, root path, timing, curves and transitions.
- [ ] Preserve source take and save non-destructive animation revisions.
- [ ] Compare planned blocking with captured performance.

### M2.3.5 — Facial capture
- [ ] Add external-camera permission and device selection.
- [ ] Add neutral-face calibration and face tracking adapter.
- [x] Map tracked expressions to blendshape/morph-target channels in the live GLB preview.
- [ ] Save a separate facial take with source-video provenance and consent controls.

### M2.3.6 — Performance Composer
- [ ] Align facial take to a recorded body take.
- [ ] Add separate body, face, gaze and dialogue tracks.
- [ ] Edit facial curves and expression keyframes independently.
- [ ] Preview the combined character performance.
- [ ] Export a composed animation reference for scene playback and rendering.

### Later
- Multi-performer network capture, additional body trackers, foot/contact solving, advanced facial capture, lip-sync refinement, and cross-rig retargeting.

## 7. First acceptance test

On a Quest headset, a performer can connect to a prepared scene, calibrate a marked floor zone, move their head and hands, and see stable tracked positions relative to the calibrated zone. The director can identify tracking availability and boundary excursions. No claim of full-body capture is made until skeletal reconstruction and additional tracking are implemented.


## Persistent facial performance assets (M2.3.13)

Facial takes are separate from body takes and belong to the Actor performance in a specific scene-run/cast-member instance. The API requires explicit performer-consent confirmation before creating a take. The confirmation and performer-name snapshot are retained as provenance metadata; the source webcam video is not uploaded or stored by this implementation.

- `POST /api/projects/{project_id}/facial-takes` creates a recording after validating the scene-run and cast-member relationship.
- `POST /api/projects/{project_id}/facial-takes/{take_id}/chunks` appends ordered ARKit-52 samples in bounded batches (up to 120 samples). Chunks are gzip-compressed, checksummed, and stored outside relational frame rows.
- `POST /api/projects/{project_id}/facial-takes/{take_id}/finalize` validates the stored sample count and duration, then makes the take immutable.
- `GET /api/projects/{project_id}/facial-takes` lists project takes; chunk metadata and checksummed downloads are available per take.
- `GET/PUT /api/projects/{project_id}/production-assets/{asset_id}/facial-rig-profile` loads and appends a versioned facial morph-target profile for a specific immutable character asset version. Stale writes return HTTP 409; a new character asset version starts with an empty profile history.

The capture UI asks the operator to confirm performer consent before recording. It persists each completed take to the shared library and also offers a local JSON export. The facial rig preview loads the shared profile for the bound character asset and can save the current mapping as a new revision. The camera stream remains browser-local throughout.


## M2.3.14 — Body/face performance synchronization

Body and facial capture remain separate, immutable Actor-owned takes. A versioned performance composition binds one finalized body take and one finalized facial take to the same cast-member instance in the same scene run.

- The shared scene-run clock is expressed in integer milliseconds.
- Each channel has an independent signed offset. `scene_time_ms = take_timestamp_ms + channel_offset_ms`.
- Positive offsets delay a channel; negative offsets advance it. The API accepts offsets from -3,600,000 to +3,600,000 ms.
- The combined timeline bounds are calculated from both offset-adjusted take durations. No source samples are rewritten.
- Composition revisions are append-only and use optimistic concurrency. A stale revision update returns HTTP 409.
- A composition cannot combine takes from different actors or scene runs, and only finalized body/facial takes are accepted.
- The production composer lists eligible takes per actor, previews their relative timing, and saves or adjusts composition revisions.

API:
- `GET/POST /api/projects/{project_id}/performance-compositions`
- `GET /api/projects/{project_id}/performance-compositions/{composition_id}/revisions`
- `POST /api/projects/{project_id}/performance-compositions/{composition_id}/revisions`

The current preview is a timing/alignment view, not yet a rendered facial-and-body animation preview. The next step is to load both sample streams into the character playback pipeline and scrub them together.


## M2.3.15 — Combined character playback and scrubbing (in progress)

The first playback layer samples the immutable body and facial streams independently against the composition's shared scene clock. Each channel maps scene time back to its own take time using the saved signed offset. Body joint positions and facial channel values are interpolated between adjacent samples; head orientation uses quaternion slerp. Samples outside a take are held at the nearest edge. If two adjacent samples are separated by more than the configured interpolation-gap threshold, playback holds the nearest sample and marks that channel stale rather than inventing motion across missing data. Body joint tracked/inferred provenance is retained.

The pure playback sampler is covered by deterministic tests for signed offsets, different sample rates, interpolation, edge clamping, large gaps, provenance and invalid timestamps. Next work is loading persisted compressed chunks, exposing a scrub/playback transport, and driving the selected character's humanoid and facial retargeters together. This initial sampler does not yet claim rendered combined-character playback.


## M2.3.16 — Persisted combined playback and transport

The Production Studio performance composer now offers a combined playback panel for saved body/face compositions. It loads ordered body capture chunks from the project take API and facial chunks from the compressed facial chunk API, decompressing facial data in the browser. The playback sampler maps both channels onto the saved shared scene clock and offsets.

Transport includes play/pause, start, seek/scrub, playback speed (0.25×–2×), and optional looping. When a character GLB is bound to the composition's cast-member character, the preview loads that production asset, discovers its humanoid rig, applies the saved humanoid rig profile when available, and retargets the sampled body pose. Facial samples are applied to the GLB's morph targets using its saved facial rig profile or automatic channel mapping. Source takes and composition revisions remain immutable.

The preview is browser-rendered and requires a bound compatible character GLB for visible character playback. It is not yet a full scene playback system: actor root trajectory extraction/recomposition, foot-lock playback, multi-actor synchronized playback, animation blending, and Quest/webcam hardware validation remain future work.


## M2.3.17 — Root-motion and foot-contact playback

The persisted single-character preview now extracts pelvis trajectory from each sampled body pose and applies the pelvis-relative articulation to the character rig. The root follows the actor-local pelvis path while the preview camera follows the character so locomotion remains in view. Root extraction preserves the recorded reference origin and displacement separately; the retargeter applies displacement relative to that captured origin, so the first frame does not jump the model to the actor-local pelvis coordinates.

Foot contacts are detected across the ordered body take using the existing height/velocity hysteresis. During playback, the nearest contact state is selected at the sampled body-take time, and planted-foot anchors are applied to the interpolated canonical pose before root extraction. This keeps the planted foot fixed in the actor-local trajectory while the character root travels. The ankle receives the same correction as its foot. Original body and facial takes and composition revisions remain immutable.

This is still a single-cast-member preview. It does not yet solve foot contacts against a transformed world floor, estimate actor yaw from the body stream, or coordinate several actors on a scene-wide transport. Physical Quest/webcam validation remains outstanding.


## M2.3.18 — Multi-actor synchronized playback foundation

The multi-actor playback coordinator introduces one scene-wide timestamp while preserving each cast-member instance's independent body and facial takes. Each actor supplies its own signed body/facial offsets; the coordinator calculates the combined scene timeline and samples every actor at the same scene timestamp by delegating to the established single-actor interpolation path. Duplicate cast-member instances and invalid/non-monotonic sample timelines are rejected. Body-only and face-only actors remain valid and expose missing channels as stale rather than blocking the other actors.

This milestone's first slice is the deterministic scheduling/sampling layer. The next slice will load compositions and character assets for all cast members into one Three.js scene, apply per-actor root motion/foot contacts/facial rigs, and expose one transport for the entire scene. The coordinator does not mutate source takes or composition revisions.


## M2.3.18 — Multi-actor synchronized scene preview

The multi-actor stage lists saved body/facial compositions associated with the selected scene run and lets the director choose one composition per cast-member instance (defaulting to the highest revision). It resolves each selected composition's cast-member instance to its production character asset. Each character receives an independent Three.js model instance, humanoid retargeter, facial morph-target profile, foot-contact track and root-motion origin. Saved production rig profiles are preferred; auto-detection remains the fallback.

A single transport (play, pause, start, scrub, playback rate and loop) advances one scene clock. The coordinator samples all actors at that timestamp using their individual body/facial offsets. Body retargeting, foot locking, root translation and facial morph targets are applied per actor; actors are laid out side-by-side as a preview arrangement. Original performance takes and composition revisions remain immutable.

Current limitations: the preview arrangement is not yet a blocking/layout editor and does not restore authored scene positions, actor yaw tracks, props or location assets. Root translation is actor-local and each actor retains the baseline orientation of its GLB. The stage is a browser preview; physical camera/Quest capture and multi-actor hardware synchronization are not validated by this milestone.
