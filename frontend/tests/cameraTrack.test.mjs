import test from "node:test";
import assert from "node:assert/strict";
import {
  focalLengthFromFov, normalizeCameraKeyframe, sampleCameraTrack, sortCameraKeyframes,
} from "../src/cameraTrack.ts";

const frame = (timestamp_ms, x, fov = 44) => ({
  timestamp_ms, position: [x, 2, 4], target: [0, 1, 0], rotation_euler: [0, x / 10, 0],
  fov_degrees: fov, focus_distance_m: 4, 
});

test("derives a 35mm-equivalent focal length from vertical FOV", () => {
  assert.ok(Math.abs(focalLengthFromFov(44) - 29.8) < 0.3);
});

test("normalizes camera samples and derives focal length when omitted", () => {
  const normalized = normalizeCameraKeyframe(frame(0, 1));
  assert.equal(normalized.position[0], 1);
  assert.ok(normalized.focal_length_mm > 0);
});

test("interpolates camera path, target and lens values at the playhead", () => {
  const sample = sampleCameraTrack([frame(0, 0, 40), frame(1000, 10, 60)], 250);
  assert.ok(sample);
  assert.deepEqual(sample.position, [2.5, 2, 4]);
  assert.deepEqual(sample.target, [0, 1, 0]);
  assert.deepEqual(sample.rotation_euler, [0, 0.25, 0]);
  assert.equal(sample.fov_degrees, 45);
  assert.ok(Math.abs(sample.focal_length_mm - focalLengthFromFov(45)) < 1e-9);
  assert.equal(sample.focus_distance_m, 4);
  assert.equal(sample.timestamp_ms, 250);
});

test("clamps before and after the recorded camera range", () => {
  const frames = [frame(100, 1), frame(200, 2)];
  assert.equal(sampleCameraTrack(frames, 0)?.position[0], 1);
  assert.equal(sampleCameraTrack(frames, 500)?.position[0], 2);
});

test("rejects duplicate timestamps and invalid lens values", () => {
  assert.throws(() => sortCameraKeyframes([frame(10, 1), frame(10, 2)]), /unique/);
  assert.throws(() => normalizeCameraKeyframe({ ...frame(0, 0), fov_degrees: 180 }), /FOV/);
  assert.throws(() => normalizeCameraKeyframe({ ...frame(0, 0), focus_distance_m: -1 }), /negative/);
});

test("empty track returns null", () => {
  assert.equal(sampleCameraTrack([], 100), null);
});


test("interpolates Euler rotation over the shortest angular path", () => {
  const start = { ...frame(0, 0), rotation_euler: [0, 3.1, 0] };
  const end = { ...frame(1000, 1), rotation_euler: [0, -3.1, 0] };
  const sample = sampleCameraTrack([start, end], 500);
  assert.ok(sample);
  assert.ok(Math.abs(Math.abs(sample.rotation_euler[1]) - Math.PI) < 0.05);
});
