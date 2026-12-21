# StoryForge ComfyUI motion-conditioning nodes

This custom-node pack converts StoryForge's versioned body-performance envelope
into a timestamped RGB pose-frame batch. Connect the resulting IMAGE batch to
the **pose control-video** input of a Wan 2.2 Fun Control workflow.

## Install

Install into the ComfyUI environment on the GPU node:

~~~bash
cd /opt/ComfyUI/custom_nodes
git clone https://github.com/KarlJohanSvampman/storyforge.git storyforge-repo
ln -s /opt/ComfyUI/custom_nodes/storyforge-repo/comfyui-custom-nodes/storyforge_motion_conditioning \
  /opt/ComfyUI/custom_nodes/storyforge_motion_conditioning
~~~

Restart ComfyUI and confirm **StoryForge Body Pose Sequence** appears under
**StoryForge/Motion**. The node uses ComfyUI's existing NumPy and PyTorch
installations; it adds no Python package dependencies.

## Workflow wiring

1. Use a Wan 2.2 Fun Control API workflow and its Wan22FunControlToVideo
   sampler/control node.
2. Add **StoryForge Body Pose Sequence**.
3. Set conditioning_json to
   {{storyforge.performance:COMPOSITION_UUID:body}}.
4. Connect pose_frames to the sampler's pose control_video IMAGE input.
5. Connect the normal positive/negative prompt and start-frame/reference inputs.
6. Map the shot's scene start (milliseconds), duration, width, height and FPS
   to the node. scene_start_ms is the shot's start on the scene timeline;
   duration_ms should match the shot duration. The node subtracts the
   performance's scene offset before sampling the body take.
7. Keep the sampler's frame count and FPS aligned with the pose batch.

The node linearly interpolates canonical actor-local-metre joint positions at
the requested output frame rate and renders a fixed-scale front-view skeleton
sequence. It holds the first/last available pose outside the captured interval.
Only tracked canonical joints are rendered; inferred/missing joints are not
fabricated by this adapter.

## Compatibility and limitations

- This is a **Wan 2.2 Fun Control pose-control adapter**, not a generic Wan
  TI2V input. It requires a workflow/model that exposes a pose control-video
  input and the matching Wan 2.2 Fun Control model components.
- The companion **StoryForge Facial Expression Sequence** node converts the
  52 normalized ARKit-style channels into an animated 2D expression-guide
  IMAGE batch. Connect it only to a workflow that explicitly supports a
  facial guide/control-video input. It is not a morph-target rig and does not
  make Wan Fun Control or TI2V accept ARKit channels natively.
- The adapter visualizes StoryForge's canonical skeleton. It does not run
  pose estimation, infer hidden limbs, or claim the rendered control sequence
  is identical to an optical motion-capture rig.
- The official Wan 2.2 Fun Control workflow is a 14B model family. Do not
  assume it will fit an RTX 3060 12 GB. Keep the existing TI2V-5B profile for
  ordinary low-VRAM generation and use Fun Control only on a worker with
  sufficient advertised GPU memory after a real benchmark.
- A successful workflow run is not proof of faithful motion transfer. Review
  the generated shot for identity, limb continuity, contacts and timing.

The renderer enforces a 10-second, 241-frame and 32-million-pixel batch budget
to avoid unexpectedly large GPU/host allocations. Shorten the shot or lower
resolution if the limit is reached.


## Facial expression guide adapter

The **StoryForge Facial Expression Sequence** node consumes the separate
face envelope:

~~~text
{{storyforge.performance:COMPOSITION_UUID:face}}
~~~

Wire this placeholder to its conditioning_json input. Set scene_start_ms to
the shot's position on the scene timeline and duration_ms/FPS to the shot
settings. The node interpolates all 52 normalized channels, applies the
facial performance offset, and produces a stable-layout RGB facial expression
guide sequence. Eyelid aperture/gaze, brow position, mouth shape/opening and
cheek/nose cues are represented independently. Missing channels are neutral;
values are clamped to the normalized 0–1 range.

This output is an animated visual control guide, **not** a photorealistic face,
a 3D morph-target animation, or a native ARKit tensor. It can be connected to
a model workflow only if that workflow has a compatible facial guide/control
input. The current Wan 2.2 TI2V-5B and Fun Control workflows are not claimed to
consume this signal. For exact character-specific facial deformation, a
separate adapter must load the character's facial rig profile and drive its
morph targets; this node does not do that.

The facial node enforces the same 10-second, 241-frame and 32-million-pixel
batch budget. Review the guide sequence and generated result for timing,
expression shape and identity before approving a shot.

## Character-specific facial morph-target conditioning

For a character with a saved facial rig profile, use the additional workflow
placeholder:

~~~text
{{storyforge.performance:COMPOSITION_UUID:face_morphs}}
~~~

Connect it to **StoryForge Facial Morph Target Sequence**. StoryForge resolves
the composition's cast member to that character's bound GLB asset, snapshots
the asset version, SHA-256, facial rig signature and profile revision into the
immutable shot package, and supplies the recorded facial samples with that
profile. The node maps each captured ARKit-style channel to the exact morph
target name configured for that GLB, applies its per-channel scale, and emits
a timestamped JSON sequence of target weights. Unmapped channels are omitted;
mapped but absent channels are neutral (zero).

This is character-specific animation data, not the generic 2D face diagram.
A downstream character-animation/control workflow must load the same pinned
GLB asset and apply the emitted target weights to its morph targets to render
a matching 3D facial performance guide. The sequence alone does not deform a
mesh, and arbitrary video models (including the current Wan TI2V/Fun Control
workflows) do not consume morph-target JSON natively. This node deliberately
fails closed if the rig profile is missing or malformed rather than silently
falling back to the generic diagram.
