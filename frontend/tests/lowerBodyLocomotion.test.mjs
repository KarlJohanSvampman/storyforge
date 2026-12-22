import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { createLowerBodyAnimationClip } from "../src/lowerBodyLocomotion.ts";

const profile = {
  id: "test-humanoid",
  label: "Test humanoid",
  bindings: [
    { bone: "Hips", start: "pelvis", end: "spine" },
    { bone: "LeftUpLeg", start: "left_hip", end: "left_knee" },
    { bone: "LeftLeg", start: "left_knee", end: "left_ankle" },
    { bone: "RightUpLeg", start: "right_hip", end: "right_knee" },
    { bone: "RightLeg", start: "right_knee", end: "right_ankle" },
    { bone: "Spine", start: "spine", end: "chest" },
    { bone: "Head", start: "neck", end: "head" },
  ],
};

test("lower-body clip keeps leg tracks and excludes torso, head and face tracks", () => {
  const source = new THREE.AnimationClip("walk", 1, [
    new THREE.QuaternionKeyframeTrack("LeftUpLeg.quaternion", [0, 1], [0, 0, 0, 1, 0, 0, 0, 1]),
    new THREE.QuaternionKeyframeTrack(".bones[LeftLeg].quaternion", [0, 1], [0, 0, 0, 1, 0, 0, 0, 1]),
    new THREE.QuaternionKeyframeTrack("RightUpLeg.quaternion", [0, 1], [0, 0, 0, 1, 0, 0, 0, 1]),
    new THREE.QuaternionKeyframeTrack("Hips.quaternion", [0, 1], [0, 0, 0, 1, 0, 0, 0, 1]),
    new THREE.QuaternionKeyframeTrack("Spine.quaternion", [0, 1], [0, 0, 0, 1, 0, 0, 0, 1]),
    new THREE.QuaternionKeyframeTrack("Head.quaternion", [0, 1], [0, 0, 0, 1, 0, 0, 0, 1]),
  ]);

  const result = createLowerBodyAnimationClip(source, profile);
  assert.deepEqual(result.includedTrackNames, [
    "LeftUpLeg.quaternion", ".bones[LeftLeg].quaternion", "RightUpLeg.quaternion",
  ]);
  assert.equal(result.clip.tracks.length, 3);
  assert.equal(result.ignoredTrackNames.length, 3);
  assert.equal(source.tracks.length, 6);
  assert.equal(result.missingLowerBodyBindings.length, 0);
});

test("reports a rig profile without lower-body mappings", () => {
  const result = createLowerBodyAnimationClip(new THREE.AnimationClip("empty", 0, []), {
    id: "upper-only",
    label: "Upper only",
    bindings: [{ bone: "Spine", start: "spine", end: "chest" }],
  });
  assert.equal(result.clip.tracks.length, 0);
  assert.equal(result.missingLowerBodyBindings.length, 1);
});
