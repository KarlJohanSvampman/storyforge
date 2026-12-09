# Roadmap

## Working method
Work in small, demonstrable increments. Each milestone should produce something runnable and testable. Prefer a vertical slice over broad scaffolding.

## M0 — Collaborative storytelling

### M0.1 — Runnable skeleton
- [x] React + TypeScript frontend starts locally.
- [x] FastAPI backend starts locally.
- [x] Frontend can call a health endpoint.
- [x] Docker Compose runs the stack.
- [x] README contains exact setup instructions.

### M0.2 — Projects
- [x] Create and list projects.
- [x] View project details.
- [x] Define basic project membership and roles.
- [x] Persist data in PostgreSQL.
- [x] Record pending collaborator invitations (email delivery and acceptance deferred).

### M0.3 — Individual story contributions
- [x] Participants submit independent story contributions.
- [x] Contributions display author and creation time.
- [x] Every edit creates an immutable revision; original text is preserved.
- [x] Project participants can read contributions according to membership permissions.
- [x] Authors can revise or withdraw their own contributions; owners/editors can moderate project contributions.
- [ ] Local migration, API, and UI verification.

### M0.4 — Discussion and suggestions
- [x] Add comments to contributions, optionally anchored to a specific revision.
- [x] Submit a proposed alternative anchored to an exact contribution revision.
- [x] Allow owners/editors to accept, reject, or defer suggestions.
- [x] Preserve comment history and append-only suggestion decision history.
- [ ] Local migration, API, permission, and UI verification.

### M0.5 — Draft compilation and AI seam
- [x] Create a combined narrative draft from selected contributions.
- [x] Record exact contribution revisions and optional accepted suggestions used by each draft version.
- [x] Provide a provider-independent compiler interface with a deterministic source-assembly implementation.
- [x] Store compiled output as an unapproved proposal with provider/model/template metadata.
- [x] Allow a participant to edit and submit a new immutable proposal version while carrying forward provenance.
- [ ] Local migration, API, permission, concurrency, and UI verification.

### M0.6 — Approval and phase progression
- [x] Configure an owner-only or majority approval rule (default: owner-only).
- [x] Record append-only approve/reject vote events; the latest vote per eligible member determines the current tally.
- [x] Freeze the rule, eligible voter list, and threshold when voting first opens for a specific version.
- [x] Finalize one immutable approval or rejection decision for the exact current narrative version.
- [x] Move the project to the storyboard phase only when the owner finalizes an approval that meets the configured threshold.
- [x] Preserve vote history, decision-time tally snapshots, and project phase transition history.
- [ ] Local migration, permission, voting, rejection, approval, phase-lock, and persistence verification.

## M1 — Storyboard and creative assets

### M1.1 — Approved narrative storyboard foundation
- [x] Initialize one storyboard from the exact narrative version that triggered the approved storyboard phase transition.
- [x] Preserve separate storyboard interpretations for each approved narrative version.
- [x] Create and reorder scenes with summaries, production requirements, estimated duration, primary location, and participating story characters.
- [x] Create and update project-level character and location story-bible records.
- [x] Link scenes to exact excerpts from the immutable approved narrative, preserving offsets and excerpt snapshots.
- [x] Add append-only, optimistic-concurrency-protected working script revisions per scene.
- [ ] Local migration, API, permissions, passage-link, script revision, ordering, and persistence verification.

### M1.2 — Structured screenplay
- [x] Represent each scene script revision as ordered action, dialogue, parenthetical, transition, and production-note elements.
- [x] Attribute dialogue to an active story character assigned to the scene, preserving the character-name snapshot in each immutable revision.
- [x] Render structured blocks into a readable screenplay while preserving the typed element records.
- [x] Edit, add, remove, and reorder screenplay blocks in the browser.
- [x] Keep M1.1 plain-text script revisions readable and support converting them into a new structured revision without changing the original.
- [ ] Local migration, screenplay validation, speaker assignment, revision concurrency, and persistence verification.

### M1.3 — Project formats and TV-series structure
- [x] Add independent project format (movie, tv_series) and content category (fiction, documentary) fields with backward-compatible defaults.
- [x] Add TV-series seasons and episodes within each storyboard interpretation.
- [x] Attach each TV-series scene to an episode and scope scene ordering to that episode.
- [x] Preserve existing movie scenes as project-level scenes with no episode assignment.
- [x] Add browser workflows to create seasons/episodes and archive/restore them without deleting scene or script history.
- [ ] Local migration, API permissions, movie compatibility, series hierarchy, scene assignment, ordering, and persistence verification.

### M1.4 — Documentary research and claim-level fact-checking
- [x] Add a documentary source register with bibliographic metadata, URLs, citations, access timestamps, notes, and archive/restore controls.
- [x] Add discrete documentary claims with human/AI-assisted origin labels.
- [x] Link claims to exact supporting, challenging, or contextual evidence excerpts with page/section/timecode locators.
- [x] Add append-only human review decisions with rationale, reviewer identity, and evidence snapshots.
- [x] Invalidate a current fact-check when evidence is added or a cited source is changed/archived, preserving prior review history.
- [x] Enforce source/evidence requirements for supported, contested, and not-supported outcomes.
- [ ] Local migration, API permission, source/evidence integrity, review invalidation, and persistence verification.

### M1.5 — Reusable story-bible management
- [x] Edit character profiles: name, story description, visual description, and personality notes.
- [x] Edit location profiles: name, environment type, time period, description, and visual notes.
- [x] Archive and restore characters and locations without deleting their project-level records.
- [x] Preserve existing scene references and script history when a character or location is archived.
- [x] Keep archived existing references editable on their scenes while blocking new assignments until restored.
- [x] Keep screenplay name snapshots immutable when story-bible character names change.
- [ ] Local UI/API permission, existing-reference, archive/restore, name-snapshot, and persistence verification.

### M1.6 — Documentary interviews, media and rights
- [x] Add interview subjects with named, pseudonymous, and anonymous identity modes, plus dated interview sessions and notes.
- [x] Track draft/signed releases, explicit consent scope, permitted uses, expiry, signed-document references, and append-only withdrawal events.
- [x] Add archival/interview media provenance, rights holder, licence/basis, territory, validity, duration, attribution and permitted-use records, with version history.
- [x] Support private source-file uploads with size/type validation, SHA-256 checksums, project membership access, and a dedicated persistent storage volume.
- [x] Link currently supported claims into documentary outlines, scenes, exact screenplay revisions, narration, lower-thirds, and captions.
- [ ] Local migration, upload/download access, consent withdrawal, rights enforcement, claim placement, and persistence verification.

## M2 — Basic virtual production

### M2.0 — Actor and casting foundation
- [x] Separate persistent user-owned Actor profiles from project-owned story Characters.
- [x] Add production-scoped CastingAssignments with active/replaced/ended history.
- [x] Allow an actor to portray multiple characters unless project settings prohibit reuse.
- [x] Configure project-level default controller type and control mode, with per-casting overrides.
- [x] Separate controller identity (user, AI agent, script engine, system) from control mode (direct, command, assisted, autonomous, scripted).
- [x] Validate human controllers against active project membership and actor ownership before casting.
- [x] Preserve casting history and prevent archiving actors with active assignments.
- [x] Add browser casting workspace, actor talent library, production cast, controller inspector, and project performance policy.
- [x] Expand integration coverage for actor ownership boundary, project isolation, recasting, reuse policy, blank role labels, and controller validation.

### M2.1 — Scene runtime foundation
- [x] Create isolated SceneRuns from storyboard scenes, snapshotting the exact storyboard narrative version and active casting assignments into CastMemberInstances.
- [x] Add authority epochs, append-only controller assignment history, and time-bounded possession lease storage.
- [x] Add lease acquisition/renewal/revocation and authority-epoch enforcement endpoints, including temporary director possession and restoration of prior control.
- [x] Render an interactive Three.js set with procedural character stand-ins and selectable virtual camera presets.
- [x] Add owner-controlled storyboard-to-production phase activation with scene/casting readiness checks.

### M2.2 — Performance and recording
- [x] Add take lifecycle and timestamped, sequenced performance-event capture API with camera-state snapshots.
- [x] Store finalized takes as structured, replayable data.
- [x] Add browser-based virtual camera controls, take recording, event capture, and take finalization/selection UI.
- [x] Add finalized-take replay endpoint with immutable scene/cast snapshots and ordered event stream.
- [x] Add browser play/pause, event stepping, timeline scrubbing, transform interpolation and camera-preset reconstruction for supported payloads.
- [x] Add timecoded director annotations with author identity, event/performer anchors, and resolution state.
- [ ] Add side-by-side take comparison, higher-frequency capture, deterministic physics replay, and skeletal animation reconstruction.

### M2.3 — Motion capture and avateering
- [x] Add Quest WebXR connection and room-scale actor-zone setup panel.
- [x] Configure physical and virtual capture-area dimensions.
- [x] Calibrate actor-zone origin and facing direction from headset pose.
- [x] Display live head/wrist telemetry and mapped zone boundary state.
- [ ] Persist capture-zone calibration profiles and per-take snapshots.
- [ ] Build live humanoid avateering with IK and explicit inferred-joint indicators.
- [ ] Record timestamped body capture streams and replay skeletal animation.
- [ ] Add editable body-action and movement refinement.
- [ ] Add external-camera facial capture as a separate animation layer.
- [ ] Build Performance Composer for synchronized body, face, gaze and dialogue tracks.

See [docs/MOTION_CAPTURE_ARCHITECTURE.md](MOTION_CAPTURE_ARCHITECTURE.md) for capture-zone mapping, body/face separation, provenance and acceptance criteria.

### M2.4.11 — Professional finishing
- [x] Add immutable Final Cut delivery profiles for web streaming, broadcast, archive and social output.
- [x] Apply profile-specific integrated loudness normalization and true-peak limiting to the final mixed audio bus.
- [x] Expand safe per-clip grading controls with gamma, temperature, tint, sharpening and vignette.
- [x] Preserve title cards, subtitle styling, clip trims and transitions in revision-locked render snapshots.
- [ ] Verify profile loudness and visual output on representative real-world footage; complete local browser and Docker-worker regression testing.

### M2.4.12 — Final master preview & quality control
- [x] Add an authenticated, on-demand QC report for completed Final Cut masters without mutating immutable render manifests.
- [x] Verify MP4 readability, SHA-256 integrity, resolution, frame rate, runtime, audio stream and source-media availability/integrity.
- [x] Scan for black segments and frozen frames; report integrated loudness/peak against the selected delivery profile.
- [x] Validate subtitle cue timing and flag overlaps/out-of-range cues.
- [x] Add in-app master preview, technical check results and a browser-persisted pre-publication manual review checklist.
- [ ] Run backend integration tests, frontend build and Docker-worker QC against representative masters; verify FFmpeg log parsing across supported container versions.

## M3 — Editing and finished-film workflow
- [x] Select takes and arrange non-destructive scene clips in an editable sequence.
- [x] Support source trims, clip reordering, cut/fade/dissolve transitions, title overlays, effect metadata, and audio cues.
- [x] Export immutable, revision-stamped JSON edit decision lists (EDLs).
- [x] Upload and privately store reusable project audio assets with content hashes and project-scoped access.
- [x] Build independent dialogue, music, effects, ambience and voiceover tracks with gain, pan, mute and solo controls.
- [x] Place non-destructive audio clips with source trims, timeline offsets and fade-in/fade-out automation.
- [x] Preview synchronized multitrack mixes in the browser using the sequence millisecond timeline and Web Audio API.
- [x] Include immutable audio source, timing and mix instructions in revision-stamped EDL exports.
- [x] Queue durable offline audio render jobs from immutable mix snapshots.
- [x] Render 48 kHz stereo PCM WAV masters with FFmpeg, source trims, timeline offsets, gain, pan, mute/solo and fade automation.
- [x] Run renders in a dedicated Docker worker and expose job status, output checksums and authenticated WAV downloads.
- [x] Capture ordered selected takes from the Three.js scene viewport as a downloadable browser-generated WebM.
- [x] Reconstruct supported transform/camera events per clip and include title overlays.
- [x] Mux a completed offline WAV master into the WebM capture.
- [x] Provide render progress, cancellation and local download controls.
- [x] Upload browser captures into durable project-scoped video render jobs with revision and source SHA-256 snapshots.
- [x] Encode H.264/yuv420p video and AAC audio into MP4 using a dedicated FFmpeg worker.
- [x] Persist completed MP4 files as immutable production video assets with duration, dimensions, size and SHA-256 metadata.
- [x] Expose project-scoped asset listing and authenticated downloads, with queued/running/completed/failed job states and interrupted-job recovery.
- [x] Render scenes headlessly from EDL/replay data without a browser capture upload.
- [x] Snapshot selected takes, scene/cast metadata and ordered performance events against an exact sequence revision.
- [x] Reconstruct timestamped position, rotation and scale events at deterministic frame times.
- [x] Apply simple camera preset framing, scene labels and title overlays.
- [x] Composite cuts, fade-through-black and cross-dissolves in frame space.
- [x] Encode headless animatic frames to MP4 and persist them as project video assets.
- [x] Add a deterministic headless Three.js/WebGL renderer using a dedicated Playwright Chromium worker.
- [x] Share the procedural character-rig builder between the interactive Three.js viewport and headless renderer.
- [x] Reconstruct per-clip character transforms, camera snapshots/events, scene labels and title overlays in actual 3D geometry.
- [x] Composite cuts, fade-through-black and cross-dissolves from rendered 3D frames before FFmpeg MP4 encoding.
- [x] Preserve immutable EDL revision snapshots, durable job status, output checksums and authenticated production-asset delivery for 3D renders.
- [x] Load project-authored character and location GLB/GLTF bindings in the interactive and headless Three.js renderers.
- [x] Snapshot exact immutable asset versions, checksums and position/rotation/scale transforms into render manifests.
- [x] Verify headless renderer asset bytes against the snapshotted SHA-256 before loading.
- [ ] Add skeletal animation clips, retargeting, deterministic physics replay and animation blending.

- [ ] Implement native cross-dissolves, effect processing, configurable render profiles and persistent thumbnails/posters.

### M4.5 — Renderer asset integration

- [x] Consume project-scoped immutable character and location GLB/GLTF bindings in the interactive viewport.
- [x] Consume the same assigned models in headless Three.js renders.
- [x] Store editable position, rotation and scale placement transforms on asset bindings.
- [x] Snapshot exact asset versions and checksums in each headless render manifest.
- [x] Verify asset integrity and restrict headless browser asset requests to the job snapshot.

## M4 — Publication and public work pages

### M4.1 — Immutable release snapshots
- [x] Publish numbered releases from a specific approved storyboard/narrative version and a completed production video asset.
- [x] Snapshot project metadata, approved narrative content, storyboard seasons/episodes/scenes, character/location descriptions, and latest structured screenplay revisions.
- [x] Snapshot the exact video asset, source sequence revision, completed render job, checksum, duration, and dimensions.
- [x] Verify the source video file against its SHA-256 before publication.
- [x] Enforce owner-only publication and project/storyboard/video provenance boundaries.
- [x] Keep release records append-only through the API and independent of later project edits.
- [ ] Local migration, authorization, release numbering, provenance snapshot, integrity, and persistence verification.

### M4.2 — Public release pages
- [x] Give each release a permanent slug-based public page with a synopsis, publication date, poster/cover, trailer (when supplied), and finished media.
- [x] Respect snapshotted private, unlisted, and public visibility; only public releases appear in the public index.
- [x] Provide public playback and poster/trailer delivery through dedicated endpoints without exposing project-private production endpoints.
- [x] Generate and snapshot an immutable 16:9 JPEG cover from the master video, with a typographic fallback when a frame cannot be extracted.
- [x] Allow an optional completed project-owned MP4 trailer to be snapshotted and delivered separately.
- [ ] Local end-to-end UI, visibility, media-range, and integrity verification.

### M4.4 — Idea-first public project profiles and trailer curation
- [x] Give each project an independently configurable public profile, available before a finished film exists.
- [x] Separate private, unlisted-link and public-gallery visibility from immutable finished-release publication.
- [x] Curate multiple completed trailer versions on one project profile, without replacing the underlying project or release history.
- [x] Select screenshot frames by source video and timecode, with optional captions; serve generated stills only from selected project-owned media.
- [x] Render opt-in contributor, cast and production credits on the idea profile.
- [x] Keep idea scores/reviews separate from each individual trailer's scores/reviews.
- [x] Add unique user reports, automatic hiding after three distinct unresolved reports, and project-owner review moderation for idea/trailer feedback.
- [ ] Add stronger rate limits, account-reputation weighting, appeals, staff escalation and moderation audit history.
- [x] Add owner-only public-profile analytics for page views, last-viewed time, idea ratings, average score, and visible reviews; count views without storing visitor identities.
- [x] Allow owners to select a curated screenshot frame as the project hero/poster, with a first-frame fallback.
- [x] Add public idea-gallery search across title, logline, tagline and synopsis, plus creator, genre, category, format, sorting and incremental pagination.
- [ ] Complete local migration, API permission, FFmpeg frame extraction, browser and Docker regression verification.

### M4.3 — Credits and release presentation
- [x] Allow contributors and production participants to opt in to named credits with role labels.
- [x] Allow actor owners to opt in cast profiles and associate them with active character assignments.
- [x] Let participants revoke consent for future releases; existing release credit snapshots remain unchanged.
- [x] Snapshot only active, explicit credit consents into the immutable release manifest and render them on public pages.
- [ ] Local UI/API permission, consent/revocation, cast ownership, and release snapshot verification.

## M5 — Ratings, reviews, and discovery
- [x] Allow one editable 1–10 rating per user per release.
- [x] Add written reviews with editing, spoiler controls, helpful reactions, and reporting.
- [x] Display aggregate score, rating count, and rating distribution.
- [x] Add one-report-per-user safeguards and automatically hide a review after three distinct reports, retaining report records.
- [x] Add public discovery filters for genre, category, and creator.
- [x] Add recent, popular (rating count), and top-rated sorting with paginated results.
- [x] Add an idea-first project gallery alongside finished release discovery.
- [x] Add opt-in public creator profiles with biographies, avatar/portfolio links, public ideas and published works.\n- [x] Add shared public discovery facets for genres, formats, categories and opted-in creators.
- [x] Add baseline project-showcase review reporting and owner moderation.
- [ ] Add stronger anti-brigading safeguards, abuse rate limits and public-review staff escalation.

## M6 — Actor profiles and production economics
- [ ] Allow any user to create one or more actor personas, whether or not they create content.
- [ ] Add public performer profiles with biographies, media, skills, availability, and published credits.
- [ ] Allow users to manage actors through explicit, revocable manager relationships.
- [ ] Support casting offers and fee snapshots, with explainable rates influenced by credits, experience, and demand.
- [ ] Add production budgets and an auditable ledger for estimated, committed, and actual costs.
- [ ] Track retakes and other production actions as resource costs rather than arbitrary quality-score deductions.
- [ ] Add configurable unlimited-budget mode that still displays notional costs.
- [ ] Track views and simulated gross revenue separately from costs, ratings, and artistic quality.
- [ ] Design compatible casting contracts for human-controlled and AI-controlled performers.

## M7 — Adaptations and lineage
- [ ] Fork projects while preserving source lineage.
- [ ] Compare alternative storyboards and scene interpretations.
- [ ] Link adaptation releases to source works.
- [ ] Separate automated production metrics from human audience ratings.

## M8 — Advanced capture and immersive tools
- [ ] Improve webcam body and face tracking.
- [ ] Add manual facial performance tools and lip-sync refinement.
- [ ] Add WebXR acting and camera operation where supported.

## Definition of done for M0
A small group can create a project, submit individual contributions, discuss and suggest changes, produce a combined draft, approve a specific version, and see the project move to the storyboard phase. The workflow must preserve authorship and history.

## Deferred
Do not implement webcam tracking, facial capture, WebXR, character rigs, virtual cameras, editing, actor marketplace, budgets, dynamic hiring prices, revenue calculations, or public review features during M0. Keep future requirements in mind without building speculative infrastructure. Production economics must be designed as a cost ledger, not as a disguised scoring system.
