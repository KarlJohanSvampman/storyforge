/** Deterministic camera keyframe interpolation for a SceneRun camera performance track.
 *
 * Camera samples are stored as ordinary timestamped camera events on the existing
 * PerformanceTake. Position/target use metres in SceneRun space; lens values are
 * descriptive camera metadata and never alter the source recording.
 */
export type CameraVector3 = [number, number, number];
export type CameraKeyframe = {
  timestamp_ms: number;
  position: CameraVector3;
  target: CameraVector3;
  rotation_euler: CameraVector3;
  fov_degrees: number;
  focus_distance_m: number;
  focal_length_mm: number;
};
export type CameraKeyframeInput = Omit<CameraKeyframe, "focal_length_mm"> & {
  focal_length_mm?: number;
};
export type CameraPoseSnapshot = Omit<CameraKeyframeInput, "timestamp_ms">;

const SENSOR_HEIGHT_MM = 24;

function finite(value: number, label: string): void {
  if (!Number.isFinite(value)) throw new RangeError(`${label} must be finite.`);
}

function vector(value: unknown, label: string): CameraVector3 {
  if (!Array.isArray(value) || value.length !== 3) {
    throw new RangeError(`${label} must contain exactly three coordinates.`);
  }
  const result = value.map(Number);
  if (!result.every(Number.isFinite)) throw new RangeError(`${label} coordinates must be finite.`);
  return result as CameraVector3;
}

export function focalLengthFromFov(fovDegrees: number, sensorHeightMm = SENSOR_HEIGHT_MM): number {
  finite(fovDegrees, "Field of view");
  finite(sensorHeightMm, "Sensor height");
  if (fovDegrees <= 0 || fovDegrees >= 179 || sensorHeightMm <= 0) {
    throw new RangeError("FOV must be between 0 and 179 degrees and sensor height must be positive.");
  }
  return sensorHeightMm / (2 * Math.tan((fovDegrees * Math.PI / 180) / 2));
}

export function normalizeCameraKeyframe(input: CameraKeyframeInput): CameraKeyframe {
  finite(input.timestamp_ms, "Camera timestamp");
  finite(input.fov_degrees, "Camera FOV");
  finite(input.focus_distance_m, "Focus distance");
  if (input.timestamp_ms < 0 || input.focus_distance_m < 0) {
    throw new RangeError("Camera timestamp and focus distance cannot be negative.");
  }
  const position = vector(input.position, "Camera position");
  const target = vector(input.target, "Camera target");
  const rotationEuler = vector(input.rotation_euler, "Camera rotation");
  const focalLength = input.focal_length_mm ?? focalLengthFromFov(input.fov_degrees);
  finite(focalLength, "Focal length");
  if (focalLength <= 0) throw new RangeError("Focal length must be positive.");
  if (input.fov_degrees <= 0 || input.fov_degrees >= 179) {
    throw new RangeError("Camera FOV must be between 0 and 179 degrees.");
  }
  return {
    timestamp_ms: input.timestamp_ms,
    position,
    target,
    rotation_euler: rotationEuler,
    fov_degrees: input.fov_degrees,
    focus_distance_m: input.focus_distance_m,
    focal_length_mm: focalLength,
  };
}

export function sortCameraKeyframes(frames: CameraKeyframeInput[]): CameraKeyframe[] {
  const sorted = frames.map(normalizeCameraKeyframe).sort((a, b) => a.timestamp_ms - b.timestamp_ms);
  for (let index = 1; index < sorted.length; index += 1) {
    if (sorted[index].timestamp_ms <= sorted[index - 1].timestamp_ms) {
      throw new RangeError("Camera keyframe timestamps must be unique and strictly increasing.");
    }
  }
  return sorted;
}

/** Clamp outside the recorded range; interpolate camera path and lens values inside it. */
export function sampleCameraTrack(frames: CameraKeyframeInput[], timestampMs: number): CameraKeyframe | null {
  finite(timestampMs, "Playback timestamp");
  if (!frames.length) return null;
  const sorted = sortCameraKeyframes(frames);
  if (timestampMs <= sorted[0].timestamp_ms) return { ...sorted[0] };
  const last = sorted[sorted.length - 1];
  if (timestampMs >= last.timestamp_ms) return { ...last };
  let rightIndex = sorted.findIndex(frame => frame.timestamp_ms >= timestampMs);
  if (rightIndex <= 0) rightIndex = 1;
  const left = sorted[rightIndex - 1], right = sorted[rightIndex];
  const amount = (timestampMs - left.timestamp_ms) / (right.timestamp_ms - left.timestamp_ms);
  const lerp = (a: number, b: number) => a + (b - a) * amount;
  const lerpVector = (a: CameraVector3, b: CameraVector3): CameraVector3 => [
    lerp(a[0], b[0]), lerp(a[1], b[1]), lerp(a[2], b[2]),
  ];
  const lerpAngle = (a: number, b: number) => {
    const fullTurn = Math.PI * 2;
    const shortestDelta = ((b - a + Math.PI) % fullTurn + fullTurn) % fullTurn - Math.PI;
    return a + shortestDelta * amount;
  };
  const fovDegrees = lerp(left.fov_degrees, right.fov_degrees);
  return {
    timestamp_ms: timestampMs,
    position: lerpVector(left.position, right.position),
    target: lerpVector(left.target, right.target),
    rotation_euler: [
      lerpAngle(left.rotation_euler[0], right.rotation_euler[0]),
      lerpAngle(left.rotation_euler[1], right.rotation_euler[1]),
      lerpAngle(left.rotation_euler[2], right.rotation_euler[2]),
    ],
    fov_degrees: fovDegrees,
    focus_distance_m: lerp(left.focus_distance_m, right.focus_distance_m),
    focal_length_mm: focalLengthFromFov(fovDegrees),
  };
}
