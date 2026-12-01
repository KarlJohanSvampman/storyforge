/** Shared scene-clock alignment helpers for independent Actor performance channels. */
export type PerformanceChannel = "body" | "face";
export type PerformanceOffsets = Record<PerformanceChannel, number>;
export type TimelineBounds = { startMs: number; endMs: number; durationMs: number };

export function takeTimeAtSceneTime(sceneTimeMs: number, offsetMs: number): number {
  if (!Number.isFinite(sceneTimeMs) || !Number.isFinite(offsetMs)) throw new RangeError("Timeline times must be finite.");
  return sceneTimeMs - offsetMs;
}

export function sceneTimeAtTakeTime(takeTimeMs: number, offsetMs: number): number {
  if (!Number.isFinite(takeTimeMs) || !Number.isFinite(offsetMs)) throw new RangeError("Timeline times must be finite.");
  return takeTimeMs + offsetMs;
}

export function calculateTimelineBounds(bodyDurationMs: number, faceDurationMs: number, offsets: PerformanceOffsets): TimelineBounds {
  for (const value of [bodyDurationMs, faceDurationMs, offsets.body, offsets.face]) {
    if (!Number.isFinite(value) || value < 0 && (value === bodyDurationMs || value === faceDurationMs)) {
      throw new RangeError("Durations must be non-negative and all values finite.");
    }
  }
  const startMs = Math.min(offsets.body, offsets.face);
  const endMs = Math.max(offsets.body + bodyDurationMs, offsets.face + faceDurationMs);
  return { startMs, endMs, durationMs: Math.max(0, endMs - startMs) };
}
