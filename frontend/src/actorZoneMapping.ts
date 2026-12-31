export type ActorZonePoint = { x: number; y: number; z: number };
export type ActorZoneCalibration = { origin: ActorZonePoint; yaw: number };
export type ActorZoneDimensions = { physicalWidth: number; physicalDepth: number; virtualWidth: number; virtualDepth: number };
export type MappedActorZonePoint = { x: number; y: number; z: number };

function validPositive(value: number): boolean {
  return Number.isFinite(value) && value > 0;
}

/** Maps a WebXR world-space point into the calibrated actor-local virtual zone. */
export function mapActorZonePoint(
  point: ActorZonePoint | null,
  calibration: ActorZoneCalibration | null,
  dimensions: ActorZoneDimensions,
): MappedActorZonePoint | null {
  if (!point || !calibration) return null;
  const { physicalWidth, physicalDepth, virtualWidth, virtualDepth } = dimensions;
  if (![point.x, point.y, point.z, calibration.origin.x, calibration.origin.z, calibration.yaw].every(Number.isFinite)
    || ![physicalWidth, physicalDepth, virtualWidth, virtualDepth].every(validPositive)) return null;

  const dx = point.x - calibration.origin.x;
  const dz = point.z - calibration.origin.z;
  const cosine = Math.cos(calibration.yaw);
  const sine = Math.sin(calibration.yaw);
  // Inverse of the zone's world-facing yaw: world coordinates -> actor-local.
  const localX = dx * cosine - dz * sine;
  const localZ = dx * sine + dz * cosine;
  return {
    x: localX * virtualWidth / physicalWidth,
    y: point.y,
    z: localZ * virtualDepth / physicalDepth,
  };
}

/** Returns whether a mapped point is inside the virtual rectangle, optionally inset by a safety margin in metres. */
export function isInsideActorZone(
  point: MappedActorZonePoint | null,
  virtualWidth: number,
  virtualDepth: number,
  safetyInset = 0,
): boolean {
  if (!point || ![point.x, point.y, point.z, virtualWidth, virtualDepth, safetyInset].every(Number.isFinite)
    || virtualWidth <= 0 || virtualDepth <= 0 || safetyInset < 0
    || safetyInset * 2 >= Math.min(virtualWidth, virtualDepth)) return false;
  return Math.abs(point.x) <= virtualWidth / 2 - safetyInset
    && Math.abs(point.z) <= virtualDepth / 2 - safetyInset;
}

export type ActorZoneOrientation = { x: number; y: number; z: number; w: number };

/** Rotates a WebXR world-space orientation into the calibrated actor-facing frame. */
export function mapActorZoneOrientation(
  orientation: ActorZoneOrientation | null,
  calibrationYaw: number,
): ActorZoneOrientation | null {
  if (!orientation || ![orientation.x, orientation.y, orientation.z, orientation.w, calibrationYaw].every(Number.isFinite)) return null;
  const norm = Math.hypot(orientation.x, orientation.y, orientation.z, orientation.w);
  if (norm < 1e-8) return null;
  const x = orientation.x / norm, y = orientation.y / norm, z = orientation.z / norm, w = orientation.w / norm;
  const half = calibrationYaw / 2;
  const inverseYaw = { x: 0, y: -Math.sin(half), z: 0, w: Math.cos(half) };
  // Hamilton product inverseYaw * orientation.
  return {
    x: inverseYaw.w * x + inverseYaw.x * w + inverseYaw.y * z - inverseYaw.z * y,
    y: inverseYaw.w * y - inverseYaw.x * z + inverseYaw.y * w + inverseYaw.z * x,
    z: inverseYaw.w * z + inverseYaw.x * y - inverseYaw.y * x + inverseYaw.z * w,
    w: inverseYaw.w * w - inverseYaw.x * x - inverseYaw.y * y - inverseYaw.z * z,
  };
}
