import test from "node:test";
import assert from "node:assert/strict";
import { calculateTimelineBounds, sceneTimeAtTakeTime, takeTimeAtSceneTime } from "../src/performanceSync.ts";

test("maps both performance channels to and from the shared scene clock", () => {
  assert.equal(sceneTimeAtTakeTime(500, 120), 620);
  assert.equal(takeTimeAtSceneTime(620, 120), 500);
  assert.equal(sceneTimeAtTakeTime(500, -80), 420);
  assert.equal(takeTimeAtSceneTime(420, -80), 500);
});

test("calculates union bounds for offset body and face takes", () => {
  assert.deepEqual(calculateTimelineBounds(1000, 900, { body: 120, face: -80 }), {
    startMs: -80, endMs: 1120, durationMs: 1200,
  });
});

test("rejects invalid durations and non-finite offsets", () => {
  assert.throws(() => calculateTimelineBounds(-1, 900, { body: 0, face: 0 }), RangeError);
  assert.throws(() => sceneTimeAtTakeTime(10, Number.NaN), RangeError);
});

test("includes an optional voice recording in the shared scene-clock bounds", () => {
  assert.deepEqual(calculateTimelineBounds(1000, 900, { body: 120, face: -80, voice: 250 }, 1800), {
    startMs: -80, endMs: 2050, durationMs: 2130,
  });
  assert.deepEqual(calculateTimelineBounds(1000, 900, { body: 120, face: -80 }), {
    startMs: -80, endMs: 1120, durationMs: 1200,
  });
});
