import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { inspectHumanoidRigCompatibility, summarizeHumanoidRigCompatibility } from "../src/humanoidRigCompatibility.ts";
import { getRigSegmentMappingState, isRigBoneAssignedElsewhere } from "../src/humanoidRigCompatibility.ts";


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
  assert.deepEqual(report.duplicateSegments, []);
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
  assert.ok(report.unusableSegments.includes("spine"));
  assert.ok(report.warnings.some(warning => warning.includes("child-bone direction")));
});


test("evaluates the active custom profile instead of automatic name detection", () => {
  const root = new THREE.Group();
  addBone(root, "ArtistChosenSpineBone");
  addSkinnedMesh(root);

  const customProfile = {
    id: "custom-humanoid-v1",
    label: "Custom humanoid",
    bindings: [{ bone: "ArtistChosenSpineBone", start: "pelvis", end: "spine" }],
  };
  const report = inspectHumanoidRigCompatibility(root, customProfile);

  assert.equal(report.status, "partial");
  assert.deepEqual(report.mappedSegments, ["spine"]);
  assert.ok(report.missingSegments.includes("chest"));
  assert.equal(report.bodyRetargetingReady, false);
  assert.equal(report.locomotionReady, false);
  assert.deepEqual(summarizeHumanoidRigCompatibility(report), {
    matchedSegments: ["spine"],
    missingSegments: report.missingSegments,
    coverage: "1/14",
  });
});

test("rejects a same-named non-bone object in a custom profile", () => {
  const root = new THREE.Group();
  const impostor = new THREE.Group();
  impostor.name = "NotActuallyABone";
  const child = new THREE.Bone();
  child.position.y = 0.1;
  impostor.add(child);
  root.add(impostor);

  const report = inspectHumanoidRigCompatibility(root, {
    id: "custom-humanoid-v1",
    label: "Custom humanoid",
    bindings: [{ bone: "NotActuallyABone", start: "pelvis", end: "spine" }],
  });

  assert.equal(report.status, "unsupported");
  assert.ok(report.unusableSegments.includes("spine"));
  assert.ok(report.warnings.some(warning => warning.includes("mapped bones")));
});

test("marks every segment sharing a bone as a duplicate and excludes it from usable coverage", () => {
  const root = new THREE.Group();
  addBone(root, "SharedBone");
  addBone(root, "OtherBone");
  addSkinnedMesh(root);
  const report = inspectHumanoidRigCompatibility(root, {
    id: "custom-humanoid-v1",
    label: "Custom humanoid",
    bindings: [
      { bone: "SharedBone", start: "pelvis", end: "spine" },
      { bone: "SharedBone", start: "spine", end: "chest" },
      { bone: "OtherBone", start: "chest", end: "neck" },
    ],
  });
  assert.deepEqual(report.duplicateSegments, ["chest", "spine"]);
  assert.deepEqual(report.mappedSegments, ["neck"]);
  assert.ok(report.missingSegments.includes("spine"));
  assert.ok(report.warnings.some(warning => warning.includes("assigned to multiple")));
});

test("prevents selecting a bone already assigned to another segment while preserving its current row", () => {
  const bindings = [
    { bone: "SpineBone", start: "pelvis", end: "spine" },
    { bone: "ChestBone", start: "spine", end: "chest" },
  ];
  assert.equal(isRigBoneAssignedElsewhere(bindings, "pelvis", "spine", "SpineBone"), false);
  assert.equal(isRigBoneAssignedElsewhere(bindings, "spine", "chest", "SpineBone"), true);
  assert.equal(isRigBoneAssignedElsewhere(bindings, "neck", "head", "UnusedBone"), false);
});

test("classifies rig mapping rows for direct repair", () => {
  assert.equal(getRigSegmentMappingState("spine", "SpineBone", [], []), "usable");
  assert.equal(getRigSegmentMappingState("leftThigh", "", ["leftThigh"], []), "unmapped");
  assert.equal(getRigSegmentMappingState("rightShin", "RightShinBone", ["rightShin"], ["rightShin"]), "unusable");
  assert.equal(getRigSegmentMappingState("chest", "SharedBone", ["chest"], [], ["chest"]), "duplicate");
});
