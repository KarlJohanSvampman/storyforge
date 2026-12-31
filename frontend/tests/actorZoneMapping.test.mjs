import test from "node:test";
import assert from "node:assert/strict";
import { mapActorZonePoint, isInsideActorZone } from "../src/actorZoneMapping.ts";

const dimensions = { physicalWidth: 2, physicalDepth: 4, virtualWidth: 4, virtualDepth: 2 };

test("maps the calibration origin to the virtual origin", () => {
  assert.deepEqual(mapActorZonePoint({ x: 3, y: 1.7, z: -2 }, { origin: { x: 3, y: 0, z: -2 }, yaw: 0 }, dimensions), { x: 0, y: 1.7, z: 0 });
});

test("scales horizontal and depth movement independently without scaling height", () => {
  assert.deepEqual(mapActorZonePoint({ x: 4, y: 1.6, z: 0 }, { origin: { x: 3, y: 0, z: 0 }, yaw: 0 }, dimensions), { x: 2, y: 1.6, z: 0 });
  assert.deepEqual(mapActorZonePoint({ x: 3, y: 1.6, z: 0 }, { origin: { x: 3, y: 0, z: 0 }, yaw: 0 }, dimensions), { x: 0, y: 1.6, z: 0 });
});

test("rotates world displacement into the calibrated actor-facing frame", () => {
  const mapped = mapActorZonePoint(
    { x: 0, y: 1.4, z: -1 },
    { origin: { x: 0, y: 0, z: 0 }, yaw: Math.PI / 2 },
    { physicalWidth: 2, physicalDepth: 2, virtualWidth: 2, virtualDepth: 2 },
  );
  assert.ok(mapped);
  assert.ok(Math.abs(mapped.x - 1) < 1e-10);
  assert.ok(Math.abs(mapped.z) < 1e-10);
});

test("returns null for missing or invalid calibration and dimensions", () => {
  assert.equal(mapActorZonePoint(null, { origin: { x: 0, y: 0, z: 0 }, yaw: 0 }, dimensions), null);
  assert.equal(mapActorZonePoint({ x: 1, y: 1, z: 1 }, null, dimensions), null);
  assert.equal(mapActorZonePoint({ x: 1, y: 1, z: 1 }, { origin: { x: 0, y: 0, z: 0 }, yaw: 0 }, { ...dimensions, physicalWidth: 0 }), null);
});

test("checks virtual bounds and optional safety inset", () => {
  assert.equal(isInsideActorZone({ x: 1.9, y: 1, z: 0 }, 4, 2), true);
  assert.equal(isInsideActorZone({ x: 1.9, y: 1, z: 0 }, 4, 2, 0.2), false);
  assert.equal(isInsideActorZone({ x: 2, y: 1, z: 0 }, 4, 2), true);
  assert.equal(isInsideActorZone({ x: 0, y: 1, z: 0 }, 4, 2, 1), false);
});


test("maps head orientation into the calibrated actor-facing frame", async () => {
  const { mapActorZoneOrientation } = await import("../src/actorZoneMapping.ts");
  const half = Math.PI / 4;
  const worldYaw = { x: 0, y: Math.sin(half), z: 0, w: Math.cos(half) };
  const local = mapActorZoneOrientation(worldYaw, Math.PI / 2);
  assert.ok(local);
  assert.ok(Math.abs(local.x) < 1e-10 && Math.abs(local.y) < 1e-10 && Math.abs(local.z) < 1e-10);
  assert.ok(Math.abs(local.w - 1) < 1e-10);
});

test("normalizes valid head orientations and rejects invalid quaternions", async () => {
  const { mapActorZoneOrientation } = await import("../src/actorZoneMapping.ts");
  const normalized = mapActorZoneOrientation({ x: 0, y: 2, z: 0, w: 2 }, 0);
  assert.ok(normalized);
  assert.ok(Math.abs(Math.hypot(normalized.x, normalized.y, normalized.z, normalized.w) - 1) < 1e-10);
  assert.equal(mapActorZoneOrientation({ x: 0, y: 0, z: 0, w: 0 }, 0), null);
  assert.equal(mapActorZoneOrientation({ x: 0, y: 0, z: 0, w: 1 }, Number.NaN), null);
});
