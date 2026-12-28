import test from "node:test";
import assert from "node:assert/strict";
import {
  actorZoneCalibrationKey,
  deleteActorZoneCalibration,
  isActorZoneCalibrationProfile,
  loadActorZoneCalibration,
  saveActorZoneCalibration,
} from "../src/actorZoneCalibrationStore.ts";

function createStorage() {
  const values = new Map();
  return {
    getItem: key => values.has(key) ? values.get(key) : null,
    setItem: (key, value) => values.set(key, value),
    removeItem: key => values.delete(key),
  };
}

const input = {
  projectId: "project/one",
  castMemberId: "cast member",
  calibration: { origin: { x: 1.25, y: 0, z: -2 }, yaw: Math.PI / 3 },
  dimensions: { physicalWidth: 2.5, physicalDepth: 3, virtualWidth: 8, virtualDepth: 9 },
};

test("stores and restores a versioned profile scoped to project and cast member", () => {
  const storage = createStorage();
  const saved = saveActorZoneCalibration(storage, input, () => new Date("2026-12-28T00:00:00.000Z"));
  assert.equal(saved.version, 1);
  assert.equal(saved.updatedAt, "2026-12-28T00:00:00.000Z");
  assert.deepEqual(loadActorZoneCalibration(storage, input.projectId, input.castMemberId), saved);
  assert.equal(storage.getItem(actorZoneCalibrationKey("other-project", input.castMemberId)), null);
});

test("does not load a profile under a different project or cast member", () => {
  const storage = createStorage();
  saveActorZoneCalibration(storage, input);
  assert.equal(loadActorZoneCalibration(storage, "other-project", input.castMemberId), null);
  assert.equal(loadActorZoneCalibration(storage, input.projectId, "other-cast"), null);
});

test("ignores malformed JSON and profiles with invalid coordinates or dimensions", () => {
  const storage = createStorage();
  const key = actorZoneCalibrationKey(input.projectId, input.castMemberId);
  storage.setItem(key, "{");
  assert.equal(loadActorZoneCalibration(storage, input.projectId, input.castMemberId), null);
  assert.equal(isActorZoneCalibrationProfile({ ...input, version: 1, updatedAt: "now",
    calibration: { origin: { x: Infinity, y: 0, z: 0 }, yaw: 0 } }), false);
  assert.throws(() => saveActorZoneCalibration(storage, {
    ...input, dimensions: { ...input.dimensions, physicalWidth: 0 },
  }), /Invalid actor-zone calibration profile/);
});

test("deletes only the selected performer profile", () => {
  const storage = createStorage();
  saveActorZoneCalibration(storage, input);
  saveActorZoneCalibration(storage, { ...input, castMemberId: "other-cast" });
  deleteActorZoneCalibration(storage, input.projectId, input.castMemberId);
  assert.equal(loadActorZoneCalibration(storage, input.projectId, input.castMemberId), null);
  assert.ok(loadActorZoneCalibration(storage, input.projectId, "other-cast"));
});
