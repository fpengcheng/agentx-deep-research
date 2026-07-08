import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi, type Mock } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppProviders } from "@/app/providers";
import { ReportVersionPage } from "@/pages/ReportVersionPage";
import { apiClient } from "@/shared/api/client";

vi.mock("@/shared/api/client", () => ({
  apiBaseUrl: "",
  apiClient: {
    GET: vi.fn(),
    POST: vi.fn(),
  },
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.restoreAllMocks();
});

describe("Report version console", () => {
  it("renders AgentX header summary from the report read model", async () => {
    const getMock = apiClient.GET as unknown as Mock;
    const reportDetail = {
        report_version: {
          report_version_id: "report-1",
          status: "completed",
          version_number: 1,
          source_set_checksum: "checksum",
          research_session_id: "session-1",
          created_at: "2026-07-01T00:00:00Z",
        },
        header_summary: {
          status: "completed",
          depth: "verified_full",
          review_mode: "auto",
          source_scope: "web_for_gaps",
          red_blue_mode: "full",
          max_dag_tasks: 8,
          citation_count: 42,
          warning_count: 3,
          warning_labels: ["1 weak coverage", "2 verifier finding"],
          label: "verified_full · auto · web_for_gaps · 8 DAG tasks · 42 citations · 3 warnings",
        },
        final_report: "# Report\n\nBody",
        citation_map: { citation_count: 42, citations: [] },
        source_runs: [],
        coverage_summary: {
          total: 8,
          covered: 7,
          weak: 1,
          missing: 0,
          pending: 0,
        },
        coverage_items: [],
        evidence_summary: { total: 12, external: 3, providers: {} },
        verification_runs: [],
        followup_contexts: [],
        audit: {},
    };
    getMock.mockImplementation((path: string) => {
      if (path.includes("/coverage")) {
        return Promise.resolve({
          data: {
            root_run_id: "run-1",
            report_version_id: "report-1",
            items: [{ coverage_item_id: "ci-1", title: "Core architecture", status: "covered" }],
            dependency_graph: {},
            coverage_summary: { weak: 1, missing: 0 },
          },
          error: undefined,
        });
      }
      if (path.includes("/evidence")) {
        return Promise.resolve({
          data: {
            root_run_id: "run-1",
            report_version_id: "report-1",
            total_entries: 1,
            entries: [{ global_ref: "GE-1", source_title: "Evidence source" }],
          },
          error: undefined,
        });
      }
      return Promise.resolve({
        data: reportDetail,
        error: undefined,
      });
    });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-1/reports/report-1"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/reports/:reportVersionId"
              element={<ReportVersionPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(await screen.findByText("Verified Full")).toBeInTheDocument();
    expect(screen.getByText("Auto")).toBeInTheDocument();
    expect(screen.getByText("Web For Gaps")).toBeInTheDocument();
    expect(screen.getByText("8 DAG tasks")).toBeInTheDocument();
    expect(screen.getByText("3 warning(s)")).toBeInTheDocument();
    expect(screen.getByText(/42 citations/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run Verification" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Report Coverage Composite" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Report Evidence Index" })).toBeInTheDocument();
    expect(await screen.findByText("Evidence source")).toBeInTheDocument();
  });

  it("does not request report composites before a queued report is materialized", async () => {
    const getMock = apiClient.GET as unknown as Mock;
    getMock.mockClear();
    getMock.mockResolvedValue({
      data: {
        report_version: {
          report_version_id: "report-queued",
          status: "queued",
          version_number: 2,
          source_set_checksum: "checksum",
          created_at: "2026-07-01T00:00:00Z",
        },
        header_summary: {
          status: "queued",
          label: "queued",
        },
        final_report: "",
        citation_map: { citation_count: 0, citations: [] },
        source_runs: [],
        coverage_summary: {},
        coverage_items: [],
        evidence_summary: {},
        verification_runs: [],
        followup_contexts: [],
        audit: {},
      },
      error: undefined,
    });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-1/reports/report-queued"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/reports/:reportVersionId"
              element={<ReportVersionPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(await screen.findByRole("button", { name: "Materialize Report" })).toBeInTheDocument();
    await waitFor(() => {
      expect(getMock).not.toHaveBeenCalledWith(
        expect.stringContaining("/coverage"),
        expect.anything(),
      );
      expect(getMock).not.toHaveBeenCalledWith(
        expect.stringContaining("/evidence"),
        expect.anything(),
      );
    });
  });
});
