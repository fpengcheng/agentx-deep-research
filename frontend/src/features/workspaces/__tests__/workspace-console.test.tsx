import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi, type Mock } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppProviders } from "@/app/providers";
import { WorkspaceLayout } from "@/app/layout/WorkspaceLayout";
import { GuidedResearchPage } from "@/pages/GuidedResearchPage";
import { PlanCoveragePage } from "@/pages/PlanCoveragePage";
import { WorkspaceDashboardPage } from "@/pages/WorkspaceDashboardPage";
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
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Workspace console async status", () => {
  it("keeps Research as the first workspace navigation item and hides Dashboard from default IA", () => {
    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-1/research"]}>
          <Routes>
            <Route path="/workspaces/:workspaceId" element={<WorkspaceLayout />}>
              <Route path="research" element={<div>Research content</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    const nav = screen.getByRole("navigation", { name: "Workspace console" });
    const links = Array.from(nav.querySelectorAll("a")).map((link) => link.textContent?.trim());
    expect(links).toEqual([
      "Research",
      "Sources",
      "QA",
      "Runs",
      "Reports",
      "Verifier",
      "History",
      "Settings",
    ]);
    expect(screen.queryByRole("link", { name: "Dashboard" })).not.toBeInTheDocument();
  });

  it("renders guided research processing with shared status and cancel action", async () => {
    const user = userEvent.setup();
    const getMock = apiClient.GET as unknown as Mock;
    const postMock = apiClient.POST as unknown as Mock;
    getMock.mockResolvedValue({
      data: {
        research_session_id: "guided-1",
        question: "How does AgentX plan research?",
        status: "compiling_snapshot",
      },
      error: undefined,
    });
    postMock.mockResolvedValue({ data: { status: "cancelled" }, error: undefined });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-1/guided-research/guided-1"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/guided-research/:sessionId"
              element={<GuidedResearchPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(await screen.findByText("compiling_snapshot")).toBeInTheDocument();
    expect(screen.getByText("Compiling snapshot...")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(postMock).toHaveBeenCalled());
  });

  it("renders dashboard active jobs with shared process status badges", async () => {
    const getMock = apiClient.GET as unknown as Mock;
    getMock.mockImplementation((path: string) => {
      if (path.includes("/ui/sources")) {
        return Promise.resolve({ data: { sources: [] }, error: undefined });
      }
      return Promise.resolve({
        data: {
          workspace: {
            id: "workspace-1",
            title: "Workspace One",
            status: "active",
          },
          source_summary: { total: 2 },
          research_summary: { total_runs: 1 },
          report_summary: { total: 1 },
          verification_summary: { total: 0 },
          active_jobs: [
            {
              item_id: "job-1",
              title: "Source ingestion",
              status: "running",
            },
          ],
          recent_activity: [],
        },
        error: undefined,
      });
    });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-1/dashboard"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/dashboard"
              element={<WorkspaceDashboardPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(await screen.findByText("Workspace One")).toBeInTheDocument();
    expect(screen.getByText("Source ingestion")).toBeInTheDocument();
    expect(screen.getByText("running")).toBeInTheDocument();
  });

  it("starts dashboard research with ready workspace sources selected", async () => {
    const user = userEvent.setup();
    const getMock = apiClient.GET as unknown as Mock;
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      return new Response(
        JSON.stringify({ research_session_id: "rs-created", status: "coverage_plan_generating" }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);
    getMock.mockImplementation((path: string) => {
      if (path.includes("/ui/sources")) {
        return Promise.resolve({
          data: {
            sources: [{
              workspace_source_id: "src-pdf",
              display_name: "paper.pdf",
              source_type: "pdf",
              ingestion_status: "ready",
              chunk_count: 32,
            }],
          },
          error: undefined,
        });
      }
      return Promise.resolve({
        data: {
          workspace: {
            id: "workspace-1",
            title: "Workspace One",
            status: "active",
          },
          source_summary: { total: 1 },
          research_summary: { total_runs: 0 },
          report_summary: { total: 0 },
          verification_summary: { total: 0 },
          active_jobs: [],
          recent_activity: [],
        },
        error: undefined,
      });
    });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-with-pdf/dashboard"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/dashboard"
              element={<WorkspaceDashboardPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    await screen.findByText("Workspace One");
    expect(await screen.findByText("1 ready workspace source will be included.")).toBeInTheDocument();
    await user.type(
      screen.getByPlaceholderText(/What is the architecture/i),
      "Summarize this PDF",
    );
    await user.click(screen.getByRole("button", { name: /Start Research/ }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const body = JSON.parse(String(fetchMock.mock.calls[0][1]?.body));
    expect(body).toEqual(expect.objectContaining({
      question: "Summarize this PDF",
      source_scope: "workspace_only",
      source_scope_mode: "explicit",
      selected_workspace_source_ids: ["src-pdf"],
      allow_external_search: false,
    }));
  });

  it("renders DAG plan lineage in the plan console", async () => {
    const getMock = apiClient.GET as unknown as Mock;
    getMock.mockResolvedValue({
      data: {
        active_plan: {
          plan_id: "plan-1",
          title: "Plan from flow",
          status: "confirmed",
          version: 1,
          research_session_id: "session-1",
          research_session_question: "How does DAG lineage work?",
        },
        plan_versions: [],
        active_coverage: {
          coverage_id: "coverage-1",
          status: "confirmed",
          item_count: 2,
          version: 1,
          research_session_id: "session-1",
          research_session_question: "How does DAG lineage work?",
        },
        coverage_versions: [],
        active_dag_plan: {
          dag_plan_id: "dag-1",
          title: "DAG Plan from Research Flow",
          status: "research_running",
          task_count: 3,
          auto_confirm: true,
          research_session_id: "session-1",
          research_session_question: "How does DAG lineage work?",
          research_run_id: "run-1",
          report_version_id: "report-1",
        },
        dag_plan_versions: [],
        source_summary: { total_sources: 1, ready_sources: 1, has_ready_sources: true },
        snapshot_summary: null,
        warnings: [],
      },
      error: undefined,
    });

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/workspace-1/plans"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/plans"
              element={<PlanCoveragePage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(await screen.findByText("DAG Plan from Research Flow")).toBeInTheDocument();
    expect(screen.getByText("3 task(s)")).toBeInTheDocument();
    expect(screen.getByText("Auto-confirm enabled")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Linked Run" })).toHaveAttribute(
      "href",
      "/workspaces/workspace-1/runs/run-1",
    );
    expect(screen.getByRole("link", { name: "Linked Report" })).toHaveAttribute(
      "href",
      "/workspaces/workspace-1/reports/report-1",
    );
  });
});
