import * as THREE from "three";
import type { CanonicalJointName, CanonicalSkeleton, Vec3 } from "./canonicalSkeleton";
import {
  applyFootLocks,
  blendCanonicalSkeletons,
  type FootContactFrame,
  type RootMotionSample,
} from "./humanoidMotion.ts";

/**
 * Configurable bridge from StoryForge's model-independent pose to a rig's bone names.
 * Each entry identifies a bone at the start joint and its child/end joint.
 */
export type HumanoidBoneBinding = {
  bone: string;
  start: CanonicalJointName;
  end: CanonicalJointName;
};
export type HumanoidRigProfile = {
  id: string;
  label: string;
  bindings: HumanoidBoneBinding[];
  /** Optional approximate target character height in metres, used for uniform fit scaling. */
  targetHeightM?: number;
  /** Defaults to true when targetHeightM is supplied. */
  fitCanonicalHeight?: boolean;
};

type BoundBone = {
  bone: THREE.Bone;
  parent: THREE.Object3D;
  start: CanonicalJointName;
  end: CanonicalJointName;
  restQuaternion: THREE.Quaternion;
  restDirectionInParent: THREE.Vector3;
};

const DEFAULT_CANONICAL_HEIGHT_M = 1.7;

/** Common Mixamo humanoid naming profile; custom profiles support other rigs. */
export const MIXAMO_HUMANOID_PROFILE: HumanoidRigProfile = {
  id: "mixamo-humanoid-v1",
  label: "Mixamo humanoid",
  bindings: [
    { bone: "mixamorigSpine", start: "pelvis", end: "spine" },
    { bone: "mixamorigSpine2", start: "spine", end: "chest" },
    { bone: "mixamorigNeck", start: "chest", end: "neck" },
    { bone: "mixamorigHead", start: "neck", end: "head" },
    { bone: "mixamorigLeftShoulder", start: "chest", end: "left_shoulder" },
    { bone: "mixamorigRightShoulder", start: "chest", end: "right_shoulder" },
    { bone: "mixamorigLeftArm", start: "left_shoulder", end: "left_elbow" },
    { bone: "mixamorigLeftForeArm", start: "left_elbow", end: "left_wrist" },
    { bone: "mixamorigRightArm", start: "right_shoulder", end: "right_elbow" },
    { bone: "mixamorigRightForeArm", start: "right_elbow", end: "right_wrist" },
    { bone: "mixamorigLeftUpLeg", start: "left_hip", end: "left_knee" },
    { bone: "mixamorigLeftLeg", start: "left_knee", end: "left_ankle" },
    { bone: "mixamorigRightUpLeg", start: "right_hip", end: "right_knee" },
    { bone: "mixamorigRightLeg", start: "right_knee", end: "right_ankle" },
  ],
};

function jointVector(pose: { joints: CanonicalSkeleton["joints"] }, name: CanonicalJointName): THREE.Vector3 | null {
  const point = pose.joints[name];
  return point ? new THREE.Vector3(point.x, point.y, point.z) : null;
}

function worldPointInParent(root: THREE.Object3D, parent: THREE.Object3D, point: THREE.Vector3): THREE.Vector3 {
  return parent.worldToLocal(root.localToWorld(point.clone()));
}

export class HumanoidRetargeter {
  readonly missingBones: string[] = [];
  readonly duplicateBones: string[] = [];
  private readonly root: THREE.Object3D;
  private readonly boundBones: BoundBone[] = [];
  private readonly originalScale: THREE.Vector3;
  private readonly originalPosition: THREE.Vector3;
  private readonly originalQuaternion: THREE.Quaternion;
  private previousSmoothedPose: CanonicalSkeleton | null = null;

  constructor(root: THREE.Object3D, profile: HumanoidRigProfile, canonicalHeightM = DEFAULT_CANONICAL_HEIGHT_M) {
    this.root = root;
    this.originalScale = root.scale.clone();
    this.originalPosition = root.position.clone();
    this.originalQuaternion = root.quaternion.clone();
    root.updateMatrixWorld(true);

    const bindingCounts = new Map<string, number>();
    for (const binding of profile.bindings) {
      bindingCounts.set(binding.bone, (bindingCounts.get(binding.bone) || 0) + 1);
    }
    const reportedDuplicates = new Set<string>();
    for (const binding of profile.bindings) {
      if ((bindingCounts.get(binding.bone) || 0) > 1) {
        if (!reportedDuplicates.has(binding.bone)) this.duplicateBones.push(binding.bone);
        reportedDuplicates.add(binding.bone);
        continue;
      }
      const object = root.getObjectByName(binding.bone);
      if (!(object instanceof THREE.Bone)) {
        this.missingBones.push(binding.bone);
        continue;
      }
      const parent = object.parent;
      if (!parent) {
        this.missingBones.push(binding.bone);
        continue;
      }
      const child = object.children.find(candidate => candidate instanceof THREE.Bone) as THREE.Bone | undefined;
      if (!child) {
        this.missingBones.push(binding.bone);
        continue;
      }
      const boneWorld = new THREE.Vector3();
      const childWorld = new THREE.Vector3();
      object.getWorldPosition(boneWorld);
      child.getWorldPosition(childWorld);
      const restDirectionInParent = parent.worldToLocal(childWorld).sub(parent.worldToLocal(boneWorld)).normalize();
      if (restDirectionInParent.lengthSq() < 1e-8) {
        this.missingBones.push(binding.bone);
        continue;
      }
      this.boundBones.push({
        bone: object,
        parent,
        start: binding.start,
        end: binding.end,
        restQuaternion: object.quaternion.clone(),
        restDirectionInParent,
      });
    }

    if (profile.fitCanonicalHeight !== false && profile.targetHeightM && profile.targetHeightM > 0) {
      const fit = canonicalHeightM / profile.targetHeightM;
      root.scale.copy(this.originalScale).multiplyScalar(fit);
      root.updateMatrixWorld(true);
    }
  }

  get boundBoneCount(): number {
    return this.boundBones.length;
  }

  apply(
    pose: CanonicalSkeleton,
    options: { footContacts?: FootContactFrame; headOrientation?: { x: number; y: number; z: number; w: number } } = {},
  ): void {
    if (pose.format !== "storyforge.humanoid" || pose.version !== 1 || pose.coordinate_space !== "actor-local-meters") {
      throw new Error("Unsupported canonical skeleton format or coordinate space.");
    }
    const effectivePose = options.footContacts ? applyFootLocks(pose, options.footContacts) : pose;
    this.applyPose(effectivePose, undefined, options.headOrientation);
  }

  /** Apply a temporally blended pose to reduce tracking jitter in live previews. */
  applySmoothed(
    pose: CanonicalSkeleton,
    alpha = 0.35,
    options: { footContacts?: FootContactFrame; headOrientation?: { x: number; y: number; z: number; w: number } } = {},
  ): void {
    if (!Number.isFinite(alpha) || alpha <= 0 || alpha > 1) {
      throw new Error("Smoothing alpha must be greater than 0 and at most 1.");
    }
    if (pose.format !== "storyforge.humanoid" || pose.version !== 1 || pose.coordinate_space !== "actor-local-meters") {
      throw new Error("Unsupported canonical skeleton format or coordinate space.");
    }
    const blended = this.previousSmoothedPose
      ? blendCanonicalSkeletons(this.previousSmoothedPose, pose, alpha)
      : pose;
    this.previousSmoothedPose = {
      ...blended,
      joints: Object.fromEntries(Object.entries(blended.joints).map(([name, point]) => [name, point ? { ...point } : point])) as CanonicalSkeleton["joints"],
      tracked: [...blended.tracked],
      inferred: [...blended.inferred],
    };
    this.apply(blended, options);
  }

  /** Smooth with a time-based half-life so the response is consistent at different frame rates. */
  applySmoothedForDelta(
    pose: CanonicalSkeleton,
    deltaTimeSeconds: number,
    halfLifeSeconds = 0.055,
    options: { footContacts?: FootContactFrame; headOrientation?: { x: number; y: number; z: number; w: number } } = {},
  ): void {
    if (!Number.isFinite(deltaTimeSeconds) || deltaTimeSeconds <= 0) {
      throw new Error("Delta time must be a positive finite number.");
    }
    if (!Number.isFinite(halfLifeSeconds) || halfLifeSeconds <= 0) {
      throw new Error("Smoothing half-life must be a positive finite number.");
    }
    const alpha = 1 - Math.exp(-Math.LN2 * deltaTimeSeconds / halfLifeSeconds);
    this.applySmoothed(pose, Math.min(1, Math.max(Number.EPSILON, alpha)), options);
  }

  private applyPose(
    pose: { joints: CanonicalSkeleton["joints"] },
    rootMotion?: Vec3,
    headOrientation?: { x: number; y: number; z: number; w: number },
  ): void {
    if (rootMotion) {
      const delta = new THREE.Vector3(rootMotion.x, rootMotion.y, rootMotion.z)
        .applyQuaternion(this.originalQuaternion);
      this.root.position.copy(this.originalPosition).add(delta);
    }
    this.root.updateMatrixWorld(true);
    for (const binding of this.boundBones) {
      const start = jointVector(pose, binding.start);
      const end = jointVector(pose, binding.end);
      if (!start || !end) continue;
      const startLocal = worldPointInParent(this.root, binding.parent, start);
      const endLocal = worldPointInParent(this.root, binding.parent, end);
      const direction = endLocal.sub(startLocal).normalize();
      if (direction.lengthSq() < 1e-8) continue;
      const correction = new THREE.Quaternion().setFromUnitVectors(binding.restDirectionInParent, direction);
      binding.bone.quaternion.copy(correction.multiply(binding.restQuaternion));
      binding.bone.updateMatrix();
      this.root.updateMatrixWorld(true);
    }

    // Apply tracked actor-space rotation after positional retargeting, preserving the rig's authored head basis.
    if (headOrientation && [headOrientation.x, headOrientation.y, headOrientation.z, headOrientation.w].every(Number.isFinite)) {
      const delta = new THREE.Quaternion(headOrientation.x, headOrientation.y, headOrientation.z, headOrientation.w);
      if (delta.lengthSq() > 1e-8) {
        delta.normalize();
        const actorWorld = this.root.getWorldQuaternion(new THREE.Quaternion());
        const bone = this.boundBones.find(binding => binding.end === "head")?.bone;
        if (bone?.parent) {
          const currentWorld = bone.getWorldQuaternion(new THREE.Quaternion());
          const desiredWorld = actorWorld.clone().multiply(delta).multiply(actorWorld.clone().invert()).multiply(currentWorld);
          const parentWorld = bone.parent.getWorldQuaternion(new THREE.Quaternion());
          bone.quaternion.copy(parentWorld.invert().multiply(desiredWorld));
          bone.updateMatrix();
          this.root.updateMatrixWorld(true);
        }
      }
    }
  }
  /** Blend two independent body performances before applying them to this character rig. */
  applyBlended(
    first: CanonicalSkeleton,
    second: CanonicalSkeleton,
    weight: number,
    options: { footContacts?: FootContactFrame; headOrientation?: { x: number; y: number; z: number; w: number } } = {},
  ): void {
    this.apply(blendCanonicalSkeletons(first, second, weight), options);
  }

  /** Apply pelvis-relative articulation at the extracted actor trajectory. */
  applyRootMotionSample(sample: RootMotionSample): void {
    if (sample.pose.format !== "storyforge.humanoid" || sample.pose.version !== 1 ||
        sample.pose.coordinate_space !== "pelvis-local-meters") {
      throw new Error("Unsupported root-motion sample format or coordinate space.");
    }
    this.applyPose(sample.pose, sample.translation);
  }

  /** Blend two pelvis-relative body performances and their independent root trajectories. */
  applyBlendedRootMotion(
    first: RootMotionSample,
    second: RootMotionSample,
    weight: number,
  ): void {
    if (!Number.isFinite(weight)) throw new Error("Blend weight must be finite.");
    const amount = Math.max(0, Math.min(1, weight));
    const pose = blendCanonicalSkeletons(first.pose, second.pose, amount);
    const firstRoot = {
      x: first.origin.x + first.translation.x,
      y: first.origin.y + first.translation.y,
      z: first.origin.z + first.translation.z,
    };
    const secondRoot = {
      x: second.origin.x + second.translation.x,
      y: second.origin.y + second.translation.y,
      z: second.origin.z + second.translation.z,
    };
    const blendedRoot = {
      x: firstRoot.x + (secondRoot.x - firstRoot.x) * amount,
      y: firstRoot.y + (secondRoot.y - firstRoot.y) * amount,
      z: firstRoot.z + (secondRoot.z - firstRoot.z) * amount,
    };
    const translation = {
      x: blendedRoot.x - first.origin.x,
      y: blendedRoot.y - first.origin.y,
      z: blendedRoot.z - first.origin.z,
    };
    this.applyRootMotionSample({ translation, origin: first.origin, pose });
  }

  reset(): void {
    this.previousSmoothedPose = null;
    this.root.position.copy(this.originalPosition);
    this.root.quaternion.copy(this.originalQuaternion);
    this.root.scale.copy(this.originalScale);
    for (const binding of this.boundBones) binding.bone.quaternion.copy(binding.restQuaternion);
    this.root.updateMatrixWorld(true);
  }
}
