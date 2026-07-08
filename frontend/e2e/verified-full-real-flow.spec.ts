import { expect, type Page, test } from "@playwright/test";

const workspaceId = "019f1690-3b6b-75fd-8e7d-3025a9b1f73f";
const backendBaseUrl = process.env.AGENTX_API_BASE_URL ?? "http://127.0.0.1:8000";
const drb69Question = "Please provide a detailed explanation of the differences and connections between Google's recently released A2A protocol and the MCP protocol. Furthermore, elaborate on the innovative aspects of the A2A protocol and the specific problems it is designed to address.";

test.skip(
  process.env.RUN_AGENTX_REAL_VERIFIED !== "1",
  "Real verified_full flow is skipped unless RUN_AGENTX_REAL_VERIFIED=1 is set.",
);

test.setTimeout(16 * 60 * 1000);

test("real UI starts and renders DRB-69 verified_full active-search run", async ({ page }) => {
  await page.goto(`/workspaces/${workspaceId}/research`);

  let sessionId = process.env.AGENTX_REAL_SESSION_ID || await activeSessionId(page);
  if (!sessionId) {
    await expect(page.getByRole("heading", { name: "Ask a research question" })).toBeVisible();
    await page.getByPlaceholder("What would you like to research?").fill(drb69Question);
    await page.getByLabel("Depth").selectOption("verified_full");
    await page.getByLabel("Review mode").selectOption("auto");
    await page.getByLabel("Source scope").selectOption("web_for_gaps");
    await page.getByRole("button", { name: /Start Research/ }).click();
    sessionId = await waitForActiveSession(page);
  }

  expect(sessionId).toBeTruthy();

  await page.goto(`/workspaces/${workspaceId}/research/${sessionId}`);
  const session = await waitForRunReadySession(page, sessionId);
  expect(
    ["research_completed", "report_generating", "report_processing", "completed"].includes(String(session.status)),
    JSON.stringify(session.errors ?? []),
  ).toBeTruthy();
  const runId = String(session.research_run_id ?? session.researchRunId ?? "");
  expect(runId).toBeTruthy();

  await page.goto(`/workspaces/${workspaceId}/runs/${runId}`);
  await expect(page.getByRole("heading", { name: "Research Run" })).toBeVisible();

  await page.getByRole("button", { name: "Audit" }).click();
  await expect(page.getByText("Run Config")).toBeVisible();
  await expect(page.getByText("verified_full")).toBeVisible();
  await expect(page.getByText("Coverage Trace", { exact: true })).toBeVisible();
  await expect(page.getByText("Retrieval Trace", { exact: true })).toBeVisible();
  await expect(page.getByText("Red-Blue Audit", { exact: true })).toBeVisible();
  await expect(page.getByText("Active Search Trace", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Discovery" }).click();
  await expect(page.getByRole("heading", { name: "Discovered Sources" })).toBeVisible();

  await page.getByRole("button", { name: "Sources" }).click();
  await expect(page.getByRole("heading", { name: "Promotion Queue" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Run Sources" })).toBeVisible();

  await page.getByRole("button", { name: "Evidence Map" }).click();
  await expect(page.getByRole("heading", { name: "Coverage Evidence Map" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Task Evidence Map" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Source Evidence Map" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Claim Evidence Map" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Citation Evidence Map" })).toBeVisible();
});

async function activeSessionId(page: Page) {
  const response = await page.request.get(
    `${backendBaseUrl}/api/workspaces/${workspaceId}/research-sessions/active`,
  );
  const payload = await response.json() as Record<string, unknown>;
  if (payload.active === false) return "";
  return String(payload.research_session_id ?? payload.researchSessionId ?? "");
}

async function waitForActiveSession(page: Page) {
  const deadline = Date.now() + 90 * 1000;
  while (Date.now() < deadline) {
    const sessionId = await activeSessionId(page);
    if (sessionId) return sessionId;
    await page.waitForTimeout(2000);
  }
  throw new Error("Timed out waiting for create-session to produce an active session.");
}

async function waitForRunReadySession(page: Page, sessionId: string) {
  const deadline = Date.now() + 15 * 60 * 1000;
  let latest: Record<string, unknown> = {};

  while (Date.now() < deadline) {
    const response = await page.request.get(
      `${backendBaseUrl}/api/workspaces/${workspaceId}/research-sessions/${sessionId}`,
    );
    latest = await response.json() as Record<string, unknown>;
    const status = String(latest.status ?? "");

    if (["failed", "cancelled"].includes(status)) {
      return latest;
    }
    if (
      ["research_completed", "report_generating", "report_processing", "completed"].includes(status)
      && (latest.research_run_id || latest.researchRunId)
    ) {
      return latest;
    }

    await page.waitForTimeout(5000);
  }

  await page.request.post(
    `${backendBaseUrl}/api/workspaces/${workspaceId}/research-sessions/${sessionId}/cancel`,
  ).catch(() => undefined);
  throw new Error(`Timed out waiting for verified_full run-ready session. Latest: ${JSON.stringify(latest).slice(0, 2000)}`);
}
