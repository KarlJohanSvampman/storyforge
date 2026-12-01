import test from "node:test";
import assert from "node:assert/strict";
import { reconstructCanonicalSkeleton } from "../src/canonicalSkeleton.ts";
import {
  applyFootLocks,
  blendCanonicalSkeletons,
  detectFootContacts,
  recomposeRootMotion,
  separateRootMotion,
} from "../src/humanoidMotion.ts";

const poseAt = (x, footY = 0.04) => {
  const pose = reconstructCanonicalSkeleton({ x, y: 1.68, z: 0 }, null, null);
  pose.joints.left_foot = { x, y: footY, z: 0.12 };
  pose.joints.left_ankle = { x: x + 0.06, y: footY + 0.06, z: 0 };
  return pose;
};

test("blends joint positions without mutating either source", () => {
  const a = poseAt(0);
  const b = poseAt(2);
  const blended = blendCanonicalSkeletons(a, b, 0.25);
  assert.equal(blended.joints.pelvis?.x, 0.5);
  assert.equal(a.joints.pelvis?.x, 0);
  assert.equal(b.joints.pelvis?.x, 2);
});

test("clamps blend weights and falls back to joints present in only one source", () => {
  const a = poseAt(0);
  const b = poseAt(2);
  delete b.joints.left_foot;
  const blended = blendCanonicalSkeletons(a, b, 2);
  assert.equal(blended.joints.pelvis?.x, 2);
  assert.deepEqual(blended.joints.left_foot, a.joints.left_foot);
});

test("separates pelvis travel from articulated pose", () => {
  const pose = poseAt(1.25);
  const separated = separateRootMotion(pose, { x: 0.25, y: 0.1, z: -0.2 });
  assert.equal(separated.translation.x, 1);
  assert.deepEqual(separated.origin, { x: 0.25, y: 0.1, z: -0.2 });
  assert.equal(separated.pose.joints.pelvis?.x, 0);
  assert.equal(separated.pose.joints.head?.x, 0);
  assert.equal(separated.pose.joints.left_foot?.x, 0);
  assert.equal(separated.pose.coordinate_space, "pelvis-local-meters");
  const recomposed = recomposeRootMotion(separated);
  assert.equal(recomposed.coordinate_space, "actor-local-meters");
  assert.ok(Math.abs(recomposed.joints.pelvis.y - pose.joints.pelvis.y) < 1e-9);
  assert.ok(Math.abs(recomposed.joints.head.y - pose.joints.head.y) < 1e-9);
  assert.ok(Math.abs(recomposed.joints.left_foot.x - pose.joints.left_foot.x) < 1e-9);
});

test("detects stable planted feet and preserves the initial contact anchor", () => {
  const frames = [
    { timestampMs: 0, pose: poseAt(0) },
    { timestampMs: 100, pose: poseAt(0.005) },
    { timestampMs: 200, pose: poseAt(0.01) },
  ];
  const contacts = detectFootContacts(frames);
  assert.equal(contacts[0].left.active, true);
  assert.deepEqual(contacts[2].left.anchor, { x: 0, y: 0.04, z: 0.12 });
});

test("releases a foot after it rises above the hysteresis threshold", () => {
  const contacts = detectFootContacts([
    { timestampMs: 0, pose: poseAt(0) },
    { timestampMs: 100, pose: poseAt(0, 0.2) },
  ]);
  assert.equal(contacts[0].left.active, true);
  assert.equal(contacts[1].left.active, false);
});

test("foot locking shifts ankle and foot together without mutating the source pose", () => {
  const pose = poseAt(0.5);
  const locked = applyFootLocks(pose, {
    left: { active: true, anchor: { x: 0, y: 0.04, z: 0.12 }, speedMps: 0 },
    right: { active: false, anchor: null, speedMps: 0 },
  });
  assert.equal(locked.joints.left_foot?.x, 0);
  assert.ok(Math.abs(locked.joints.left_ankle.x - 0.06) < 1e-9);
  assert.equal(pose.joints.left_foot?.x, 0.5);
});

test("rejects non-monotonic timestamps", () => {
  assert.throws(() => detectFootContacts([
    { timestampMs: 10, pose: poseAt(0) },
    { timestampMs: 10, pose: poseAt(0) },
  ]), /strictly increasing/);
});

test("rejects non-finite performance blend weights", () => {
  assert.throws(() => blendCanonicalSkeletons(poseAt(0), poseAt(1), Number.NaN), /finite/);
});

test("blends pelvis-relative body articulation without mixing coordinate spaces", () => {
  const first = separateRootMotion(poseAt(0));
  const second = separateRootMotion(poseAt(2));
  const blended = blendCanonicalSkeletons(first.pose, second.pose, 0.5);
  assert.equal(blended.coordinate_space, "pelvis-local-meters");
  assert.equal(blended.joints.pelvis?.x, 0);
  assert.equal(blended.joints.head?.x, 0);
  assert.throws(() => blendCanonicalSkeletons(first.pose, poseAt(2), 0.5), /incompatible/);
});
