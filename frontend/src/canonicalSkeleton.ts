/**
 * StoryForge canonical humanoid pose v1.
 * Coordinates are metres in calibrated actor-local space (Y up).
 * Tracked joints retain their source; inferred joints are explicitly marked.
 */
export type Vec3 = { x: number; y: number; z: number };
export type CanonicalJointName =
  | "pelvis" | "spine" | "chest" | "neck" | "head"
  | "left_shoulder" | "left_elbow" | "left_wrist" | "left_hand"
  | "right_shoulder" | "right_elbow" | "right_wrist" | "right_hand"
  | "left_hip" | "left_knee" | "left_ankle" | "left_foot"
  | "right_hip" | "right_knee" | "right_ankle" | "right_foot";
export type CanonicalSkeleton = {
  format: "storyforge.humanoid";
  version: 1;
  coordinate_space: "actor-local-meters";
  joints: Partial<Record<CanonicalJointName, Vec3>>;
  tracked: CanonicalJointName[];
  inferred: CanonicalJointName[];
};

const add = (a: Vec3, b: Vec3): Vec3 => ({ x: a.x + b.x, y: a.y + b.y, z: a.z + b.z });
const sub = (a: Vec3, b: Vec3): Vec3 => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
const scale = (a: Vec3, s: number): Vec3 => ({ x: a.x * s, y: a.y * s, z: a.z * s });
const length = (a: Vec3): number => Math.hypot(a.x, a.y, a.z);
const normalize = (a: Vec3, fallback: Vec3 = { x: 0, y: -1, z: 0 }): Vec3 => {
  const n = length(a);
  return n > 1e-8 && Number.isFinite(n) ? scale(a, 1 / n) : { ...fallback };
};
const lerp = (a: Vec3, b: Vec3, t: number): Vec3 => add(a, scale(sub(b, a), t));
const clamp = (value: number, min: number, max: number): number => Math.max(min, Math.min(max, value));
const finitePoint = (point: Vec3 | null): point is Vec3 =>
  Boolean(point && Number.isFinite(point.x) && Number.isFinite(point.y) && Number.isFinite(point.z));

/** Stable two-bone IK with a side-specific pole vector and safe degenerate-pose handling. */
function twoBone(start: Vec3, end: Vec3, upper: number, lower: number, pole: Vec3): Vec3 {
  const rawDelta = sub(end, start);
  const rawDistance = length(rawDelta);
  const axis = normalize(rawDelta);
  const minReach = Math.abs(upper - lower) + 1e-4;
  const maxReach = Math.max(minReach, upper + lower - 1e-4);
  const distance = clamp(Number.isFinite(rawDistance) ? rawDistance : minReach, minReach, maxReach);
  const along = (upper * upper - lower * lower + distance * distance) / (2 * distance);
  const height = Math.sqrt(Math.max(0, upper * upper - along * along));

  const projection = pole.x * axis.x + pole.y * axis.y + pole.z * axis.z;
  let perpendicular = sub(pole, scale(axis, projection));
  if (length(perpendicular) < 1e-5) {
    const fallback = Math.abs(axis.y) < 0.9 ? { x: 0, y: 1, z: 0 } : { x: 1, y: 0, z: 0 };
    perpendicular = sub(fallback, scale(axis, fallback.x * axis.x + fallback.y * axis.y + fallback.z * axis.z));
  }
  return add(add(start, scale(axis, along)), scale(normalize(perpendicular), height));
}

export function reconstructCanonicalSkeleton(
  head: Vec3 | null,
  leftWrist: Vec3 | null,
  rightWrist: Vec3 | null,
): CanonicalSkeleton {
  const h = finitePoint(head) ? head : { x: 0, y: 1.68, z: 0 };
  const stature = clamp(h.y / 1.68, 0.75, 1.25);
  const pelvis = { x: h.x, y: h.y - 0.91 * stature, z: h.z };

  // Both hands reaching in the same direction create a small chest response.
  // This is intentionally subtle: wrists remain directly driven by Quest data.
  const trackedWrists = [leftWrist, rightWrist].filter(finitePoint);
  const averageReachZ = trackedWrists.length
    ? trackedWrists.reduce((sum, wrist) => sum + wrist.z, 0) / trackedWrists.length
    : h.z;
  const torsoReach = clamp(averageReachZ - h.z, -0.3, 0.3);
  // Asymmetric arm elevation adds a restrained lateral posture response. This
  // lets imported spine/chest bones follow a raised shoulder without moving
  // the tracked wrists or exaggerating ordinary one-handed gestures.
  const leftLift = finitePoint(leftWrist) ? clamp(leftWrist.y - (h.y - 0.48 * stature), 0, 0.55 * stature) : 0;
  const rightLift = finitePoint(rightWrist) ? clamp(rightWrist.y - (h.y - 0.48 * stature), 0, 0.55 * stature) : 0;
  const asymmetricLean = clamp(leftLift - rightLift, -0.55 * stature, 0.55 * stature) * 0.10;
  const chest = {
    x: h.x + (trackedWrists.length === 2 ? clamp((leftWrist!.x + rightWrist!.x) / 2 - h.x, -0.15, 0.15) * 0.12 : 0) - asymmetricLean,
    y: pelvis.y + (h.y - pelvis.y) * 0.67,
    z: h.z + torsoReach * 0.16,
  };
  const spine = lerp(pelvis, chest, 0.55);
  const neck = lerp(chest, h, 0.68);

  const shoulder = (side: -1 | 1, wrist: Vec3 | null): Vec3 => {
    const base = { x: chest.x + side * 0.23 * stature, y: chest.y + 0.10 * stature, z: chest.z };
    if (!finitePoint(wrist)) return base;
    const outwardReach = side * (wrist.x - base.x);
    const outwardShift = clamp(outwardReach - 0.42 * stature, 0, 0.18 * stature) * 0.22;
    const raised = clamp(wrist.y - base.y - 0.08 * stature, 0, 0.45 * stature);
    return {
      x: base.x + side * outwardShift,
      y: base.y + clamp(raised * 0.16, 0, 0.07 * stature),
      z: base.z + clamp(wrist.z - base.z, -0.3, 0.3) * 0.08,
    };
  };
  const ls = shoulder(-1, leftWrist);
  const rs = shoulder(1, rightWrist);
  const lw = finitePoint(leftWrist) ? leftWrist : { x: ls.x - 0.27 * stature, y: ls.y - 0.22 * stature, z: ls.z + 0.04 * stature };
  const rw = finitePoint(rightWrist) ? rightWrist : { x: rs.x + 0.27 * stature, y: rs.y - 0.22 * stature, z: rs.z + 0.04 * stature };
  const le = twoBone(ls, lw, 0.31 * stature, 0.29 * stature, { x: -0.2, y: 0.1, z: 1 });
  const re = twoBone(rs, rw, 0.31 * stature, 0.29 * stature, { x: 0.2, y: 0.1, z: 1 });

  const lh = { x: pelvis.x - 0.12 * stature, y: pelvis.y, z: pelvis.z };
  const rh = { x: pelvis.x + 0.12 * stature, y: pelvis.y, z: pelvis.z };
  const la = { x: lh.x, y: 0.10 * stature, z: pelvis.z };
  const ra = { x: rh.x, y: 0.10 * stature, z: pelvis.z };
  const lk = twoBone(lh, la, 0.43 * stature, 0.43 * stature, { x: -0.1, y: 0, z: 1 });
  const rk = twoBone(rh, ra, 0.43 * stature, 0.43 * stature, { x: 0.1, y: 0, z: 1 });

  const joints: CanonicalSkeleton["joints"] = {
    pelvis, spine, chest, neck, head: h,
    left_shoulder: ls, left_elbow: le, left_wrist: lw, left_hand: lw,
    right_shoulder: rs, right_elbow: re, right_wrist: rw, right_hand: rw,
    left_hip: lh, left_knee: lk, left_ankle: la, left_foot: { x: la.x, y: 0.04 * stature, z: la.z + 0.12 * stature },
    right_hip: rh, right_knee: rk, right_ankle: ra, right_foot: { x: ra.x, y: 0.04 * stature, z: ra.z + 0.12 * stature },
  };
  const tracked: CanonicalJointName[] = [];
  if (finitePoint(head)) tracked.push("head");
  if (finitePoint(leftWrist)) tracked.push("left_wrist", "left_hand");
  if (finitePoint(rightWrist)) tracked.push("right_wrist", "right_hand");
  const inferred = (Object.keys(joints) as CanonicalJointName[]).filter(name => !tracked.includes(name));
  return { format: "storyforge.humanoid", version: 1, coordinate_space: "actor-local-meters", joints, tracked, inferred };
}
