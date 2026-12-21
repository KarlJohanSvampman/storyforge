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
- It does not convert facial ARKit blendshape channels into facial motion.
  Facial samples remain available through StoryForge's separate face
  conditioning envelope for a future facial-rig/model adapter.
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
