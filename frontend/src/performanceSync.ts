/** Shared scene-clock alignment helpers for independent Actor performance channels. */
export type PerformanceChannel = "body" | "face" | "voice";
export type PerformanceOffsets = Pick<Record<PerformanceChannel, number>, "body" | "face"> & { voice?: number };
export type TimelineBounds = { startMs: number; endMs: number; durationMs: number };

export function takeTimeAtSceneTime(sceneTimeMs: number, offsetMs: number): number {
  if (!Number.isFinite(sceneTimeMs) || !Number.isFinite(offsetMs)) throw new RangeError("Timeline times must be finite.");
  return sceneTimeMs - offsetMs;
}

export function sceneTimeAtTakeTime(takeTimeMs: number, offsetMs: number): number {
  if (!Number.isFinite(takeTimeMs) || !Number.isFinite(offsetMs)) throw new RangeError("Timeline times must be finite.");
  return takeTimeMs + offsetMs;
}

export function calculateTimelineBounds(
  bodyDurationMs: number,
  faceDurationMs: number,
  offsets: PerformanceOffsets,
  voiceDurationMs = 0,
): TimelineBounds {
  const values = [bodyDurationMs, faceDurationMs, voiceDurationMs, offsets.body, offsets.face];
  if (offsets.voice !== undefined) values.push(offsets.voice);
  if (!values.every(Number.isFinite) || bodyDurationMs < 0 || faceDurationMs < 0 || voiceDurationMs < 0) {
    throw new RangeError("Durations must be non-negative and all values finite.");
  }
  const starts = [offsets.body, offsets.face];
  const ends = [offsets.body + bodyDurationMs, offsets.face + faceDurationMs];
  if (offsets.voice !== undefined) {
    starts.push(offsets.voice);
    ends.push(offsets.voice + voiceDurationMs);
  }
  const startMs = Math.min(...starts);
  const endMs = Math.max(...ends);
  return { startMs, endMs, durationMs: Math.max(0, endMs - startMs) };
}
