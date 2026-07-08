import { expect, test } from "@playwright/test";

const workspaceId = "019f1690-3b6b-75fd-8e7d-3025a9b1f73f";
const runId = "019f28ad-8a49-717a-9ce8-05ba91a7a275";

test("real DRB-69 run renders source lifecycle panels", async ({ page }) => {
  await page.goto(`/workspaces/${workspaceId}/runs/${runId}`);

  await expect(page.getByText("Run Sources").first()).toBeVisible();
  await expect(page.getByText("26").first()).toBeVisible();

  await page.getByRole("button", { name: "Discovery" }).click();
  await expect(page.getByText("Fetch Failed")).toBeVisible();
  await expect(page.getByText("46").first()).toBeVisible();
  await expect(page.getByText("provider_diagnostic")).toBeVisible();

  await page.getByRole("button", { name: "Sources" }).click();
  await expect(page.getByRole("heading", { name: "Promotion Queue" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Run Sources" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Save verified \(0\)/ })).toBeDisabled();
  await expect(page.getByText("citation-safe").first()).toBeVisible();

  await page.getByRole("button", { name: "Evidence Map" }).click();
  await expect(page.getByRole("heading", { name: "Source Evidence Map" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Claim Evidence Map" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Citation Evidence Map" })).toBeVisible();
});

test("real workspace source renders lifecycle drawer", async ({ page }) => {
  await page.goto(`/workspaces/${workspaceId}/sources`);

  await expect(page.getByRole("heading", { name: "Workspace Sources" })).toBeVisible();
  await expect(page.getByText("Announcing the Agent2Agent Protocol (A2A)").first()).toBeVisible();

  await page
    .getByRole("row", { name: /Announcing the Agent2Agent Protocol \(A2A\)/ })
    .getByLabel("Preview")
    .click();

  await expect(page.getByRole("heading", { name: "Promotion Lineage" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Source Lifecycle" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Historical Runs" })).toBeVisible();
  await expect(page.getByText("promotions")).toBeVisible();
  await expect(page.getByText("runs used")).toBeVisible();
  await expect(page.getByText("URL Dedupe")).toBeVisible();
  await expect(page.getByRole("link", { name: runId }).first()).toBeVisible();
});
