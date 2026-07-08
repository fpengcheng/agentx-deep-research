import { expect, test } from "@playwright/test";

const workspaceId = "019f1690-3b6b-75fd-8e7d-3025a9b1f73f";
const runId = "019f302f-b5a9-7f28-969a-b5d21b43abf2";
const reportVersionId = "019f319c-b7ae-7fba-bd4c-0539cb9aa2e7";

test("real DRB-69 run renders rebuilt artifact contract", async ({ page }) => {
  await page.goto(`/workspaces/${workspaceId}/runs/${runId}`);

  await page.getByRole("button", { name: "Contract" }).click();

  await expect(page.getByRole("heading", { name: "Artifact Contract" })).toBeVisible();
  await expect(page.getByText("verified_full").first()).toBeVisible();
  await expect(page.getByText("dag_fulltext_claim_bound_verified").first()).toBeVisible();
  await expect(page.getByText("red_blue_audit.json")).toBeVisible();
  await expect(page.getByText("iterative_retrieval_trace.json")).toBeVisible();
  await expect(page.getByText("present").first()).toBeVisible();
});

test("real DRB-69 run renders rebuilt source lifecycle timeline", async ({ page }) => {
  const rebuild = await page.request.post(
    `/api/workspaces/${workspaceId}/research-runs/${runId}/source-lifecycle/rebuild`,
  );
  expect(rebuild.ok()).toBeTruthy();
  const promotion = await page.request.post(
    `/api/workspaces/${workspaceId}/research-runs/${runId}/sources/promotions`,
    {
      data: {
        run_source_id: "doc:DOC_5c1fcbf6862adbf0",
        reason: "real lifecycle E2E already-promoted check",
      },
    },
  );
  expect(promotion.ok()).toBeTruthy();
  const rebuildAfterPromotion = await page.request.post(
    `/api/workspaces/${workspaceId}/research-runs/${runId}/source-lifecycle/rebuild`,
  );
  expect(rebuildAfterPromotion.ok()).toBeTruthy();

  await page.goto(`/workspaces/${workspaceId}/runs/${runId}`);
  await page.getByRole("button", { name: "Lifecycle" }).click();

  await expect(page.getByRole("heading", { name: "Source Lifecycle Timeline" })).toBeVisible();
  await expect(page.getByText("Lifecycle Events")).toBeVisible();
  await expect(page.getByText("Live", { exact: true })).toBeVisible();
  await expect(page.getByText("promoted_to_workspace").first()).toBeVisible();
  await expect(page.getByText("workspace_promotion").first()).toBeVisible();
  await expect(page.getByText("already_promoted").first()).toBeVisible();
  await expect(page.getByText("read_model_rebuild").first()).toBeVisible();
  await expect(page.getByText("discovered").first()).toBeVisible();
  await expect(page.getByText("run_evidence").first()).toBeVisible();
});

test("real DRB-69 run renders source scope enforcement", async ({ page }) => {
  await page.goto(`/workspaces/${workspaceId}/runs/${runId}`);
  await page.getByRole("button", { name: "Discovery" }).click();

  await expect(page.getByRole("heading", { name: "Source Scope Enforcement" })).toBeVisible();
  await expect(page.getByText("web_for_gaps").first()).toBeVisible();
  await expect(page.getByText("External Invoked")).toBeVisible();
  await expect(page.getByText("Source Routing Decisions")).toBeVisible();
});

test("real DRB-69 run renders coverage and evidence map bindings", async ({ page }) => {
  await page.goto(`/workspaces/${workspaceId}/runs/${runId}`);

  await page.getByRole("button", { name: "Coverage" }).click();
  await expect(
    page.getByRole("row", {
      name: /Research the differences and connections.*covered.*3/,
    }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Evidence Map" }).click();
  await expect(page.getByRole("heading", { name: "Evidence Graph Contract" })).toBeVisible();
  await expect(page.getByText(/\d+ nodes/).first()).toBeVisible();
  await expect(page.getByText(/\d+ edges/).first()).toBeVisible();
  await expect(page.getByText("claim_supported_by_chunk").first()).toBeVisible();
  await expect(page.getByText("citation_resolves_to_chunk").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Coverage Evidence Map" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Claim Evidence Map" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Citation Evidence Map" })).toBeVisible();
});

test("real DRB-69 run renders evidence chunks and focused chunk graph", async ({ page }) => {
  await page.goto(`/workspaces/${workspaceId}/runs/${runId}`);

  await page.getByRole("button", { name: "Evidence Chunks" }).click();

  await expect(page.getByRole("heading", { name: "Evidence Chunks" })).toBeVisible();
  await expect(page.getByText("Run-scoped evidence chunks from the active attempt evidence store.")).toBeVisible();
  await expect(page.getByText(/\d+ documents · \d+ chunks/).first()).toBeVisible();
  await expect(page.getByText("Chunk Flow", { exact: true })).toBeVisible();
  await expect(page.getByText("Source Block", { exact: true })).toBeVisible();
  await expect(page.getByText("Retrieval Hit", { exact: true })).toBeVisible();
  await expect(page.getByText("Claim / Citation", { exact: true })).toBeVisible();
  await expect(page.getByText("Retrieval Hits", { exact: true })).toBeVisible();
  await expect(page.getByText("Focused Graph", { exact: true })).toBeVisible();
  await expect(page.getByText("document_has_chunk").first()).toBeVisible();
  await expect(page.getByText("retrieval_hit_chunk").first()).toBeVisible();
  await expect(page.getByText("task_used_chunk").first()).toBeVisible();
});

test("real DRB-69 run renders repair merge summary", async ({ page }) => {
  const rebuild = await page.request.post(
    `/api/workspaces/${workspaceId}/research-runs/${runId}/repair-summary/rebuild`,
  );
  expect(rebuild.ok()).toBeTruthy();

  await page.goto(`/workspaces/${workspaceId}/runs/${runId}`);
  await page.getByRole("button", { name: "Repair" }).click();

  await expect(page.getByRole("heading", { name: "Repair Merge Summary" })).toBeVisible();
  await expect(page.getByText("019f3195-9c44-7691-ae58-c43712b39f11").first()).toBeVisible();
  await expect(page.getByText("verifier rerun recommended")).toBeVisible();
});

test("real DRB-69 report renders rebuilt baseline and report contract", async ({ page }) => {
  await page.goto(`/workspaces/${workspaceId}/reports/${reportVersionId}`);

  await expect(page.getByText("Report Baseline")).toBeVisible();
  await expect(page.getByText("Artifact Contract")).toBeVisible();
  await expect(page.getByText("complete").first()).toBeVisible();
  await expect(page.getByText("pass").first()).toBeVisible();
  await expect(page.getByText("Run Sources", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Chunks", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Claims", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Citations", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Claim Graph")).toBeVisible();
  await expect(page.getByText("Citation Graph")).toBeVisible();
  await expect(page.getByText("evidence_db").first()).toBeVisible();
  await expect(page.getByText("report_citation_map").first()).toBeVisible();
  await expect(page.getByText("dag_fulltext_claim_bound_verified").first()).toBeVisible();
});
