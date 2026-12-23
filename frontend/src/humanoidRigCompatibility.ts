import * as THREE from "three";
import { detectHumanoidRigProfile, type HumanoidRigDetection } from "./humanoidRigProfiles";

export type HumanoidRigCompatibility = {
  status: "ready" | "partial" | "unsupported";
  boneCount: number;
  skinnedMeshCount: number;
  mappedSegments: string[];
  missingSegments: string[];
  unusableSegments: string[];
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

/**
 * Inspects an imported Three.js character before it is used for capture
 * retargeting or locomotion. A name match alone is not enough: each mapped
 * bone must have a non-zero child-bone direction, as required by the
 * HumanoidRetargeter, and the rig must contain a skinned mesh to deform.
 */
export function inspectHumanoidRigCompatibility(root: THREE.Object3D): HumanoidRigCompatibility {
  root.updateMatrixWorld(true);
  const bones: THREE.Bone[] = [];
  let skinnedMeshCount = 0;
  root.traverse(object => {
    if (object instanceof THREE.Bone) bones.push(object);
    if (object instanceof THREE.SkinnedMesh) skinnedMeshCount += 1;
  });

  const detection = detectHumanoidRigProfile(root);
  const usable = new Set<string>();
  const unusableSegments: string[] = [];
  for (const binding of detection.profile.bindings) {
    const bone = root.getObjectByName(binding.bone);
    const child = bone?.children.find(candidate => candidate instanceof THREE.Bone) as THREE.Bone | undefined;
    if (!bone || !child) {
      unusableSegments.push(detection.matchedSegments.find(segment =>
        detection.profile.bindings.some(candidate => candidate.bone === binding.bone && candidate.start === binding.start && candidate.end === binding.end)
      ) || binding.bone);
      continue;
    }
    const start = new THREE.Vector3();
    const end = new THREE.Vector3();
    bone.getWorldPosition(start);
    child.getWorldPosition(end);
    if (start.distanceToSquared(end) < 1e-10) {
      unusableSegments.push(binding.bone);
      continue;
    }
    const segment = detection.matchedSegments.find(name =>
      detection.profile.bindings.some(candidate => candidate.bone === binding.bone && candidate.start === binding.start && candidate.end === binding.end)
    );
    if (segment) usable.add(segment);
  }

  const missingSegments = detection.missingSegments.filter(segment => !usable.has(segment));
  const bodyRetargetingReady = BODY_SEGMENTS.every(segment => usable.has(segment));
  const locomotionReady = LOCOMOTION_SEGMENTS.every(segment => usable.has(segment));
  const warnings: string[] = [];
  if (!bones.length) warnings.push("No humanoid skeleton bones were found.");
  if (!skinnedMeshCount) warnings.push("No skinned mesh was found; bone motion cannot deform a character mesh.");
  if (!bodyRetargetingReady) warnings.push("Full-body capture retargeting is incomplete; map the missing body segments.");
  if (!locomotionReady) warnings.push("Bilateral thigh and shin bindings are required for lower-body locomotion.");
  if (unusableSegments.length) warnings.push("Some detected bones have no usable child-bone direction.");
  const status = !bones.length || !usable.size
    ? "unsupported"
    : bodyRetargetingReady && locomotionReady && skinnedMeshCount > 0 && !unusableSegments.length
      ? "ready"
      : "partial";

  return {
    status,
    boneCount: bones.length,
    skinnedMeshCount,
    mappedSegments: [...usable].sort(),
    missingSegments: [...new Set(missingSegments)].sort(),
    unusableSegments: [...new Set(unusableSegments)].sort(),
    bodyRetargetingReady,
    locomotionReady,
    warnings,
    detection,
  };
}
