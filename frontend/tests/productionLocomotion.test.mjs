import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { createHumanoidLocomotionGlb } from "./fixtures/humanoidLocomotionGlb.mjs";
import { applyProductionLocomotion } from "../src/productionScene.ts";
import { detectHumanoidRigProfile } from "../src/humanoidRigProfiles.ts";
import { discoverLocomotionClips } from "../src/locomotionClipLibrary.ts";
import { LowerBodyLocomotionMixer } from "../src/lowerBodyLocomotionMixer.ts";

const plan = {
  schema: "storyforge.locomotion-plan",
  version: 1,
  path: {
    id: "straight-path",
    name: "Straight path",
    coordinateSpace: "environment-local-meters",
    points: [{ x: 0, z: 0 }, { x: 4, z: 0 }],
  },
  profiles: [{
    id: "walk",
    name: "Walk",
    gait: "walk",
    animationClipId: "character-asset:animation:0",
    animationClipIdsByMember: { "cast-member-a": "character-asset:animation:0" },
    travelSpeedMps: 1,
    playbackRate: 1,
    strideScale: 1,
    style: "natural",
  }],
  initialProfileId: "walk",
  events: [],
};

test("production locomotion moves the cast rig and seeks its discovered GLTF lower-body clip", () => {
  const root = new THREE.Group();
  const thigh = new THREE.Bone();
  thigh.name = "mixamorigLeftUpLeg";
  const spine = new THREE.Bone();
  spine.name = "mixamorigSpine";
  root.add(thigh, spine);

  const walkClip = new THREE.AnimationClip("Walk", 1, [
    new THREE.QuaternionKeyframeTrack(
      "mixamorigLeftUpLeg.quaternion",
      [0, 1],
      [0, 0, 0, 1, 0, Math.sin(Math.PI / 4), 0, Math.cos(Math.PI / 4)],
    ),
    new THREE.QuaternionKeyframeTrack(
      "mixamorigSpine.quaternion",
      [0, 1],
      [0, 0, 0, 1, Math.sin(Math.PI / 8), 0, 0, Math.cos(Math.PI / 8)],
    ),
  ]);
  const detected = detectHumanoidRigProfile(root);
  assert.ok(detected.profile.bindings.some(binding =>
    binding.bone === "mixamorigLeftUpLeg" && binding.start === "left_hip"));

  const discovered = discoverLocomotionClips("character-asset", [walkClip], detected.profile);
  assert.equal(discovered.clips.length, 1);
  assert.equal(discovered.clips[0].id, "character-asset:animation:0");
  const mixer = new LowerBodyLocomotionMixer(root, discovered.clips);
  const castRig = new THREE.Group();

  const pose = applyProductionLocomotion(castRig, mixer, plan, "cast-member-a", 500);

  assert.ok(pose.x > 0.35 && pose.x < 0.65, `expected about half a metre of travel, got ${pose.x}`);
  assert.ok(Math.abs(pose.z) < 0.05);
  assert.ok(Math.abs(castRig.position.x - pose.x) < 1e-9);
  assert.ok(Math.abs(castRig.position.z - pose.z) < 1e-9);
  assert.ok(Math.abs(castRig.rotation.y - pose.headingRadians) < 1e-9);
  assert.ok(thigh.quaternion.angleTo(new THREE.Quaternion()) > 0.2,
    "the selected lower-body animation should change the mapped thigh bone at 500ms");
  assert.ok(spine.quaternion.angleTo(new THREE.Quaternion()) < 1e-8,
    "the locomotion layer must not apply the source clip's upper-body spine track");

  mixer.dispose();
});


test("an imported GLB humanoid discovers and plays its embedded lower-body animation", async () => {
  const loader = new GLTFLoader();
  const gltf = await loader.parseAsync(createHumanoidLocomotionGlb(), "");
  assert.equal(gltf.animations.length, 1);
  assert.equal(gltf.animations[0].name, "Fixture Walk");

  const detection = detectHumanoidRigProfile(gltf.scene);
  assert.ok(detection.profile.bindings.some(binding =>
    binding.bone === "mixamorigLeftUpLeg" && binding.start === "left_hip"));
  assert.ok(detection.profile.bindings.some(binding =>
    binding.bone === "mixamorigSpine" && binding.start === "pelvis"));

  const discovered = discoverLocomotionClips("fixture-character", gltf.animations, detection.profile);
  assert.equal(discovered.clips.length, 1);
  assert.deepEqual(discovered.clips[0].includedTrackNames, ["mixamorigLeftUpLeg.quaternion"]);
  assert.deepEqual(discovered.clips[0].ignoredTrackNames, ["mixamorigSpine.quaternion"]);

  const skinnedMesh = [];
  gltf.scene.traverse(object => {
    if (object.isSkinnedMesh) skinnedMesh.push(object);
  });
  assert.equal(skinnedMesh.length, 1, "fixture must be parsed as a real skinned mesh");
  assert.ok(skinnedMesh[0].skeleton.bones.length >= 4, "fixture must contain a humanoid bone hierarchy");

  const mixer = new LowerBodyLocomotionMixer(gltf.scene, discovered.clips);
  const castRig = new THREE.Group();
  const importedThigh = detection.profile.bindings.find(binding => binding.bone === "mixamorigLeftUpLeg");
  let thighBone;
  gltf.scene.traverse(object => {
    if (object.isBone && object.name === importedThigh.bone) thighBone = object;
  });
  assert.ok(thighBone, "GLB loader should expose the mapped thigh as a Three.js Bone");

  const pose = applyProductionLocomotion(castRig, mixer, {
    ...plan,
    profiles: [{ ...plan.profiles[0], animationClipId: "fixture-character:animation:0",
      animationClipIdsByMember: { "cast-member-a": "fixture-character:animation:0" } }],
  }, "cast-member-a", 500);

  assert.ok(pose.x > 0.35 && pose.x < 0.65);
  assert.ok(Math.abs(castRig.position.x - pose.x) < 1e-9);
  assert.ok(thighBone.quaternion.angleTo(new THREE.Quaternion()) > 0.2,
    "the imported GLB's thigh pose should change at the requested absolute time");

  mixer.dispose();
});
