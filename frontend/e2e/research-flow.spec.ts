import { expect, test, type Page } from "@playwright/test";

const workspaceId = "e2e-workspace";
const sessionId = "e2e-session";
const sessionPath = `/workspaces/${workspaceId}/research/${sessionId}`;

type SessionOverrides = Record<string, unknown>;

function sessionPayload(overrides: SessionOverrides = {}) {
  return {
    research_session_id: sessionId,
    workspace_id: workspaceId,
    question: "How should AgentX research workspaces guide source-grounded research?",
    status: "coverage_plan_review",
    current_stage: "coverage_plan_review",
    source_scope_mode: "all_ready",
    allow_external_search: false,
    coverage_plan_id: "coverage-e2e",
    dag_plan_id: "dag-e2e",
    research_run_id: "run-e2e",
    report_version_id: "report-e2e",
    review: {
      deadline_at: new Date(Date.now() + 60_000).toISOString(),
      remaining_seconds: 60,
      auto_confirm: true,
    },
    coverage_plan: {
      items: [
        {
          coverage_item_id: "cov-e2e",
          title: "Source-grounded workflow",
          description: "Verify the guided flow stays tied to ready workspace sources.",
          priority: "required",
          category: "workflow",
        },
      ],
    },
    dag_plan: {
      tasks: [
        {
          task_id: "T1",
          title: "Inspect source coverage",
          description: "Collect evidence for the workflow claim.",
          expected_output: "Evidence-backed task summary",
          priority: "high",
          depends_on: [],
        },
      ],
    },
    research_run: { status: "running" },
    research_run_detail: {
      coverage_items: [
        { coverage_item_id: "cov-e2e", title: "Source-grounded workflow", status: "covered", evidence_count: 2 },
      ],
      task_items: [
        { task_id: "T1", status: "SUCCESS", coverage_ids: ["cov-e2e"] },
      ],
      events: [
        { event_id: "event-e2e", event_type: "task_completed", created_at: "2026-07-01T00:00:00Z" },
      ],
      artifacts: [{ artifact_id: "artifact-e2e", artifact_type: "dag_plan" }],
      evidence_summary: { total: 2 },
    },
    report: { status: "completed" },
    report_detail: {
      report_version: { status: "completed" },
      final_report: "# Final Report\n\nAgentX keeps research grounded in workspace sources.",
      citation_map: {
        citation_count: 1,
        citations: [{ marker: "[1]", citation_key: "1" }],
      },
      coverage_summary: { total: 1, covered: 1 },
      evidence_summary: { total: 2 },
      verification_runs: [
        { verification_run_id: "verifier-e2e", status: "completed", verifier_mode: "lite", finding_count: 0 },
      ],
      followup_contexts: [],
    },
    assistant: { conversation_id: "assistant-e2e" },
    events: [],
    errors: [],
    ...overrides,
  };
}

async function mockResearchFlow(page: Page, payload: Record<string, unknown>) {
  await page.route(`**/api/workspaces/${workspaceId}/research-sessions/active`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({ research_session_id: sessionId }),
    });
  });
  await page.route(`**/api/workspaces/${workspaceId}/research-sessions/${sessionId}`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify(payload),
    });
  });
  await page.route(`**/api/workspaces/${workspaceId}/research-sessions/${sessionId}/assistant/conversation`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({ conversation_id: "assistant-e2e", messages: [] }),
    });
  });
}

test("coverage review stays on the research session page", async ({ page }) => {
  await mockResearchFlow(page, sessionPayload());

  await page.goto(sessionPath);

  await expect(page).toHaveURL(new RegExp(`/workspaces/${workspaceId}/research/${sessionId}$`));
  await expect(page.getByRole("heading", { name: "Coverage Plan Review" })).toBeVisible();
  await expect(page.getByPlaceholder("Coverage item title")).toHaveValue("Source-grounded workflow");
  await expect(page.getByText("Auto-confirm in")).toBeVisible();
  await expect(page.getByText("Research Context")).toBeVisible();
});

test("coverage and DAG generating states stay in the research flow shell", async ({ page }) => {
  await mockResearchFlow(page, sessionPayload({
    status: "coverage_plan_generating",
    current_stage: "coverage_plan_generating",
  }));

  await page.goto(sessionPath);

  await expect(page).toHaveURL(new RegExp(`/workspaces/${workspaceId}/research/${sessionId}$`));
  await expect(page.getByRole("heading", { name: "Generating Coverage Plan..." })).toBeVisible();
  await expect(page.getByText("Research Context")).toBeVisible();

  await mockResearchFlow(page, sessionPayload({
    status: "dag_plan_generating",
    current_stage: "dag_plan_generating",
  }));
  await page.reload();

  await expect(page).toHaveURL(new RegExp(`/workspaces/${workspaceId}/research/${sessionId}$`));
  await expect(page.getByRole("heading", { name: "Generating DAG Plan..." })).toBeVisible();
  await expect(page.getByText("Research Context")).toBeVisible();
});

test("dag review renders editable tasks without leaving research flow", async ({ page }) => {
  await mockResearchFlow(page, sessionPayload({
    status: "dag_plan_review",
    current_stage: "dag_plan_review",
  }));

  await page.goto(sessionPath);

  await expect(page).toHaveURL(new RegExp(`/workspaces/${workspaceId}/research/${sessionId}$`));
  await expect(page.getByRole("heading", { name: "DAG Plan Review" })).toBeVisible();
  await expect(page.getByText("Auto-confirm in")).toBeVisible();
  await expect(page.getByText("Task Graph")).toBeVisible();
  await expect(page.getByPlaceholder("Task title")).toHaveValue("Inspect source coverage");
  await expect(page.getByRole("button", { name: "Confirm and Start Research" })).toBeVisible();
});

test("research running renders in the flow shell", async ({ page }) => {
  await mockResearchFlow(page, sessionPayload({
    status: "research_running",
    current_stage: "research_running",
  }));

  await page.goto(sessionPath);

  await expect(page.getByRole("heading", { name: "Research Running" })).toBeVisible();
  await expect(page.getByText("DAG Tasks")).toBeVisible();
  await expect(page.getByText("task_completed")).toBeVisible();
});

test("report processing renders citations and follow-up in the flow shell", async ({ page }) => {
  await mockResearchFlow(page, sessionPayload({
    status: "report_processing",
    current_stage: "report_processing",
  }));

  await page.goto(sessionPath);

  await expect(page).toHaveURL(new RegExp(`/workspaces/${workspaceId}/research/${sessionId}$`));
  await expect(page.getByRole("heading", { name: "Report Processing" })).toBeVisible();
  await expect(page.getByText("[1]")).toBeVisible();
  await expect(page.getByText("Report Follow-up")).toBeVisible();
});

test("assistant suggested coverage action requires an explicit click", async ({ page }) => {
  let coveragePatchBody: Record<string, unknown> | undefined;
  await mockResearchFlow(page, sessionPayload());
  await page.route(`**/api/workspaces/${workspaceId}/research-sessions/${sessionId}/assistant/conversation`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        conversation_id: "assistant-e2e",
        messages: [
          {
            message_id: "assistant-message-e2e",
            role: "assistant",
            content: "I found a missing angle in the coverage plan.",
            created_at: "2026-07-01T00:00:00Z",
            model_metadata: {
              suggested_actions: [
                {
                  action_type: "add_to_coverage_plan",
                  label: "Add to Coverage Plan",
                  payload: {
                    item_key: "cov-assistant",
                    title: "Assistant suggested angle",
                    description: "Cover the missing source-grounded angle.",
                    priority: "required",
                    category: "workflow",
                  },
                },
              ],
            },
          },
        ],
      }),
    });
  });
  await page.route(`**/api/workspaces/${workspaceId}/research-sessions/${sessionId}/coverage-plan`, async (route) => {
    coveragePatchBody = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({ status: "ok" }),
    });
  });

  await page.goto(sessionPath);
  await expect(page.getByText("I found a missing angle")).toBeVisible();
  await expect.poll(() => coveragePatchBody).toBeUndefined();

  await page.getByRole("button", { name: "Add to Coverage Plan" }).click();

  await expect.poll(() => coveragePatchBody).toMatchObject({
    items: [
      expect.objectContaining({ item_key: "cov-e2e" }),
      expect.objectContaining({
        item_key: "cov-assistant",
        title: "Assistant suggested angle",
      }),
    ],
  });
});

test("research home lists previous sessions when no session is active", async ({ page }) => {
  await page.route(`**/api/workspaces/${workspaceId}/research-sessions/active`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({ active: false }),
    });
  });
  await page.route(`**/api/workspaces/${workspaceId}/research-sessions`, async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            research_session_id: "previous-session",
            workspace_id: workspaceId,
            question: "Previous source-grounded research",
            title: "Previous research",
            status: "completed",
            current_stage: "completed",
            created_at: "2026-07-01T00:00:00Z",
            completed_at: "2026-07-01T00:05:00Z",
            research_run_id: "previous-run",
            report_version_id: "previous-report",
          },
        ],
      }),
    });
  });
  await page.route(`**/api/workspaces/${workspaceId}/ui/sources`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        workspace_id: workspaceId,
        sources: [],
        active_jobs: [],
        recent_events: [],
        totals: { ready_sources: 0 },
      }),
    });
  });

  await page.goto(`/workspaces/${workspaceId}/research`);

  await expect(page.getByRole("heading", { name: "Ask a research question" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Recent Research Sessions" })).toBeVisible();
  await expect(page.getByText("Previous source-grounded research")).toBeVisible();
  await expect(page.getByRole("link", { name: "Report", exact: true })).toHaveAttribute("href", `/workspaces/${workspaceId}/reports/previous-report`);
  await page.getByRole("link", { name: "Previous source-grounded research" }).click();
  await expect(page).toHaveURL(new RegExp(`/workspaces/${workspaceId}/research/previous-session$`));
});

test("dashboard start research sends explicit external source policy", async ({ page }) => {
  let createBody: Record<string, unknown> | undefined;
  await page.route(`**/api/workspaces/${workspaceId}/ui/dashboard`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        workspace: { id: workspaceId, title: "E2E Workspace", status: "active" },
        source_summary: { total: 2 },
        research_summary: { total_runs: 0 },
        report_summary: { total: 0 },
        verification_summary: { total: 0 },
        active_jobs: [],
        recent_activity: [],
      }),
    });
  });
  await page.route(`**/api/workspaces/${workspaceId}/research-sessions`, async (route) => {
    createBody = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        research_session_id: sessionId,
        status: "coverage_plan_review",
        current_stage: "coverage_plan_review",
      }),
    });
  });

  await page.goto(`/workspaces/${workspaceId}/dashboard`);
  await page.getByPlaceholder(/architecture of AgentX/).fill("How should AgentX use external evidence?");
  await page.getByLabel("Allow external web search").check();
  await page.getByRole("button", { name: "Start Research" }).click();

  await expect.poll(() => createBody).toMatchObject({
    question: "How should AgentX use external evidence?",
    source_scope_mode: "external_allowed",
    selected_workspace_source_ids: [],
    allow_external_search: true,
  });
  await expect(page).toHaveURL(new RegExp(`/workspaces/${workspaceId}/research/${sessionId}$`));
});
