/**
 * Model-independent locomotion planning primitives.
 *
 * Paths use environment-local metres on the ground plane (x/z). Profile
 * transitions are timeline events; they never modify captured face or
 * upper-body performance data.
 */
export type LocomotionGait = "idle" | "walk" | "jog" | "run" | "custom";

export type LocomotionProfile = {
  id: string;
  name: string;
  gait: LocomotionGait;
  animationClipId: string | null;
  /** Asset-specific animation choices keyed by cast-member instance ID. */
  animationClipIdsByMember?: Record<string, string | null>;
  travelSpeedMps: number;
  playbackRate: number;
  strideScale: number;
  style: string;
};

export type LocomotionPathPoint = { x: number; z: number };

export type LocomotionPath = {
  id: string;
  name: string;
  coordinateSpace: "environment-local-meters";
  points: LocomotionPathPoint[];
};

export type LocomotionProfileEvent = {
  id: string;
  timeMs: number;
  profileId: string;
  transitionMs: number;
};

export type LocomotionPlan = {
  schema: "storyforge.locomotion-plan";
  version: 1;
  path: LocomotionPath;
  initialProfileId: string;
  profiles: LocomotionProfile[];
  events: LocomotionProfileEvent[];
};

export type ResolvedLocomotion = {
  from: LocomotionProfile;
  to: LocomotionProfile;
  blend: number;
  travelSpeedMps: number;
  playbackRate: number;
  strideScale: number;
  gaitWeights: Partial<Record<LocomotionGait, number>>;
  animationClipIds: { from: string | null; to: string | null };
};

type PathSample = { distance: number; point: LocomotionPathPoint };

const finite = (value: number): boolean => Number.isFinite(value);
const clamp = (value: number, min: number, max: number): number => Math.max(min, Math.min(max, value));
const distance = (a: LocomotionPathPoint, b: LocomotionPathPoint): number => Math.hypot(b.x - a.x, b.z - a.z);

export function validateLocomotionPlan(plan: LocomotionPlan): void {
  if (plan.schema !== "storyforge.locomotion-plan" || plan.version !== 1) {
    throw new Error("Unsupported locomotion plan schema.");
  }
  if (!plan.path.id.trim() || !plan.path.name.trim() || plan.path.coordinateSpace !== "environment-local-meters") {
    throw new Error("A locomotion path needs an ID, name and environment-local metre coordinates.");
  }
  if (!Array.isArray(plan.path.points) || plan.path.points.length < 2 ||
      plan.path.points.some(point => !finite(point.x) || !finite(point.z)) || getLocomotionPathLength(plan.path) <= 0) {
    throw new Error("A locomotion path requires at least two distinct finite ground-plane points.");
  }
  const ids = new Set<string>();
  for (const profile of plan.profiles) {
    if (!profile.id.trim() || ids.has(profile.id)) throw new Error("Locomotion profile IDs must be non-empty and unique.");
    ids.add(profile.id);
    if (!profile.name.trim() || !["idle", "walk", "jog", "run", "custom"].includes(profile.gait) ||
        !finite(profile.travelSpeedMps) || profile.travelSpeedMps < 0 ||
        !finite(profile.playbackRate) || profile.playbackRate < 0.1 || profile.playbackRate > 3 ||
        !finite(profile.strideScale) || profile.strideScale < 0.25 || profile.strideScale > 3 ||
        (profile.gait === "idle" ? profile.travelSpeedMps !== 0 : profile.travelSpeedMps <= 0)) {
      throw new Error(`Locomotion profile "${profile.id}" has invalid gait or movement settings.`);
    }
  }
  if (!ids.has(plan.initialProfileId)) throw new Error("The initial locomotion profile does not exist.");
  const eventIds = new Set<string>();
  let previousEnd = -1;
  for (const event of plan.events) {
    if (!event.id.trim() || eventIds.has(event.id)) throw new Error("Locomotion event IDs must be non-empty and unique.");
    eventIds.add(event.id);
    if (!finite(event.timeMs) || event.timeMs < 0 || !Number.isInteger(event.timeMs) ||
        !finite(event.transitionMs) || event.transitionMs < 0 || !Number.isInteger(event.transitionMs)) {
      throw new Error("Locomotion event times and transition durations must be non-negative integer milliseconds.");
    }
    if (!ids.has(event.profileId)) throw new Error(`Locomotion event "${event.id}" references an unknown profile.`);
    if (event.timeMs < previousEnd) throw new Error("Locomotion profile transitions cannot overlap; move the next event after the previous blend.");
    previousEnd = event.timeMs + event.transitionMs;
  }
}

/** Approximate spline length using Catmull–Rom samples, in metres. */
export function getLocomotionPathLength(path: LocomotionPath, samplesPerSegment = 16): number {
  const samples = buildPathSamples(path, samplesPerSegment);
  return samples.length ? samples[samples.length - 1].distance : 0;
}

function catmullRom(p0: LocomotionPathPoint, p1: LocomotionPathPoint, p2: LocomotionPathPoint,
                    p3: LocomotionPathPoint, t: number): LocomotionPathPoint {
  const t2 = t * t, t3 = t2 * t;
  return {
    x: 0.5 * ((2 * p1.x) + (-p0.x + p2.x) * t + (2*p0.x - 5*p1.x + 4*p2.x - p3.x) * t2 + (-p0.x + 3*p1.x - 3*p2.x + p3.x) * t3),
    z: 0.5 * ((2 * p1.z) + (-p0.z + p2.z) * t + (2*p0.z - 5*p1.z + 4*p2.z - p3.z) * t2 + (-p0.z + 3*p1.z - 3*p2.z + p3.z) * t3),
  };
}

function buildPathSamples(path: LocomotionPath, samplesPerSegment = 16): PathSample[] {
  if (!Array.isArray(path.points) || path.points.length < 2) return [];
  const count = Math.max(2, Math.floor(samplesPerSegment));
  const result: PathSample[] = [{ distance: 0, point: { ...path.points[0] } }];
  let total = 0;
  for (let segment = 0; segment < path.points.length - 1; segment++) {
    const p1 = path.points[segment], p2 = path.points[segment + 1];
    const p0 = path.points[Math.max(0, segment - 1)], p3 = path.points[Math.min(path.points.length - 1, segment + 2)];
    for (let step = 1; step <= count; step++) {
      const point = catmullRom(p0, p1, p2, p3, step / count);
      total += distance(result[result.length - 1].point, point);
      result.push({ distance: total, point });
    }
  }
  return result;
}

/** Samples the smoothed path by travelled distance, avoiding spline parameter speed changes. */
export function sampleLocomotionPath(path: LocomotionPath, progress: number): LocomotionPathPoint {
  if (!finite(progress)) throw new Error("Path progress must be finite.");
  const samples = buildPathSamples(path);
  if (!samples.length) throw new Error("A locomotion path needs at least two points.");
  const target = clamp(progress, 0, 1) * samples[samples.length - 1].distance;
  let right = samples.findIndex(sample => sample.distance >= target);
  if (right <= 0) return { ...samples[0].point };
  if (right < 0) return { ...samples[samples.length - 1].point };
  const a = samples[right - 1], b = samples[right];
  const span = b.distance - a.distance;
  const amount = span > 0 ? (target - a.distance) / span : 0;
  return { x: a.point.x + (b.point.x - a.point.x) * amount, z: a.point.z + (b.point.z - a.point.z) * amount };
}

function resolveAt(events: LocomotionProfileEvent[], profiles: Map<string, LocomotionProfile>,
                   initial: LocomotionProfile, timeMs: number): ResolvedLocomotion {
  let from = initial;
  for (const event of events) {
    const target = profiles.get(event.profileId)!;
    if (timeMs < event.timeMs) break;
    if (event.transitionMs > 0 && timeMs < event.timeMs + event.transitionMs) {
      return blendProfiles(from, target, clamp((timeMs - event.timeMs) / event.transitionMs, 0, 1));
    }
    from = target;
  }
  return blendProfiles(from, from, 1);
}

function blendProfiles(from: LocomotionProfile, to: LocomotionProfile, blend: number): ResolvedLocomotion {
  const amount = clamp(blend, 0, 1);
  const gaitWeights: Partial<Record<LocomotionGait, number>> = {};
  gaitWeights[from.gait] = (gaitWeights[from.gait] || 0) + (1 - amount);
  gaitWeights[to.gait] = (gaitWeights[to.gait] || 0) + amount;
  return {
    from, to, blend: amount,
    travelSpeedMps: from.travelSpeedMps + (to.travelSpeedMps - from.travelSpeedMps) * amount,
    playbackRate: from.playbackRate + (to.playbackRate - from.playbackRate) * amount,
    strideScale: from.strideScale + (to.strideScale - from.strideScale) * amount,
    gaitWeights,
    animationClipIds: { from: from.animationClipId, to: to.animationClipId },
  };
}

/** Resolves a profile and its gait cross-fade at an absolute scene timeline time. */
export function resolveLocomotionAt(plan: LocomotionPlan, timeMs: number): ResolvedLocomotion {
  validateLocomotionPlan(plan);
  if (!finite(timeMs) || timeMs < 0) throw new Error("Locomotion playhead must be a non-negative finite time.");
  const profiles = new Map(plan.profiles.map(profile => [profile.id, profile]));
  return resolveAt(plan.events, profiles, profiles.get(plan.initialProfileId)!, timeMs);
}
