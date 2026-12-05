/** Deterministic clock mapping and capture-quality diagnostics for SceneRun channels.
 *
 * Raw device timestamps remain untouched in capture chunks. These helpers map them
 * onto the SceneRun monotonic clock for previews, synchronization reports and later
 * shot-manifest construction.
 */
export type CaptureChannel = "body" | "face" | "voice" | "camera";
export type ClockAnchor = { source_timestamp_ms: number; scene_timestamp_ms: number };
export type ClockMapping = {
  clock_id: string;
  source: string;
  anchors: ClockAnchor[];
};
export type TimedCaptureSample = { source_timestamp_ms: number };
export type ChannelCapture = {
  channel: CaptureChannel;
  mapping: ClockMapping;
  samples: TimedCaptureSample[];
  expected_interval_ms: number;
};
export type CaptureGap = { from_ms: number; to_ms: number; duration_ms: number };
export type ChannelSyncReport = {
  channel: CaptureChannel;
  clock_id: string;
  sample_count: number;
  first_scene_timestamp_ms: number | null;
  last_scene_timestamp_ms: number | null;
  median_interval_ms: number | null;
  gaps: CaptureGap[];
};
export type SynchronizationReport = {
  clock_id: string;
  scene_start_ms: number | null;
  scene_end_ms: number | null;
  channel_reports: ChannelSyncReport[];
  warnings: string[];
};

function finite(value: number, label: string): void {
  if (!Number.isFinite(value)) throw new RangeError(`${label} must be finite.`);
}

/** Map a device/source timestamp using piecewise-linear clock calibration anchors. */
export function mapSourceTimestampToSceneTime(sourceTimestampMs: number, mapping: ClockMapping): number {
  finite(sourceTimestampMs, "Source timestamp");
  if (!mapping.clock_id.trim()) throw new RangeError("Clock id is required.");
  if (!mapping.anchors.length) throw new RangeError("At least one clock anchor is required.");
  const anchors = [...mapping.anchors].sort((a, b) => a.source_timestamp_ms - b.source_timestamp_ms);
  for (const anchor of anchors) {
    finite(anchor.source_timestamp_ms, "Anchor source timestamp");
    finite(anchor.scene_timestamp_ms, "Anchor scene timestamp");
  }
  for (let i = 1; i < anchors.length; i++) {
    if (anchors[i].source_timestamp_ms <= anchors[i - 1].source_timestamp_ms ||
        anchors[i].scene_timestamp_ms <= anchors[i - 1].scene_timestamp_ms) {
      throw new RangeError("Clock anchors must increase strictly in both clock domains.");
    }
  }
  if (anchors.length === 1) {
    return sourceTimestampMs + anchors[0].scene_timestamp_ms - anchors[0].source_timestamp_ms;
  }
  let right = anchors.findIndex(anchor => anchor.source_timestamp_ms >= sourceTimestampMs);
  if (right < 0) right = anchors.length - 1;
  if (right === 0) right = 1;
  const leftAnchor = anchors[right - 1], rightAnchor = anchors[right];
  const ratio = (sourceTimestampMs - leftAnchor.source_timestamp_ms) /
    (rightAnchor.source_timestamp_ms - leftAnchor.source_timestamp_ms);
  return leftAnchor.scene_timestamp_ms +
    ratio * (rightAnchor.scene_timestamp_ms - leftAnchor.scene_timestamp_ms);
}

function median(values: number[]): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b), middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

/** Build a deterministic gap/drift summary without modifying or discarding source samples. */
export function buildSynchronizationReport(channels: ChannelCapture[]): SynchronizationReport {
  const clockIds = [...new Set(channels.map(channel => channel.mapping.clock_id))];
  if (clockIds.length > 1) throw new RangeError("All channels in a report must target the same SceneRun clock.");
  const clockId = clockIds[0] || "scene-run";
  const warnings: string[] = [];
  const reports = channels.map(channel => {
    finite(channel.expected_interval_ms, "Expected sample interval");
    if (channel.expected_interval_ms <= 0) throw new RangeError("Expected sample interval must be positive.");
    const times = channel.samples
      .map(sample => mapSourceTimestampToSceneTime(sample.source_timestamp_ms, channel.mapping))
      .sort((a, b) => a - b);
    const intervals = times.slice(1).map((time, index) => time - times[index]);
    const gapThreshold = channel.expected_interval_ms * 1.5;
    const gaps = intervals.flatMap((interval, index) => interval > gapThreshold ? [{
      from_ms: times[index], to_ms: times[index + 1], duration_ms: interval,
    }] : []);
    if (!times.length) warnings.push(`${channel.channel}: no samples recorded.`);
    if (gaps.length) warnings.push(`${channel.channel}: ${gaps.length} capture gap(s) detected.`);
    return {
      channel: channel.channel,
      clock_id: channel.mapping.clock_id,
      sample_count: times.length,
      first_scene_timestamp_ms: times[0] ?? null,
      last_scene_timestamp_ms: times.length ? times[times.length - 1] : null,
      median_interval_ms: median(intervals),
      gaps,
    } satisfies ChannelSyncReport;
  });
  const starts = reports.flatMap(report => report.first_scene_timestamp_ms === null ? [] : [report.first_scene_timestamp_ms]);
  const ends = reports.flatMap(report => report.last_scene_timestamp_ms === null ? [] : [report.last_scene_timestamp_ms]);
  if (starts.length > 1 && Math.max(...starts) - Math.min(...starts) > 100) {
    warnings.push("Channel start times differ by more than 100 ms; review alignment offsets.");
  }
  return {
    clock_id: clockId,
    scene_start_ms: starts.length ? Math.min(...starts) : null,
    scene_end_ms: ends.length ? Math.max(...ends) : null,
    channel_reports: reports,
    warnings,
  };
}
