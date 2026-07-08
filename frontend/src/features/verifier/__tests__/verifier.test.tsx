import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi, type Mock } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppProviders } from "@/app/providers";
import { VerificationDetailPage } from "@/pages/VerificationDetailPage";
import { apiClient } from "@/shared/api/client";

vi.mock("@/shared/api/client", () => ({
  apiBaseUrl: "",
  apiClient: {
    GET: vi.fn(),
  },
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Verification console", () => {
  it("retries a failed verifier run from the detail page", async () => {
    const user = userEvent.setup();
    const getMock = apiClient.GET as unknown as Mock;
    getMock.mockResolvedValue({
      data: {
        verification_run: {
          verification_run_id: "verifier-1",
          status: "failed",
          verifier_mode: "deterministic_lite",
          report_version_id: "report-1",
          research_session_id: "session-1",
          finding_count: 1,
        },
        findings: [],
        audit: {
          canonical_effective_config: {
            status: "present",
            raw_path: "/tmp/run/canonical_effective_config.json",
            raw_url:
              "/api/workspaces/workspace-1/ui/verifications/verifier-1/audit-artifacts/canonical_effective_config",
            summary: {
              depth: "verified_full",
              review_mode: "auto",
              source_scope: "web_for_gaps",
            },
          },
          red_blue_audit: {
            status: "present",
            raw_path: "/tmp/run/red_blue_audit.json",
            raw_url:
              "/api/workspaces/workspace-1/ui/verifications/verifier-1/audit-artifacts/red_blue_audit",
            summary: { status: "success", claim_count: 16 },
          },
          active_search_trace: {
            status: "present",
            raw_path: "/tmp/run/active_search_trace.json",
            raw_url:
              "/api/workspaces/workspace-1/ui/verifications/verifier-1/audit-artifacts/active_search_trace",
            summary: { searched_claims: 2 },
          },
          iterative_retrieval_trace: {
            status: "present",
            raw_path: "/tmp/run/iterative_retrieval_trace.json",
            raw_url:
              "/api/workspaces/workspace-1/ui/verifications/verifier-1/audit-artifacts/iterative_retrieval_trace",
            summary: { total_rounds: 2 },
          },
        },
      },
      error: undefined,
    });
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => ({ verification_run_id: "verifier-1", status: "queued" }),
    } as Response);

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-1/verifications/verifier-1"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/verifications/:verificationRunId"
              element={<VerificationDetailPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(await screen.findByText("failed")).toBeInTheDocument();
    expect(screen.getByText("Verification Audit")).toBeInTheDocument();
    expect(screen.getByText("Run Config")).toBeInTheDocument();
    expect(screen.getByText("Red-Blue Audit")).toBeInTheDocument();
    expect(screen.getByText("Active Search Trace")).toBeInTheDocument();
    expect(screen.getByText("Iterative Retrieval Trace")).toBeInTheDocument();
    expect(screen.getByText("verified_full")).toBeInTheDocument();
    expect(screen.getByText("/tmp/run/red_blue_audit.json")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Open raw artifact" })[0]).toHaveAttribute(
      "href",
      "/api/workspaces/workspace-1/ui/verifications/verifier-1/audit-artifacts/canonical_effective_config",
    );
    await user.click(screen.getByRole("button", { name: "Retry verifier" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/workspaces/workspace-1/verifications/verifier-1/retry",
        { method: "POST" },
      );
    });
  });
});
