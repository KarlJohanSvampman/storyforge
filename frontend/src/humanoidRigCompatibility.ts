import * as THREE from "three";
import { detectHumanoidRigProfile, type HumanoidRigDetection } from "./humanoidRigProfiles";
import type { HumanoidBoneBinding, HumanoidRigProfile } from "./humanoidRetargeter";

export type HumanoidRigCompatibility = {
  status: "ready" | "partial" | "unsupported";
  boneCount: number;
  skinnedMeshCount: number;
  mappedSegments: string[];
  missingSegments: string[];
  unusableSegments: string[];
  duplicateSegments: string[];
  bodyRetargetingReady: boolean;
  locomotionReady: boolean;
  warnings: string[];
  detection: HumanoidRigDetection;
};

const BODY_SEGMENTS = [
  "spine", "chest", "neck", "head",
  "leftClavicle", "rightClavicle",
  "leftUpperArm", "leftForearm", "rightUpperArm", "rightForearm",
  "leftThigh", "leftShin", "rightThigh", "rightShin",
];

const LOCOMOTION_SEGMENTS = ["leftThigh", "leftShin", "rightThigh", "rightShin"];

const SEGMENT_BY_BINDING: Record<string, string> = {
  "pelvis:spine": "spine",
  "spine:chest": "chest",
  "chest:neck": "neck",
  "neck:head": "head",
  "chest:left_shoulder": "leftClavicle",
  "chest:right_shoulder": "rightClavicle",
  "left_shoulder:left_elbow": "leftUpperArm",
  "left_elbow:left_wrist": "leftForearm",
  "right_shoulder:right_elbow": "rightUpperArm",
  "right_elbow:right_wrist": "rightForearm",
  "left_hip:left_knee": "leftThigh",
  "left_knee:left_ankle": "leftShin",
  "right_hip:right_knee": "rightThigh",
  "right_knee:right_ankle": "rightShin",
};

function segmentForBinding(binding: HumanoidBoneBinding): string {
  return SEGMENT_BY_BINDING[`${binding.start}:${binding.end}`] || `${binding.start} → ${binding.end}`;
}

/**
 * Inspects an imported Three.js character before it is used for capture
 * retargeting or locomotion. Pass the effective profile used by the
 * retargeter so custom mappings are assessed rather than auto-detection alone.
 */
export function inspectHumanoidRigCompatibility(
  root: THREE.Object3D,
  profileOverride?: HumanoidRigProfile | null,
): HumanoidRigCompatibility {
  root.updateMatrixWorld(true);
  const bones: THREE.Bone[] = [];
  let skinnedMeshCount = 0;
  root.traverse(object => {
    if (object instanceof THREE.Bone) bones.push(object);
    if (object instanceof THREE.SkinnedMesh) skinnedMeshCount += 1;
  });

  const detection = detectHumanoidRigProfile(root);
  const profile = profileOverride || detection.profile;
  const usable = new Set<string>();
  const unusableSegments: string[] = [];
  const duplicateSegments: string[] = [];
  const bindingsByBone = new Map<string, HumanoidBoneBinding[]>();
  for (const binding of profile.bindings) {
    const matches = bindingsByBone.get(binding.bone) || [];
    matches.push(binding);
    bindingsByBone.set(binding.bone, matches);
  }
  for (const binding of profile.bindings) {
    const segment = segmentForBinding(binding);
    if ((bindingsByBone.get(binding.bone)?.length || 0) > 1) {
      duplicateSegments.push(segment);
      continue;
    }
    const object = root.getObjectByName(binding.bone);
    const bone = object instanceof THREE.Bone ? object : null;
    const child = bone?.children.find(candidate => candidate instanceof THREE.Bone) as THREE.Bone | undefined;
    if (!bone || !child) {
      unusableSegments.push(segment);
      continue;
    }
    const start = new THREE.Vector3();
    const end = new THREE.Vector3();
    bone.getWorldPosition(start);
    child.getWorldPosition(end);
    if (start.distanceToSquared(end) < 1e-10) {
      unusableSegments.push(segment);
      continue;
    }
    usable.add(segment);
  }

  const missingSegments = BODY_SEGMENTS.filter(segment => !usable.has(segment));
  const bodyRetargetingReady = BODY_SEGMENTS.every(segment => usable.has(segment));
  const locomotionReady = LOCOMOTION_SEGMENTS.every(segment => usable.has(segment));
  const warnings: string[] = [];
  if (!bones.length) warnings.push("No humanoid skeleton bones were found.");
  if (!skinnedMeshCount) warnings.push("No skinned mesh was found; bone motion cannot deform a character mesh.");
  if (!bodyRetargetingReady) warnings.push("Full-body capture retargeting is incomplete; map the missing body segments.");
  if (!locomotionReady) warnings.push("Bilateral thigh and shin bindings are required for lower-body locomotion.");
  if (unusableSegments.length) warnings.push("Some mapped bones are missing or have no usable child-bone direction.");
  if (duplicateSegments.length) warnings.push("A bone is assigned to multiple body segments; give each segment a distinct bone.");
  const status = !bones.length || !usable.size
    ? "unsupported"
    : bodyRetargetingReady && locomotionReady && skinnedMeshCount > 0 && !unusableSegments.length && !duplicateSegments.length
      ? "ready"
      : "partial";

  return {
    status,
    boneCount: bones.length,
    skinnedMeshCount,
    mappedSegments: [...usable].sort(),
    missingSegments: [...new Set(missingSegments)].sort(),
    unusableSegments: [...new Set(unusableSegments)].sort(),
    duplicateSegments: [...new Set(duplicateSegments)].sort(),
    bodyRetargetingReady,
    locomotionReady,
    warnings,
    detection,
  };
}

/**
 * Builds the segment lists and coverage shown by the live preview from the
 * effective profile's compatibility report, never from auto-detection.
 */
export function summarizeHumanoidRigCompatibility(compatibility: HumanoidRigCompatibility): {
  matchedSegments: string[];
  missingSegments: string[];
  coverage: string;
} {
  const matchedSegments = compatibility.mappedSegments;
  const missingSegments = compatibility.missingSegments;
  return {
    matchedSegments,
    missingSegments,
    coverage: `${matchedSegments.length}/${matchedSegments.length + missingSegments.length}`,
  };
}

export function isRigBoneAssignedElsewhere(
  bindings: HumanoidBoneBinding[],
  start: HumanoidBoneBinding["start"],
  end: HumanoidBoneBinding["end"],
  bone: string,
): boolean {
  return bindings.some(binding =>
    binding.bone === bone && (binding.start !== start || binding.end !== end)
  );
}

export type RigSegmentMappingState = "usable" | "unmapped" | "unusable" | "duplicate";

export function getRigSegmentMappingState(
  segmentKey: string,
  selectedBone: string,
  missingSegments: string[],
  unusableSegments: string[],
  duplicateSegments: string[] = [],
): RigSegmentMappingState {
  if (duplicateSegments.includes(segmentKey)) return "duplicate";
  if (unusableSegments.includes(segmentKey)) return "unusable";
  if (missingSegments.includes(segmentKey) || !selectedBone) return "unmapped";
  return "usable";
}

