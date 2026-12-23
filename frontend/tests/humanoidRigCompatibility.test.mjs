import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { inspectHumanoidRigCompatibility } from "../src/humanoidRigCompatibility.ts";

const completeRigBones = [
  ["Spine", "spine", "chest"],
  ["Spine2", "chest", "neck"],
  ["Neck", "neck", "head"],
  ["Head", "head", "head"],
  ["LeftShoulder", "leftClavicle", "leftUpperArm"],
  ["RightShoulder", "rightClavicle", "rightUpperArm"],
  ["LeftArm", "leftUpperArm", "leftForearm"],
  ["LeftForeArm", "leftForearm", "leftThigh"],
  ["RightArm", "rightUpperArm", "rightForearm"],
  ["RightForeArm", "rightForearm", "rightThigh"],
  ["LeftUpLeg", "leftThigh", "leftShin"],
  ["LeftLeg", "leftShin", "rightThigh"],
  ["RightUpLeg", "rightThigh", "rightShin"],
  ["RightLeg", "rightShin", "rightShin"],
];

function addBone(root, name) {
  const bone = new THREE.Bone();
  bone.name = name;
  const child = new THREE.Bone();
  child.position.set(0, 0.1, 0);
  bone.add(child);
  root.add(bone);
}

function addSkinnedMesh(root) {
  root.add(new THREE.SkinnedMesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial()));
}

test("reports a fully mapped skinned humanoid as ready for capture and locomotion", () => {
  const root = new THREE.Group();
  for (const [name] of completeRigBones) addBone(root, name);
  addSkinnedMesh(root);

  const report = inspectHumanoidRigCompatibility(root);
  assert.equal(report.status, "ready");
  assert.equal(report.bodyRetargetingReady, true);
  assert.equal(report.locomotionReady, true);
  assert.equal(report.skinnedMeshCount, 1);
  assert.deepEqual(report.missingSegments, []);
  assert.deepEqual(report.unusableSegments, []);
});

test("distinguishes partial rigs from unsupported skeletons", () => {
  const partial = new THREE.Group();
  addBone(partial, "mixamorigLeftUpLeg");
  addBone(partial, "mixamorigLeftLeg");
  const report = inspectHumanoidRigCompatibility(partial);
  assert.equal(report.status, "partial");
  assert.equal(report.locomotionReady, false);
  assert.equal(report.bodyRetargetingReady, false);
  assert.ok(report.warnings.some(warning => warning.includes("No skinned mesh")));

  const unsupported = inspectHumanoidRigCompatibility(new THREE.Group());
  assert.equal(unsupported.status, "unsupported");
  assert.ok(unsupported.warnings.some(warning => warning.includes("No humanoid skeleton")));
});

test("flags a mapped bone with no child direction as unusable", () => {
  const root = new THREE.Group();
  const spine = new THREE.Bone();
  spine.name = "Spine";
  root.add(spine);
  const report = inspectHumanoidRigCompatibility(root);
  assert.ok(report.unusableSegments.includes("Spine"));
  assert.ok(report.warnings.some(warning => warning.includes("child-bone direction")));
});
