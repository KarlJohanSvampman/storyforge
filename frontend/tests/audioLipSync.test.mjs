import test from "node:test";
import assert from "node:assert/strict";
import { buildAmplitudeMouthTrack, buildCalibrationVisemeChannels, buildDialogueVisemeTrack, buildPhonemeVisemeTrack, sampleMouthOpen, sampleVisemeChannels } from "../src/audioLipSync.ts";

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


test("dialogue text creates timed mouth-shape cues", () => {
  const track = buildDialogueVisemeTrack("Maybe we move now.", 1800);
  assert.ok(track.length > 10);
  assert.ok(track.some(frame => frame.channels.mouthPressLeft > 0.5));
  assert.ok(track.some(frame => frame.channels.mouthFunnel > 0.3 || frame.channels.mouthPucker > 0.3));
  assert.ok(track.some(frame => frame.channels.jawOpen > 0.5));
  assert.ok(Object.keys(sampleVisemeChannels(track, 500)).length > 0);
  assert.deepEqual(sampleVisemeChannels([], 10), {});
});

test("aligned phoneme marks map to distinct viseme mouth shapes", () => {
  const track = buildPhonemeVisemeTrack([
    { phoneme: "M", start_ms: 0, end_ms: 100 },
    { phoneme: "AA1", start_ms: 100, end_ms: 240 },
    { phoneme: "F", start_ms: 240, end_ms: 340 },
    { phoneme: "UW1", start_ms: 340, end_ms: 480 },
  ], 20);
  assert.ok(track[0].channels.mouthPressLeft > 0.5);
  assert.ok(track[6].channels.jawOpen > 0.5);
  assert.ok(track[13].channels.mouthUpperUpLeft > 0.2);
  assert.ok(track[18].channels.mouthPucker > 0.5);
  assert.throws(() => buildPhonemeVisemeTrack([{ phoneme: "AA", start_ms: 10, end_ms: 5 }]), /valid positive durations/);
});


test("Swedish IPA phonemes map to shared viseme channels", () => {
  const track = buildPhonemeVisemeTrack([
    { phoneme: "m", start_ms: 0, end_ms: 80 },
    { phoneme: "a", start_ms: 80, end_ms: 180 },
    { phoneme: "f", start_ms: 180, end_ms: 260 },
    { phoneme: "uː", start_ms: 260, end_ms: 360 },
  ], 20);
  assert.ok(track[0].channels.mouthPressLeft > 0.5);
  assert.ok(track[5].channels.jawOpen > 0.5);
  assert.ok(track[10].channels.mouthUpperUpLeft > 0.2);
  assert.ok(track[15].channels.mouthPucker > 0.5);
});

test("Swedish MFA inventory uses rounded and unrounded vowel visemes", () => {
  const track = buildPhonemeVisemeTrack([
    { phoneme: "pʰ", start_ms: 0, end_ms: 60 },
    { phoneme: "iː", start_ms: 60, end_ms: 120 },
    { phoneme: "yː", start_ms: 120, end_ms: 180 },
    { phoneme: "ʉː", start_ms: 180, end_ms: 240 },
    { phoneme: "øː", start_ms: 240, end_ms: 300 },
    { phoneme: "a", start_ms: 300, end_ms: 360 },
  ], 20);
  assert.ok(track[0].channels.mouthPressLeft > 0.5);
  assert.ok(track[4].channels.mouthSmileLeft > 0.3);
  assert.ok(track[6].channels.mouthPucker > 0.5);
  assert.ok(track[9].channels.mouthPucker > 0.5);
  assert.ok(track[13].channels.mouthFunnel > 0.5);
  assert.ok(track[15].channels.jawOpen > 0.5);
});

test("Swedish MFA IPA case-folding covers central vowels and labiodental approximants", () => {
  const track = buildPhonemeVisemeTrack([
    { phoneme: "ɪ", start_ms: 0, end_ms: 60 },
    { phoneme: "ɐ", start_ms: 60, end_ms: 120 },
    { phoneme: "ɜ", start_ms: 120, end_ms: 180 },
    { phoneme: "ʋ", start_ms: 180, end_ms: 240 },
    { phoneme: "ʂ", start_ms: 240, end_ms: 300 },
    { phoneme: "ɔ", start_ms: 300, end_ms: 360 },
  ], 20);
  assert.ok(track[0].channels.mouthSmileLeft > 0.3);
  assert.ok(track[3].channels.jawOpen > 0.5);
  assert.ok(track[6].channels.jawOpen > 0.5);
  assert.ok(track[10].channels.mouthUpperUpLeft > 0.2);
  assert.ok(track[13].channels.mouthSmileLeft > 0.3);
  assert.ok(track[16].channels.mouthFunnel > 0.5);
});

test("isolated English calibration labels produce expected mouth poses", () => {
  assert.ok(buildCalibrationVisemeChannels("193281__margo_heston__mm.wav").mouthPressLeft > 0.5);
  assert.ok(buildCalibrationVisemeChannels("pp").mouthClose > 0.5);
  assert.ok(buildCalibrationVisemeChannels("ff").mouthUpperUpLeft > 0.2);
  assert.ok(buildCalibrationVisemeChannels("aah").jawOpen > 0.5);
  assert.ok(buildCalibrationVisemeChannels("ee").mouthSmileLeft > 0.3);
  assert.ok(buildCalibrationVisemeChannels("ooo").mouthPucker > 0.5);
  assert.ok(buildCalibrationVisemeChannels("shh").mouthSmileLeft > 0.3);
});

test("all supplied English isolated sound labels have explicit calibration poses", () => {
  const cases = [
    ["aah", "jawOpen"], ["eh", "mouthSmileLeft"], ["ee", "mouthSmileLeft"],
    ["d", "tongueOut"], ["aye", "mouthSmileLeft"], ["ff", "mouthUpperUpLeft"],
    ["ewe", "mouthPucker"], ["ss", "mouthStretchLeft"], ["tt", "tongueOut"],
    ["qu", "mouthPucker"], ["rr", "mouthPucker"], ["jj", "mouthSmileLeft"],
    ["ih", "mouthSmileLeft"], ["ay", "mouthSmileLeft"], ["aww", "jawOpen"], ["ahh", "jawOpen"],
  ];
  for (const [label, channel] of cases) {
    const pose = buildCalibrationVisemeChannels(`193000__margo_heston__${label}.wav`);
    assert.ok((pose[channel] ?? 0) > 0, `${label} should activate ${channel}`);
  }
});


test("English MFA consonant inventory maps non-vowel phonemes to useful mouth poses", () => {
  const track = buildPhonemeVisemeTrack([
    { phoneme: "K", start_ms: 0, end_ms: 60 },
    { phoneme: "SH", start_ms: 60, end_ms: 120 },
    { phoneme: "T", start_ms: 120, end_ms: 180 },
    { phoneme: "R", start_ms: 180, end_ms: 240 },
    { phoneme: "ER0", start_ms: 240, end_ms: 300 },
    { phoneme: "NG", start_ms: 300, end_ms: 360 },
  ], 20);

  assert.ok(track[0].channels.jawOpen > 0, "velar consonants should not collapse to REST");
  assert.ok(track[3].channels.mouthStretchLeft > 0, "sibilants should use a visible narrow-mouth pose");
  assert.ok(track[6].channels.tongueOut > 0, "alveolar consonants should use the available tongue cue");
  assert.ok(track[9].channels.mouthPucker > 0, "R should use a rounded/retracted mouth pose");
  assert.ok(track[12].channels.mouthPucker > 0, "ER should use the rhotic mouth pose");
  assert.ok(track[15].channels.jawOpen > 0, "nasal/velar consonants should retain a subtle articulation pose");
});

test("English MFA diphthongs and silence use stable viseme classes", () => {
  const track = buildPhonemeVisemeTrack([
    { phoneme: "AY1", start_ms: 0, end_ms: 80 },
    { phoneme: "AW1", start_ms: 80, end_ms: 160 },
    { phoneme: "SP", start_ms: 160, end_ms: 240 },
  ], 20);

  assert.ok(track[0].channels.mouthSmileLeft > 0, "AY should begin with a front-vowel pose");
  assert.ok(track[4].channels.mouthFunnel > 0, "AW should use a rounded opening pose");
  assert.ok(track[8].channels.mouthClose > 0, "SP should resolve to silence");
});


test("aligned phonemes coarticulate smoothly across boundaries and release to silence", () => {
  const track = buildPhonemeVisemeTrack([
    { phoneme: "M", start_ms: 0, end_ms: 100 },
    { phoneme: "AA1", start_ms: 100, end_ms: 220 },
    { phoneme: "F", start_ms: 220, end_ms: 300 },
  ], 10);

  const beforeBoundary = sampleVisemeChannels(track, 80);
  const atBoundary = sampleVisemeChannels(track, 100);
  const afterBoundary = sampleVisemeChannels(track, 120);
  assert.ok(beforeBoundary.mouthPressLeft > atBoundary.mouthPressLeft);
  assert.ok(atBoundary.mouthPressLeft > afterBoundary.mouthPressLeft);
  assert.ok(atBoundary.jawOpen > 0.02 && atBoundary.jawOpen < 0.82,
    "the boundary should blend the closing and opening poses");

  const finalPose = sampleVisemeChannels(track, 300);
  const releasedPose = sampleVisemeChannels(track, 380);
  assert.ok(finalPose.mouthUpperUpLeft > 0);
  assert.ok((releasedPose.jawOpen ?? 0) <= 0.03);
  assert.ok((releasedPose.mouthUpperUpLeft ?? 0) < 0.01);
});


test("English lexical stress changes vowel jaw emphasis without changing its viseme", () => {
  const track = buildPhonemeVisemeTrack([
    { phoneme: "AE1", start_ms: 0, end_ms: 100 },
    { phoneme: "AE0", start_ms: 120, end_ms: 220 },
  ], 10);
  const primary = sampleVisemeChannels(track, 50);
  const unstressed = sampleVisemeChannels(track, 170);
  assert.ok(primary.jawOpen > unstressed.jawOpen);
  assert.ok(primary.mouthLowerDownLeft > 0);
  assert.equal(primary.mouthLowerDownLeft, unstressed.mouthLowerDownLeft);
});
