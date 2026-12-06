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


export type VisemeName = "sil" | "MBP" | "FV" | "TH" | "AA" | "EE" | "OH" | "OO" | "WQ" | "REST";
export type VisemeChannels = Partial<Record<"jawOpen" | "mouthClose" | "mouthPressLeft" | "mouthPressRight" | "mouthFunnel" | "mouthPucker" | "mouthSmileLeft" | "mouthSmileRight" | "mouthStretchLeft" | "mouthStretchRight" | "mouthUpperUpLeft" | "mouthUpperUpRight" | "mouthLowerDownLeft" | "mouthLowerDownRight" | "tongueOut", number>>;
export type VisemeMotionSample = { timestamp_ms: number; channels: VisemeChannels };
export type TimedPhoneme = { phoneme: string; start_ms: number; end_ms: number };

const VISEME_CHANNELS: Record<VisemeName, VisemeChannels> = {
  sil: { jawOpen: 0.02, mouthClose: 0.05 },
  REST: { jawOpen: 0.04 },
  MBP: { jawOpen: 0.02, mouthClose: 0.82, mouthPressLeft: 0.75, mouthPressRight: 0.75 },
  FV: { jawOpen: 0.08, mouthUpperUpLeft: 0.35, mouthUpperUpRight: 0.35, mouthLowerDownLeft: 0.4, mouthLowerDownRight: 0.4 },
  TH: { jawOpen: 0.2, tongueOut: 0.55 },
  AA: { jawOpen: 0.82, mouthLowerDownLeft: 0.35, mouthLowerDownRight: 0.35 },
  EE: { jawOpen: 0.28, mouthSmileLeft: 0.45, mouthSmileRight: 0.45, mouthStretchLeft: 0.25, mouthStretchRight: 0.25 },
  OH: { jawOpen: 0.38, mouthFunnel: 0.7 },
  OO: { jawOpen: 0.2, mouthPucker: 0.8, mouthFunnel: 0.45 },
  WQ: { jawOpen: 0.16, mouthPucker: 0.6, mouthFunnel: 0.55 },
};

/** Return the target mouth pose for one of the isolated sound-file labels used by the calibration library. */
export function buildCalibrationVisemeChannels(label: string): VisemeChannels {
  const stem = label.toLowerCase().replace(/\.[^.]+$/, "").split("__").pop() || label.toLowerCase();
  const key = stem.replace(/\(\d+\)$/, "").replace(/[^a-z]/g, "");
  // Stop consonants and sibilants have no single ARKit viseme, so use small,
  // explicit tongue/teeth poses rather than treating them as vowels.
  if (["d","t","tt"].includes(key)) return { jawOpen: 0.1, tongueOut: 0.18 };
  if (["s","ss","z"].includes(key)) return { jawOpen: 0.04, mouthStretchLeft: 0.16, mouthStretchRight: 0.16 };
  if (["r","rr"].includes(key)) return { jawOpen: 0.12, mouthPucker: 0.16, mouthFunnel: 0.08 };
  let viseme: VisemeName = "REST";
  if (["m","mm","p","pp","b","mbp"].includes(key)) viseme = "MBP";
  else if (["f","ff","v","fv"].includes(key)) viseme = "FV";
  else if (key === "th") viseme = "TH";
  else if (["a","aa","aah","ahh","aww","arr","au"].includes(key)) viseme = "AA";
  else if (["e","eh","ee","i","ih","aye","ay","err"].includes(key)) viseme = "EE";
  else if (["o","oh","ohh","oy"].includes(key)) viseme = "OH";
  else if (["u","oo","ooo","ewe","oww","qu","w"].includes(key)) viseme = "OO";
  else if (["sh","shh","ch","jj"].includes(key)) viseme = "EE";
  return { ...VISEME_CHANNELS[viseme] };
}

function graphemesToVisemes(text: string): VisemeName[] {
  const input = text.toLowerCase().replace(/[^a-z' ]/g, " ").replace(/\s+/g, " ").trim();
  const result: VisemeName[] = [];
  for (let i = 0; i < input.length;) {
    if (input[i] === " ") { result.push("sil"); i++; continue; }
    const pair = input.slice(i, i + 2);
    if (pair === "th") { result.push("TH"); i += 2; continue; }
    if (["sh", "ch", "zh"].includes(pair)) { result.push("EE"); i += 2; continue; }
    if (pair === "ph") { result.push("FV"); i += 2; continue; }
    if (["oo", "ou", "ew"].includes(pair)) { result.push("OO"); i += 2; continue; }
    if (["ow", "oa"].includes(pair)) { result.push("OH"); i += 2; continue; }
    if (["ee", "ea", "ie"].includes(pair)) { result.push("EE"); i += 2; continue; }
    const char = input[i++];
    if ("bmp".includes(char)) result.push("MBP");
    else if ("fv".includes(char)) result.push("FV");
    else if ("ouw".includes(char)) result.push("WQ");
    else if (char === "a") result.push("AA");
    else if ("eiy".includes(char)) result.push("EE");
    else if (char === "o") result.push("OH");
    else if (char === "'") result.push("sil");
    else result.push("REST");
  }
  return result;
}

/** Approximate text-timed visemes. Use aligned phoneme timestamps for production-grade synchronization. */
export function buildDialogueVisemeTrack(text: string, durationMs: number, frameMs = 20): VisemeMotionSample[] {
  if (!Number.isFinite(durationMs) || durationMs < 0) throw new RangeError("Dialogue duration must be non-negative.");
  if (!Number.isFinite(frameMs) || frameMs <= 0) throw new RangeError("Frame interval must be positive.");
  if (!text.trim() || durationMs === 0) return [];
  const visemes = graphemesToVisemes(text);
  if (!visemes.length) return [];
  const weights = visemes.map(v => v === "sil" ? 1.8 : v === "REST" ? 0.85 : v === "AA" ? 1.5 : 1);
  const totalWeight = weights.reduce((sum, value) => sum + value, 0);
  const boundaries: number[] = [0];
  for (const weight of weights) boundaries.push(boundaries[boundaries.length - 1] + durationMs * weight / totalWeight);
  const result: VisemeMotionSample[] = [];
  for (let time = 0; time <= durationMs; time += frameMs) {
    let index = 0;
    while (index < visemes.length - 1 && time >= boundaries[index + 1]) index++;
    const current = VISEME_CHANNELS[visemes[index]];
    const next = VISEME_CHANNELS[visemes[Math.min(visemes.length - 1, index + 1)]];
    const blend = Math.max(0, Math.min(1, (time - boundaries[index]) / Math.max(1, boundaries[index + 1] - boundaries[index])));
    const channels: Record<string, number> = {};
    for (const key of new Set([...Object.keys(current), ...Object.keys(next)])) {
      channels[key] = ((current as Record<string, number>)[key] || 0) * (1 - blend) + ((next as Record<string, number>)[key] || 0) * blend;
    }
    result.push({ timestamp_ms: time, channels });
  }
  return result;
}

/** Convert real phoneme alignment marks into visemes; suitable for WhisperX/MFA-style aligner adapters. */
export function buildPhonemeVisemeTrack(phonemes: TimedPhoneme[], frameMs = 20): VisemeMotionSample[] {
  if (!Number.isFinite(frameMs) || frameMs <= 0) throw new RangeError("Frame interval must be positive.");
  const ordered = [...phonemes].sort((a, b) => a.start_ms - b.start_ms);
  for (const item of ordered) if (!Number.isFinite(item.start_ms) || !Number.isFinite(item.end_ms) || item.start_ms < 0 || item.end_ms <= item.start_ms) throw new RangeError("Phoneme intervals must have valid positive durations.");
  if (!ordered.length) return [];
  const last = ordered[ordered.length - 1].end_ms;
  const visemeFor = (phoneme: string): VisemeName => {
    const raw = phoneme.trim().replace(/[0-9]/g, "");
    const p = raw.toUpperCase();
    // MFA English uses ARPABET; the Swedish model uses the IPA inventory in its model card.
    if (/^(P|Pʰ|B|M|Mʲ)$/.test(p)) return "MBP";
    if (/^(F|V|Fʲ|Vʲ|Ʋ)$/.test(p)) return "FV";
    if (/^(TH|DH|Θ|Ð|T̪|D̪|T̪ʰ|D̪ʲ)$/.test(p)) return "TH";
    if (/^(AA|AE|AH|AO|AW|AY|A|Aː|Ɑː|Æ|Ɛ|Ɛː|Ɐ|Ɜ|ɜː)$/.test(p)) return "AA";
    if (/^(IY|IH|EY|EH|I|Iː|E|Eː|ɪ|Ɪ|J|Jː|Ç|ɕ|ʃ|ʒ|S̪|S̪ː|S̪ʲ|S̪ʰ|Ʂ)$/.test(p)) return "EE";
    if (/^(OW|OY|O|Oː|Ɵ|Ø|Øː|Ө|Ɔ|Ɔː|Œ)$/.test(p)) return "OH";
    if (/^(UW|UH|W|U|Uː|Ʊ|Ʊː|Ʉ|Ʉː|ʉː|ɵ|ʊ|Yː|ʏ)$/.test(p)) return "OO";
    if (/^(SIL|SP|PAUSE|SPN)$/.test(p)) return "sil";
    return "REST";
  };
  const result: VisemeMotionSample[] = [];
  for (let time = 0; time <= last; time += frameMs) {
    const active = ordered.find(item => time >= item.start_ms && time < item.end_ms);
    result.push({ timestamp_ms: time, channels: { ...VISEME_CHANNELS[active ? visemeFor(active.phoneme) : "sil"] } });
  }
  return result;
}

export function sampleVisemeChannels(samples: VisemeMotionSample[], timestampMs: number): VisemeChannels {
  if (!samples.length || !Number.isFinite(timestampMs) || timestampMs < 0) return {};
  if (timestampMs <= samples[0].timestamp_ms) return samples[0].channels;
  const last = samples[samples.length - 1];
  if (timestampMs >= last.timestamp_ms) return last.channels;
  let low = 0, high = samples.length - 1;
  while (low + 1 < high) { const mid = (low + high) >> 1; if (samples[mid].timestamp_ms <= timestampMs) low = mid; else high = mid; }
  const a = samples[low], b = samples[high];
  const amount = (timestampMs - a.timestamp_ms) / Math.max(1, b.timestamp_ms - a.timestamp_ms);
  const channels: Record<string, number> = {};
  for (const key of new Set([...Object.keys(a.channels), ...Object.keys(b.channels)])) {
    channels[key] = ((a.channels as Record<string, number>)[key] || 0) * (1 - amount) + ((b.channels as Record<string, number>)[key] || 0) * amount;
  }
  return channels;
}
