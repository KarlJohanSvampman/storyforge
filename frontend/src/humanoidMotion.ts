import type { CanonicalJointName, CanonicalSkeleton, Vec3 } from "./canonicalSkeleton.ts";

/** A canonical pose sampled at an absolute take time. */
export type HumanoidMotionFrame = {
  timestampMs: number;
  pose: CanonicalSkeleton;
};

export type FootSide = "left" | "right";
export type FootContact = {
  active: boolean;
  anchor: Vec3 | null;
  speedMps: number;
};
export type FootContactFrame = Record<FootSide, FootContact>;

export type FootContactOptions = {
  enterHeightM?: number;
  exitHeightM?: number;
  enterSpeedMps?: number;
  exitSpeedMps?: number;
};

export type RootRelativeSkeleton = Omit<CanonicalSkeleton, "coordinate_space"> & {
  coordinate_space: "pelvis-local-meters";
};

export type RootMotionSample = {
  /** Actor-local displacement of the pelvis from the take's origin, in metres. */
  translation: Vec3;
  /** Actor-local reference origin used when the root trajectory was extracted. */
  origin: Vec3;
  /** Pose with all joints expressed relative to the pelvis (pelvis is at the origin). */
  pose: RootRelativeSkeleton;
};

const SIDES: FootSide[] = ["left", "right"];
const subtract = (a: Vec3, b: Vec3): Vec3 => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
const add = (a: Vec3, b: Vec3): Vec3 => ({ x: a.x + b.x, y: a.y + b.y, z: a.z + b.z });
const distance = (a: Vec3, b: Vec3): number => Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z);
const finiteVec = (value: Vec3 | null | undefined): value is Vec3 =>
  Boolean(value && Number.isFinite(value.x) && Number.isFinite(value.y) && Number.isFinite(value.z));
const clamp01 = (value: number): number => Math.max(0, Math.min(1, value));

function clonePose(pose: CanonicalSkeleton): CanonicalSkeleton {
  return {
    ...pose,
    joints: Object.fromEntries(Object.entries(pose.joints).map(([name, point]) =>
      [name, point ? { ...point } : point])) as CanonicalSkeleton["joints"],
    tracked: [...pose.tracked],
    inferred: [...pose.inferred],
  };
}

/**
 * Blends two model-independent body performances. Missing joints fall back to
 * the available source; provenance follows the source contributing the larger
 * weight. The input poses are never mutated.
 */
export type BlendableHumanoidPose = CanonicalSkeleton | RootRelativeSkeleton;

export function blendCanonicalSkeletons<T extends BlendableHumanoidPose>(
  first: T,
  second: T,
  weight: number,
): T {
  if (first.format !== "storyforge.humanoid" || second.format !== "storyforge.humanoid" ||
      first.version !== 1 || second.version !== 1 ||
      first.coordinate_space !== second.coordinate_space ||
      (first.coordinate_space !== "actor-local-meters" && first.coordinate_space !== "pelvis-local-meters")) {
    throw new Error("Cannot blend incompatible canonical skeleton formats.");
  }
  if (!Number.isFinite(weight)) throw new Error("Blend weight must be finite.");
  const amount = clamp01(weight);
  const joints: CanonicalSkeleton["joints"] = {};
  const tracked: CanonicalJointName[] = [];
  const inferred: CanonicalJointName[] = [];
  const names = new Set<CanonicalJointName>([
    ...Object.keys(first.joints), ...Object.keys(second.joints),
  ] as CanonicalJointName[]);

  for (const name of names) {
    const a = first.joints[name];
    const b = second.joints[name];
    if (finiteVec(a) && finiteVec(b)) {
      joints[name] = {
        x: a.x + (b.x - a.x) * amount,
        y: a.y + (b.y - a.y) * amount,
        z: a.z + (b.z - a.z) * amount,
      };
    } else if (finiteVec(a) || finiteVec(b)) {
      joints[name] = { ...(finiteVec(b) ? b : a)! };
    }
    if (!joints[name]) continue;
    const source = amount >= 0.5 ? second : first;
    const other = source === first ? second : first;
    if (source.tracked.includes(name) ||
        (!source.tracked.includes(name) && !source.inferred.includes(name) && other.tracked.includes(name))) {
      tracked.push(name);
    } else {
      inferred.push(name);
    }
  }
  return {
    format: "storyforge.humanoid",
    version: 1,
    coordinate_space: first.coordinate_space,
    joints,
    tracked,
    inferred,
  } as T;
}

/**
 * Separates actor translation from body articulation. The returned pose is
 * pelvis-relative, allowing the same body performance to be placed at a
 * different world trajectory without baking root travel into every joint.
 */
export function separateRootMotion(pose: CanonicalSkeleton, origin?: Vec3): RootMotionSample {
  const pelvis = pose.joints.pelvis;
  if (!finiteVec(pelvis)) throw new Error("Root-motion extraction requires a valid pelvis joint.");
  const base = origin ?? { x: 0, y: 0, z: 0 };
  if (!finiteVec(base)) throw new Error("Root-motion origin must contain finite coordinates.");
  const joints: CanonicalSkeleton["joints"] = {};
  for (const [name, point] of Object.entries(pose.joints)) {
    if (finiteVec(point)) joints[name as CanonicalJointName] = subtract(point, pelvis);
  }
  return {
    translation: subtract(pelvis, base),
    origin: { ...base },
    pose: {
      format: pose.format,
      version: pose.version,
      coordinate_space: "pelvis-local-meters",
      joints,
      tracked: [...pose.tracked],
      inferred: [...pose.inferred],
    },
  };
}

/**
 * Detects planted feet from actor-local foot height and velocity. Hysteresis
 * prevents contact flicker; anchors are captured at contact entry and retained
 * until the foot clearly leaves the floor.
 */
export function detectFootContacts(
  frames: HumanoidMotionFrame[],
  options: FootContactOptions = {},
): FootContactFrame[] {
  const enterHeight = options.enterHeightM ?? 0.08;
  const exitHeight = options.exitHeightM ?? 0.13;
  const enterSpeed = options.enterSpeedMps ?? 0.18;
  const exitSpeed = options.exitSpeedMps ?? 0.3;
  if (enterHeight < 0 || exitHeight < enterHeight || enterSpeed < 0 || exitSpeed < enterSpeed) {
    throw new Error("Foot-contact thresholds must be non-negative and exit thresholds must be >= enter thresholds.");
  }
  let previousTime: number | null = null;
  const previousFeet: Partial<Record<FootSide, Vec3>> = {};
  const state: Record<FootSide, FootContact> = {
    left: { active: false, anchor: null, speedMps: 0 },
    right: { active: false, anchor: null, speedMps: 0 },
  };
  return frames.map(frame => {
    if (!Number.isFinite(frame.timestampMs) || (previousTime !== null && frame.timestampMs <= previousTime)) {
      throw new Error("Motion frame timestamps must be finite and strictly increasing.");
    }
    const dt = previousTime === null ? 0 : (frame.timestampMs - previousTime) / 1000;
    const result = {} as FootContactFrame;
    for (const side of SIDES) {
      const foot = frame.pose.joints[`${side}_foot`];
      const previous = previousFeet[side];
      const speed = finiteVec(foot) && finiteVec(previous) && dt > 0 ? distance(foot, previous) / dt : 0;
      if (finiteVec(foot)) previousFeet[side] = { ...foot };
      if (state[side].active) {
        if (!finiteVec(foot) || foot.y > exitHeight || speed > exitSpeed) {
          state[side] = { active: false, anchor: null, speedMps: speed };
        } else {
          state[side] = { ...state[side], speedMps: speed };
        }
      } else if (finiteVec(foot) && foot.y <= enterHeight && speed <= enterSpeed) {
        state[side] = { active: true, anchor: { ...foot }, speedMps: speed };
      } else {
        state[side] = { active: false, anchor: null, speedMps: speed };
      }
      result[side] = { ...state[side], anchor: state[side].anchor ? { ...state[side].anchor } : null };
    }
    previousTime = frame.timestampMs;
    return result;
  });
}

/** Applies planted-foot anchors to a pose, shifting each ankle by the same delta. */
export function applyFootLocks(pose: CanonicalSkeleton, contacts: FootContactFrame): CanonicalSkeleton {
  const result = clonePose(pose);
  for (const side of SIDES) {
    const contact = contacts[side];
    const footName = `${side}_foot` as const;
    const ankleName = `${side}_ankle` as const;
    const foot = result.joints[footName];
    if (!contact?.active || !finiteVec(contact.anchor) || !finiteVec(foot)) continue;
    const delta = subtract(contact.anchor, foot);
    result.joints[footName] = add(foot, delta);
    const ankle = result.joints[ankleName];
    if (finiteVec(ankle)) result.joints[ankleName] = add(ankle, delta);
  }
  return result;
}


/** Rebuilds an actor-local canonical pose from its pelvis-relative articulation and root translation. */
export function recomposeRootMotion(sample: RootMotionSample): CanonicalSkeleton {
  if (sample.pose.coordinate_space !== "pelvis-local-meters" ||
      !finiteVec(sample.translation) || !finiteVec(sample.origin)) {
    throw new Error("Cannot recompose an invalid root-motion sample.");
  }
  const joints: CanonicalSkeleton["joints"] = {};
  for (const [name, point] of Object.entries(sample.pose.joints)) {
    if (finiteVec(point)) joints[name as CanonicalJointName] =
      add(point, add(sample.translation, sample.origin));
  }
  return {
    format: sample.pose.format,
    version: sample.pose.version,
    coordinate_space: "actor-local-meters",
    joints,
    tracked: [...sample.pose.tracked],
    inferred: [...sample.pose.inferred],
  };
}
