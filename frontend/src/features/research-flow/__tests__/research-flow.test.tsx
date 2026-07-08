import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppProviders } from "@/app/providers";
import {
  CoveragePlanReviewPanel,
  DAGPlanReviewPanel,
  ReportProcessingPanel,
  ResearchAssistantPanel,
  ResearchFailurePanel,
  ResearchFlowPage,
  ResearchFlowStepper,
  ResearchRunningPanel,
} from "@/pages/ResearchFlowPage";
import {
  mapAssistantActionToCoverageItem,
  mapAssistantActionToDAGTask,
  mapAssistantActionToEvidenceTarget,
  mapAssistantConversation,
  mapResearchSession,
  mapResearchSessionSummaries,
  mapResearchSourceOptions,
} from "@/features/research-flow/mappers";
import {
  ProcessLogDrawer,
  ProcessProgressBar,
  ProcessStatusBadge,
} from "@/shared/ui/ProcessStatus";

const mocks = vi.hoisted(() => ({
  openEvidence: vi.fn(),
  assistantConversation: vi.fn(),
  createResearchSession: vi.fn(),
  sendAssistantMessage: vi.fn(),
  researchSourceOptions: vi.fn(),
}));

vi.mock("@/widgets/EvidenceDrawer", () => ({
  EvidenceDrawerProvider: ({ children }: { children: unknown }) => children,
  useEvidenceDrawer: () => ({
    openEvidence: mocks.openEvidence,
    closeEvidence: vi.fn(),
    target: null,
    workspaceId: null,
  }),
}));

vi.mock("@/features/research-flow/hooks", async (importOriginal) => {
  const actual = await importOriginal<Record<string, unknown>>();
  const mutation = () => ({ mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false });
  const query = () => ({ data: undefined, isLoading: false, isError: false, error: null });
  return {
    ...actual,
    useActiveResearchSession: query,
    useCancelResearchSession: mutation,
    useConfirmCoveragePlan: mutation,
    useConfirmDAGPlan: mutation,
    useCreateCoverageRerun: mutation,
    useCreateResearchSession: () => ({
      mutate: vi.fn(),
      mutateAsync: mocks.createResearchSession,
      isPending: false,
    }),
    useResearchAssistantConversation: mocks.assistantConversation,
    useResearchSession: query,
    useResearchSessions: () => ({ data: [], isLoading: false, isError: false, error: null }),
    useResearchSourceOptions: () => ({ data: mocks.researchSourceOptions(), isLoading: false }),
    useReopenCoveragePlan: mutation,
    useRetryResearchSession: mutation,
    useSendResearchAssistantMessage: mocks.sendAssistantMessage,
    useUpdateCoveragePlan: mutation,
    useUpdateDAGPlan: mutation,
  };
});

vi.mock("@/features/model-routes/api", () => ({
  useModelRouteDefaults: () => ({
    data: {
      defaultBaseModel: "deepseek:deepseek-v4-flash",
      groups: {},
      routes: ["coverage_planner", "final_writer"],
      catalog: [{
        model: "deepseek:deepseek-v4-flash",
        provider: "deepseek",
        configured: true,
        status: "available",
        capabilities: ["chat_ping", "structured_output", "long_context"],
      }],
    },
    isLoading: false,
    isError: false,
    error: null,
  }),
}));

beforeEach(() => {
  mocks.openEvidence.mockClear();
  mocks.createResearchSession.mockReset();
  mocks.createResearchSession.mockResolvedValue({
    researchSessionId: "rs-created",
    status: "coverage_plan_generating",
  });
  mocks.assistantConversation.mockReturnValue({
    data: { conversationId: "conv-assistant", messages: [] },
    isLoading: false,
  });
  mocks.sendAssistantMessage.mockReturnValue({
    mutate: vi.fn(),
    isPending: false,
  });
  mocks.researchSourceOptions.mockReturnValue([]);
});

afterEach(() => cleanup());

describe("ResearchFlowPage", () => {
  it("submits canonical AgentX controls when starting a research session", async () => {
    const user = userEvent.setup();

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/ws-flow/research"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/research"
              element={<ResearchFlowPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    await user.type(
      screen.getByPlaceholderText("What would you like to research?"),
      "Run the full AgentX path",
    );
    await user.selectOptions(screen.getByLabelText("Depth"), "verified_full");
    await user.selectOptions(screen.getByLabelText("Review mode"), "auto");
    await user.selectOptions(screen.getByLabelText("Source scope"), "web_for_gaps");
    expect(screen.getByRole("combobox", { name: "Base model" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Start Research/ }));

    await waitFor(() => expect(mocks.createResearchSession).toHaveBeenCalled());
    expect(mocks.createResearchSession).toHaveBeenCalledWith(expect.objectContaining({
      question: "Run the full AgentX path",
      depth: "verified_full",
      review_mode: "auto",
      source_scope: "web_for_gaps",
      source_scope_mode: "all_ready",
      selected_workspace_source_ids: [],
      allow_external_search: true,
      model_matrix: expect.objectContaining({
        base_model: "deepseek:deepseek-v4-flash",
        route_overrides: {},
      }),
    }));
  });

  it("separates web source scope from workspace source selection labels", async () => {
    mocks.researchSourceOptions.mockReturnValue([
      { id: "src-1", title: "Ready paper", sourceType: "pdf", chunkCount: 12, ready: true },
      { id: "src-2", title: "Ready page", sourceType: "url", chunkCount: 5, ready: true },
    ]);

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/ws-flow/research"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/research"
              element={<ResearchFlowPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    expect(screen.getByLabelText("Source scope")).toHaveValue("web_for_gaps");
    expect(screen.getByRole("button", { name: /All ready workspace sources/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Selected workspace sources/i })).toBeInTheDocument();
    expect(screen.getByText("2 workspace sources in scope")).toBeInTheDocument();
    expect(screen.getByText("Source Routing")).toBeInTheDocument();
    expect(screen.getByText("Workspace set")).toBeInTheDocument();
    expect(screen.getAllByText("Web policy").length).toBeGreaterThan(0);
    expect(screen.getByText("External search")).toBeInTheDocument();
    expect(screen.getAllByText("Web For Gaps").length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: /Workspace only/i })).not.toBeInTheDocument();
  });

  it("submits selected workspace sources with a separate web policy", async () => {
    const user = userEvent.setup();
    mocks.researchSourceOptions.mockReturnValue([
      { id: "src-paper", title: "Ready paper", sourceType: "pdf", chunkCount: 12, ready: true },
      { id: "src-page", title: "Ready page", sourceType: "url", chunkCount: 5, ready: true },
    ]);

    render(
      <AppProviders>
        <MemoryRouter initialEntries={["/workspaces/ws-flow/research"]}>
          <Routes>
            <Route
              path="/workspaces/:workspaceId/research"
              element={<ResearchFlowPage />}
            />
          </Routes>
        </MemoryRouter>
      </AppProviders>,
    );

    await user.type(
      screen.getByPlaceholderText("What would you like to research?"),
      "Compare the selected sources",
    );
    await user.click(screen.getByRole("button", { name: /Selected workspace sources/i }));
    await user.click(screen.getByRole("checkbox", { name: /Ready page/i }));
    await user.selectOptions(screen.getByLabelText("Source scope"), "web_for_gaps");
    await user.click(screen.getByRole("button", { name: /Start Research/ }));

    await waitFor(() => expect(mocks.createResearchSession).toHaveBeenCalled());
    expect(mocks.createResearchSession).toHaveBeenCalledWith(expect.objectContaining({
      question: "Compare the selected sources",
      source_scope: "web_for_gaps",
      source_scope_mode: "explicit",
      selected_workspace_source_ids: ["src-paper"],
      allow_external_search: true,
    }));
  });

  it("maps research session read models to camelCase defaults", () => {
    const session = mapResearchSession({
      research_session_id: "rs1",
      workspace_id: "ws1",
      question: "Map this",
      status: "coverage_plan_review",
      source_scope_mode: "all_ready",
      allow_external_search: false,
      review: { deadline_at: "2026-07-01T00:01:00Z", remaining_seconds: 50, auto_confirm: true },
      coverage_plan: {
        items: [{ coverage_item_id: "ci1", title: "Coverage", evidence_count: 2 }],
      },
      dag_plan: {
        tasks: [{ task_id: "T1", title: "Task", depends_on: ["T0"], coverage_ids: ["ci1"] }],
      },
      assistant: {
        conversation_id: "conv-research",
      },
      research_run_detail: {
        task_items: [{ task_id: "T1", status: "SUCCESS" }],
        evidence_summary: { total: 3 },
      },
      report_detail: {
        citation_map: { citation_count: 1, citations: [{ marker: "[1]", citation_key: "1" }] },
        coverage_summary: { total: 3, covered: 1, weak: 1, missing: 1, pending: 0 },
      },
    });

    expect(session.researchSessionId).toBe("rs1");
    expect(session.review.deadlineAt).toBe("2026-07-01T00:01:00Z");
    expect(session.coverageItems[0].coverageItemId).toBe("ci1");
    expect(session.coverageItems[0].evidenceCount).toBe(2);
    expect(session.dagTasks[0].dependsOn).toEqual(["T0"]);
    expect(session.researchRunDetail.evidenceTotal).toBe(3);
    expect(session.reportDetail.citations[0].citationKey).toBe("1");
    expect(session.reportDetail.coverageWeak).toBe(1);
    expect(session.reportDetail.coverageMissing).toBe(1);
    expect(session.assistantConversationId).toBe("conv-research");
  });

  it("maps assistant suggested actions from message metadata", () => {
    const conversation = mapAssistantConversation({
      conversation_id: "conv-1",
      messages: [{
        message_id: "msg-1",
        role: "assistant",
        content: "Suggested plan change.",
        model_metadata: {
          suggested_actions: [{
            actionType: "addToCoveragePlan",
            label: "Add to Coverage Plan",
            payload: { title: "New coverage" },
          }],
        },
      }],
    });

    expect(conversation.messages[0].suggestedActions[0]).toMatchObject({
      actionType: "add_to_coverage_plan",
      label: "Add to Coverage Plan",
      payload: { title: "New coverage" },
    });
  });

  it("maps assistant action payloads through centralized mappers", () => {
    const coverageAction = {
      actionType: "add_to_coverage_plan",
      label: "Add coverage",
      payload: {
        item_key: "market-risk",
        title: "Market risk",
        evidence_count: 2,
      },
    };
    const dagAction = {
      actionType: "add_to_dag_plan",
      label: "Add task",
      payload: {
        taskId: "T_MARKET",
        expected_output: "Risk summary",
        depends_on: ["T_BASE"],
        coverageIds: ["market-risk"],
      },
    };
    const evidenceAction = {
      actionType: "open_evidence",
      label: "Open evidence",
      payload: {
        citation_key: "cite-1",
        report_version_id: "rv-action",
      },
    };

    expect(mapAssistantActionToCoverageItem(coverageAction, 0)).toMatchObject({
      itemKey: "market-risk",
      title: "Market risk",
      evidenceCount: 2,
    });
    expect(mapAssistantActionToDAGTask(dagAction, 0)).toMatchObject({
      taskId: "T_MARKET",
      expectedOutput: "Risk summary",
      dependsOn: ["T_BASE"],
      coverageIds: ["market-risk"],
    });
    expect(mapAssistantActionToEvidenceTarget(evidenceAction, "rv-fallback")).toEqual({
      kind: "report_citation",
      reportVersionId: "rv-action",
      citationKey: "cite-1",
    });
  });

  it("runs an assistant Open Evidence action without modifying the flow", async () => {
    const user = userEvent.setup();
    mocks.assistantConversation.mockReturnValue({
      data: mapAssistantConversation({
        conversation_id: "conv-assistant",
        messages: [{
          message_id: "msg-assistant",
          role: "assistant",
          content: "Open the cited evidence.",
          suggested_actions: [{
            action_type: "open_evidence",
            label: "Open Evidence",
            payload: {
              report_version_id: "rv-123",
              citation_key: "citation-1",
            },
          }],
        }],
      }),
      isLoading: false,
    });

    render(
      <ResearchAssistantPanel
        workspaceId="workspace-123456"
        sessionId="rs-assistant"
        status="report_processing"
        data={mapResearchSession({
          research_session_id: "rs-assistant",
          workspace_id: "workspace-123456",
          question: "Assistant action test",
          status: "report_processing",
          report_version_id: "rv-123",
          retryable: true,
        })}
        onAddCoverageItem={vi.fn()}
        onAddDAGTask={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Open Evidence" }));

    expect(mocks.openEvidence).toHaveBeenCalledWith("workspace-123456", {
      kind: "report_citation",
      reportVersionId: "rv-123",
      citationKey: "citation-1",
    });
  });

  it("runs an assistant Ask Report Follow-up action by focusing the follow-up panel", async () => {
    const user = userEvent.setup();
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    mocks.assistantConversation.mockReturnValue({
      data: mapAssistantConversation({
        conversation_id: "conv-assistant",
        messages: [{
          message_id: "msg-assistant",
          role: "assistant",
          content: "Continue in the report follow-up.",
          suggested_actions: [{
            action_type: "ask_report_followup",
            label: "Ask Report Follow-up",
            payload: {},
          }],
        }],
      }),
      isLoading: false,
    });

    render(
      <>
        <div id="report-followup-panel" />
        <ResearchAssistantPanel
          workspaceId="workspace-123456"
          sessionId="rs-assistant"
          status="report_processing"
          data={mapResearchSession({
            research_session_id: "rs-assistant",
            workspace_id: "workspace-123456",
            question: "Assistant follow-up test",
            status: "report_processing",
            report_version_id: "rv-123",
            retryable: true,
          })}
          onAddCoverageItem={vi.fn()}
          onAddDAGTask={vi.fn()}
        />
      </>,
    );

    await user.click(screen.getByRole("button", { name: "Ask Report Follow-up" }));

    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "start" });
    expect(mocks.openEvidence).not.toHaveBeenCalled();
  });

  it("maps research session list summaries", () => {
    const sessions = mapResearchSessionSummaries({
      items: [{
        research_session_id: "rs-list-1",
        workspace_id: "ws1",
        question: "Previous research",
        title: "Previous",
        status: "completed",
        current_stage: "completed",
        created_at: "2026-07-01T00:00:00Z",
        completed_at: "2026-07-01T00:05:00Z",
        research_run_id: "run-1",
        report_version_id: "report-1",
      }],
    });

    expect(sessions[0]).toMatchObject({
      researchSessionId: "rs-list-1",
      question: "Previous research",
      status: "completed",
      researchRunId: "run-1",
      reportVersionId: "report-1",
    });
  });

  it("maps ready research source options without page-level field guessing", () => {
    const options = mapResearchSourceOptions({
      sources: [
        {
          workspace_source_id: "src-1",
          display_name: "Ready paper",
          source_type: "pdf",
          status: "ready",
          chunk_count: 12,
        },
        {
          workspaceSourceId: "src-2",
          displayName: "Still ingesting",
          sourceType: "url",
          ingestionStatus: "ingesting",
          chunkCount: 0,
        },
      ],
    });

    expect(options).toEqual([
      {
        id: "src-1",
        title: "Ready paper",
        sourceType: "pdf",
        chunkCount: 12,
        ready: true,
      },
      {
        id: "src-2",
        title: "Still ingesting",
        sourceType: "url",
        chunkCount: 0,
        ready: false,
      },
    ]);
  });

  it("renders reusable process status widgets", () => {
    render(
      <AppProviders>
        <ProcessStatusBadge status="running" />
        <ProcessProgressBar value={40} />
        <ProcessLogDrawer
          events={[
            {
              eventId: "e1",
              eventType: "coverage_plan_generated",
              createdAt: "2026-07-01T00:00:00Z",
              source: "research_flow",
              payload: { stage: "coverage" },
            },
          ]}
        />
      </AppProviders>,
    );

    expect(screen.getByText("running")).toBeInTheDocument();
    expect(screen.getAllByText("coverage_plan_generated").length).toBeGreaterThan(0);
    expect(screen.getByText("research_flow")).toBeInTheDocument();
  });

  it("renders stepper with coverage_plan_generating status", () => {
    render(
      <AppProviders>
        <ResearchFlowStepper status="coverage_plan_generating" />
      </AppProviders>,
    );
    expect(screen.getByText("Coverage Plan")).toBeInTheDocument();
    expect(screen.getByText("DAG Plan")).toBeInTheDocument();
    expect(screen.getByText("Research")).toBeInTheDocument();
    expect(screen.getByText("Report")).toBeInTheDocument();
  });

  it("renders stepper with completed status", () => {
    render(
      <AppProviders>
        <ResearchFlowStepper status="completed" />
      </AppProviders>,
    );
    expect(screen.getByText("Done")).toBeInTheDocument();
  });

  it("renders research running progress in the flow page", () => {
    render(
      <AppProviders>
        <ResearchRunningPanel
          runId="run-1234567890"
          runStatus="running"
          workspaceId="workspace-123456"
          runDetail={{
            coverageItems: [
              { coverageItemId: "ci1", itemKey: "ci1", title: "Core concept", description: "", priority: "required", category: "background", status: "covered", evidenceCount: 2 },
            ],
            taskItems: [
              { taskId: "T1", title: "T1", description: "", expectedOutput: "", taskType: "research", priority: "medium", status: "SUCCESS", dependsOn: [], coverageIds: ["cov_0"] },
            ],
            events: [
              { eventId: "e1", eventType: "attempt_started", createdAt: "2026-06-30T00:00:00Z", message: "", severity: "info", source: "flow", stage: "", payload: {} },
            ],
            artifacts: [{ artifactId: "a1", artifactType: "dag_plan" }],
            evidenceTotal: 2,
          }}
          onOpenFullDetails={vi.fn()}
        />
      </AppProviders>,
    );

    expect(screen.getByText("Research Running")).toBeInTheDocument();
    expect(screen.getByText("DAG Tasks")).toBeInTheDocument();
    expect(screen.getByText("T1")).toBeInTheDocument();
    expect(screen.getByText("attempt_started")).toBeInTheDocument();
    expect(screen.getByText("Core concept")).toBeInTheDocument();
  });

  it("renders report processing content and citations in the flow page", () => {
    render(
      <AppProviders>
        <ReportProcessingPanel
          reportId="rv-1234567890"
          reportStatus="completed"
          workspaceId="workspace-123456"
          rootRunId="run-1234567890"
          coverageItems={[
            { coverageItemId: "ci1", itemKey: "ci1", title: "Weak area", description: "", priority: "required", category: "background", status: "weak", evidenceCount: 1 },
          ]}
          pendingCoverageRerun={false}
          onStartCoverageRerun={vi.fn()}
          reportDetail={{
            reportStatus: "completed",
            finalReport: "# Final Report\n\nThe report is ready.",
            citationCount: 1,
            citations: [{ marker: "[1]", citationKey: "1" }],
            coverageTotal: 2,
            coverageCovered: 1,
            coverageWeak: 1,
            coverageMissing: 0,
            coveragePending: 0,
            evidenceTotal: 3,
            verificationRuns: [{ verificationRunId: "v1", status: "completed", verifierMode: "lite", findingCount: 0 }],
            followupContexts: [],
          }}
          onOpenFullReport={vi.fn()}
        />
      </AppProviders>,
    );

    expect(screen.getByText("Report Processing")).toBeInTheDocument();
    expect(screen.getByText("Final Report")).toBeInTheDocument();
    expect(screen.getByText("[1]")).toBeInTheDocument();
    expect(screen.getByText("Verifier Summary")).toBeInTheDocument();
    expect(screen.getByText("Report Follow-up")).toBeInTheDocument();
    expect(screen.getByText(/strict_report/)).toBeInTheDocument();
    expect(screen.getByText("Coverage needs attention")).toBeInTheDocument();
    expect(screen.getByText("Weak area")).toBeInTheDocument();
  });

  it("starts a targeted coverage rerun from report processing", async () => {
    const user = userEvent.setup();
    const onStartCoverageRerun = vi.fn().mockResolvedValue("child-run-1");

    render(
      <AppProviders>
        <ReportProcessingPanel
          reportId="rv-1234567890"
          reportStatus="completed"
          workspaceId="workspace-123456"
          rootRunId="run-1234567890"
          coverageItems={[
            { coverageItemId: "ci-weak", itemKey: "ci-weak", title: "Weak area", description: "", priority: "required", category: "background", status: "weak", evidenceCount: 1 },
            { coverageItemId: "ci-ok", itemKey: "ci-ok", title: "Covered area", description: "", priority: "required", category: "background", status: "covered", evidenceCount: 3 },
          ]}
          pendingCoverageRerun={false}
          onStartCoverageRerun={onStartCoverageRerun}
          reportDetail={{
            reportStatus: "completed",
            finalReport: "# Final Report",
            citationCount: 0,
            citations: [],
            coverageTotal: 2,
            coverageCovered: 1,
            coverageWeak: 1,
            coverageMissing: 0,
            coveragePending: 0,
            evidenceTotal: 3,
            verificationRuns: [],
            followupContexts: [],
          }}
          onOpenFullReport={vi.fn()}
        />
      </AppProviders>,
    );

    await user.click(screen.getByRole("button", { name: "Start Targeted Rerun" }));

    await waitFor(() => expect(onStartCoverageRerun).toHaveBeenCalledWith(["ci-weak"]));
  });

  it("shows stage-specific recovery actions for DAG plan generation failures", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();
    const onCancel = vi.fn();
    const onReopenCoveragePlan = vi.fn();

    render(
      <AppProviders>
        <ResearchFailurePanel
          workspaceId="workspace-123456"
          data={mapResearchSession({
            research_session_id: "rs-failed",
            workspace_id: "workspace-123456",
            question: "Why did DAG fail?",
            status: "failed",
            failed_stage: "dag_plan_generating",
            error_message: "planner timeout",
            retryable: true,
          })}
          onRetry={onRetry}
          onCancel={onCancel}
          onReopenCoveragePlan={onReopenCoveragePlan}
          onNavigate={vi.fn()}
          pendingRetry={false}
          pendingCancel={false}
          pendingReopenCoveragePlan={false}
          pendingCoverageRerun={false}
          onStartCoverageRerun={vi.fn()}
        />
      </AppProviders>,
    );

    expect(screen.getByText("DAG Plan Generation Failed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry DAG Plan" }));
    await user.click(screen.getByRole("button", { name: "Back to Coverage Plan" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(onRetry).toHaveBeenCalledOnce();
    expect(onReopenCoveragePlan).toHaveBeenCalledOnce();
    expect(onCancel).toHaveBeenCalledOnce();
  });

  it("shows concrete DAG validation errors and retry action", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();

    render(
      <AppProviders>
        <ResearchFailurePanel
          workspaceId="workspace-123456"
          data={mapResearchSession({
            research_session_id: "rs-validation-failed",
            workspace_id: "workspace-123456",
            question: "Why did validation fail?",
            status: "failed",
            failed_stage: "dag_plan_confirming",
            error_code: "DAG_PLAN_VALIDATION_FAILED",
            error_message: "DAG plan validation failed: Task T1 missing expected_output; duplicate task_id T1; Task T2 depends_on missing task T9",
            retryable: true,
          })}
          onRetry={onRetry}
          onCancel={vi.fn()}
          onReopenCoveragePlan={vi.fn()}
          onNavigate={vi.fn()}
          pendingRetry={false}
          pendingCancel={false}
          pendingReopenCoveragePlan={false}
          pendingCoverageRerun={false}
          onStartCoverageRerun={vi.fn()}
        />
      </AppProviders>,
    );

    expect(screen.getByText("DAG Plan Validation Failed")).toBeInTheDocument();
    expect(screen.getByText(/Task T1 missing expected_output/)).toBeInTheDocument();
    expect(screen.getByText(/duplicate task_id T1/)).toBeInTheDocument();
    expect(screen.getByText(/Task T2 depends_on missing task T9/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Retry Validation" }));
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("starts a targeted rerun from the run failed recovery panel", async () => {
    const user = userEvent.setup();
    const onStartCoverageRerun = vi.fn().mockResolvedValue("child-run-1");

    render(
      <AppProviders>
        <ResearchFailurePanel
          workspaceId="workspace-123456"
          data={mapResearchSession({
            research_session_id: "rs-run-failed",
            workspace_id: "workspace-123456",
            question: "Why did run fail?",
            status: "failed",
            failed_stage: "research_running",
            error_message: "task failed",
            retryable: true,
            research_run_id: "run-123",
            errors: [{
              event_id: "run-123:dag_issue:0",
              event_type: "dag_issue",
              stage: "research_running",
              severity: "error",
              source: "research_run",
              message: "Task 'T1' references invalid source families: academic_literature",
              payload: {},
            }],
            coverage_plan: {
              items: [
                { coverage_item_id: "ci-weak", item_key: "ci-weak", title: "Weak coverage", status: "weak", evidence_count: 1 },
                { coverage_item_id: "ci-ok", item_key: "ci-ok", title: "Covered", status: "covered", evidence_count: 3 },
              ],
            },
          })}
          onRetry={vi.fn()}
          onCancel={vi.fn()}
          onReopenCoveragePlan={vi.fn()}
          onNavigate={vi.fn()}
          pendingRetry={false}
          pendingCancel={false}
          pendingReopenCoveragePlan={false}
          pendingCoverageRerun={false}
          onStartCoverageRerun={onStartCoverageRerun}
        />
      </AppProviders>,
    );

    expect(screen.getByText("Run Failed")).toBeInTheDocument();
    expect(screen.getByText("Diagnostics")).toBeInTheDocument();
    expect(screen.getByText("Task 'T1' references invalid source families: academic_literature")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start Targeted Rerun" }));

    await waitFor(() => expect(onStartCoverageRerun).toHaveBeenCalledWith(["ci-weak"]));
  });

  it("does not confirm coverage when saving the edited draft fails", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockRejectedValue(new Error("network down"));
    const onConfirm = vi.fn();

    render(
      <AppProviders>
        <CoveragePlanReviewPanel
          items={[
            {
              coverageItemId: "ci1",
              itemKey: "ci1",
              title: "Original title",
              description: "Original description",
              priority: "required",
              category: "background",
              status: "pending",
              evidenceCount: 0,
            },
          ]}
          review={{ deadlineAt: "2026-06-30T00:01:00Z", remainingSeconds: 60, autoConfirm: true }}
          onSave={onSave}
          onConfirm={onConfirm}
          pendingConfirm={false}
          pendingSave={false}
        />
      </AppProviders>,
    );

    await user.clear(screen.getByDisplayValue("Original title"));
    await user.type(screen.getByPlaceholderText("Coverage item title"), "Updated title");
    await user.click(screen.getByRole("button", { name: "Confirm and Continue" }));

    await waitFor(() => expect(onSave).toHaveBeenCalled());
    expect(onConfirm).not.toHaveBeenCalled();
    expect(await screen.findByText(/Save failed: network down/)).toBeInTheDocument();
  });

  it("keeps coverage dirty when an older save resolves after a newer edit", async () => {
    const user = userEvent.setup();
    let resolveSave: (() => void) | undefined;
    const onSave = vi.fn().mockImplementation(
      () => new Promise<void>((resolve) => {
        resolveSave = resolve;
      }),
    );

    render(
      <AppProviders>
        <CoveragePlanReviewPanel
          items={[
            {
              coverageItemId: "ci1",
              itemKey: "ci1",
              title: "Original title",
              description: "Original description",
              priority: "required",
              category: "background",
              status: "pending",
              evidenceCount: 0,
            },
          ]}
          review={{ deadlineAt: "2026-06-30T00:01:00Z", remainingSeconds: 60, autoConfirm: true }}
          onSave={onSave}
          onConfirm={vi.fn()}
          pendingConfirm={false}
          pendingSave={false}
        />
      </AppProviders>,
    );

    await user.clear(screen.getByDisplayValue("Original title"));
    await user.type(screen.getByPlaceholderText("Coverage item title"), "First edit");
    await user.click(screen.getByRole("button", { name: "Save Draft" }));
    await user.type(screen.getByLabelText(/Evidence scope/i), " plus second edit");
    resolveSave?.();

    await waitFor(() => expect(onSave).toHaveBeenCalledOnce());
    expect(screen.getByRole("button", { name: "Save Draft" })).toBeInTheDocument();
  });

  it("allows DAG expected output and priority edits before confirming", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);
    const onConfirm = vi.fn();

    render(
      <AppProviders>
        <DAGPlanReviewPanel
          tasks={[
            {
              taskId: "T0",
              title: "Prerequisite task",
              description: "Sets context",
              expectedOutput: "Context",
              taskType: "research",
              priority: "low",
              status: "completed",
              dependsOn: [],
              coverageIds: ["ci0"],
            },
            {
              taskId: "T1",
              title: "Original task",
              description: "Original description",
              expectedOutput: "Original output",
              taskType: "research",
              priority: "medium",
              status: "pending",
              dependsOn: ["T0"],
              coverageIds: ["ci1"],
            },
          ]}
          review={{ deadlineAt: "2026-06-30T00:01:00Z", remainingSeconds: 60, autoConfirm: true }}
          onSave={onSave}
          onConfirm={onConfirm}
          pendingConfirm={false}
          pendingSave={false}
        />
      </AppProviders>,
    );

    expect(screen.getByText("Task Graph")).toBeInTheDocument();
    expect(screen.getByText("T0 -> T1")).toBeInTheDocument();
    expect(screen.getAllByText("coverage: ci1").length).toBeGreaterThan(0);

    const expectedOutputInput = screen.getByDisplayValue("Original output");
    await user.clear(expectedOutputInput);
    await user.type(expectedOutputInput, "Updated output");
    await user.selectOptions(screen.getByLabelText("Priority for T1"), "high");
    await user.click(screen.getByRole("button", { name: "Confirm and Start Research" }));

    await waitFor(() => expect(onSave).toHaveBeenCalled());
    expect(onSave).toHaveBeenLastCalledWith([
      expect.objectContaining({
        taskId: "T0",
      }),
      expect.objectContaining({
        expectedOutput: "Updated output",
        priority: "high",
      }),
    ]);
    expect(onConfirm).toHaveBeenCalledOnce();
  });

  it("does not confirm DAG plan when saving the edited draft fails", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockRejectedValue(new Error("dag save failed"));
    const onConfirm = vi.fn();

    render(
      <AppProviders>
        <DAGPlanReviewPanel
          tasks={[
            {
              taskId: "T2",
              title: "Original task",
              description: "Original description",
              expectedOutput: "Original output",
              taskType: "research",
              priority: "medium",
              status: "pending",
              dependsOn: [],
              coverageIds: ["ci1"],
            },
          ]}
          review={{ deadlineAt: "2026-06-30T00:01:00Z", remainingSeconds: 60, autoConfirm: true }}
          onSave={onSave}
          onConfirm={onConfirm}
          pendingConfirm={false}
          pendingSave={false}
        />
      </AppProviders>,
    );

    await user.clear(screen.getByDisplayValue("Original task"));
    await user.type(screen.getByPlaceholderText("Task title"), "Updated task");
    await user.click(screen.getByRole("button", { name: "Confirm and Start Research" }));

    await waitFor(() => expect(onSave).toHaveBeenCalled());
    expect(onConfirm).not.toHaveBeenCalled();
    expect(await screen.findByText(/Save failed: dag save failed/)).toBeInTheDocument();
  });

  it("keeps DAG dirty when an older save resolves after a newer edit", async () => {
    const user = userEvent.setup();
    let resolveSave: (() => void) | undefined;
    const onSave = vi.fn().mockImplementation(
      () => new Promise<void>((resolve) => {
        resolveSave = resolve;
      }),
    );

    render(
      <AppProviders>
        <DAGPlanReviewPanel
          tasks={[
            {
              taskId: "T2",
              title: "Original task",
              description: "Original description",
              expectedOutput: "Original output",
              taskType: "research",
              priority: "medium",
              status: "pending",
              dependsOn: [],
              coverageIds: ["ci1"],
            },
          ]}
          review={{ deadlineAt: "2026-06-30T00:01:00Z", remainingSeconds: 60, autoConfirm: true }}
          onSave={onSave}
          onConfirm={vi.fn()}
          pendingConfirm={false}
          pendingSave={false}
        />
      </AppProviders>,
    );

    await user.clear(screen.getByDisplayValue("Original task"));
    await user.type(screen.getByPlaceholderText("Task title"), "First task edit");
    await user.click(screen.getByRole("button", { name: "Save Draft" }));
    await user.type(screen.getByPlaceholderText("Task description"), " plus second edit");
    resolveSave?.();

    await waitFor(() => expect(onSave).toHaveBeenCalledOnce());
    expect(screen.getByRole("button", { name: "Save Draft" })).toBeInTheDocument();
  });
});
