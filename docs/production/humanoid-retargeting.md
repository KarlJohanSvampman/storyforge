# Humanoid pose and rig retargeting

## Canonical source pose

StoryForge capture uses `storyforge.humanoid` v1 in calibrated actor-local metres (Y-up). The capture stream preserves raw Quest head/wrist measurements and stores a reconstructed joint map with separate `tracked` and `inferred` provenance lists.

A take's canonical pose is model-independent. It must not contain target character bone names, bind-pose transforms, mesh scale, or other asset-specific data.

## Retargeting adapter

`frontend/src/humanoidRetargeter.ts` provides `HumanoidRetargeter`.

A `HumanoidRigProfile` maps a rig's bone names to canonical start/end joints. The adapter:
1. Resolves the configured bones in a loaded Three.js hierarchy.
2. Caches their bind-pose local rotations and parent-space segment directions.
3. Optionally applies a uniform character-height fit.
4. Converts canonical joint endpoints into each bone parent's local space.
5. Applies a quaternion correction from the bind direction to the performance direction.

The retargeting preview now uses `detectHumanoidRigProfile` to inspect a loaded skeleton and match common aliases from Mixamo, Blender/Rigify, Unity-style and generic humanoid rigs. It reports mapped and missing semantic segments in the capture workspace. Detection is best-effort: ambiguous or custom rigs should use a hand-authored `HumanoidRigProfile`. The original Mixamo profile remains available as a reference profile.

The motion-capture workspace now resolves the selected cast member's bound character GLB from the project's production asset bindings. If its rig matches the included Mixamo profile, the live/replay canonical pose is applied to that imported model. The procedural preview remains visible when there is no bound model or no compatible mapped bone. This is an initial preview integration, not automatic rig detection or a final production retargeting pipeline.

Example:

```ts
const retargeter = new HumanoidRetargeter(gltf.scene, MIXAMO_HUMANOID_PROFILE, 1.7);
retargeter.apply(canonicalPose);
```

For another rig, provide a profile with that asset's actual bone names and the canonical joints each bone spans. Do not edit the captured take to accommodate a target rig.

## Current limitations

- This first adapter rotates mapped bones but does not yet solve twist distribution, hand/finger articulation, facial animation, root-motion policy, foot locking, or animation blending.
- Height fitting is uniform and approximate; it does not independently normalize limb proportions.
- The GLTF/GLB preview path is wired to project character bindings, but compatibility with real uploaded character assets still requires browser validation.
- Auto-detection is heuristic and name-based; it does not inspect mesh weights or infer bone meaning from geometry. Custom rigs may need hand-authored profiles.
- The inspector currently reports semantic segment coverage but does not yet provide an interactive bone-mapping editor.
- The preview is a capture-workspace validation surface, not yet the full production scene retargeting pipeline.

## Next validation

Upload representative Mixamo, Blender/Rigify and Unity-style humanoid GLB assets. Verify detected bone aliases, mapped/missing segment reports, replay alignment, scale, facing direction, fallback and cleanup. Add interactive profile editing and persistence after validating the heuristic detector on real assets.


## Interactive rig profile editor (M2.3.8)

The motion-capture workspace includes a manual bone-mapping editor for detected character rigs. Each canonical StoryForge segment can be assigned to a detected bone, or left unmapped. Custom assignments override the automatic name-based profile and are applied immediately to the live avatar preview.

Profiles are stored in browser local storage under the character ID (or cast-member ID when no character ID is available). This is a local per-browser convenience, not server-side production metadata; it does not synchronize between collaborators or devices. Use the editor's JSON export/import controls to move a profile between browsers or projects. The exported schema is `storyforge.humanoid-rig-profile`, version 1.

The editor warns about duplicate bone assignments. A mapping is only usable by the current retargeter when the selected bone has a child bone that establishes its segment direction. The inspector reports missing/unusable mappings. Custom mappings should be checked against a real character asset before production use.


Profile JSON imports are validated against the supported canonical segment pairs before being applied. Bone names are resolved against the currently loaded character asset at retarget time, so a profile imported for a different rig may show missing mappings until corrected in the editor.


## Shared, versioned rig profiles (M2.3.9)

Rig profiles are now stored by the backend against a specific immutable character production-asset version. A character asset re-upload creates a new asset ID/version and therefore starts with no inherited rig profile; the previous asset and its profile history remain available. This prevents a bone map from silently being applied to a changed skeleton.

The project-scoped API exposes:
- `GET /api/projects/{project_id}/production-assets/{asset_id}/rig-profile` — current profile, or `null` when none has been saved.
- `PUT /api/projects/{project_id}/production-assets/{asset_id}/rig-profile` — append a new profile revision using `expected_revision` for optimistic concurrency.
- `GET /api/projects/{project_id}/production-assets/{asset_id}/rig-profile/versions` — revision history (most recent first).

Only character assets accept rig profiles. The same project membership and write permissions as production assets apply; viewers cannot save, and published projects remain read-only. Concurrent stale saves return HTTP 409 instead of silently overwriting a collaborator's changes. Each revision records its author, timestamp, asset version and optional detected-rig signature.

The capture workspace loads the shared profile for the currently bound character asset and saves edits through this API. M2.3.8 browser-local profiles are migrated to the shared store on first load where possible; local storage remains a fallback if the API is temporarily unavailable. JSON import/export remains available for portability.


## Retargeting quality and motion processing (M2.3.10)

`frontend/src/humanoidMotion.ts` adds model-independent utilities for preparing canonical body performances:

- `blendCanonicalSkeletons(first, second, weight)` blends joint positions without mutating either source and retains tracked/inferred provenance. It supports both actor-local poses and pelvis-local poses, but rejects mixing coordinate spaces.
- `separateRootMotion(pose, origin)` extracts pelvis travel in actor-local metres and returns a pose explicitly marked `pelvis-local-meters`. `recomposeRootMotion(sample)` restores an actor-local canonical pose when needed.
- `detectFootContacts(frames, options)` detects planted feet using floor height and foot velocity, with separate enter/exit thresholds to avoid contact flicker. Each contact captures a stable anchor.
- `applyFootLocks(pose, contacts)` keeps a planted foot at its anchor and translates the ankle by the same correction.

`HumanoidRetargeter.apply(pose, options)` accepts optional foot-contact data. `applyBlended(first, second, weight, options)` blends actor-local body performances before retargeting them to the selected character rig. `applyBlendedRootMotion(first, second, weight)` blends pelvis-relative articulation and the independent root trajectories together. For root-motion-separated takes, `applyRootMotionSample(sample)` applies the pelvis-relative articulation at the extracted actor trajectory without double-applying translation. Foot-contact anchors are applied on actor-local poses; root-motion and contact processing remain explicit stages so callers can choose the correct coordinate space.

The frontend CI now runs deterministic Node-based regression tests for blending, root-motion separation, contact hysteresis, foot locking, input immutability and timestamp validation before the TypeScript production build.

These utilities operate on canonical actor-local poses and do not alter captured takes or character rig profiles. Twist distribution, hand/finger articulation, face animation and non-uniform limb proportion fitting remain separate follow-up work. Real GLB assets and Quest-captured takes still require hands-on browser/headset validation.


## Clavicle and shoulder articulation (M2.3.11)

The canonical skeleton already contains chest and left/right shoulder joints. Rig profiles can now map a dedicated clavicle bone from the chest joint to the corresponding shoulder joint. Automatic detection recognizes common Mixamo, Blender-style and generic clavicle/shoulder aliases; the interactive profile editor exposes both clavicle mappings. Existing profiles remain valid because these bindings are optional.

The retargeter applies the clavicle's swing from the chest-to-shoulder vector before the upper-arm segment is solved. This gives rigs with separate clavicle bones an additional articulation point for shoulder elevation and reach, while rigs without clavicle bones continue using the existing upper-arm mapping. The server validates the two new canonical segment pairs and retains the existing duplicate-segment and duplicate-bone protections.

This remains a position-driven approximation: canonical v1 does not contain independent joint orientation or axial twist data, so it cannot faithfully reconstruct shoulder roll or distribute forearm twist. Those require a later canonical pose extension and source capture data, rather than guessing twist from endpoint positions.
