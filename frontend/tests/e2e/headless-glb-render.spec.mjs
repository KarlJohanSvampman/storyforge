import { test, expect } from "@playwright/test";
import { Buffer } from "node:buffer";
import { createHumanoidLocomotionGlb } from "../fixtures/humanoidLocomotionGlb.mjs";

const locomotionPlan = {
  schema: "storyforge.locomotion-plan",
  version: 1,
  path: {
    id: "browser-render-path",
    name: "Browser render path",
    coordinateSpace: "environment-local-meters",
    points: [{ x: 0, z: 0 }, { x: 1.5, z: 0 }],
  },
  profiles: [{
    id: "walk",
    name: "Walk",
    gait: "walk",
    animationClipId: "fixture-asset:animation:0",
    animationClipIdsByMember: { "cast-member-a": "fixture-asset:animation:0" },
    travelSpeedMps: 1,
    playbackRate: 1,
    strideScale: 1,
    style: "natural",
  }],
  initialProfileId: "walk",
  events: [],
};

test("headless renderer loads an imported humanoid GLB and composites animated frames", async ({ page }) => {
  await page.goto("/headless-render.html");
  await page.waitForFunction(() => Boolean(window.storyForgeRenderer));

  const glbBase64 = Buffer.from(createHumanoidLocomotionGlb()).toString("base64");
  const renderUrl = `data:model/gltf-binary;base64,${glbBase64}`;

  const result = await page.evaluate(async ({ renderUrl, locomotionPlan }) => {
    const renderer = window.storyForgeRenderer;
    if (!renderer) throw new Error("Headless renderer API was not installed.");

    try {
      const initialized = await renderer.initialize({
        renderer: "storyforge-headless-3d-v1",
        width: 640,
        height: 360,
        fps: 12,
        clips: [{
          scene_title: "Imported GLB locomotion",
          in_ms: 0,
          duration_ms: 1000,
          camera_snapshot: { preset: "wide", target: [0, 1, 0] },
          cast_members: [{
            id: "cast-member-a",
            character_id: "fixture-character",
            character_name: "GLB Test Character",
          }],
          production_assets: [{
            asset_id: "fixture-asset",
            target_type: "character",
            target_id: "fixture-character",
            version: 1,
            sha256: "fixture-sha",
            file_format: "glb",
            render_url: renderUrl,
            transform: { position: [0, 0, 0], rotation: [0, 0, 0], scale: [2.5, 2.5, 2.5] },
          }],
          locomotion_plan_snapshot: locomotionPlan,
          events: [],
        }],
      });

      if (initialized.frame_count !== 12) {
        throw new Error(`Expected 12 frames, received ${initialized.frame_count}.`);
      }

      renderer.renderFrame(0);
      const canvas = document.querySelector("#frame");
      if (!(canvas instanceof HTMLCanvasElement)) throw new Error("Compositor canvas is missing.");
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Compositor 2D context is unavailable.");
      const first = context.getImageData(0, 0, canvas.width, canvas.height).data;

      renderer.renderFrame(6);
      const second = context.getImageData(0, 0, canvas.width, canvas.height).data;
      let changedPixels = 0;
      const colors = new Set();
      for (let offset = 0; offset < second.length; offset += 4) {
        if (first[offset] !== second[offset] ||
            first[offset + 1] !== second[offset + 1] ||
            first[offset + 2] !== second[offset + 2]) changedPixels += 1;
        if (colors.size < 256) colors.add(`${second[offset]},${second[offset + 1]},${second[offset + 2]}`);
      }

      return {
        width: canvas.width,
        height: canvas.height,
        changedPixels,
        distinctColors: colors.size,
      };
    } finally {
      renderer.dispose();
    }
  }, { renderUrl, locomotionPlan });

  expect(result.width).toBe(640);
  expect(result.height).toBe(360);
  expect(result.distinctColors).toBeGreaterThan(8);
  expect(result.changedPixels).toBeGreaterThan(0);
});
