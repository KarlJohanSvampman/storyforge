# Locomotion planning contract

This is the model-independent planning layer for procedural character locomotion. It is intentionally separate from captured face and upper-body performance streams.

## Version 1 plan

A `storyforge.locomotion-plan` contains:
- One open ground-plane path in environment-local metres (`x/z`).
- A named set of locomotion profiles.
- An initial profile and timecoded profile-change events.

Each profile groups gait, optional animation clip identity, world travel speed (m/s), animation playback rate, stride scale and a descriptive style label. Idle profiles have zero travel speed; walk, jog, run and custom profiles require positive travel speed.

Profile events specify an absolute scene-timeline time and a transition duration. During a transition, travel speed, playback rate and stride scale are linearly interpolated and the outgoing/incoming gait clips are exposed with complementary cross-fade weights. Overlapping transitions are rejected in v1 so a transition always has an unambiguous source and destination.

Paths are smoothed with a Catmull–Rom spline and sampled by approximate travelled distance rather than spline parameter. This gives downstream playback a stable path-progress coordinate even when control points are unevenly spaced.

## Deliberate boundaries

- The path and profile data do not mutate a performance take.
- Captured facial and upper-body streams remain authoritative for their channels.
- The locomotion plan is intended to drive lower-body animation and actor root translation only.
- This module does not yet load animation assets, retarget clips, edit paths in the UI, or render the resulting motion. Those are follow-on milestones.
- Imported clips will need a compatible humanoid rig mapping and leg-only channel mask before they can be used as locomotion sources.
