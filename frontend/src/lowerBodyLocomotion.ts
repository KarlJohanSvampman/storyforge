import * as THREE from "three";
import type { HumanoidRigProfile } from "./humanoidRetargeter";

/** Canonical joints that belong to the locomotion layer. Torso, arms, neck and head are deliberately excluded. */
const LOWER_BODY_JOINTS = new Set([
  "left_hip", "left_knee", "left_ankle", "left_foot",
  "right_hip", "right_knee", "right_ankle", "right_foot",
]);

export type LowerBodyClipResult = {
  clip: THREE.AnimationClip;
  includedTrackNames: string[];
  ignoredTrackNames: string[];
  missingLowerBodyBindings: string[];
};

/**
 * Creates an animation layer containing only tracks targeting bones mapped to
 * lower-body canonical joints. The input clip is not mutated.
 *
 * Supports standard Three.js PropertyBinding names such as
 * "mixamorigLeftUpLeg.quaternion" and ".bones[mixamorigLeftUpLeg].quaternion".
 */
export function createLowerBodyAnimationClip(
  source: THREE.AnimationClip,
  profile: HumanoidRigProfile,
): LowerBodyClipResult {
  const lowerBindings = profile.bindings.filter(binding =>
    LOWER_BODY_JOINTS.has(binding.start) || LOWER_BODY_JOINTS.has(binding.end),
  );
  const allowedBones = new Set(lowerBindings.map(binding => binding.bone));
  const missingLowerBodyBindings = lowerBindings.length
    ? []
    : ["No rig bindings map to canonical lower-body joints."];

  const includedTrackNames: string[] = [];
  const ignoredTrackNames: string[] = [];
  const tracks = source.tracks.filter(track => {
    const target = track.name.match(/\\.bones\\[([^\\]]+)\\]/)?.[1]
      ?? track.name.match(/^([^.[\\]]+)\\./)?.[1]
      ?? "";
    const include = allowedBones.has(target);
    (include ? includedTrackNames : ignoredTrackNames).push(track.name);
    return include;
  });

  return {
    clip: new THREE.AnimationClip(source.name + ":lower-body", source.duration, tracks),
    includedTrackNames,
    ignoredTrackNames,
    missingLowerBodyBindings,
  };
}
