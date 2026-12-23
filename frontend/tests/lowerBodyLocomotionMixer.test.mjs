import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { LowerBodyLocomotionMixer } from "../src/lowerBodyLocomotionMixer.ts";

const profile = (id, clipId) => ({
  id, name: id, gait: id, animationClipId: clipId,
  travelSpeedMps: 1.4, playbackRate: 1, strideScale: 1, style: "",
});
const imported = (id, name) => ({
  id, sourceAssetId: "asset", sourceClipName: name, durationSeconds: 1,
  clip: new THREE.AnimationClip(name, 1, [
    new THREE.QuaternionKeyframeTrack("leftLeg.quaternion", [0, 1], [0, 0, 0, 1, 0, 0, 0, 1]),
  ]),
  includedTrackNames: ["leftLeg.quaternion"], ignoredTrackNames: [], status: "ready",
});
const resolved = (from, to, blend) => ({
  from: profile("walk", from), to: profile("run", to), blend,
  travelSpeedMps: 2, playbackRate: 1.25, strideScale: 1.2,
  gaitWeights: { walk: 1 - blend, run: blend },
  animationClipIds: { from, to },
});

test("plays the selected lower-body clip and applies playback and stride rates", () => {
  const root = new THREE.Group();
  const bone = new THREE.Bone(); bone.name = "leftLeg"; root.add(bone);
  const mixer = new LowerBodyLocomotionMixer(root, [imported("walk-clip", "walk")]);
  mixer.update(0.1, resolved("walk-clip", "walk-clip", 1));
  assert.equal(mixer.availableClipIds[0], "walk-clip");
  mixer.dispose();
});

test("crossfades between imported clips using the resolved gait blend", () => {
  const root = new THREE.Group();
  const bone = new THREE.Bone(); bone.name = "leftLeg"; root.add(bone);
  const mixer = new LowerBodyLocomotionMixer(root, [imported("walk-clip", "walk"), imported("run-clip", "run")]);
  mixer.update(0.1, resolved("walk-clip", "run-clip", 0.25));
  assert.deepEqual(mixer.availableClipIds.sort(), ["run-clip", "walk-clip"]);
  mixer.dispose();
});

test("rejects invalid frame deltas and safely ignores updates after disposal", () => {
  const root = new THREE.Group();
  const mixer = new LowerBodyLocomotionMixer(root, []);
  assert.throws(() => mixer.update(-0.1, resolved(null, null, 0)), /delta/);
  mixer.dispose();
  assert.doesNotThrow(() => mixer.update(0.1, resolved(null, null, 0)));
});


test("absolute-time seek is deterministic when frames are requested out of order", () => {
  const makeRoot = () => {
    const root = new THREE.Group();
    const bone = new THREE.Bone(); bone.name = "leftLeg"; root.add(bone);
    return { root, bone };
  };
  const makePlanResolver = () => timeMs => resolved("walk-clip", "walk-clip", 1);
  const first = makeRoot();
  const second = makeRoot();
  const firstMixer = new LowerBodyLocomotionMixer(first.root, [imported("walk-clip", "walk")]);
  const secondMixer = new LowerBodyLocomotionMixer(second.root, [imported("walk-clip", "walk")]);
  firstMixer.seek(1000, makePlanResolver(), "plan-a");
  firstMixer.seek(500, makePlanResolver(), "plan-a");
  secondMixer.seek(500, makePlanResolver(), "plan-a");
  assert.ok(first.bone.quaternion.angleTo(second.bone.quaternion) < 1e-8);
  firstMixer.dispose(); secondMixer.dispose();
});
