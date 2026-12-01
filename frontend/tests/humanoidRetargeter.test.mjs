import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { HumanoidRetargeter } from "../src/humanoidRetargeter.ts";
import { separateRootMotion } from "../src/humanoidMotion.ts";

test("root-motion retargeting applies both the extracted origin and displacement", () => {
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
  assert.ok(Math.abs(root.position.x - 2.5) < 1e-8);
  assert.ok(Math.abs(root.position.y - 0.2) < 1e-8);
  assert.ok(Math.abs(root.position.z + 0.25) < 1e-8);
});
