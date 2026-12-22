import test from "node:test";
import assert from "node:assert/strict";
import {
  getLocomotionPathLength,
  resolveLocomotionAt,
  sampleLocomotionPath,
  validateLocomotionPlan,
  type LocomotionPlan,
} from "../src/locomotion.ts";

const walk = {
  id: "walk", name: "Walk", gait: "walk" as const, animationClipId: "walk-loop",
  travelSpeedMps: 1.4, playbackRate: 1, strideScale: 1, style: "relaxed",
};
const run = {
  id: "run", name: "Run", gait: "run" as const, animationClipId: "run-loop",
  travelSpeedMps: 4.8, playbackRate: 1.2, strideScale: 1.1, style: "urgent",
};
const plan: LocomotionPlan = {
  schema: "storyforge.locomotion-plan",
  version: 1,
  path: {
    id: "street-path", name: "Street to entrance", coordinateSpace: "environment-local-meters",
    points: [{ x: 0, z: 0 }, { x: 4, z: 0 }, { x: 8, z: 3 }],
  },
  initialProfileId: "walk",
  profiles: [walk, run],
  events: [{ id: "run-up", timeMs: 2000, profileId: "run", transitionMs: 1000 }],
};

test("validates a versioned path and profile plan", () => {
  assert.doesNotThrow(() => validateLocomotionPlan(plan));
  assert.ok(getLocomotionPathLength(plan.path) > 8);
});

test("samples path endpoints and clamps progress", () => {
  assert.deepEqual(sampleLocomotionPath(plan.path, 0), { x: 0, z: 0 });
  const end = sampleLocomotionPath(plan.path, 1);
  assert.ok(Math.abs(end.x - 8) < 1e-9);
  assert.ok(Math.abs(end.z - 3) < 1e-9);
  assert.deepEqual(sampleLocomotionPath(plan.path, -1), { x: 0, z: 0 });
  assert.deepEqual(sampleLocomotionPath(plan.path, 2), end);
});

test("resolves the initial gait before timeline changes", () => {
  const resolved = resolveLocomotionAt(plan, 1500);
  assert.equal(resolved.from.id, "walk");
  assert.equal(resolved.to.id, "walk");
  assert.equal(resolved.travelSpeedMps, 1.4);
  assert.equal(resolved.gaitWeights.walk, 1);
});

test("interpolates movement settings and exposes gait cross-fade weights", () => {
  const resolved = resolveLocomotionAt(plan, 2500);
  assert.equal(resolved.from.id, "walk");
  assert.equal(resolved.to.id, "run");
  assert.equal(resolved.blend, 0.5);
  assert.equal(resolved.travelSpeedMps, 3.1);
  assert.equal(resolved.playbackRate, 1.1);
  assert.equal(resolved.strideScale, 1.05);
  assert.equal(resolved.gaitWeights.walk, 0.5);
  assert.equal(resolved.gaitWeights.run, 0.5);
  assert.deepEqual(resolved.animationClipIds, { from: "walk-loop", to: "run-loop" });
});

test("uses the new profile after its transition completes", () => {
  const resolved = resolveLocomotionAt(plan, 3000);
  assert.equal(resolved.from.id, "run");
  assert.equal(resolved.to.id, "run");
  assert.equal(resolved.travelSpeedMps, 4.8);
});

test("rejects unknown profiles, overlapping transitions and invalid settings", () => {
  assert.throws(() => validateLocomotionPlan({ ...plan, initialProfileId: "missing" }), /initial locomotion profile/);
  assert.throws(() => validateLocomotionPlan({
    ...plan, events: [
      ...plan.events,
      { id: "walk-again", timeMs: 2500, profileId: "walk", transitionMs: 500 },
    ],
  }), /cannot overlap/);
  assert.throws(() => validateLocomotionPlan({ ...plan, profiles: [{ ...walk, travelSpeedMps: -1 }, run] }), /invalid gait/);
  assert.throws(() => validateLocomotionPlan({
    ...plan, path: { ...plan.path, points: [{ x: Number.NaN, z: 0 }, { x: 1, z: 1 }] },
  }), /finite ground-plane/);
});

test("rejects negative or non-finite playhead times", () => {
  assert.throws(() => resolveLocomotionAt(plan, -1), /non-negative/);
  assert.throws(() => resolveLocomotionAt(plan, Number.NaN), /non-negative/);
});
