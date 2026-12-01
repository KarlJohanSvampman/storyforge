import type { CanonicalJointName, CanonicalSkeleton, Vec3 } from "./canonicalSkeleton.ts";
import type { FacialChannel, FacialChannelValues, FacialPerformanceSample } from "./facialPerformance.ts";
import { takeTimeAtSceneTime } from "./performanceSync.ts";

export type BodyPerformanceSample = {
  timestamp_ms: number;
  skeleton?: CanonicalSkeleton | null;
  head_orientation?: { x: number; y: number; z: number; w: number } | null;
};
export type BodyPlaybackSample = { timestamp_ms: number; skeleton: CanonicalSkeleton; head_orientation?: BodyPerformanceSample["head_orientation"] };
export type PerformancePlaybackFrame = {
  scene_time_ms: number;
  body_time_ms: number;
  face_time_ms: number;
  body: BodyPlaybackSample | null;
  face: FacialPerformanceSample | null;
  body_stale: boolean;
  face_stale: boolean;
};
export type PlaybackOptions = { maxInterpolationGapMs?: number };

function validateTimeline<T extends { timestamp_ms: number }>(samples: T[], label: string): void {
  let previous = -Infinity;
  for (const sample of samples) {
    if (!Number.isFinite(sample.timestamp_ms) || sample.timestamp_ms < 0 || sample.timestamp_ms <= previous) {
      throw new RangeError(`${label} timestamps must be non-negative and strictly increasing.`);
    }
    previous = sample.timestamp_ms;
  }
}
function mix(a: number, b: number, t: number): number { return a + (b - a) * t; }
function interpolateVec(a: Vec3, b: Vec3, t: number): Vec3 {
  return { x: mix(a.x,b.x,t), y: mix(a.y,b.y,t), z: mix(a.z,b.z,t) };
}
function interpolateQuaternion(a: NonNullable<BodyPerformanceSample["head_orientation"]>, b: NonNullable<BodyPerformanceSample["head_orientation"]>, t: number) {
  let bx=b.x, by=b.y, bz=b.z, bw=b.w;
  let cosine=a.x*bx+a.y*by+a.z*bz+a.w*bw;
  if (cosine < 0) { cosine=-cosine; bx=-bx; by=-by; bz=-bz; bw=-bw; }
  if (cosine > 0.9995) {
    const x=mix(a.x,bx,t), y=mix(a.y,by,t), z=mix(a.z,bz,t), w=mix(a.w,bw,t);
    const length=Math.hypot(x,y,z,w)||1;
    return {x:x/length,y:y/length,z:z/length,w:w/length};
  }
  const theta=Math.acos(Math.max(-1,Math.min(1,cosine))), sin=Math.sin(theta);
  const left=Math.sin((1-t)*theta)/sin, right=Math.sin(t*theta)/sin;
  return {x:a.x*left+bx*right,y:a.y*left+by*right,z:a.z*left+bz*right,w:a.w*left+bw*right};
}
function pairAt<T extends {timestamp_ms:number}>(samples:T[], time:number): {a:T;b:T;t:number;stale:boolean}|null {
  if (!samples.length) return null;
  if (time <= samples[0].timestamp_ms) return {a:samples[0],b:samples[0],t:0,stale:time<samples[0].timestamp_ms};
  const last=samples[samples.length-1];
  if (time >= last.timestamp_ms) return {a:last,b:last,t:0,stale:time>last.timestamp_ms};
  let low=0, high=samples.length-1;
  while(low+1<high){const mid=(low+high)>>1;if(samples[mid].timestamp_ms<=time)low=mid;else high=mid;}
  const a=samples[low],b=samples[high],gap=b.timestamp_ms-a.timestamp_ms;
  return {a,b,t:gap?((time-a.timestamp_ms)/gap):0,stale:false};
}
function bodyAt(samples:BodyPlaybackSample[], time:number, maxGap:number):{sample:BodyPlaybackSample|null;stale:boolean}{
  const pair=pairAt(samples,time);if(!pair)return {sample:null,stale:true};
  if(pair.a===pair.b)return {sample:pair.a,stale:pair.stale};
  if(pair.b.timestamp_ms-pair.a.timestamp_ms>maxGap){
    const nearest=pair.t<0.5?pair.a:pair.b;return {sample:nearest,stale:true};
  }
  const joints:CanonicalSkeleton["joints"]={};
  const names=new Set<CanonicalJointName>([...Object.keys(pair.a.skeleton.joints),...Object.keys(pair.b.skeleton.joints)] as CanonicalJointName[]);
  for(const name of names){
    const a=pair.a.skeleton.joints[name],b=pair.b.skeleton.joints[name];
    if(a&&b)joints[name]=interpolateVec(a,b,pair.t);else if(a||b)joints[name]={...(a||b)!};
  }
  const source=pair.t<0.5?pair.a.skeleton:pair.b.skeleton;
  const other=source===pair.a.skeleton?pair.b.skeleton:pair.a.skeleton;
  const tracked=namesFor(joints,source.tracked,other.tracked);
  const inferred=Object.keys(joints).filter(name=>!tracked.includes(name as CanonicalJointName)) as CanonicalJointName[];
  const skeleton:CanonicalSkeleton={format:"storyforge.humanoid",version:1,coordinate_space:"actor-local-meters",joints,tracked,inferred};
  const qa=pair.a.head_orientation,qb=pair.b.head_orientation;
  const orientation=qa&&qb?interpolateQuaternion(qa,qb,pair.t):qa||qb||undefined;
  return {sample:{timestamp_ms:time,skeleton,head_orientation:orientation},stale:false};
}
function namesFor(joints:CanonicalSkeleton["joints"],preferred:CanonicalJointName[],fallback:CanonicalJointName[]):CanonicalJointName[]{
  return (Object.keys(joints) as CanonicalJointName[]).filter(name=>preferred.includes(name)||fallback.includes(name));
}
function faceAt(samples:FacialPerformanceSample[],time:number,maxGap:number):{sample:FacialPerformanceSample|null;stale:boolean}{
  const pair=pairAt(samples,time);if(!pair)return {sample:null,stale:true};
  if(pair.a===pair.b)return {sample:pair.a,stale:pair.stale};
  if(pair.b.timestamp_ms-pair.a.timestamp_ms>maxGap){const nearest=pair.t<0.5?pair.a:pair.b;return {sample:nearest,stale:true};}
  const channels={} as FacialChannelValues;
  const keys=new Set<FacialChannel>([...Object.keys(pair.a.channels),...Object.keys(pair.b.channels)] as FacialChannel[]);
  for(const key of keys)channels[key]=mix(pair.a.channels[key]??0,pair.b.channels[key]??0,pair.t);
  return {sample:{timestamp_ms:time,channels},stale:false};
}

/** Samples independent immutable takes at one scene-clock position. */
export function sampleCombinedPerformance(
  sceneTimeMs:number,
  bodySamples:BodyPlaybackSample[],
  faceSamples:FacialPerformanceSample[],
  offsets:{body:number;face:number},
  options:PlaybackOptions={},
):PerformancePlaybackFrame{
  if(!Number.isFinite(sceneTimeMs)||!Number.isFinite(offsets.body)||!Number.isFinite(offsets.face))throw new RangeError("Scene time and offsets must be finite.");
  const maxGap=options.maxInterpolationGapMs??250;
  if(!Number.isFinite(maxGap)||maxGap<0)throw new RangeError("Maximum interpolation gap must be a non-negative finite number.");
  validateTimeline(bodySamples,"Body");validateTimeline(faceSamples,"Facial");
  const bodyTime=takeTimeAtSceneTime(sceneTimeMs,offsets.body),faceTime=takeTimeAtSceneTime(sceneTimeMs,offsets.face);
  const body=bodyAt(bodySamples,bodyTime,maxGap),face=faceAt(faceSamples,faceTime,maxGap);
  return {scene_time_ms:sceneTimeMs,body_time_ms:bodyTime,face_time_ms:faceTime,body:body.sample,face:face.sample,body_stale:body.stale,face_stale:face.stale};
}
