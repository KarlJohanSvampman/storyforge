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


test("contributors can discuss an idea and accept an alternative suggestion", async ({ page }) => {
  await page.unroute("**/api/**");

  const project = {
    id: "discussion-project", title: "Shared Ground", description: "A collaboration test.",
    logline: "Two perspectives meet.", genre: "Drama", format: "movie",
    category: "fiction", visibility: "private", current_phase: "development",
    owner_user_id: "e2e-user", created_at: "2026-12-21T00:00:00Z",
    updated_at: "2026-12-21T00:00:00Z", member_count: 1,
  };
  const membership = {
    id: "owner-membership", user_id: "e2e-user", display_name: "Browser Tester",
    email: "browser-tester@storyforge.local", invited_email: null,
    role: "owner", status: "active", created_at: project.created_at,
  };
  let contribution = null;
  let revision = null;
  const comments = [];
  let suggestion = null;
  const contributionDetail = () => ({
    ...contribution, current_revision_number: 1, current_revision_id: revision.id,
    current_body: revision.body, revisions: [{ ...revision }],
  });

  await page.route("**/api/**", async route => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const pathname = url.pathname;
    const json = (body, status = 200) => route.fulfill({ status, json: body });

    if (pathname === "/api/health") return json({ status: "ok", service: "storyforge-api", version: "e2e" });
    if (pathname === "/api/me") return json({ id: "e2e-user", display_name: "Browser Tester", email: "browser-tester@storyforge.local" });
    if (pathname === "/api/projects" && method === "GET") return json([project]);
    if (pathname === "/api/projects/discussion-project" && method === "GET") return json({ ...project, members: [membership] });
    if (pathname === "/api/projects/discussion-project/contributions" && method === "GET") return json(contribution ? [{ ...contributionDetail() }] : []);
    if (pathname === "/api/projects/discussion-project/contributions" && method === "POST") {
      const body = route.request().postDataJSON();
      contribution = {
        id: "contribution-1", project_id: project.id, author_user_id: "e2e-user",
        author_display_name: "Browser Tester", title: body.title, status: "active",
        created_at: project.created_at,
      };
      revision = {
        id: "revision-1", revision_number: 1, title: body.title, body: body.body,
        author_user_id: "e2e-user", author_display_name: "Browser Tester", created_at: project.created_at,
      };
      return json({ ...contributionDetail() }, 201);
    }
    if (pathname === "/api/projects/discussion-project/contributions/contribution-1" && method === "GET") return json(contributionDetail());
    if (pathname === "/api/projects/discussion-project/contributions/contribution-1/comments" && method === "GET") return json(comments);
    if (pathname === "/api/projects/discussion-project/contributions/contribution-1/comments" && method === "POST") {
      const body = route.request().postDataJSON();
      const created = {
        id: "comment-1", contribution_id: "contribution-1", revision_id: body.revision_id,
        parent_comment_id: null, author_user_id: "e2e-user", author_display_name: "Browser Tester",
        body: body.body, created_at: "2026-12-21T00:01:00Z",
      };
      comments.push(created);
      return json(created, 201);
    }
    if (pathname === "/api/projects/discussion-project/contributions/contribution-1/suggestions" && method === "GET") return json(suggestion ? [suggestion] : []);
    if (pathname === "/api/projects/discussion-project/contributions/contribution-1/suggestions" && method === "POST") {
      const body = route.request().postDataJSON();
      suggestion = {
        id: "suggestion-1", contribution_id: "contribution-1", target_revision_id: body.target_revision_id,
        author_user_id: "e2e-user", author_display_name: "Browser Tester", title: body.title,
        rationale: body.rationale, proposed_text: body.proposed_text, status: "pending",
        created_at: "2026-12-21T00:02:00Z", updated_at: "2026-12-21T00:02:00Z", decisions: [],
      };
      return json(suggestion, 201);
    }
    if (pathname === "/api/projects/discussion-project/contributions/contribution-1/suggestions/suggestion-1/decision" && method === "POST") {
      const body = route.request().postDataJSON();
      suggestion = {
        ...suggestion, status: body.status, updated_at: "2026-12-21T00:03:00Z",
        decisions: [{
          id: "decision-1", actor_user_id: "e2e-user", actor_display_name: "Browser Tester",
          previous_status: "pending", new_status: body.status, note: body.note,
          created_at: "2026-12-21T00:03:00Z",
        }],
      };
      return json(suggestion);
    }
    if (pathname === "/api/projects/discussion-project/draft") return json(null);
    if (pathname === "/api/projects/discussion-project/approval") return json({
      project_id: project.id, current_phase: "development",
      rule: { mode: "owner_only", configured: true, updated_by_user_id: "e2e-user", updated_at: project.created_at },
      versions: [], phase_history: [],
    });
    if (pathname === "/api/projects/discussion-project/storyboard") return json(null);
    return json({ detail: `Unexpected API request: ${method} ${pathname}` }, 404);
  });

  await page.goto("/");
  await page.getByRole("button", { name: /My projects/ }).click();
  await page.getByRole("button", { name: "Shared Ground" }).click();
  await page.getByLabel("Contribution title").fill("The meeting");
  await page.getByLabel("Your contribution").fill("They meet at the station.");
  await page.getByRole("button", { name: "Submit contribution" }).click();

  await page.getByRole("button", { name: /The meeting/ }).click();
  await page.getByPlaceholder("Add a comment…").fill("Could we make the location more specific?");
  await page.getByRole("button", { name: "Comment" }).click();
  await expect(page.getByText("Could we make the location more specific?")).toBeVisible();

  await page.getByPlaceholder("Suggestion title").fill("Move the meeting to the old ferry terminal");
  await page.getByPlaceholder("Why would this improve the contribution? (optional)").fill("The setting gives the scene a stronger visual identity.");
  await page.getByPlaceholder("Your proposed alternative…").fill("They meet at the abandoned ferry terminal during a storm.");
  await page.getByRole("button", { name: "Submit suggestion" }).click();
  await expect(page.getByText("Move the meeting to the old ferry terminal")).toBeVisible();

  await page.getByRole("button", { name: "Accept" }).click();
  await expect(page.locator(".suggestion-item")).toContainText("accepted");
  await expect(page.locator(".suggestion-item")).toContainText("Browser Tester: accepted");
});
