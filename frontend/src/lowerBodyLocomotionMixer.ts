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
  private seekCacheKey = "";
  private seekSteps = 0;
  private readonly seekStepMs = 50;
  private seekPhases = new Map<string, number>();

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

  /**
   * Evaluate an absolute timeline time without depending on the previous frame.
   * Clip phase is integrated in cached 50ms steps, so sequential rendering is
   * cheap while backward or out-of-order frame requests remain deterministic.
   */
  seek(
    timeMs: number,
    resolveAt: (timeMs: number) => ResolvedLocomotion,
    cacheKey: string,
  ): void {
    if (this.disposed) return;
    if (!Number.isFinite(timeMs) || timeMs < 0) throw new Error("Locomotion seek time must be non-negative and finite.");
    if (cacheKey !== this.seekCacheKey) {
      this.seekCacheKey = cacheKey;
      this.seekSteps = 0;
      this.seekPhases.clear();
    }

    const targetSteps = Math.floor(timeMs / this.seekStepMs);
    while (this.seekSteps < targetSteps) {
      const sample = resolveAt(this.seekSteps * this.seekStepMs + this.seekStepMs / 2);
      this.accumulateSeekPhases(sample, this.seekStepMs / 1000);
      this.seekSteps += 1;
    }
    const phases = new Map(this.seekPhases);
    const remainderMs = timeMs - targetSteps * this.seekStepMs;
    if (remainderMs > 0) {
      this.accumulateSeekPhases(resolveAt(targetSteps * this.seekStepMs + remainderMs / 2), remainderMs / 1000, phases);
    }

    const current = resolveAt(timeMs);
    const weights = this.clipWeights(current);
    this.mixer.stopAllAction();
    for (const [id, action] of this.actions) {
      const weight = weights.get(id) || 0;
      action.reset();
      if (weight <= 0) { action.enabled = false; continue; }
      action.enabled = true;
      action.setEffectiveWeight(weight);
      action.setEffectiveTimeScale(0);
      action.play();
      const duration = action.getClip().duration;
      action.time = duration > 0 ? (phases.get(id) || 0) % duration : 0;
    }
    this.mixer.update(0);
  }

  private clipWeights(locomotion: ResolvedLocomotion): Map<string, number> {
    const weights = new Map<string, number>();
    const fromId = locomotion.animationClipIds.from;
    const toId = locomotion.animationClipIds.to;
    if (fromId) weights.set(fromId, (weights.get(fromId) || 0) + (1 - locomotion.blend));
    if (toId) weights.set(toId, (weights.get(toId) || 0) + locomotion.blend);
    return weights;
  }

  private accumulateSeekPhases(
    locomotion: ResolvedLocomotion,
    deltaSeconds: number,
    target = this.seekPhases,
  ): void {
    const weights = this.clipWeights(locomotion);
    const rate = locomotion.playbackRate * locomotion.strideScale * deltaSeconds;
    for (const [id, weight] of weights) {
      if (weight > 0) target.set(id, (target.get(id) || 0) + rate * weight);
    }
  }

  reset(): void {
    if (this.disposed) return;
    this.mixer.stopAllAction();
    for (const action of this.actions.values()) action.reset();
    this.seekCacheKey = ""; this.seekSteps = 0; this.seekPhases.clear();
  }

  dispose(): void {
    if (this.disposed) return;
    this.reset();
    this.mixer.uncacheRoot(this.mixer.getRoot());
    this.actions.clear();
    this.disposed = true;
  }
}
