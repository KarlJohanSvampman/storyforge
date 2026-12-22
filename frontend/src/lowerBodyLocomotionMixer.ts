import * as THREE from "three";
import type { ImportedLocomotionClip } from "./locomotionClipLibrary";
import type { ResolvedLocomotion } from "./locomotion";

/**
 * Plays imported lower-body clips on one character clone. The clip library
 * already strips non-locomotion tracks, so this mixer never writes torso,
 * arm, neck, head, or facial properties.
 */
export class LowerBodyLocomotionMixer {
  private readonly mixer: THREE.AnimationMixer;
  private readonly actions = new Map<string, THREE.AnimationAction>();
  private disposed = false;

  constructor(root: THREE.Object3D, clips: ImportedLocomotionClip[]) {
    this.mixer = new THREE.AnimationMixer(root);
    for (const imported of clips) {
      if (imported.status !== "ready" || !imported.clip.tracks.length) continue;
      this.actions.set(imported.id, this.mixer.clipAction(imported.clip));
    }
  }

  get availableClipIds(): string[] {
    return [...this.actions.keys()];
  }

  /** Advance the character's lower-body layer using the resolved scene gait. */
  update(deltaSeconds: number, locomotion: ResolvedLocomotion): void {
    if (this.disposed) return;
    if (!Number.isFinite(deltaSeconds) || deltaSeconds < 0) {
      throw new Error("Locomotion mixer delta must be a non-negative finite number.");
    }

    const weights = new Map<string, number>();
    const fromId = locomotion.animationClipIds.from;
    const toId = locomotion.animationClipIds.to;
    if (fromId) weights.set(fromId, (weights.get(fromId) || 0) + (1 - locomotion.blend));
    if (toId) weights.set(toId, (weights.get(toId) || 0) + locomotion.blend);

    for (const [id, action] of this.actions) {
      const weight = weights.get(id) || 0;
      if (weight > 0) {
        if (!action.isRunning()) action.reset().play();
        action.enabled = true;
        action.setEffectiveWeight(weight);
        action.setEffectiveTimeScale(locomotion.playbackRate * locomotion.strideScale);
      } else {
        action.setEffectiveWeight(0);
        action.enabled = false;
      }
    }
    this.mixer.update(deltaSeconds);
  }

  reset(): void {
    if (this.disposed) return;
    this.mixer.stopAllAction();
    for (const action of this.actions.values()) action.reset();
  }

  dispose(): void {
    if (this.disposed) return;
    this.reset();
    this.mixer.uncacheRoot(this.mixer.getRoot());
    this.actions.clear();
    this.disposed = true;
  }
}
