import type { FacialPerformanceSample } from "./facialPerformance.ts";
import { sampleCombinedPerformance, type BodyPlaybackSample, type PerformancePlaybackFrame } from "./performancePlayback.ts";

export type ActorPerformanceInput = {
  cast_member_instance_id: string;
  actor_label: string;
  body_samples: BodyPlaybackSample[];
  facial_samples: FacialPerformanceSample[];
  body_offset_ms: number;
  facial_offset_ms: number;
};
export type ActorPerformanceFrame = {
  cast_member_instance_id: string;
  actor_label: string;
  frame: PerformancePlaybackFrame;
};
export type MultiActorTimeline = { start_ms: number; end_ms: number; duration_ms: number };

function channelBounds(samples: Array<{timestamp_ms:number}>, offset:number): [number,number] | null {
  if (!Number.isFinite(offset)) throw new RangeError("Performance offsets must be finite.");
  if (!samples.length) return null;
  let previous=-Infinity;
  for (const sample of samples) {
    if (!Number.isFinite(sample.timestamp_ms) || sample.timestamp_ms<0 || sample.timestamp_ms<=previous) {
      throw new RangeError("Actor performance timestamps must be non-negative and strictly increasing.");
    }
    previous=sample.timestamp_ms;
  }
  return [offset, offset+samples[samples.length-1].timestamp_ms];
}

/** Calculates one scene-wide clock range across every actor's independent channels. */
export function calculateMultiActorTimeline(actors: ActorPerformanceInput[]): MultiActorTimeline {
  const ids=new Set<string>();
  const bounds:Array<[number,number]>=[];
  for (const actor of actors) {
    if (!actor.cast_member_instance_id.trim()) throw new RangeError("Every actor performance requires a cast-member instance id.");
    if (ids.has(actor.cast_member_instance_id)) throw new RangeError("A cast-member instance may appear only once in a multi-actor timeline.");
    ids.add(actor.cast_member_instance_id);
    const body=channelBounds(actor.body_samples,actor.body_offset_ms);
    const face=channelBounds(actor.facial_samples,actor.facial_offset_ms);
    if(body)bounds.push(body);
    if(face)bounds.push(face);
  }
  if(!bounds.length)return {start_ms:0,end_ms:0,duration_ms:0};
  const start_ms=Math.min(...bounds.map(item=>item[0]));
  const end_ms=Math.max(...bounds.map(item=>item[1]));
  return {start_ms,end_ms,duration_ms:Math.max(0,end_ms-start_ms)};
}

/**
 * Samples every cast member against the same scene timestamp. Each actor keeps
 * independent immutable takes, offsets, stale-state and interpolation behavior.
 */
export function sampleMultiActorPerformance(
  sceneTimeMs:number,
  actors:ActorPerformanceInput[],
):ActorPerformanceFrame[] {
  if(!Number.isFinite(sceneTimeMs))throw new RangeError("Scene time must be finite.");
  const ids=new Set<string>();
  return actors.map(actor=>{
    if(!actor.cast_member_instance_id.trim())throw new RangeError("Every actor performance requires a cast-member instance id.");
    if(ids.has(actor.cast_member_instance_id))throw new RangeError("A cast-member instance may appear only once in a multi-actor sample.");
    ids.add(actor.cast_member_instance_id);
    return {
      cast_member_instance_id:actor.cast_member_instance_id,
      actor_label:actor.actor_label,
      frame:sampleCombinedPerformance(sceneTimeMs,actor.body_samples,actor.facial_samples,{
        body:actor.body_offset_ms,face:actor.facial_offset_ms,
      }),
    };
  });
}
