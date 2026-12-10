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
