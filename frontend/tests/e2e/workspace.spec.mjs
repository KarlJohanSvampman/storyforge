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


test("a new project can be created and opened in its Story workspace", async ({ page }) => {
  await page.unroute("**/api/**");

  const project = {
    id: "created-project",
    title: "A Test Story",
    description: "A browser-tested project.",
    logline: "A story created through the workspace.",
    genre: "Drama",
    format: "movie",
    category: "fiction",
    visibility: "private",
    current_phase: "development",
    owner_user_id: "e2e-user",
    created_at: "2026-12-20T12:00:00Z",
    updated_at: "2026-12-20T12:00:00Z",
    member_count: 1,
  };

  await page.route("**/api/**", async route => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const pathname = url.pathname;

    if (pathname === "/api/health") {
      await route.fulfill({ json: { status: "ok", service: "storyforge-api", version: "e2e" } });
    } else if (pathname === "/api/me") {
      await route.fulfill({ json: { id: "e2e-user", display_name: "Browser Tester", email: "browser-tester@storyforge.local" } });
    } else if (pathname === "/api/projects" && method === "POST") {
      await route.fulfill({ status: 201, json: project });
    } else if (pathname === "/api/projects" && method === "GET") {
      await route.fulfill({ json: [project] });
    } else if (pathname === "/api/projects/created-project" && method === "GET") {
      await route.fulfill({ json: { ...project, members: [{
        id: "owner-membership", user_id: "e2e-user", display_name: "Browser Tester",
        email: "browser-tester@storyforge.local", invited_email: null,
        role: "owner", status: "active", created_at: project.created_at,
      }] } });
    } else if (pathname === "/api/projects/created-project/contributions") {
      await route.fulfill({ json: [] });
    } else if (pathname === "/api/projects/created-project/draft") {
      await route.fulfill({ json: null });
    } else if (pathname === "/api/projects/created-project/approval") {
      await route.fulfill({ json: {
        project_id: project.id, current_phase: "development",
        rule: { mode: "owner_only", configured: true, updated_by_user_id: "e2e-user", updated_at: project.created_at },
        versions: [], phase_history: [],
      } });
    } else if (pathname === "/api/projects/created-project/storyboard") {
      await route.fulfill({ json: null });
    } else {
      await route.fulfill({ status: 404, json: { detail: `Unexpected API request: ${method} ${pathname}` } });
    }
  });

  await page.goto("/");
  await page.getByRole("button", { name: /My projects/ }).click();
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Project title").fill(project.title);
  await page.getByLabel("Logline").fill(project.logline);
  await page.getByLabel("Genre / subject").fill(project.genre);
  await page.getByRole("button", { name: "Create project" }).click();

  await expect(page.locator('[data-tour="story-workspace"]')).toBeVisible();
  await expect(page.getByRole("heading", { name: /Share a story contribution/ })).toBeVisible();
  await expect(page.getByText(project.title, { exact: true })).toBeVisible();
});


test("a contributor can submit an idea and preserve revisions in the Story workspace", async ({ page }) => {
  await page.unroute("**/api/**");

  const project = {
    id: "story-project", title: "The Long Road", description: "A test project.",
    logline: "A journey through change.", genre: "Drama", format: "movie",
    category: "fiction", visibility: "private", current_phase: "development",
    owner_user_id: "e2e-user", created_at: "2026-12-21T00:00:00Z",
    updated_at: "2026-12-21T00:00:00Z", member_count: 1,
  };
  const membership = {
    id: "owner-membership", user_id: "e2e-user", display_name: "Browser Tester",
    email: "browser-tester@storyforge.local", invited_email: null,
    role: "owner", status: "active", created_at: project.created_at,
  };
  const revisions = [];
  let contribution = null;

  const contributionSnapshot = () => ({
    ...contribution,
    current_revision_number: revisions.length,
    current_revision_id: revisions.at(-1).id,
    current_body: revisions.at(-1).body,
    updated_at: revisions.at(-1).created_at,
  });
  const detailSnapshot = () => ({
    ...contributionSnapshot(),
    revisions: revisions.map(item => ({ ...item })),
  });

  await page.route("**/api/**", async route => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const pathname = url.pathname;
    const json = (body, status = 200) => route.fulfill({ status, json: body });

    if (pathname === "/api/health") return json({ status: "ok", service: "storyforge-api", version: "e2e" });
    if (pathname === "/api/me") return json({ id: "e2e-user", display_name: "Browser Tester", email: "browser-tester@storyforge.local" });
    if (pathname === "/api/projects" && method === "GET") return json([project]);
    if (pathname === "/api/projects/story-project" && method === "GET") return json({ ...project, members: [membership] });
    if (pathname === "/api/projects/story-project/contributions" && method === "GET") {
      return json(contribution ? [contributionSnapshot()] : []);
    }
    if (pathname === "/api/projects/story-project/contributions" && method === "POST") {
      const body = route.request().postDataJSON();
      contribution = {
        id: "contribution-1", project_id: project.id, author_user_id: "e2e-user",
        author_display_name: "Browser Tester", title: body.title, status: "active",
        created_at: project.created_at,
      };
      revisions.push({
        id: "revision-1", revision_number: 1, title: body.title, body: body.body,
        author_user_id: "e2e-user", author_display_name: "Browser Tester",
        created_at: project.created_at,
      });
      return json(contributionSnapshot(), 201);
    }
    if (pathname === "/api/projects/story-project/contributions/contribution-1" && method === "GET") {
      return json(detailSnapshot());
    }
    if (pathname === "/api/projects/story-project/contributions/contribution-1" && method === "PATCH") {
      const body = route.request().postDataJSON();
      revisions.push({
        id: `revision-${revisions.length + 1}`, revision_number: revisions.length + 1,
        title: body.title, body: body.body, author_user_id: "e2e-user",
        author_display_name: "Browser Tester", created_at: "2026-12-21T00:05:00Z",
      });
      contribution.title = body.title;
      return json(contributionSnapshot());
    }
    if (pathname === "/api/projects/story-project/draft") return json(null);
    if (pathname === "/api/projects/story-project/approval") return json({
      project_id: project.id, current_phase: "development",
      rule: { mode: "owner_only", configured: true, updated_by_user_id: "e2e-user", updated_at: project.created_at },
      versions: [], phase_history: [],
    });
    if (pathname === "/api/projects/story-project/storyboard") return json(null);
    if (pathname === "/api/projects/story-project/contributions/contribution-1/comments") return json([]);
    if (pathname === "/api/projects/story-project/contributions/contribution-1/suggestions") return json([]);
    return json({ detail: `Unexpected API request: ${method} ${pathname}` }, 404);
  });

  await page.goto("/");
  await page.getByRole("button", { name: /My projects/ }).click();
  await page.getByRole("button", { name: "The Long Road" }).click();

  await page.getByLabel("Contribution title").fill("A difficult homecoming");
  await page.getByLabel("Your contribution").fill("The protagonist returns to a town that no longer recognizes them.");
  await page.getByRole("button", { name: "Submit contribution" }).click();

  const contributionCard = page.getByRole("button", { name: /A difficult homecoming/ });
  await expect(contributionCard).toBeVisible();
  await contributionCard.click();
  await expect(page.getByText("The protagonist returns to a town that no longer recognizes them.")).toBeVisible();

  await page.getByRole("button", { name: /Create a revision/ }).click();
  await page.getByLabel("Contribution title").fill("A difficult homecoming — revised");
  await page.getByLabel("Your contribution").fill("The protagonist returns, but their childhood home has been replaced by a railway station.");
  await page.getByRole("button", { name: "Save new revision" }).click();

  await expect(page.getByText("Revision 1 · A difficult homecoming")).toBeVisible();
  await expect(page.getByText("Revision 2 · A difficult homecoming — revised")).toBeVisible();
  await expect(page.getByText("The protagonist returns, but their childhood home has been replaced by a railway station.")).toBeVisible();
});
