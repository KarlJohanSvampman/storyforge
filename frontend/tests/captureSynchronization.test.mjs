import test from "node:test";
import assert from "node:assert/strict";
import { buildSynchronizationReport, mapSourceTimestampToSceneTime } from "../src/captureSynchronization.ts";

const mapping = { clock_id: "scene-run-1", source: "quest-headset", anchors: [
  { source_timestamp_ms: 1000, scene_timestamp_ms: 5000 },
  { source_timestamp_ms: 2000, scene_timestamp_ms: 6000 },
] };

test("maps device time onto the SceneRun clock with calibrated anchors", () => {
  assert.equal(mapSourceTimestampToSceneTime(1500, mapping), 5500);
  assert.equal(mapSourceTimestampToSceneTime(2500, mapping), 6500);
});

test("supports a single-anchor offset for legacy/simple capture devices", () => {
  assert.equal(mapSourceTimestampToSceneTime(1250, {
    clock_id: "scene-run-1", source: "legacy", anchors: [{ source_timestamp_ms: 1000, scene_timestamp_ms: 4000 }],
  }), 4250);
});

test("rejects non-monotonic calibration anchors", () => {
  assert.throws(() => mapSourceTimestampToSceneTime(1500, {
    ...mapping, anchors: [
      { source_timestamp_ms: 1000, scene_timestamp_ms: 5000 },
      { source_timestamp_ms: 2000, scene_timestamp_ms: 4900 },
    ],
  }), /increase strictly/);
});

test("reports channel gaps and preserves channel-specific timing", () => {
  const report = buildSynchronizationReport([
    { channel: "body", mapping, expected_interval_ms: 20, samples: [1000, 1020, 1100].map(source_timestamp_ms => ({ source_timestamp_ms })) },
    { channel: "voice", mapping: { ...mapping, source: "microphone" }, expected_interval_ms: 100, samples: [{ source_timestamp_ms: 1000 }, { source_timestamp_ms: 1100 }] },
  ]);
  assert.equal(report.scene_start_ms, 5000);
  assert.equal(report.scene_end_ms, 5100);
  assert.equal(report.channel_reports[0].gaps.length, 1);
  assert.equal(report.channel_reports[1].gaps.length, 0);
  assert.match(report.warnings.join(" "), /capture gap/);
});

test("rejects channels targeting different SceneRun clocks", () => {
  assert.throws(() => buildSynchronizationReport([
    { channel: "body", mapping, expected_interval_ms: 20, samples: [] },
    { channel: "face", mapping: { ...mapping, clock_id: "other-run" }, expected_interval_ms: 30, samples: [] },
  ]), /same SceneRun clock/);
});
