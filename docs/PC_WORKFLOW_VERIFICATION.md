# PC workflow verification

This guide is the manual acceptance checklist for the browser/desktop workflow. It follows the current UI and deliberately separates what can be verified from the regular PC browser from the later headset-only VR checks.

## Start the application

From the repository root:

```bash
docker compose up --build
```

Wait for the backend health endpoint to respond, then open:

- Creator workspace: http://localhost:5173
- Backend health: http://localhost:8000/api/health
- API documentation: http://localhost:8000/docs

The default local Compose configuration uses a fixed development identity. It is suitable for exercising the owner workflow, not for production authentication or true multi-user permission testing.

## Workflow at a glance

| Stage | Workspace | What you do | Completion evidence |
|---|---|---|---|
| 1 | Overview / My projects | Create and open a project | Project overview shows the new project |
| 2 | Story | Add contributions, revise them, discuss suggestions, assemble a draft and approve a version | An approved immutable narrative version |
| 3 | Pre-production | Initialize the storyboard; create scenes, characters and environments; assign characters to scenes | Scene list and creative assets are saved |
| 4 | Studio — Stage | Open a storyboard scene as a scene run; arrange the set and cast | A scene run appears in Studio |
| 5 | Studio — Capture | Record a take, append performance events, finalize it and select it for editing | A finalized/selected take is available to the editor |
| 6 | Studio — Generate shots | Prepare AI shot packages from the scene and its visual references; review generated results | Approved generated footage is available as an edit source |
| 7 | Post-production | Create a working edit, add selected takes and approved shots, refine the sequence and render/review | A reviewed working edit and, when eligible, completed scene masters |
| 8 | Delivery | Manage credits, publish an immutable release and configure the evolving project profile | Public release page and project profile show the intended material |

The exact controls available at a stage depend on the project's phase and the data already created. Do not treat a hidden or disabled later-stage tab as a failure before its prerequisite is complete.

## Detailed PC walkthrough

### 1. Start a project

1. Open **My projects** in the left navigation.
2. Select **New project**.
3. Enter a project title. Add a logline, description and genre/subject if useful.
4. Choose **Movie** or **TV series**, then **Fiction** or **Documentary**.
5. Create the project and confirm that its overview opens.

For the first pass, use a small fictional movie with one short scene. This keeps the initial verification focused on the production flow rather than series structure or documentary research.

### 2. Develop and approve the story

1. Open the **Story** project tab.
2. Add a contribution with a title and body.
3. Confirm that it appears in the contribution list.
4. Revise the contribution and confirm that the previous revision remains available in its history.
5. Add a comment or proposed alternative where available; verify that the suggestion's decision history is visible.
6. In **Combined story draft**, select the contribution revision(s) to include and assemble a draft proposal.
7. Revise the proposal once and confirm that a new immutable version is created with its source provenance.
8. Review the approval rule and cast the required vote.
9. As project owner, finalize the decision using **Approve narrative & enter storyboarding**.

Expected result: the project moves into storyboarding and the approved narrative version remains the source snapshot for the storyboard.

For a documentary project, also verify the research workspace separately: register a source, create a claim, attach evidence and record a fact-check decision. This is an additional branch, not a prerequisite for the fiction walkthrough.

### 3. Prepare the storyboard

1. Open **Pre-production**.
2. If no storyboard exists, select **Initialize storyboard**.
3. In **Scenes**, create a scene with a title and summary. Add requirements, an estimated duration and a location if appropriate.
4. In **Characters**, add a project character and fill in the story description, visual description and personality notes.
5. If testing a sequel, use the character import flow from another project. Confirm that the imported character is an independent project-local copy and that its source project is identified.
6. Assign the character to the scene and save.
7. In **Environments**, create or edit the scene location. Review its visual notes, elements, layout and available condition/activity settings.
8. Reopen the scene and verify that its character and environment assignments persisted.

For a TV series, also verify **Series structure** by creating a season and episode and assigning the scene to the correct episode.

### 4. Stage a scene in Studio

1. Open **Studio** once it becomes available for the project.
2. In the **Stage** subtab, choose the storyboard scene under **Prepare scene**.
3. Select **Open scene in Studio**.
4. Confirm that the scene run appears and the 3D viewport loads.
5. Review the cast-member instances and scene environment.
6. Exercise the available camera presets and scene arrangement controls.

Expected result: Studio is working against a scene run created from the storyboard, rather than editing the storyboard record itself.

### 5. Capture a performance

1. Switch to **Capture**.
2. Select the current scene run.
3. Select the character whose performance you want to record, where the UI asks for one.
4. Start a take.
5. Append at least one event (for example, a cue, gesture, expression, transform or voice marker) with a timestamp.
6. Finalize the take and select it for editing.
7. Review the take's event list, duration and replay controls.

Expected result: the take is finalized and can be selected as an editorial source. A recording that is still in progress must not be treated as a finished take.

This PC pass verifies the browser controls and data flow. Quest/WebXR connection, room-scale calibration and headset tracking are a separate VR pass.

### 6. Generate additional shots

1. Switch to **Generate shots**.
2. Select the scene run if it is not already selected.
3. Open the AI shot-package workflow.
4. Review the scene, character and visual-reference inputs before submitting work to a configured render provider/node.
5. When a result is available, inspect it and use the review/approval controls before treating it as an edit source.

Expected result: generated footage remains subject to review; it is not silently treated as approved editorial material.

If no render node/provider is configured, verify the package preparation and its visible queued/unavailable state, and record that the actual generation step is environment-blocked. Do not mark generation as passed merely because the panel opens.

### 7. Edit and finish

1. Open **Post-production** and choose the **Edit** workspace.
2. Create a **Working edit** sequence.
3. Add a selected take and, when available, an approved AI-generated shot.
4. Review the timeline and adjust clip order, trims, transitions, title overlays, effects and audio cues as supported.
5. Save changes and reopen the sequence to verify persistence.
6. Review the render/preview and quality-control information.
7. Only after a scene has been completed and promoted, verify that its scene master can be used in a **Final Cut** sequence. Raw takes and individual AI shots must not be accepted as Final Cut scene masters.

Expected result: the working edit remains non-destructive, and Final Cut eligibility is limited to completed, promoted scene masters.

### 8. Deliver and publish

1. Open **Delivery**.
2. Review project credits and the publication controls.
3. Create a release from the finished master when one is available.
4. Verify the release's title, synopsis, trailer/media and credit snapshot.
5. Open the public release page and confirm that it represents the immutable release.
6. Review **Project profile** settings separately. The evolving project profile/gallery is not the same thing as the permanent release snapshot.

Expected result: later edits to the project do not silently rewrite an already published release.

## Screenshot and evidence checklist

Capture screenshots from the running application, not mockups. Save them under a dated folder such as `docs/screenshots/pc/YYYY-MM-DD/` and use these filenames:

1. `01-overview.png` — workspace overview and navigation.
2. `02-project-create.png` — new-project form with format/category.
3. `03-story-contributions.png` — contribution form and contribution list.
4. `04-story-draft-approval.png` — draft provenance and approval state.
5. `05-preproduction-scenes.png` — scene list and scene editor.
6. `06-preproduction-characters.png` — character profile and import/source indication.
7. `07-preproduction-environments.png` — environment editor and layout.
8. `08-studio-stage.png` — scene run and 3D viewport.
9. `09-studio-capture.png` — capture controls and take review.
10. `10-studio-generation.png` — AI shot-package inputs and result/review state.
11. `11-postproduction-edit.png` — working edit timeline.
12. `12-delivery-release.png` — release controls or public release page.
13. `13-project-profile.png` — public project profile/gallery.

Avoid including personal information, credentials, private source material or real collaborator email addresses in screenshots.

## Verification record

For each numbered stage, record:

- **Result:** Pass / Fail / Blocked.
- **Environment:** browser and OS; Docker Compose revision.
- **Evidence:** screenshot filename and relevant browser-console/backend log excerpt.
- **Issue:** concise reproduction steps and expected vs. actual behavior.

A stage is **Blocked**, not **Passed**, when it depends on an unavailable render provider, worker, media asset or external device.

## Current test boundary

The repository CI currently runs backend migrations/tests, deterministic frontend logic tests, the TypeScript/Vite production build and Docker Compose configuration validation. Those checks do not replace a real browser walkthrough of the creator UI. This document makes that manual PC acceptance pass repeatable; actual UI screenshots and live provider/device checks must be captured from a running environment.

After the PC walkthrough is complete, repeat the relevant Studio capture checks with the supported headset/WebXR setup and record that as a separate VR verification pass.
