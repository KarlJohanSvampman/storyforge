import {
  getLocomotionPathLength,
  resolveLocomotionAt,
  sampleLocomotionPath,
  validateLocomotionPlan,
  type LocomotionPlan,
} from "./locomotion";

export type LocomotionPlaybackPose = {
  x: number;
  z: number;
  headingRadians: number;
  travelledMeters: number;
};

/** Integrates the scene's resolved speed profile, then samples its ground path. */
export function sampleLocomotionPlayback(
  plan: LocomotionPlan,
  timeMs: number,
  integrationStepMs = 50,
): LocomotionPlaybackPose {
  validateLocomotionPlan(plan);
  if (!Number.isFinite(timeMs) || timeMs < 0) {
    throw new Error("Locomotion playback time must be a non-negative finite value.");
  }
  if (!Number.isInteger(integrationStepMs) || integrationStepMs < 1 || integrationStepMs > 250) {
    throw new Error("Locomotion integration step must be an integer from 1 to 250 ms.");
  }

  let travelledMeters = 0;
  let previousMs = 0;
  while (previousMs < timeMs) {
    const nextMs = Math.min(timeMs, previousMs + integrationStepMs);
    const midpoint = (previousMs + nextMs) / 2;
    travelledMeters += resolveLocomotionAt(plan, midpoint).travelSpeedMps * (nextMs - previousMs) / 1000;
    previousMs = nextMs;
  }

  const pathLength = getLocomotionPathLength(plan.path);
  const progress = Math.min(1, travelledMeters / pathLength);
  const point = sampleLocomotionPath(plan.path, progress);
  const ahead = sampleLocomotionPath(plan.path, Math.min(1, progress + 0.002));
  const behind = sampleLocomotionPath(plan.path, Math.max(0, progress - 0.002));
  const dx = ahead.x - behind.x;
  const dz = ahead.z - behind.z;
  return {
    x: point.x,
    z: point.z,
    headingRadians: Math.hypot(dx, dz) > 1e-8 ? Math.atan2(dx, dz) : 0,
    travelledMeters,
  };
}
