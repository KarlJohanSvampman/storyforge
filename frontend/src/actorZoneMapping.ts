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
