export type MouthMotionSample = { timestamp_ms: number; jaw_open: number };

/** Build a lightweight, amplitude-driven jaw track. This is useful as a fallback, not phoneme-accurate lip sync. */
export function buildAmplitudeMouthTrack(channels: Float32Array[], sampleRate: number, windowMs = 30): MouthMotionSample[] {
  if (!Number.isFinite(sampleRate) || sampleRate <= 0) throw new RangeError("Sample rate must be positive.");
  if (!Number.isFinite(windowMs) || windowMs <= 0) throw new RangeError("Window size must be positive.");
  if (!channels.length) return [];
  const length = Math.min(...channels.map(channel => channel.length));
  const frameSize = Math.max(1, Math.round(sampleRate * windowMs / 1000));
  const result: MouthMotionSample[] = [];
  let smoothed = 0;
  for (let start = 0; start < length; start += frameSize) {
    const end = Math.min(length, start + frameSize);
    let energy = 0;
    let count = 0;
    for (const channel of channels) for (let index = start; index < end; index++) {
      const value = channel[index]; energy += value * value; count++;
    }
    const rms = count ? Math.sqrt(energy / count) : 0;
    const target = Math.max(0, Math.min(0.82, (rms - 0.009) * 13));
    smoothed += (target - smoothed) * (target > smoothed ? 0.72 : 0.38);
    result.push({ timestamp_ms: start / sampleRate * 1000, jaw_open: smoothed });
  }
  return result;
}

export function sampleMouthOpen(samples: MouthMotionSample[], timestampMs: number): number {
  if (!samples.length || !Number.isFinite(timestampMs) || timestampMs < 0) return 0;
  if (timestampMs <= samples[0].timestamp_ms) return samples[0].jaw_open;
  const last = samples[samples.length - 1];
  if (timestampMs >= last.timestamp_ms) return last.jaw_open;
  let low = 0, high = samples.length - 1;
  while (low + 1 < high) { const mid = (low + high) >> 1; if (samples[mid].timestamp_ms <= timestampMs) low = mid; else high = mid; }
  const a = samples[low], b = samples[high];
  const amount = (timestampMs - a.timestamp_ms) / Math.max(1, b.timestamp_ms - a.timestamp_ms);
  return a.jaw_open + (b.jaw_open - a.jaw_open) * amount;
}
