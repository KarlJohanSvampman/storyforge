import { FACIAL_CHANNELS, type FacialChannel } from "./facialPerformance.ts";

export type FacialRigProfile = {
  schema: "storyforge.facial-rig-profile";
  version: 1;
  label: string;
  mappings: Partial<Record<FacialChannel, string>>;
  scales: Partial<Record<FacialChannel, number>>;
};

export type MorphTargetBinding = { channel: FacialChannel; target: string; scale: number };

const ALIASES: Partial<Record<FacialChannel, string[]>> = {
  browDownLeft: ["browDownL","browLowerLeft"], browDownRight: ["browDownR","browLowerRight"],
  browOuterUpLeft: ["browOuterUpL"], browOuterUpRight: ["browOuterUpR"],
  cheekSquintLeft: ["cheekSquintL","cheekRaiseLeft"], cheekSquintRight: ["cheekSquintR","cheekRaiseRight"],
  eyeBlinkLeft: ["eyeBlinkL","blinkLeft"], eyeBlinkRight: ["eyeBlinkR","blinkRight"],
  eyeSquintLeft: ["eyeSquintL"], eyeSquintRight: ["eyeSquintR"],
  eyeWideLeft: ["eyeWideL"], eyeWideRight: ["eyeWideR"],
  jawOpen: ["jawOpen","mouthOpen"], jawForward: ["jawForward","jawThrust"],
  mouthFrownLeft: ["mouthFrownL"], mouthFrownRight: ["mouthFrownR"],
  mouthSmileLeft: ["mouthSmileL","smileLeft"], mouthSmileRight: ["mouthSmileR","smileRight"],
  mouthPucker: ["mouthPucker","lipPucker"], mouthFunnel: ["mouthFunnel","lipFunnel"],
  mouthLeft: ["mouthShiftLeft"], mouthRight: ["mouthShiftRight"],
  mouthUpperUpLeft: ["mouthUpperUpL","upperLipRaiseLeft"], mouthUpperUpRight: ["mouthUpperUpR","upperLipRaiseRight"],
  mouthLowerDownLeft: ["mouthLowerDownL"], mouthLowerDownRight: ["mouthLowerDownR"],
  noseSneerLeft: ["noseSneerL"], noseSneerRight: ["noseSneerR"],
};

export function normalizeMorphTargetName(name: string): string {
  return name.toLowerCase().replace(/^(blendshape|blendshapes|bs|face)[_ .-]*/,"").replace(/[^a-z0-9]/g,"");
}

export function createFacialRigProfile(label = "Custom facial rig"): FacialRigProfile {
  return { schema: "storyforge.facial-rig-profile", version: 1, label, mappings: {}, scales: {} };
}

export function autoMapFacialTargets(targetNames: string[]): FacialRigProfile {
  const profile = createFacialRigProfile("Auto-detected facial rig");
  const byNormalized = new Map<string,string>();
  for (const name of targetNames) {
    const key = normalizeMorphTargetName(name);
    if (key && !byNormalized.has(key)) byNormalized.set(key,name);
  }
  const used = new Set<string>();
  for (const channel of FACIAL_CHANNELS) {
    const candidates = [channel, ...(ALIASES[channel] || [])];
    const target = candidates.map(normalizeMorphTargetName).map(key=>byNormalized.get(key)).find(name=>!!name&&!used.has(name));
    if (target) { profile.mappings[channel] = target; used.add(target); }
  }
  return profile;
}

export function listFacialBindings(profile: FacialRigProfile): MorphTargetBinding[] {
  return FACIAL_CHANNELS.flatMap(channel => {
    const target = profile.mappings[channel];
    return target ? [{ channel, target, scale: clampScale(profile.scales[channel] ?? 1) }] : [];
  });
}

export function applyFacialChannelsToMorphTargets(
  channels: Partial<Record<FacialChannel, number>>,
  profile: FacialRigProfile,
  dictionary: Record<string, number>,
  influences: number[],
): void {
  for (const binding of listFacialBindings(profile)) {
    const index = dictionary[binding.target];
    if (!Number.isInteger(index) || index < 0 || index >= influences.length) continue;
    const value = Number.isFinite(channels[binding.channel]) ? channels[binding.channel]! : 0;
    influences[index] = Math.max(0, Math.min(1, value * binding.scale));
  }
}

function clampScale(value: number): number {
  return Number.isFinite(value) ? Math.max(0, Math.min(2, value)) : 1;
}
