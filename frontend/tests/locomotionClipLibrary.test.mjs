import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { discoverLocomotionClips } from "../src/locomotionClipLibrary.ts";

const profile = {
  id: "mixamo-test",
  label: "Test rig",
  bindings: [
    { bone: "mixamorigLeftUpLeg", start: "left_hip", end: "left_knee" },
    { bone: "mixamorigLeftLeg", start: "left_knee", end: "left_ankle" },
    { bone: "mixamorigRightUpLeg", start: "right_hip", end: "right_knee" },
    { bone: "mixamorigRightLeg", start: "right_knee", end: "right_ankle" },
    { bone: "mixamorigSpine", start: "pelvis", end: "spine" },
  ],
};

test("discovers usable lower-body clips from GLTF animations", () => {
  const walk = new THREE.AnimationClip("Walk", 1.2, [
    new THREE.QuaternionKeyframeTrack("mixamorigLeftUpLeg.quaternion", [0, 1.2], [0, 0, 0, 1, 0, 0, 0, 1]),
    new THREE.QuaternionKeyframeTrack("mixamorigSpine.quaternion", [0, 1.2], [0, 0, 0, 1, 0, 0, 0, 1]),
  ]);
  const faceOnly = new THREE.AnimationClip("Face", 1, [
    new THREE.NumberKeyframeTrack(".morphTargetInfluences[Smile]", [0, 1], [0, 1]),
  ]);
  const empty = new THREE.AnimationClip("Empty", 0, []);
  const result = discoverLocomotionClips("character-asset-v3", [walk, faceOnly, empty], profile);

  assert.equal(result.clips.length, 1);
  assert.equal(result.clips[0].id, "character-asset-v3:animation:0");
  assert.equal(result.clips[0].sourceClipName, "Walk");
  assert.equal(result.clips[0].durationSeconds, 1.2);
  assert.equal(result.clips[0].clip.tracks.length, 1);
  assert.equal(result.clips[0].ignoredTrackNames.length, 1);
  assert.equal(result.ignoredSourceClips.length, 2);
});

test("reports when a rig has no lower-body bindings", () => {
  const clip = new THREE.AnimationClip("Walk", 1, [
    new THREE.QuaternionKeyframeTrack("Spine.quaternion", [0, 1], [0, 0, 0, 1, 0, 0, 0, 1]),
  ]);
  const result = discoverLocomotionClips("asset", [clip], {
    id: "upper-only", label: "Upper only",
    bindings: [{ bone: "Spine", start: "spine", end: "chest" }],
  });
  assert.equal(result.clips.length, 0);
  assert.match(result.ignoredSourceClips[0].reason, /no lower-body bindings/);
});
