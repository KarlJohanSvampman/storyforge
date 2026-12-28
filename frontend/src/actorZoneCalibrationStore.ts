export type ActorZoneCalibration = { origin: { x: number; y: number; z: number }; yaw: number };
export type ActorZoneDimensions = {
  physicalWidth: number;
  physicalDepth: number;
  virtualWidth: number;
  virtualDepth: number;
};
export type ActorZoneCalibrationProfile = {
  version: 1;
  projectId: string;
  castMemberId: string;
  calibration: ActorZoneCalibration;
  dimensions: ActorZoneDimensions;
  updatedAt: string;
};

export interface CalibrationStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

const STORAGE_PREFIX = "storyforge.actor-zone-calibration.v1";

export function actorZoneCalibrationKey(projectId: string, castMemberId: string): string {
  return `${STORAGE_PREFIX}:${encodeURIComponent(projectId)}:${encodeURIComponent(castMemberId)}`;
}

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function validDimensions(value: unknown): value is ActorZoneDimensions {
  if (!value || typeof value !== "object") return false;
  const dimensions = value as Record<string, unknown>;
  return ["physicalWidth", "physicalDepth", "virtualWidth", "virtualDepth"].every(key =>
    finite(dimensions[key]) && (dimensions[key] as number) > 0
  );
}

export function isActorZoneCalibrationProfile(value: unknown): value is ActorZoneCalibrationProfile {
  if (!value || typeof value !== "object") return false;
  const profile = value as Record<string, unknown>;
  const calibration = profile.calibration as Record<string, unknown> | null;
  const origin = calibration?.origin as Record<string, unknown> | null;
  return profile.version === 1 &&
    typeof profile.projectId === "string" && profile.projectId.length > 0 &&
    typeof profile.castMemberId === "string" && profile.castMemberId.length > 0 &&
    typeof profile.updatedAt === "string" &&
    !!calibration && !!origin &&
    finite(origin.x) && finite(origin.y) && finite(origin.z) && finite(calibration.yaw) &&
    validDimensions(profile.dimensions);
}

export function loadActorZoneCalibration(
  storage: CalibrationStorage,
  projectId: string,
  castMemberId: string,
): ActorZoneCalibrationProfile | null {
  if (!projectId || !castMemberId) return null;
  try {
    const raw = storage.getItem(actorZoneCalibrationKey(projectId, castMemberId));
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isActorZoneCalibrationProfile(parsed) ||
        parsed.projectId !== projectId || parsed.castMemberId !== castMemberId) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function saveActorZoneCalibration(
  storage: CalibrationStorage,
  input: Omit<ActorZoneCalibrationProfile, "version" | "updatedAt">,
  now: () => Date = () => new Date(),
): ActorZoneCalibrationProfile {
  const profile: ActorZoneCalibrationProfile = {
    ...input,
    version: 1,
    updatedAt: now().toISOString(),
  };
  if (!isActorZoneCalibrationProfile(profile)) {
    throw new TypeError("Invalid actor-zone calibration profile");
  }
  storage.setItem(actorZoneCalibrationKey(profile.projectId, profile.castMemberId), JSON.stringify(profile));
  return profile;
}

export function deleteActorZoneCalibration(storage: CalibrationStorage, projectId: string, castMemberId: string): void {
  if (!projectId || !castMemberId) return;
  try {
    storage.removeItem(actorZoneCalibrationKey(projectId, castMemberId));
  } catch {
    // Storage can be unavailable in private browsing or restricted browser contexts.
  }
}
