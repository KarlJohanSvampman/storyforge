import test from "node:test";
import assert from "node:assert/strict";
import { buildAmplitudeMouthTrack, sampleMouthOpen } from "../src/audioLipSync.ts";

test("audio amplitude produces a smooth jaw track and silence stays closed", () => {
  const sampleRate = 1000;
  const voice = new Float32Array(120);
  for (let i = 30; i < 90; i++) voice[i] = Math.sin(i * 0.7) * 0.35;
  const track = buildAmplitudeMouthTrack([voice], sampleRate, 30);
  assert.equal(track.length, 4);
  assert.equal(track[0].jaw_open, 0);
  assert.ok(track[2].jaw_open > 0.2);
  assert.ok(track.every(sample => sample.jaw_open >= 0 && sample.jaw_open <= 0.82));
});

test("mouth track sampling interpolates and clamps at its boundaries", () => {
  const track = [{ timestamp_ms: 0, jaw_open: 0 }, { timestamp_ms: 100, jaw_open: 1 }];
  assert.equal(sampleMouthOpen(track, -10), 0);
  assert.equal(sampleMouthOpen(track, 50), 0.5);
  assert.equal(sampleMouthOpen(track, 150), 1);
  assert.equal(sampleMouthOpen([], 50), 0);
});
