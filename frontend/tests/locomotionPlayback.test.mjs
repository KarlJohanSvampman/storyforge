import test from "node:test";
import assert from "node:assert/strict";
import { sampleLocomotionPlayback } from "../src/locomotionPlayback.ts";

const plan = {
  schema: "storyforge.locomotion-plan",
  version: 1,
  path: { id: "path", name: "Path", coordinateSpace: "environment-local-meters", points: [{ x: 0, z: 0 }, { x: 10, z: 0 }] },
  initialProfileId: "walk",
  profiles: [
    { id: "walk", name: "Walk", gait: "walk", animationClipId: null, travelSpeedMps: 2, playbackRate: 1, strideScale: 1, style: "" },
    { id: "run", name: "Run", gait: "run", animationClipId: null, travelSpeedMps: 4, playbackRate: 1, strideScale: 1, style: "" },
  ],
  events: [{ id: "run-event", timeMs: 1000, profileId: "run", transitionMs: 1000 }],
};

test("integrates profile speed and samples the ground path", () => {
  const pose = sampleLocomotionPlayback(plan, 2000);
  assert.ok(pose.travelledMeters > 2.9 && pose.travelledMeters < 3.1);
  assert.ok(pose.x > 2.9 && pose.x < 3.1);
  assert.equal(pose.z, 0);
});

test("clamps position at the path end while retaining integrated distance", () => {
  const pose = sampleLocomotionPlayback(plan, 10000);
  assert.equal(pose.x, 10);
  assert.ok(pose.travelledMeters > 10);
});

test("rejects invalid time and integration step", () => {
  assert.throws(() => sampleLocomotionPlayback(plan, -1), /time/);
  assert.throws(() => sampleLocomotionPlayback(plan, 1000, 0), /integration step/);
});
