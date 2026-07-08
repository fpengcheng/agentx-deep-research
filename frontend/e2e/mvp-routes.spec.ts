import { expect, test, type Page, type Route } from "@playwright/test";

const workspaceId = "route-smoke";
const sessionId = "session-smoke";
const runId = "run-smoke";
const reportId = "report-smoke";
const verificationId = "verification-smoke";
const conversationId = "conversation-smoke";

async function json(route: Route, body: unknown) {
  await route.fulfill({
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

async function installApiMocks(page: Page) {
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;

    if (!path.startsWith("/api/")) {
      return route.continue();
    }

    if (path === "/api/workspaces") {
      return json(route, {
        items: [{
          workspace_id: workspaceId,
          title: "Route Smoke Workspace",
          slug: "route-smoke",
          status: "active",
          created_at: "2026-07-03T00:00:00Z",
          updated_at: "2026-07-03T00:00:00Z",
        }],
      });
    }
    if (path === "/api/model-routes/defaults") {
      return json(route, {
        default_base_model: "deepseek:deepseek-v4-flash",
        groups: {
          planning: ["coverage_planner", "dag_planner"],
          writer: ["final_writer"],
          verifier: ["red_agent", "blue_agent"],
        },
        routes: ["coverage_planner", "dag_planner", "final_writer", "red_agent", "blue_agent"],
      });
    }
    if (path === "/api/models/catalog") {
      return json(route, {
        items: [{
          model: "deepseek:deepseek-v4-flash",
          provider: "deepseek",
          configured: true,
          status: "available",
        }],
      });
    }
    if (path.endsWith("/settings")) {
      return json(route, {
        workspace_id: workspaceId,
        active_settings_version_id: "settings-smoke",
        active_version: 1,
        settings: {
          general: { default_language: "zh-CN" },
          ingestion_policy: {},
          qa_policy: { model: "deepseek:deepseek-v4-flash" },
          research_defaults: {
            depth: "deep",
            review_mode: "guided",
            source_scope: "web_for_gaps",
            source_policy_name: "auto",
            model_matrix: { base_model: "deepseek:deepseek-v4-flash", route_overrides: {} },
          },
          storage_policy: {},
        },
      });
    }
    if (path.endsWith("/settings/versions")) {
      return json(route, { items: [] });
    }
    if (path.endsWith("/ui/dashboard")) {
      return json(route, {
        workspace_id: workspaceId,
        source_summary: { total: 0, ready: 0 },
        research_summary: { total: 0 },
        report_summary: { total: 0 },
        verification_summary: { total: 0 },
        active_jobs: [],
        recent_activity: [],
      });
    }
    if (path.endsWith("/ui/sources")) {
      return json(route, {
        workspace_id: workspaceId,
        sources: [],
        ingestion_jobs: [],
        recent_events: [],
        summary: { total: 0, ready: 0, processing: 0, failed: 0 },
      });
    }
    if (path.endsWith("/conversations")) {
      return json(route, {
        items: [{
          conversation_id: conversationId,
          title: "Route smoke chat",
          status: "active",
          conversation_type: "workspace_qa",
        }],
      });
    }
    if (path.endsWith(`/ui/conversations/${conversationId}`)) {
      return json(route, {
        conversation: { conversation_id: conversationId, title: "Route smoke chat" },
        messages: [],
        latest_qa_run: null,
      });
    }
    if (path.endsWith("/ui/research-control")) {
      return json(route, {
        active_plan: null,
        active_coverage: null,
        active_dag_plan: null,
        plan_versions: [],
        coverage_versions: [],
        dag_plan_versions: [],
        warnings: [],
        source_summary: { ready: 0 },
        snapshot_summary: null,
      });
    }
    if (path.endsWith("/ui/research-runs")) {
      return json(route, {
        workspace_id: workspaceId,
        runs: [{
          research_run_id: runId,
          status: "completed",
          research_session_id: sessionId,
          research_session_question: "Route smoke research",
          coverage_item_count: 1,
          task_count: 1,
          evidence_count: 1,
          created_at: "2026-07-03T00:00:00Z",
        }],
        totals: { total_runs: 1, queued_runs: 0, running_runs: 0, completed_runs: 1, failed_runs: 0 },
      });
    }
    if (path.endsWith(`/ui/research-runs/${runId}`)) {
      return json(route, {
        run: {
          research_run_id: runId,
          status: "completed",
          snapshot_id: "snapshot-smoke",
          research_session_id: sessionId,
          research_session_question: "Route smoke research",
          created_at: "2026-07-03T00:00:00Z",
        },
        attempts: [],
        coverage_items: [],
        task_items: [],
        evidence_summary: { total: 0, external: 0, providers: {} },
        events: [],
        artifacts: [],
        audit: {},
        child_runs: [],
        report_versions: [],
      });
    }
    if (path.endsWith("/ui/report-versions")) {
      return json(route, {
        items: [{
          report_version_id: reportId,
          version_number: 1,
          status: "completed",
          source_set_checksum: "checksum",
          research_session_id: sessionId,
          research_session_question: "Route smoke research",
          created_at: "2026-07-03T00:00:00Z",
        }],
      });
    }
    if (path.endsWith(`/ui/report-versions/${reportId}`)) {
      return json(route, {
        report_version: {
          report_version_id: reportId,
          version_number: 1,
          status: "completed",
          source_set_checksum: "checksum",
          research_session_id: sessionId,
          created_at: "2026-07-03T00:00:00Z",
        },
        header_summary: {
          status: "completed",
          depth: "verified_full",
          review_mode: "auto",
          source_scope: "web_for_gaps",
          citation_count: 1,
          warning_count: 0,
          warning_labels: [],
          label: "verified_full · auto · web_for_gaps · 1 citations · 0 warnings",
        },
        final_report: "# Route Smoke Report\n\nBody [1].",
        citation_map: { citation_count: 1, citations: [{ marker: "[1]", citation_key: "1" }] },
        source_runs: [],
        coverage_summary: { total: 1, covered: 1, weak: 0, missing: 0, pending: 0, coverage_ratio: 1 },
        coverage_items: [],
        evidence_summary: { total: 1, external: 0, providers: {} },
        followup_contexts: [],
        verification_runs: [],
        audit: {},
      });
    }
    if (path.endsWith("/ui/verifications")) {
      return json(route, {
        workspace_id: workspaceId,
        verification_runs: [{
          verification_run_id: verificationId,
          workspace_id: workspaceId,
          report_version_id: reportId,
          report_status: "completed",
          root_run_id: runId,
          research_session_id: sessionId,
          research_session_question: "Route smoke research",
          status: "completed",
          verifier_mode: "existing_audit",
          finding_count: 0,
          error_count: 0,
          warning_count: 0,
          created_at: "2026-07-03T00:00:00Z",
        }],
      });
    }
    if (path.endsWith(`/ui/verifications/${verificationId}`)) {
      return json(route, {
        verification_run: {
          verification_run_id: verificationId,
          workspace_id: workspaceId,
          report_version_id: reportId,
          report_status: "completed",
          root_run_id: runId,
          research_session_id: sessionId,
          research_session_question: "Route smoke research",
          status: "completed",
          verifier_mode: "existing_audit",
          finding_count: 0,
          created_at: "2026-07-03T00:00:00Z",
        },
        findings: [],
        audit: {},
      });
    }
    if (path.endsWith("/ui/history")) {
      return json(route, []);
    }
    if (path.endsWith("/research-sessions/active")) {
      return json(route, {});
    }
    if (path.endsWith("/research-sessions")) {
      return json(route, { items: [] });
    }
    if (path.endsWith(`/research-sessions/${sessionId}`)) {
      return json(route, {
        research_session_id: sessionId,
        workspace_id: workspaceId,
        question: "Route smoke research",
        status: "coverage_plan_review",
        current_stage: "coverage_plan_review",
        source_scope_mode: "all_ready",
        allow_external_search: false,
        review: { auto_confirm: false },
        coverage_plan: { items: [] },
        dag_plan: { tasks: [] },
        research_run_detail: { coverage_items: [], task_items: [], events: [], artifacts: [], evidence_summary: { total: 0 } },
        report_detail: { coverage_summary: { total: 0, covered: 0, weak: 0, missing: 0, pending: 0 }, citation_map: { citation_count: 0, citations: [] }, verification_runs: [] },
        events: [],
        errors: [],
      });
    }
    if (path.endsWith(`/research-sessions/${sessionId}/assistant/conversation`)) {
      return json(route, { conversation_id: "assistant-smoke", messages: [] });
    }

    return json(route, {});
  });
}

const routes = [
  { path: "/workspaces", text: "Workspaces", hasWorkspaceNav: false },
  { path: `/workspaces/${workspaceId}`, text: "Ask a research question" },
  { path: `/workspaces/${workspaceId}/dashboard`, text: "Dashboard" },
  { path: `/workspaces/${workspaceId}/research`, text: "Ask a research question" },
  { path: `/workspaces/${workspaceId}/research/${sessionId}`, text: "Coverage Plan Review" },
  { path: `/workspaces/${workspaceId}/research/sessions/${sessionId}`, text: "Coverage Plan Review" },
  { path: `/workspaces/${workspaceId}/sources`, text: "Workspace Sources" },
  { path: `/workspaces/${workspaceId}/qa`, text: "Chats" },
  { path: `/workspaces/${workspaceId}/chat`, text: "Chats" },
  { path: `/workspaces/${workspaceId}/chat/${conversationId}`, text: "Route smoke chat" },
  { path: `/workspaces/${workspaceId}/plans`, text: "Plan & Coverage" },
  { path: `/workspaces/${workspaceId}/runs`, text: "Research Runs" },
  { path: `/workspaces/${workspaceId}/runs/${runId}`, text: "Research Run" },
  { path: `/workspaces/${workspaceId}/reports`, text: "Reports" },
  { path: `/workspaces/${workspaceId}/reports/${reportId}`, text: "Route Smoke Report" },
  { path: `/workspaces/${workspaceId}/verifier`, text: "Verifications" },
  { path: `/workspaces/${workspaceId}/verifier/${verificationId}`, text: "Verification Detail" },
  { path: `/workspaces/${workspaceId}/verifications`, text: "Verifications" },
  { path: `/workspaces/${workspaceId}/verifications/${verificationId}`, text: "Verification Detail" },
  { path: `/workspaces/${workspaceId}/history`, text: "History" },
  { path: `/workspaces/${workspaceId}/settings`, text: "Settings" },
  { path: `/workspaces/${workspaceId}/guided-research/${sessionId}`, text: "Guided Research" },
];

for (const routeCase of routes) {
  test(`route ${routeCase.path} renders workspace surface`, async ({ page }) => {
    await installApiMocks(page);
    const response = await page.goto(routeCase.path);
    expect(response?.status()).toBeLessThan(500);
    await expect(page.getByText(routeCase.text).first()).toBeVisible();
    if (routeCase.hasWorkspaceNav !== false) {
      await expect(page.getByRole("navigation", { name: "Workspace console" })).toBeVisible();
    }
  });
}
