import type { Vec3 } from "./canonicalSkeleton.ts";

/** Unit direction of the torso's pelvis-to-chest axis, with a safe upright fallback. */
export function torsoOrientationFromJoints(pelvis: Vec3, chest: Vec3): Vec3 {
  const x = chest.x - pelvis.x;
  const y = chest.y - pelvis.y;
  const z = chest.z - pelvis.z;
  const magnitude = Math.hypot(x, y, z);
  if (!Number.isFinite(magnitude) || magnitude < 1e-8) return { x: 0, y: 1, z: 0 };
  return { x: x / magnitude, y: y / magnitude, z: z / magnitude };
}
