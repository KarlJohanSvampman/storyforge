import { test, expect } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("**/api/**", async route => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname === "/api/health") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ status: "ok", service: "storyforge-api", version: "e2e" }),
      });
      return;
    }
    if (pathname === "/api/me") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "e2e-user",
          display_name: "Browser Tester",
          email: "browser-tester@storyforge.local",
        }),
      });
      return;
    }
    if (pathname === "/api/projects") {
      await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
      return;
    }
    await route.fulfill({
      status: 404,
      contentType: "application/json",
      body: JSON.stringify({ detail: `Unexpected API request: ${pathname}` }),
    });
  });
  await page.goto("/");
});

test("workspace loads and contextual tours can be completed and replayed", async ({ page }) => {
  await expect(page.getByRole("heading", { name: /Every great story/ })).toBeVisible();
  await expect(page.locator('[data-tour="workspace-nav"]')).toBeVisible();
  await expect(page.getByText("New to StoryForge?")).toBeVisible();

  await page.getByRole("button", { name: /Take the tour/ }).click();
  const tour = page.getByRole("dialog", { name: "Your workspace" });
  await expect(tour).toBeVisible();
  await expect(tour).toContainText("1 of 3");

  await tour.getByRole("button", { name: /Next/ }).click();
  await expect(page.getByRole("dialog", { name: "Start a project" })).toContainText("2 of 3");

  await page.getByRole("dialog").getByRole("button", { name: /Next/ }).click();
  await expect(page.getByRole("dialog", { name: "The creative journey" })).toContainText("3 of 3");

  await page.getByRole("dialog").getByRole("button", { name: /Finish/ }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await page.getByRole("button", { name: /^Help$/ }).click();
  await expect(page.getByRole("dialog", { name: "Your workspace" })).toBeVisible();
});

test("project navigation opens the new-project form", async ({ page }) => {
  await page.getByRole("button", { name: /My projects/ }).click();
  await expect(page.getByRole("heading", { name: /My projects/ })).toBeVisible();
  await expect(page.locator('[data-tour="projects-content"]')).toBeVisible();

  await page.getByRole("button", { name: "New project" }).click();
  await expect(page.getByRole("heading", { name: "Start with an idea." })).toBeVisible();
  await expect(page.getByLabel("Project title")).toBeVisible();
  await expect(page.getByLabel("Production format")).toBeVisible();
  await expect(page.getByLabel("Content category")).toBeVisible();
});
