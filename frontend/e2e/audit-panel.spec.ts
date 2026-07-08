import { expect, test } from "@playwright/test";

const workspaceId = "audit-workspace";
const runId = "run-audit-e2e";
const reportId = "report-audit-e2e";
const verificationId = "verification-audit-e2e";

const audit = {
  canonical_effective_config: {
    status: "present",
    raw_path: "/tmp/audit/canonical_effective_config.json",
    summary: {
      depth: "verified_full",
      review_mode: "auto",
      source_scope: "web_for_gaps",
      red_blue_mode: "full",
    },
  },
  resolved_model_matrix: {
    status: "present",
    raw_path: "/tmp/audit/resolved_model_matrix.json",
    summary: { final_writer: "deepseek:deepseek-v4-flash" },
  },
  coverage_trace: {
    status: "present",
    raw_path: "/tmp/audit/coverage_trace.json",
    summary: { item_count: 6 },
  },
  retrieval_trace: {
    status: "present",
    raw_path: "/tmp/audit/retrieval_trace.json",
    summary: { call_count: 17 },
  },
  red_blue_audit: {
    status: "present",
    raw_path: "/tmp/audit/red_blue_audit.json",
    summary: { status: "success", red_blue_mode: "full" },
  },
  active_search_trace: {
    status: "present",
    raw_path: "/tmp/audit/active_search_trace.json",
    summary: { searched_claims: 2 },
  },
  iterative_retrieval_trace: {
    status: "present",
    raw_path: "/tmp/audit/iterative_retrieval_trace.json",
    summary: { total_rounds: 2 },
  },
  citation_render_trace: {
    status: "present",
    raw_path: "/tmp/audit/citation_render_trace.json",
    summary: { valid_citation_marker_count: 42 },
  },
};

test("research run audit tab renders full backend traces", async ({ page }) => {
  await page.route(
    `**/api/workspaces/${workspaceId}/ui/research-runs/${runId}`,
    async (route) => {
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          run: {
            research_run_id: runId,
            workspace_id: workspaceId,
            status: "completed",
            snapshot_id: "snapshot-audit-e2e",
            research_session_id: "session-audit-e2e",
            research_session_question: "Audit AgentX full backend integration",
          },
          coverage_items: [],
          task_items: [],
          events: [],
          artifacts: [],
          audit,
          report_versions: [],
          evidence_items: [],
        }),
      });
    },
  );

  await page.goto(`/workspaces/${workspaceId}/runs/${runId}`);
  await page.getByRole("button", { name: "Audit" }).click();

  await expect(page.getByRole("heading", { name: "Run Audit" })).toBeVisible();
  await expect(page.getByText("Run Config")).toBeVisible();
  await expect(page.getByText("Model Matrix")).toBeVisible();
  await expect(page.getByText("Coverage Trace")).toBeVisible();
  await expect(page.getByText("Retrieval Trace", { exact: true })).toBeVisible();
  await expect(page.getByText("Red-Blue Audit")).toBeVisible();
  await expect(page.getByText("Active Search Trace")).toBeVisible();
  await expect(page.getByText("Iterative Retrieval Trace")).toBeVisible();
  await expect(page.getByText("Citation Trace")).toBeVisible();
  await expect(page.getByText("verified_full")).toBeVisible();
  await expect(page.getByText("/tmp/audit/red_blue_audit.json")).toBeVisible();
});

test("report audit panel renders full backend traces", async ({ page }) => {
  await page.route(
    `**/api/workspaces/${workspaceId}/ui/report-versions/${reportId}`,
    async (route) => {
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          report_version: {
            report_version_id: reportId,
            status: "completed",
            root_run_id: runId,
            research_session_id: "session-audit-e2e",
          },
          final_report: "# Final Report\n\nAgentX audit traces are visible.",
          citation_map: { citation_count: 0, citations: [] },
          source_runs: [{ research_run_id: runId, status: "completed" }],
          verification_runs: [],
          audit,
          coverage_summary: { total: 0, covered: 0 },
          evidence_summary: { total: 0 },
          coverage_items: [],
          followup_contexts: [],
        }),
      });
    },
  );

  await page.goto(`/workspaces/${workspaceId}/reports/${reportId}`);

  await expect(page.getByRole("heading", { name: "Report Audit" })).toBeVisible();
  await expect(page.getByText("Run Config")).toBeVisible();
  await expect(page.getByText("Coverage Trace")).toBeVisible();
  await expect(page.getByText("Retrieval Trace", { exact: true })).toBeVisible();
  await expect(page.getByText("Red-Blue Audit")).toBeVisible();
  await expect(page.getByText("Active Search Trace")).toBeVisible();
  await expect(page.getByText("Iterative Retrieval Trace")).toBeVisible();
  await expect(page.getByText("Citation Trace")).toBeVisible();
  await expect(page.getByText("/tmp/audit/citation_render_trace.json")).toBeVisible();
});

test("verification audit panel renders full backend traces", async ({ page }) => {
  await page.route(
    `**/api/workspaces/${workspaceId}/ui/verifications/${verificationId}`,
    async (route) => {
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          verification_run: {
            verification_run_id: verificationId,
            workspace_id: workspaceId,
            report_version_id: reportId,
            report_status: "completed",
            root_run_id: runId,
            research_session_id: "session-audit-e2e",
            research_session_question: "Audit AgentX verification traces",
            status: "completed",
            verifier_mode: "full",
            finding_count: 0,
            created_at: "2026-07-03T00:00:00Z",
          },
          findings: [],
          audit,
        }),
      });
    },
  );

  await page.goto(`/workspaces/${workspaceId}/verifications/${verificationId}`);

  await expect(page.getByRole("heading", { name: "Verification Audit" })).toBeVisible();
  await expect(page.getByText("Run Config")).toBeVisible();
  await expect(page.getByText("Retrieval Trace", { exact: true })).toBeVisible();
  await expect(page.getByText("Red-Blue Audit")).toBeVisible();
  await expect(page.getByText("Active Search Trace")).toBeVisible();
  await expect(page.getByText("Iterative Retrieval Trace")).toBeVisible();
  await expect(page.getByText("/tmp/audit/active_search_trace.json")).toBeVisible();
});
