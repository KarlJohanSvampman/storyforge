import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { HumanoidRetargeter } from "../src/humanoidRetargeter.ts";
import { detectHumanoidRigProfile } from "../src/humanoidRigProfiles.ts";
import { separateRootMotion } from "../src/humanoidMotion.ts";

test("tracked head orientation rotates imported head in actor space and reset restores its rest pose", () => {
  const root = new THREE.Group();
  root.quaternion.setFromAxisAngle(new THREE.Vector3(0, 1, 0), 0.4);
  const neck = new THREE.Bone(); neck.name = "mixamorigNeck"; neck.position.y = 1.4;
  const head = new THREE.Bone(); head.name = "mixamorigHead"; head.position.y = 0.2;
  const tip = new THREE.Bone(); tip.position.y = 0.18;
  root.add(neck); neck.add(head); head.add(tip); root.updateMatrixWorld(true);
  const rest = head.quaternion.clone();
  const retargeter = new HumanoidRetargeter(root, { id: "head-test", label: "Head test", bindings: [{ bone: "mixamorigHead", start: "neck", end: "head" }] });
  const pose = { format: "storyforge.humanoid", version: 1, coordinate_space: "actor-local-meters", joints: { neck: { x: 0, y: 1.4, z: 0 }, head: { x: 0, y: 1.6, z: 0 } }, tracked: ["head"], inferred: ["neck"] };
  const yaw = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 3);
  retargeter.apply(pose, { headOrientation: { x: yaw.x, y: yaw.y, z: yaw.z, w: yaw.w } });
  const actual = head.getWorldQuaternion(new THREE.Quaternion());
  const actor = root.getWorldQuaternion(new THREE.Quaternion());
  const baseline = head.parent.getWorldQuaternion(new THREE.Quaternion()).multiply(rest);
  const expected = actor.clone().multiply(yaw).multiply(actor.clone().invert()).multiply(baseline);
  assert.ok(actual.angleTo(expected) < 1e-6);
  retargeter.reset();
  assert.ok(head.quaternion.angleTo(rest) < 1e-8);
});

test("asymmetric raised wrist gives the inferred torso a subtle lateral response", async () => {
  const { reconstructCanonicalSkeleton } = await import("../src/canonicalSkeleton.ts");
  const head = { x: 0, y: 1.68, z: 0 };
  const neutral = reconstructCanonicalSkeleton(head, { x: -0.48, y: 1.05, z: 0 }, { x: 0.48, y: 1.05, z: 0 });
  const raisedLeft = reconstructCanonicalSkeleton(head, { x: -0.48, y: 1.65, z: 0 }, { x: 0.48, y: 1.05, z: 0 });
  assert.ok(raisedLeft.joints.chest.x < neutral.joints.chest.x);
  assert.ok(raisedLeft.joints.spine.x < neutral.joints.spine.x);
  assert.ok(Math.abs(raisedLeft.joints.chest.x - neutral.joints.chest.x) < 0.04);
  assert.deepEqual(raisedLeft.joints.left_wrist, { x: -0.48, y: 1.65, z: 0 });
});

test("root-motion retargeting applies displacement relative to the captured origin", () => {
  const root = new THREE.Group();
  root.position.set(2, 0, 1);
  root.quaternion.setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 2);
  const retargeter = new HumanoidRetargeter(root, { id: "empty", label: "Empty", bindings: [] });
  const pose = {
    format: "storyforge.humanoid",
    version: 1,
    coordinate_space: "actor-local-meters",
    joints: { pelvis: { x: 1.25, y: 0.2, z: 0.5 }, head: { x: 1.25, y: 1.9, z: 0.5 } },
    tracked: ["head"],
    inferred: ["pelvis"],
  };
  const sample = separateRootMotion(pose, { x: 0.25, y: 0.1, z: -0.5 });
  retargeter.applyRootMotionSample(sample);
  assert.ok(Math.abs(root.position.x - 3) < 1e-8);
  assert.ok(Math.abs(root.position.y - 0.1) < 1e-8);
  assert.ok(Math.abs(root.position.z) < 1e-8);
});


test("clavicle bindings retarget shoulder reach from the chest joint", () => {
  const root = new THREE.Group();
  const clavicle = new THREE.Bone();
  clavicle.name = "mixamorigLeftShoulder";
  const upperArm = new THREE.Bone();
  upperArm.position.set(-0.2, 0, 0);
  const elbow = new THREE.Bone();
  elbow.position.set(-0.3, 0, 0);
  root.add(clavicle);
  clavicle.add(upperArm);
  upperArm.add(elbow);
  root.updateMatrixWorld(true);

  const retargeter = new HumanoidRetargeter(root, {
    id: "clavicle-test",
    label: "Clavicle test",
    bindings: [{ bone: "mixamorigLeftShoulder", start: "chest", end: "left_shoulder" }],
  });
  assert.equal(retargeter.boundBoneCount, 1);
  const pose = {
    format: "storyforge.humanoid",
    version: 1,
    coordinate_space: "actor-local-meters",
    joints: {
      chest: { x: 0, y: 1.2, z: 0 },
      left_shoulder: { x: -0.2, y: 1.2, z: 0 },
    },
    tracked: [],
    inferred: ["chest", "left_shoulder"],
  };
  retargeter.apply(pose);
  const before = clavicle.quaternion.clone();
  retargeter.apply({
    ...pose,
    joints: { ...pose.joints, left_shoulder: { x: 0, y: 1.2, z: 0.2 } },
  });
  assert.ok(clavicle.quaternion.angleTo(before) > 0.1);
  retargeter.reset();
  assert.ok(clavicle.quaternion.angleTo(new THREE.Quaternion()) < 1e-8);
});

test("does not bind one bone to multiple canonical body segments", () => {
  const root = new THREE.Group();
  const shared = new THREE.Bone();
  shared.name = "SharedBone";
  const child = new THREE.Bone();
  child.position.y = 0.2;
  shared.add(child);
  root.add(shared);

  const retargeter = new HumanoidRetargeter(root, {
    id: "duplicate-test",
    label: "Duplicate test",
    bindings: [
      { bone: "SharedBone", start: "pelvis", end: "spine" },
      { bone: "SharedBone", start: "spine", end: "chest" },
    ],
  });
  assert.equal(retargeter.boundBoneCount, 0);
  assert.deepEqual(retargeter.missingBones, []);
  assert.deepEqual(retargeter.duplicateBones, ["SharedBone"]);
});

test("rig detection recognizes Mixamo clavicle bones as canonical shoulder segments", () => {
  const root = new THREE.Group();
  for (const side of ["Left", "Right"]) {
    const clavicle = new THREE.Bone();
    clavicle.name = `mixamorig${side}Shoulder`;
    const upperArm = new THREE.Bone();
    upperArm.position.x = side === "Left" ? -0.2 : 0.2;
    clavicle.add(upperArm);
    root.add(clavicle);
  }
  const detected = detectHumanoidRigProfile(root);
  assert.ok(detected.profile.bindings.some(binding =>
    binding.bone === "mixamorigLeftShoulder" && binding.start === "chest" && binding.end === "left_shoulder"
  ));
  assert.ok(detected.profile.bindings.some(binding =>
    binding.bone === "mixamorigRightShoulder" && binding.start === "chest" && binding.end === "right_shoulder"
  ));
});


test("Quest upper-body IK mirrors elbow bends and keeps all joints finite", async () => {
  const { reconstructCanonicalSkeleton } = await import("../src/canonicalSkeleton.ts");
  const pose = reconstructCanonicalSkeleton(
    { x: 0, y: 1.68, z: 0 },
    { x: -0.5, y: 1.25, z: 0.2 },
    { x: 0.5, y: 1.25, z: 0.2 },
  );
  assert.ok(pose.joints.left_elbow.x < 0);
  assert.ok(pose.joints.right_elbow.x > 0);
  assert.ok(Math.abs(pose.joints.left_elbow.x + pose.joints.right_elbow.x) < 1e-6);
  for (const point of Object.values(pose.joints)) {
    assert.ok(Number.isFinite(point.x) && Number.isFinite(point.y) && Number.isFinite(point.z));
  }
});

test("raised Quest wrists produce a bounded shoulder lift", async () => {
  const { reconstructCanonicalSkeleton } = await import("../src/canonicalSkeleton.ts");
  const head = { x: 0, y: 1.68, z: 0 };
  const neutral = reconstructCanonicalSkeleton(head, { x: -0.48, y: 1.05, z: 0 }, { x: 0.48, y: 1.05, z: 0 });
  const raised = reconstructCanonicalSkeleton(head, { x: -0.48, y: 1.65, z: 0 }, { x: 0.48, y: 1.65, z: 0 });
  assert.ok(raised.joints.left_shoulder.y > neutral.joints.left_shoulder.y);
  assert.ok(raised.joints.right_shoulder.y > neutral.joints.right_shoulder.y);
  assert.ok(raised.joints.left_shoulder.y - neutral.joints.left_shoulder.y <= 0.071);
  assert.ok(raised.joints.right_shoulder.y - neutral.joints.right_shoulder.y <= 0.071);
});

test("bilateral forward reach gives the chest a subtle response without moving the tracked wrists", async () => {
  const { reconstructCanonicalSkeleton } = await import("../src/canonicalSkeleton.ts");
  const head = { x: 0, y: 1.68, z: 0 };
  const left = { x: -0.48, y: 1.05, z: 0.8 };
  const right = { x: 0.48, y: 1.05, z: 0.8 };
  const pose = reconstructCanonicalSkeleton(head, left, right);
  assert.ok(pose.joints.chest.z > 0.04);
  assert.deepEqual(pose.joints.left_wrist, left);
  assert.deepEqual(pose.joints.right_wrist, right);
});

test("missing and degenerate Quest samples fall back safely without NaN joints", async () => {
  const { reconstructCanonicalSkeleton } = await import("../src/canonicalSkeleton.ts");
  const pose = reconstructCanonicalSkeleton(null, { x: Number.NaN, y: 0, z: 0 }, { x: 0, y: 1.68, z: 0 });
  assert.ok(!pose.tracked.includes("head"));
  assert.ok(!pose.tracked.includes("left_wrist"));
  for (const point of Object.values(pose.joints)) {
    assert.ok(Number.isFinite(point.x) && Number.isFinite(point.y) && Number.isFinite(point.z));
  }
});


test("live pose smoothing damps sudden wrist movement and reset clears its history", () => {
  const root = new THREE.Group();
  const retargeter = new HumanoidRetargeter(root, { id: "smoothing-test", label: "Smoothing test", bindings: [] });
  const makePose = z => ({
    format: "storyforge.humanoid", version: 1, coordinate_space: "actor-local-meters",
    joints: { pelvis: { x: 0, y: 0.8, z: 0 }, left_wrist: { x: -0.4, y: 1.1, z } },
    tracked: ["left_wrist"], inferred: ["pelvis"],
  });
  retargeter.applySmoothed(makePose(0));
  retargeter.applySmoothed(makePose(1), 0.25);
  assert.ok(Math.abs(retargeter["previousSmoothedPose"].joints.left_wrist.z - 0.25) < 1e-8);
  retargeter.reset();
  retargeter.applySmoothed(makePose(1), 0.25);
  assert.equal(retargeter["previousSmoothedPose"].joints.left_wrist.z, 1);
});

test("live pose smoothing rejects invalid blend factors", () => {
  const retargeter = new HumanoidRetargeter(new THREE.Group(), { id: "smoothing-test", label: "Smoothing test", bindings: [] });
  const pose = { format: "storyforge.humanoid", version: 1, coordinate_space: "actor-local-meters", joints: {}, tracked: [], inferred: [] };
  assert.throws(() => retargeter.applySmoothed(pose, 0), /Smoothing alpha/);
  assert.throws(() => retargeter.applySmoothed(pose, 1.1), /Smoothing alpha/);
});


test("time-based pose smoothing gives equivalent response at 60 and 90 Hz", () => {
  const makePose = z => ({
    format: "storyforge.humanoid", version: 1, coordinate_space: "actor-local-meters",
    joints: { pelvis: { x: 0, y: 0.8, z: 0 }, left_wrist: { x: -0.4, y: 1.1, z } },
    tracked: ["left_wrist"], inferred: ["pelvis"],
  });
  const at60 = new HumanoidRetargeter(new THREE.Group(), { id: "hz60", label: "60 Hz", bindings: [] });
  const at90 = new HumanoidRetargeter(new THREE.Group(), { id: "hz90", label: "90 Hz", bindings: [] });
  at60.applySmoothed(makePose(0));
  at90.applySmoothed(makePose(0));
  for (let i = 0; i < 60; i++) at60.applySmoothedForDelta(makePose(1), 1 / 60, 0.055);
  for (let i = 0; i < 90; i++) at90.applySmoothedForDelta(makePose(1), 1 / 90, 0.055);
  const z60 = at60["previousSmoothedPose"].joints.left_wrist.z;
  const z90 = at90["previousSmoothedPose"].joints.left_wrist.z;
  assert.ok(Math.abs(z60 - z90) < 1e-8, `60 Hz=${z60}, 90 Hz=${z90}`);
});

test("time-based smoothing rejects invalid timing parameters", () => {
  const retargeter = new HumanoidRetargeter(new THREE.Group(), { id: "timing-test", label: "Timing test", bindings: [] });
  const pose = { format: "storyforge.humanoid", version: 1, coordinate_space: "actor-local-meters", joints: {}, tracked: [], inferred: [] };
  assert.throws(() => retargeter.applySmoothedForDelta(pose, 0), /Delta time/);
  assert.throws(() => retargeter.applySmoothedForDelta(pose, 1 / 60, 0), /half-life/);
});

test("procedural torso orientation follows forward and lateral chest lean", async () => {
  const { torsoOrientationFromJoints } = await import("../src/humanoidPoseMath.ts");
  const upright = torsoOrientationFromJoints({ x: 0, y: 0.8, z: 0 }, { x: 0, y: 1.3, z: 0 });
  const forward = torsoOrientationFromJoints({ x: 0, y: 0.8, z: 0 }, { x: 0, y: 1.25, z: 0.2 });
  const lateral = torsoOrientationFromJoints({ x: 0, y: 0.8, z: 0 }, { x: 0.2, y: 1.25, z: 0 });
  assert.ok(Math.abs(upright.x) < 1e-8 && Math.abs(upright.z) < 1e-8);
  assert.ok(Math.abs(forward.z) > 0.1);
  assert.ok(Math.abs(lateral.x) > 0.1);
  assert.ok(Math.abs(Math.hypot(forward.x, forward.y, forward.z) - 1) < 1e-8);
});

test("procedural torso orientation falls back safely for degenerate joints", async () => {
  const { torsoOrientationFromJoints } = await import("../src/humanoidPoseMath.ts");
  assert.deepEqual(torsoOrientationFromJoints({ x: 0, y: 1, z: 0 }, { x: 0, y: 1, z: 0 }), { x: 0, y: 1, z: 0 });
});


test("imported shoulder, upper arm and forearm follow a raised reaching pose and reset cleanly", () => {
  const root = new THREE.Group();
  const shoulder = new THREE.Bone(); shoulder.name = "leftShoulder";
  const upperArm = new THREE.Bone(); upperArm.name = "leftUpperArm"; upperArm.position.x = -0.2;
  const forearm = new THREE.Bone(); forearm.name = "leftForeArm"; forearm.position.x = -0.3;
  const hand = new THREE.Bone(); hand.position.x = -0.25;
  root.add(shoulder); shoulder.add(upperArm); upperArm.add(forearm); forearm.add(hand);
  root.updateMatrixWorld(true);
  const rest = [shoulder, upperArm, forearm].map(bone => bone.quaternion.clone());
  const retargeter = new HumanoidRetargeter(root, {
    id: "imported-arm-chain",
    label: "Imported arm chain",
    bindings: [
      { bone: "leftShoulder", start: "chest", end: "left_shoulder" },
      { bone: "leftUpperArm", start: "left_shoulder", end: "left_elbow" },
      { bone: "leftForeArm", start: "left_elbow", end: "left_wrist" },
    ],
  });
  const pose = (shoulderPoint, elbow, wrist) => ({
    format: "storyforge.humanoid", version: 1, coordinate_space: "actor-local-meters",
    joints: {
      chest: { x: 0, y: 1.2, z: 0 },
      left_shoulder: shoulderPoint,
      left_elbow: elbow,
      left_wrist: wrist,
    },
    tracked: ["left_wrist"], inferred: ["chest", "left_shoulder", "left_elbow"],
  });
  retargeter.apply(pose(
    { x: -0.2, y: 1.2, z: 0 },
    { x: -0.5, y: 1.2, z: 0 },
    { x: -0.75, y: 1.2, z: 0 },
  ));
  retargeter.apply(pose(
    { x: -0.15, y: 1.35, z: 0.02 },
    { x: -0.05, y: 1.55, z: 0.12 },
    { x: 0.12, y: 1.72, z: 0.28 },
  ));
  for (const bone of [shoulder, upperArm, forearm]) {
    assert.ok(bone.quaternion.angleTo(rest[[shoulder, upperArm, forearm].indexOf(bone)]) > 0.05,
      `${bone.name} should rotate with the reaching pose`);
  }
  retargeter.reset();
  for (let i = 0; i < 3; i++) assert.ok([shoulder, upperArm, forearm][i].quaternion.angleTo(rest[i]) < 1e-8);
});
