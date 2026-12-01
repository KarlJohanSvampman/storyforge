export const FACIAL_CHANNELS = ["browDownLeft","browDownRight","browInnerUp","browOuterUpLeft","browOuterUpRight","cheekPuff","cheekSquintLeft","cheekSquintRight","eyeBlinkLeft","eyeBlinkRight","eyeLookDownLeft","eyeLookDownRight","eyeLookInLeft","eyeLookInRight","eyeLookOutLeft","eyeLookOutRight","eyeLookUpLeft","eyeLookUpRight","eyeSquintLeft","eyeSquintRight","eyeWideLeft","eyeWideRight","jawForward","jawLeft","jawOpen","jawRight","mouthClose","mouthDimpleLeft","mouthDimpleRight","mouthFrownLeft","mouthFrownRight","mouthFunnel","mouthLeft","mouthLowerDownLeft","mouthLowerDownRight","mouthPressLeft","mouthPressRight","mouthPucker","mouthRight","mouthRollLower","mouthRollUpper","mouthShrugLower","mouthShrugUpper","mouthSmileLeft","mouthSmileRight","mouthStretchLeft","mouthStretchRight","mouthUpperUpLeft","mouthUpperUpRight","noseSneerLeft","noseSneerRight","tongueOut"] as const;
export type FacialChannel = typeof FACIAL_CHANNELS[number];
export type FacialChannelValues = Record<FacialChannel, number>;
export type BlendshapeCategory = { categoryName: string; score: number };
export function readFacialChannels(categories: BlendshapeCategory[]): FacialChannelValues {
 const values = Object.fromEntries(FACIAL_CHANNELS.map(name=>[name,0])) as FacialChannelValues;
 for(const item of categories) if((FACIAL_CHANNELS as readonly string[]).includes(item.categoryName)) values[item.categoryName as FacialChannel]=Math.max(0,Math.min(1,Number.isFinite(item.score)?item.score:0));
 return values;
}
export function calibrateFacialChannels(current: FacialChannelValues, neutral: FacialChannelValues|null): FacialChannelValues {
 return Object.fromEntries(FACIAL_CHANNELS.map(name=>[name,Math.max(0,Math.min(1,current[name]-(neutral?.[name]??0)))])) as FacialChannelValues;
}
export type FacialPerformanceSample = {timestamp_ms:number;channels:FacialChannelValues};
export function createFacialPerformanceSample(timestampMs:number,categories:BlendshapeCategory[],neutral:FacialChannelValues|null=null):FacialPerformanceSample {
 return {timestamp_ms:Math.max(0,Math.round(timestampMs)),channels:calibrateFacialChannels(readFacialChannels(categories),neutral)};
}
