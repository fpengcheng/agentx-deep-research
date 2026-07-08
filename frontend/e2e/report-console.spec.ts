import { expect, test } from "@playwright/test";

const workspaceId = "e2e-workspace";
const reportId = "report-e2e";
const verificationId = "verifier-e2e";

test("report console exposes citation evidence and targeted rerun", async ({ page }) => {
  let rerunRequested = false;

  await page.route(`**/api/workspaces/${workspaceId}/ui/report-versions/${reportId}`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        report_version: {
          report_version_id: reportId,
          status: "completed",
          research_session_id: "session-e2e",
        },
        final_report: "# Final Report\n\nEvidence-backed result [1].",
        citation_map: {
          citation_count: 1,
          citations: [{ marker: "[1]", citation_key: "1" }],
        },
        source_runs: [{ research_run_id: "run-e2e", attempt_id: "attempt-e2e", status: "completed", evidence_count: 2 }],
        coverage_summary: { total: 2, covered: 1, weak: 1, missing: 0, pending: 0, coverage_ratio: 0.5 },
        coverage_items: [
          { coverage_item_id: "cov-weak", item_key: "weak", title: "Weak coverage", status: "weak", evidence_count: 1 },
          { coverage_item_id: "cov-covered", item_key: "covered", title: "Covered", status: "covered", evidence_count: 3 },
        ],
        evidence_summary: { total: 2, external: 0, providers: {} },
        verification_runs: [{ verification_run_id: verificationId, status: "completed", verifier_mode: "lite", finding_count: 1 }],
        followup_contexts: [],
      }),
    });
  });

  await page.route(`**/api/workspaces/${workspaceId}/research-runs/run-e2e/coverage-reruns`, async (route) => {
    rerunRequested = true;
    const body = route.request().postDataJSON() as Record<string, unknown>;
    expect(body.target_coverage_ids).toEqual(["cov-weak"]);
    await route.fulfill({
      status: 202,
      contentType: "application/json",
      body: JSON.stringify({
        child_run_id: "child-run-e2e",
        child_snapshot_id: "child-snap-e2e",
        child_attempt_id: "child-attempt-e2e",
        derivation_id: "derivation-e2e",
        target_coverage_ids: ["cov-weak"],
      }),
    });
  });

  await page.route(`**/api/workspaces/${workspaceId}/ui/evidence/resolve`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        results: [{
          resolved: true,
          source_title: "Evidence Source",
          source_type: "report",
          text: "Resolved citation text.",
        }],
      }),
    });
  });

  await page.goto(`/workspaces/${workspaceId}/reports/${reportId}`);

  await expect(page.getByText("Coverage needs attention")).toBeVisible();
  await expect(page.getByText("Weak coverage")).toBeVisible();
  await page.getByRole("button", { name: "[1]" }).click();
  await expect(page.getByText("Resolved citation text.")).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.getByText("Resolved citation text.")).toBeHidden();

  await page.getByRole("button", { name: "Start Targeted Rerun" }).click();
  await expect.poll(() => rerunRequested).toBe(true);
  await expect(page).toHaveURL(new RegExp(`/workspaces/${workspaceId}/runs/child-run-e2e$`));
});

test("verification finding opens evidence drawer", async ({ page }) => {
  await page.route(`**/api/workspaces/${workspaceId}/ui/verifications/${verificationId}`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        verification_run: {
          verification_run_id: verificationId,
          report_version_id: reportId,
          report_status: "completed",
          root_run_id: "run-e2e",
          research_session_id: "session-e2e",
          research_session_question: "How does report verification trace?",
          status: "completed",
          verifier_mode: "lite",
          finding_count: 1,
        },
        findings: [{
          finding_id: "finding-e2e",
          severity: "warning",
          finding_type: "weak_coverage",
          message: "Coverage is weak.",
          subject_type: "coverage",
          subject_ref: "cov-weak",
        }],
      }),
    });
  });

  await page.route(`**/api/workspaces/${workspaceId}/ui/evidence/resolve`, async (route) => {
    const body = route.request().postDataJSON() as { targets?: Array<Record<string, unknown>> };
    expect(body.targets?.[0]).toMatchObject({ kind: "verification_finding", id: "finding-e2e" });
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        results: [{
          resolved: true,
          source_title: "Finding Source",
          source_type: "verification",
          text: "Finding evidence text.",
        }],
      }),
    });
  });

  await page.goto(`/workspaces/${workspaceId}/verifications/${verificationId}`);

  await expect(page.getByRole("link", { name: "Open Research Flow" })).toHaveAttribute(
    "href",
    `/workspaces/${workspaceId}/research/session-e2e`,
  );
  await expect(page.getByRole("link", { name: "View Report" })).toHaveAttribute(
    "href",
    `/workspaces/${workspaceId}/reports/${reportId}`,
  );
  await expect(page.getByText("How does report verification trace?")).toBeVisible();
  await expect(page.getByText("run-e2e")).toBeVisible();
  await expect(page.getByText("Coverage is weak.")).toBeVisible();
  await page.getByRole("button", { name: "Open Evidence" }).click();
  await expect(page.getByText("Finding evidence text.")).toBeVisible();
});

test("verification list keeps report and research lineage visible", async ({ page }) => {
  await page.route(`**/api/workspaces/${workspaceId}/ui/verifications`, async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        workspace_id: workspaceId,
        verification_runs: [{
          verification_run_id: verificationId,
          workspace_id: workspaceId,
          report_version_id: reportId,
          report_status: "completed",
          root_run_id: "run-e2e",
          research_session_id: "session-e2e",
          research_session_question: "How does report verification trace?",
          status: "completed",
          verifier_mode: "strict_report",
          finding_count: 2,
          error_count: 1,
          warning_count: 1,
          created_at: "2026-01-01T00:00:00+00:00",
          completed_at: "2026-01-01T00:01:00+00:00",
        }],
      }),
    });
  });

  await page.goto(`/workspaces/${workspaceId}/verifications`);

  await expect(page.getByText("How does report verification trace?")).toBeVisible();
  await expect(page.getByRole("link", { name: "How does report verification trace?" })).toHaveAttribute(
    "href",
    `/workspaces/${workspaceId}/research/session-e2e`,
  );
  await expect(page.getByRole("link", { name: `${reportId}...` })).toHaveAttribute(
    "href",
    `/workspaces/${workspaceId}/reports/${reportId}`,
  );
  await expect(page.getByText("1 error / 1 warning")).toBeVisible();
});
