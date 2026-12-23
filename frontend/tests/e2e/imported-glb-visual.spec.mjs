import { test, expect } from "@playwright/test";
import { Buffer } from "node:buffer";
import { createHumanoidLocomotionGlb } from "../fixtures/humanoidLocomotionGlb.mjs";

const locomotionPlan = {
  schema: "storyforge.locomotion-plan",
  version: 1,
  path: {
    id: "visual-validation-path",
    name: "Visual validation path",
    coordinateSpace: "environment-local-meters",
    points: [{ x: 0, z: 0 }, { x: 1.5, z: 0 }],
  },
  profiles: [{
    id: "walk",
    name: "Walk",
    gait: "walk",
    animationClipId: "visual-fixture:animation:0",
    animationClipIdsByMember: { "visual-cast-member": "visual-fixture:animation:0" },
    travelSpeedMps: 1,
    playbackRate: 1,
    strideScale: 1,
    style: "natural",
  }],
  initialProfileId: "walk",
  events: [],
};

test("imported GLB contributes visible pixels and its embedded walk animation changes the rendered frame", async ({ page }) => {
  await page.goto("/headless-render.html");
  await page.waitForFunction(() => Boolean(window.storyForgeRenderer));

  const renderUrl = `data:model/gltf-binary;base64,${Buffer.from(createHumanoidLocomotionGlb()).toString("base64")}`;

  const differences = await page.evaluate(async ({ renderUrl, locomotionPlan }) => {
    const renderer = window.storyForgeRenderer;
    if (!renderer) throw new Error("Headless renderer API was not installed.");

    const member = {
      id: "visual-cast-member",
      character_id: "visual-character",
      character_name: "Imported GLB",
    };
    const asset = {
      asset_id: "visual-fixture",
      target_type: "character",
      target_id: "visual-character",
      version: 1,
      sha256: "visual-fixture-sha",
      file_format: "glb",
      render_url: renderUrl,
      transform: { position: [0, 0, 0], rotation: [0, 0, 0], scale: [4, 4, 4] },
    };

    const manifest = (productionAssets, plan) => ({
      renderer: "storyforge-headless-3d-v1",
      width: 640,
      height: 360,
      fps: 12,
      clips: [{
        scene_title: "Imported GLB visual validation",
        in_ms: 0,
        duration_ms: 1000,
        camera_snapshot: { preset: "wide", target: [0, 1, 0] },
        cast_members: [member],
        production_assets: productionAssets,
        locomotion_plan_snapshot: plan,
        events: [],
      }],
    });

    const capture = async (productionAssets, plan) => {
      await renderer.initialize(manifest(productionAssets, plan));
      try {
        renderer.renderFrame(6);
        const canvas = document.querySelector("#frame");
        if (!(canvas instanceof HTMLCanvasElement)) throw new Error("Compositor canvas is missing.");
        const context = canvas.getContext("2d");
        if (!context) throw new Error("Compositor 2D context is unavailable.");
        return new Uint8ClampedArray(context.getImageData(0, 0, canvas.width, canvas.height).data);
      } finally {
        renderer.dispose();
      }
    };

    const proceduralFallback = await capture([], null);
    const importedStatic = await capture([asset], null);
    const importedAnimated = await capture([asset], locomotionPlan);

    const countChangedPixels = (left, right) => {
      let changed = 0;
      let totalChannelDelta = 0;
      for (let offset = 0; offset < left.length; offset += 4) {
        const delta = Math.abs(left[offset] - right[offset]) +
          Math.abs(left[offset + 1] - right[offset + 1]) +
          Math.abs(left[offset + 2] - right[offset + 2]);
        if (delta > 12) changed += 1;
        totalChannelDelta += delta;
      }
      return { changed, totalChannelDelta };
    };

    return {
      importedVsFallback: countChangedPixels(proceduralFallback, importedStatic),
      animatedVsStatic: countChangedPixels(importedStatic, importedAnimated),
    };
  }, { renderUrl, locomotionPlan });

  expect(differences.importedVsFallback.changed).toBeGreaterThan(20);
  expect(differences.importedVsFallback.totalChannelDelta).toBeGreaterThan(1000);
  expect(differences.animatedVsStatic.changed).toBeGreaterThan(5);
  expect(differences.animatedVsStatic.totalChannelDelta).toBeGreaterThan(100);
});
