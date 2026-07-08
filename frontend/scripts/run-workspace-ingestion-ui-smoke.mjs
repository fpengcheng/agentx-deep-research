#!/usr/bin/env node
import { chromium } from "playwright";

const workspaceId = process.env.WORKSPACE_ID;
const baseUrl = process.env.FRONTEND_BASE_URL || "http://127.0.0.1:5174";
const screenshotPath =
  process.env.SCREENSHOT_PATH ||
  "../data/agentx_ingestion_eval/runs/current_frontend_ui_smoke_20260707/source-page.png";

if (!workspaceId) {
  console.error("WORKSPACE_ID is required.");
  process.exit(2);
}

const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
const failures = [];

try {
  page.on("pageerror", (error) => failures.push(`pageerror:${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") failures.push(`console_error:${message.text()}`);
  });

  await page.goto(`${baseUrl}/workspaces/${workspaceId}/sources`, {
    waitUntil: "networkidle",
    timeout: 60_000,
  });

  await expectVisibleText(page, "Workspace Sources");
  await expectVisibleText(page, "Workspace Source Inventory");
  await expectVisibleText(page, "Chunks");
  await expectVisibleText(page, "agentx markdown table code");
  await expectVisibleText(page, "agentx image only pdf");

  const previewButton = page.getByRole("button", { name: "Preview" }).first();
  await previewButton.click();
  await expectVisibleText(page, "Source Lifecycle");
  await expectVisibleText(page, "Evidence Preview");

  await expectVisibleText(page, "Parsed Chunks");
  await expectVisibleText(page, "Quality");

  const firstChunkButton = page.locator("button").filter({ hasText: /DOC_/ }).first();
  if ((await firstChunkButton.count()) > 0) {
    await firstChunkButton.click();
  }

  await expectVisibleText(page, "Chunk Detail");
  await expectVisibleText(page, "Text");

} catch (error) {
  failures.push(error instanceof Error ? error.message : String(error));
} finally {
  await page.screenshot({ path: screenshotPath, fullPage: true }).catch(() => undefined);
  await browser.close();
}

const payload = {
  workspace_id: workspaceId,
  base_url: baseUrl,
  screenshot_path: screenshotPath,
  failure_count: failures.length,
  failures,
};
console.log(JSON.stringify(payload, null, 2));

if (failures.length > 0) {
  process.exit(2);
}

async function expectVisibleText(page, text) {
  await page.getByText(text, { exact: false }).first().waitFor({
    state: "visible",
    timeout: 15_000,
  });
}
