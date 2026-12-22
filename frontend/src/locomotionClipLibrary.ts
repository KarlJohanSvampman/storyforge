import * as THREE from "three";
import type { HumanoidRigProfile } from "./humanoidRetargeter";
import { createLowerBodyAnimationClip } from "./lowerBodyLocomotion";

export type ImportedLocomotionClip = {
  id: string;
  sourceAssetId: string;
  sourceClipName: string;
  durationSeconds: number;
  clip: THREE.AnimationClip;
  includedTrackNames: string[];
  ignoredTrackNames: string[];
  status: "ready" | "no-lower-body-tracks";
};

export type LocomotionClipDiscovery = {
  clips: ImportedLocomotionClip[];
  ignoredSourceClips: Array<{ name: string; reason: string }>;
};

/**
 * Discovers locomotion-ready clips embedded in a GLB/GLTF character asset.
 * Clip IDs are deterministic for an asset version and source animation index.
 */
export function discoverLocomotionClips(
  sourceAssetId: string,
  animations: THREE.AnimationClip[],
  rigProfile: HumanoidRigProfile,
): LocomotionClipDiscovery {
  const clips: ImportedLocomotionClip[] = [];
  const ignoredSourceClips: LocomotionClipDiscovery["ignoredSourceClips"] = [];

  animations.forEach((source, index) => {
    if (!source.tracks.length || !Number.isFinite(source.duration) || source.duration <= 0) {
      ignoredSourceClips.push({ name: source.name || `Animation ${index + 1}`, reason: "Animation has no usable timed tracks." });
      return;
    }

    const filtered = createLowerBodyAnimationClip(source, rigProfile);
    if (!filtered.clip.tracks.length) {
      ignoredSourceClips.push({
        name: source.name || `Animation ${index + 1}`,
        reason: filtered.missingLowerBodyBindings.length
          ? "Character rig profile has no lower-body bindings."
          : "Animation contains no tracks for mapped lower-body bones.",
      });
      return;
    }

    clips.push({
      id: `${sourceAssetId}:animation:${index}`,
      sourceAssetId,
      sourceClipName: source.name || `Animation ${index + 1}`,
      durationSeconds: source.duration,
      clip: filtered.clip,
      includedTrackNames: filtered.includedTrackNames,
      ignoredTrackNames: filtered.ignoredTrackNames,
      status: "ready",
    });
  });

  return { clips, ignoredSourceClips };
}
