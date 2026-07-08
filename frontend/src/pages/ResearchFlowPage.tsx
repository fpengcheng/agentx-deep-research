import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AlertCircle, ArrowRight, CheckCircle2, Database, GitBranch, Globe2, ListChecks, MessageSquare, Save, Search, ShieldCheck, Sparkles, Timer } from "lucide-react";
import {
  useActiveResearchSession,
  useCancelResearchSession,
  useConfirmCoveragePlan,
  useConfirmDAGPlan,
  useCreateCoverageRerun,
  useCreateResearchSession,
  useResearchAssistantConversation,
  useResearchSession,
  useResearchSessions,
  useResearchSourceOptions,
  useReopenCoveragePlan,
  useRetryResearchSession,
  useSendResearchAssistantMessage,
  useUpdateCoveragePlan,
  useUpdateDAGPlan,
} from "@/features/research-flow/hooks";
import { useModelRouteDefaults } from "@/features/model-routes/api";
import {
  AutoConfirmCountdown,
  ResearchFlowStepper,
} from "@/features/research-flow/components";
import {
  mapAssistantActionToCoverageItem,
  mapAssistantActionToDAGTask,
  mapAssistantActionToEvidenceTarget,
} from "@/features/research-flow/mappers";
import type {
  AssistantAction,
  AssistantMessage,
  CreateResearchSessionInput,
  CoverageItem,
  DAGTask,
  ProcessEvent,
  ReportDetail,
  ResearchRunDetail,
  ResearchSessionSummary,
  ResearchSessionStartResponse,
  ResearchSessionView,
  ReviewWindow,
} from "@/features/research-flow/types";
import { ReportFollowupPanel } from "@/features/reports/ReportFollowupPanel";
import { useEvidenceDrawer } from "@/widgets/EvidenceDrawer";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ErrorState } from "@/shared/ui/ErrorState";
import { MarkdownContent } from "@/shared/markdown/MarkdownContent";
import {
  CancelAction,
  ProcessLogDrawer,
  ProcessProgressBar,
  ProcessStatusBadge,
  RetryAction,
} from "@/shared/ui/ProcessStatus";
import { ActionButton, ActionRouterLink } from "@/shared/ui/Primitives";

export function ResearchFlowPage() {
  const { workspaceId, sessionId } = useParams();
  const navigate = useNavigate();
  const activeQuery = useActiveResearchSession(workspaceId);
  const createSession = useCreateResearchSession(workspaceId);

  const effectiveSessionId = sessionId || activeQuery.data?.researchSessionId;
  const hasActiveSession = Boolean(effectiveSessionId);

  const query = useResearchSession(workspaceId, effectiveSessionId);
  const sessionsQuery = useResearchSessions(workspaceId);
  const confirmCoverage = useConfirmCoveragePlan(workspaceId, effectiveSessionId);
  const confirmDAG = useConfirmDAGPlan(workspaceId, effectiveSessionId);
  const cancelSession = useCancelResearchSession(workspaceId, effectiveSessionId);
  const retrySession = useRetryResearchSession(workspaceId, effectiveSessionId);
  const reopenCoveragePlan = useReopenCoveragePlan(workspaceId, effectiveSessionId);
  const updateCoverage = useUpdateCoveragePlan(workspaceId, effectiveSessionId);
  const updateDAG = useUpdateDAGPlan(workspaceId, effectiveSessionId);

  const data = query.data;
  const coverageRerun = useCreateCoverageRerun(workspaceId, data?.researchRunId);
  const status = data?.status ?? "";
  const question = data?.question ?? "";

  const handleCancel = useCallback(() => {
    cancelSession.mutate();
  }, [cancelSession]);

  const handleRetry = useCallback(() => {
    retrySession.mutate();
  }, [retrySession]);

  const handleCreateSession = useCallback(async (input: CreateResearchSessionInput) => {
    const result = await createSession.mutateAsync(input);
    const newId = (result as ResearchSessionStartResponse).researchSessionId;
    navigate(`/workspaces/${workspaceId}/research/${newId}`, { replace: true });
  }, [createSession, navigate, workspaceId]);

  const handleStartCoverageRerun = useCallback(async (targetCoverageIds: string[]) => {
    const result = await coverageRerun.mutateAsync({
      targetCoverageIds,
      reason: "Report processing targeted coverage rerun",
    });
    if (result.childRunId) {
      navigate(`/workspaces/${workspaceId}/runs/${result.childRunId}`);
    }
    return result.childRunId;
  }, [coverageRerun, navigate, workspaceId]);

  if (!workspaceId) return <ErrorState error={new Error("Missing workspace")} />;

  if (activeQuery.isLoading) return <LoadingState label="Loading..." />;

  if (!hasActiveSession) {
    return (
      <div className="space-y-6">
        <QuestionInput workspaceId={workspaceId} onSubmit={handleCreateSession} pending={createSession.isPending} />
        <RecentResearchSessions
          workspaceId={workspaceId}
          sessions={sessionsQuery.data ?? []}
          loading={sessionsQuery.isLoading}
          error={sessionsQuery.isError ? sessionsQuery.error : null}
        />
      </div>
    );
  }

  if (query.isError) return <ErrorState error={query.error} />;
  if (query.isLoading || !data) return <LoadingState label="Loading research session..." />;

  return (
    <div className="mx-auto max-w-[1320px] space-y-5">
      <ResearchSessionOverview
        data={data}
        sessionId={effectiveSessionId}
        onCancel={handleCancel}
      />

      <ResearchFlowStepper status={status} />

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
        <CurrentStagePanel
          data={data}
          status={status}
          workspaceId={workspaceId}
          onConfirmCoverage={() => confirmCoverage.mutate()}
          onConfirmDAG={() => confirmDAG.mutate()}
          onUpdateCoverage={async (items) => { await updateCoverage.mutateAsync(items); }}
          onUpdateDAG={async (tasks) => { await updateDAG.mutateAsync(tasks); }}
          onRetry={() => retrySession.mutate()}
          onCancel={() => cancelSession.mutate()}
          onReopenCoveragePlan={() => reopenCoveragePlan.mutate()}
          onNavigate={(path) => navigate(path)}
          pendingConfirmCoverage={confirmCoverage.isPending}
          pendingConfirmDAG={confirmDAG.isPending}
          pendingUpdateCoverage={updateCoverage.isPending}
          pendingUpdateDAG={updateDAG.isPending}
          pendingRetry={retrySession.isPending}
          pendingCancel={cancelSession.isPending}
          pendingReopenCoveragePlan={reopenCoveragePlan.isPending}
          pendingCoverageRerun={coverageRerun.isPending}
          onStartCoverageRerun={handleStartCoverageRerun}
        />
        <ResearchAssistantPanel
          workspaceId={workspaceId}
          sessionId={effectiveSessionId}
          status={status}
          data={data}
          onAddCoverageItem={async (item) => {
            await updateCoverage.mutateAsync([...data.coverageItems, item]);
          }}
          onAddDAGTask={async (task) => {
            await updateDAG.mutateAsync([...data.dagTasks, task]);
          }}
        />
      </div>
    </div>
  );
}

export { ResearchFlowStepper };

function researchPhaseLabel(status: string) {
  if (status.startsWith("coverage_plan")) return "Coverage planning";
  if (status.startsWith("dag_plan")) return "DAG planning";
  if (status.startsWith("research")) return "Research execution";
  if (status.startsWith("report")) return "Report processing";
  if (status === "completed") return "Completed";
  if (status === "failed") return "Needs attention";
  if (status === "cancelled") return "Cancelled";
  return "Research Flow";
}

function sourcePolicySummary(data: ResearchSessionView) {
  if (data.allowExternalSearch || data.sourceScopeMode === "external_allowed") {
    return {
      label: "External search enabled",
      detail: "User explicitly allowed web search",
      tone: "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]",
      icon: <Globe2 className="h-4 w-4" />,
    };
  }
  if (data.sourceScopeMode === "explicit") {
    return {
      label: "Selected workspace sources",
      detail: `${data.selectedWorkspaceSourceIds.length} selected`,
      tone: "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]",
      icon: <Search className="h-4 w-4" />,
    };
  }
  return {
    label: "Workspace-only sources",
    detail: "No external fallback",
    tone: "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]",
    icon: <ShieldCheck className="h-4 w-4" />,
  };
}

function ResearchSessionOverview({
  data,
  sessionId,
  onCancel,
}: {
  data: ResearchSessionView;
  sessionId?: string;
  onCancel: () => void;
}) {
  const policy = sourcePolicySummary(data);
  const cancellable = ["coverage_plan_generating", "coverage_plan_review", "dag_plan_generating", "dag_plan_review"].includes(data.status);
  const activeReview = data.review?.deadlineAt ? data.review : null;
  const coverageTotal = data.coverageItems.length;
  const taskTotal = data.dagTasks.length || data.researchRunDetail.taskItems.length;
  const evidenceTotal = data.researchRunDetail.evidenceTotal || data.reportDetail.evidenceTotal;
  const citationTotal = data.reportDetail.citationCount;

  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-[var(--agentx-primary)] px-2 py-1 text-xs font-semibold uppercase tracking-wide text-white">
                Research Flow
              </span>
              <span className="text-sm font-medium text-[var(--agentx-ink-muted)]">{researchPhaseLabel(data.status)}</span>
            </div>
            <h1 className="mt-3 max-w-4xl text-2xl font-semibold leading-tight tracking-tight text-[var(--agentx-ink)]">
              {data.question || "Research Session"}
            </h1>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-[var(--agentx-ink-muted)]">
              <span>Session</span>
              <span className="rounded bg-[var(--agentx-surface)] px-1.5 py-0.5 font-mono ring-1 ring-inset ring-[var(--agentx-border)]">
                {(sessionId || data.researchSessionId).slice(0, 18)}
              </span>
              {data.researchRunId ? (
                <>
                  <span>Run</span>
                  <span className="rounded bg-[var(--agentx-surface)] px-1.5 py-0.5 font-mono ring-1 ring-inset ring-[var(--agentx-border)]">
                    {data.researchRunId.slice(0, 18)}
                  </span>
                </>
              ) : null}
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <ProcessStatusBadge status={data.status} />
            {activeReview ? <AutoConfirmCountdown deadlineAt={activeReview.deadlineAt} compact /> : null}
            {cancellable ? <CancelAction onClick={onCancel} /> : null}
          </div>
        </div>
      </div>

      <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-5">
        <div className={`rounded-[8px] border p-3 shadow-[var(--agentx-shadow-tight)] ${policy.tone}`}>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase">
            {policy.icon}
            Source policy
          </div>
          <div className="mt-2 text-sm font-semibold">{policy.label}</div>
          <div className="mt-1 text-xs opacity-80">{policy.detail}</div>
        </div>
        <OverviewMetric label="Coverage" value={coverageTotal} helper={data.coveragePlanId ? "planned" : "pending"} />
        <OverviewMetric label="Task Count" value={taskTotal} helper={data.dagPlanId || data.dagTasks.length ? "planned" : "pending"} />
        <OverviewMetric label="Evidence" value={evidenceTotal} helper={evidenceTotal ? "collected" : "pending"} />
        <OverviewMetric label="Citations" value={citationTotal} helper={citationTotal ? "mapped" : "pending"} />
      </div>
    </section>
  );
}

function OverviewMetric({
  label,
  value,
  helper,
}: {
  label: string;
  value: number;
  helper: string;
}) {
  return (
    <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
      <div className="text-xs font-medium uppercase tracking-wide text-[var(--agentx-ink-faint)]">{label}</div>
      <div className="mt-1 font-mono text-2xl font-semibold tracking-tight text-[var(--agentx-ink)]">{value}</div>
      <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{helper}</div>
    </div>
  );
}

function CurrentStagePanel(props: {
  data: ResearchSessionView;
  status: string;
  workspaceId: string;
  onConfirmCoverage: () => void;
  onConfirmDAG: () => void;
  onUpdateCoverage: (items: CoverageItem[]) => Promise<void>;
  onUpdateDAG: (tasks: DAGTask[]) => Promise<void>;
  onRetry: () => void;
  onCancel: () => void;
  onReopenCoveragePlan: () => void;
  onNavigate: (path: string) => void;
  pendingConfirmCoverage: boolean;
  pendingConfirmDAG: boolean;
  pendingUpdateCoverage: boolean;
  pendingUpdateDAG: boolean;
  pendingRetry: boolean;
  pendingCancel: boolean;
  pendingReopenCoveragePlan: boolean;
  pendingCoverageRerun: boolean;
  onStartCoverageRerun: (targetCoverageIds: string[]) => Promise<string | undefined>;
}) {
  const { data, status, workspaceId, onConfirmCoverage, onConfirmDAG, onUpdateCoverage, onUpdateDAG, onRetry, onCancel, onReopenCoveragePlan, onNavigate, pendingConfirmCoverage, pendingConfirmDAG, pendingUpdateCoverage, pendingUpdateDAG, pendingRetry, pendingCancel, pendingReopenCoveragePlan, pendingCoverageRerun, onStartCoverageRerun } = props;

  if (status === "coverage_plan_generating" || status === "coverage_plan_confirming") {
    return <GeneratingPanel label="Coverage Plan" />;
  }

  if (status === "coverage_plan_review") {
    return (
      <CoveragePlanReviewPanel
        items={data.coverageItems}
        review={data.review}
        generationMethod={data.coveragePlanGenerationMethod}
        generationMetadata={data.coveragePlanGenerationMetadata}
        onConfirm={onConfirmCoverage}
        onSave={onUpdateCoverage}
        pendingConfirm={pendingConfirmCoverage}
        pendingSave={pendingUpdateCoverage}
      />
    );
  }

  if (status === "dag_plan_generating" || status === "dag_plan_confirming") {
    return <GeneratingPanel label="DAG Plan" />;
  }

  if (status === "dag_plan_review") {
    return (
      <DAGPlanReviewPanel
        tasks={data.dagTasks}
        review={data.review}
        onConfirm={onConfirmDAG}
        onSave={onUpdateDAG}
        pendingConfirm={pendingConfirmDAG}
        pendingSave={pendingUpdateDAG}
      />
    );
  }

  if (status === "research_run_starting" || status === "research_running") {
    const run = data.researchRun;
    const runId = data.researchRunId;
    return (
      <ResearchRunningPanel
        runId={runId}
        runStatus={String(run.status ?? status)}
        runDetail={data.researchRunDetail}
        workspaceId={workspaceId}
        onOpenFullDetails={() => onNavigate(`/workspaces/${workspaceId}/runs/${runId}`)}
      />
    );
  }

  if (status === "research_completed") {
    return <GeneratingPanel label="Report" subLabel="Preparing report generation..." />;
  }

  if (status === "report_generating") {
    return <GeneratingPanel label="Report" subLabel="Report worker is generating the report..." />;
  }

  if (status === "report_processing") {
    const reportId = data.reportVersionId;
    return (
      <ReportProcessingPanel
        reportId={reportId}
        reportStatus={data.reportStatus}
        reportDetail={data.reportDetail}
        rootRunId={data.researchRunId}
        coverageItems={data.coverageItems}
        workspaceId={workspaceId}
        pendingCoverageRerun={pendingCoverageRerun}
        onStartCoverageRerun={onStartCoverageRerun}
        onOpenFullReport={() => onNavigate(`/workspaces/${workspaceId}/reports/${reportId}`)}
      />
    );
  }

  if (status === "completed") {
    const reportId = data.reportVersionId;
    if (reportId && data.reportDetail.finalReport) {
      return (
        <ReportProcessingPanel
          reportId={reportId}
          reportStatus={data.reportStatus || "completed"}
          reportDetail={data.reportDetail}
          rootRunId={data.researchRunId}
          coverageItems={data.coverageItems}
          workspaceId={workspaceId}
          pendingCoverageRerun={pendingCoverageRerun}
          onStartCoverageRerun={onStartCoverageRerun}
          onOpenFullReport={() => onNavigate(`/workspaces/${workspaceId}/reports/${reportId}`)}
        />
      );
    }
    return (
      <div className="agentx-panel p-6 text-center">
        <h2 className="text-lg font-semibold text-[var(--agentx-ink)]">Research Complete</h2>
        <p className="mt-2 text-sm text-[var(--agentx-ink-muted)]">Your research report is ready.</p>
        {reportId && (
          <button onClick={() => onNavigate(`/workspaces/${workspaceId}/reports/${reportId}`)} className="mt-4 rounded-md bg-[var(--agentx-primary)] px-4 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-accent)]">
            View Report
          </button>
        )}
      </div>
    );
  }

  if (status === "failed") {
    return (
      <ResearchFailurePanel
        data={data}
        workspaceId={workspaceId}
        onRetry={onRetry}
        onCancel={onCancel}
        onReopenCoveragePlan={onReopenCoveragePlan}
        onNavigate={onNavigate}
        pendingRetry={pendingRetry}
        pendingCancel={pendingCancel}
        pendingReopenCoveragePlan={pendingReopenCoveragePlan}
        pendingCoverageRerun={pendingCoverageRerun}
        onStartCoverageRerun={onStartCoverageRerun}
      />
    );
  }

  if (status === "cancelled") {
    return (
      <div className="agentx-panel p-6 text-center">
        <h2 className="text-lg font-semibold text-[var(--agentx-ink-muted)]">Research Cancelled</h2>
      </div>
    );
  }

  return <GeneratingPanel label="Processing" subLabel={`Status: ${status}`} />;
}

export function ResearchFailurePanel({
  data,
  workspaceId,
  onRetry,
  onCancel,
  onReopenCoveragePlan,
  onNavigate,
  pendingRetry,
  pendingCancel,
  pendingReopenCoveragePlan,
  pendingCoverageRerun,
  onStartCoverageRerun,
}: {
  data: ResearchSessionView;
  workspaceId: string;
  onRetry: () => void;
  onCancel: () => void;
  onReopenCoveragePlan: () => void;
  onNavigate: (path: string) => void;
  pendingRetry: boolean;
  pendingCancel: boolean;
  pendingReopenCoveragePlan: boolean;
  pendingCoverageRerun: boolean;
  onStartCoverageRerun: (targetCoverageIds: string[]) => Promise<string | undefined>;
}) {
  const [rerunError, setRerunError] = useState<string | null>(null);
  const failedStage = data.failedStage || "unknown";
  const errorMessage = data.errorMessage || "Unknown error";
  const runId = data.researchRunId;
  const verificationId = data.verificationId || data.reportDetail.verificationRuns[0]?.verificationRunId || "";
  const diagnosticErrors = data.errors.filter((event) => {
    const message = event.message.trim();
    return message && message !== errorMessage;
  });
  const targetCoverageIds = Array.from(
    new Set(
      data.coverageItems
        .filter((item) => {
          const normalized = item.status.toLowerCase();
          return ["weak", "missing", "pending", "contradicted", "failed"].includes(normalized) || item.evidenceCount <= 0;
        })
        .map((item) => item.coverageItemId || item.itemKey)
        .filter(Boolean),
    ),
  );
  const canReopenCoverage = failedStage === "dag_plan_generating";
  const retryLabel = failedStage === "dag_plan_generating"
    ? "Retry DAG Plan"
    : failedStage === "report_generating"
      ? "Retry Report"
      : failedStage === "coverage_plan_confirming"
        ? "Retry Save"
        : failedStage === "dag_plan_confirming"
          ? "Retry Validation"
          : "Retry";

  const startTargetedRerun = async () => {
    if (targetCoverageIds.length === 0) return;
    try {
      setRerunError(null);
      await onStartCoverageRerun(targetCoverageIds);
    } catch (error) {
      setRerunError((error as Error)?.message || "Targeted rerun failed");
    }
  };

  return (
    <div className="agentx-panel space-y-5 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[var(--agentx-danger)]">{failureTitle(failedStage)}</h2>
          <p className="mt-2 text-sm text-[var(--agentx-ink-muted)]">{failureHelpText(failedStage)}</p>
        </div>
        <ProcessStatusBadge status="failed" />
      </div>

      <div className="rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] p-4 text-sm">
        <dl className="grid gap-2 sm:grid-cols-2">
          <div>
            <dt className="text-xs font-medium uppercase text-[var(--agentx-danger)]">Stage</dt>
            <dd className="mt-1 font-mono text-[var(--agentx-ink)]">{failedStage}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium uppercase text-[var(--agentx-danger)]">Error</dt>
            <dd className="mt-1 text-[var(--agentx-ink)]">{errorMessage}</dd>
          </div>
        </dl>
      </div>

      {diagnosticErrors.length > 0 ? (
        <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-4">
          <div className="text-xs font-semibold uppercase tracking-wide text-[var(--agentx-danger)]">
            Diagnostics
          </div>
          <div className="mt-3 space-y-2">
            {diagnosticErrors.slice(0, 5).map((event) => (
              <div key={event.eventId || `${event.eventType}:${event.message}`} className="rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-sm text-[var(--agentx-ink)]">
                <div className="font-medium">{event.message}</div>
                <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-[var(--agentx-danger)]">
                  <span className="rounded bg-[var(--agentx-surface)] px-1.5 py-0.5">{event.eventType}</span>
                  {event.source ? <span className="rounded bg-[var(--agentx-surface)] px-1.5 py-0.5">{event.source}</span> : null}
                  {event.stage ? <span className="rounded bg-[var(--agentx-surface)] px-1.5 py-0.5">{event.stage}</span> : null}
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      <div className="flex flex-wrap gap-3">
        {data.retryable ? (
          <RetryAction onClick={onRetry} disabled={pendingRetry} label={pendingRetry ? "Retrying..." : retryLabel} />
        ) : null}
        {canReopenCoverage ? (
          <button
            type="button"
            onClick={onReopenCoveragePlan}
            disabled={pendingReopenCoveragePlan}
            className="rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-surface)] px-4 py-2 text-sm font-medium text-[var(--agentx-danger)] hover:bg-[var(--agentx-danger-soft)] disabled:opacity-50"
          >
            {pendingReopenCoveragePlan ? "Opening..." : "Back to Coverage Plan"}
          </button>
        ) : null}
        {["coverage_plan_generating", "dag_plan_generating"].includes(failedStage) ? (
          <CancelAction onClick={onCancel} disabled={pendingCancel} label={pendingCancel ? "Cancelling..." : "Cancel"} />
        ) : null}
        {failedStage === "coverage_plan_generating" ? (
          <button
            type="button"
            onClick={() => onNavigate(`/workspaces/${workspaceId}/research`)}
            className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-2 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]"
          >
            Edit Question
          </button>
        ) : null}
        {failedStage === "research_running" && runId ? (
          <button
            type="button"
            onClick={() => onNavigate(`/workspaces/${workspaceId}/runs/${runId}`)}
            className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-2 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]"
          >
            Open Full Run Details
          </button>
        ) : null}
        {failedStage === "research_running" && runId ? (
          <button
            type="button"
            onClick={() => void startTargetedRerun()}
            disabled={targetCoverageIds.length === 0 || pendingCoverageRerun}
            className="rounded-md bg-[var(--agentx-warning)] px-4 py-2 text-sm font-medium text-white hover:brightness-95 disabled:opacity-50"
          >
            {pendingCoverageRerun ? "Starting rerun..." : "Start Targeted Rerun"}
          </button>
        ) : null}
        {failedStage === "report_generating" && runId ? (
          <button
            type="button"
            onClick={() => onNavigate(`/workspaces/${workspaceId}/runs/${runId}`)}
            className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-2 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]"
          >
            Open Run Details
          </button>
        ) : null}
        {failedStage === "verifier" && verificationId ? (
          <button
            type="button"
            onClick={() => onNavigate(`/workspaces/${workspaceId}/verifier/${verificationId}`)}
            className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-2 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]"
          >
            Open Verifier
          </button>
        ) : null}
        {!runId && !["coverage_plan_generating", "dag_plan_generating"].includes(failedStage) ? (
          <button
            type="button"
            onClick={() => onNavigate(`/workspaces/${workspaceId}/runs`)}
            className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-2 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]"
          >
            View Runs
          </button>
        ) : null}
      </div>
      {failedStage === "research_running" && targetCoverageIds.length === 0 ? (
        <p className="text-xs text-[var(--agentx-danger)]">No target coverage ids are available yet. Open full run details to inspect failed tasks.</p>
      ) : null}
      {rerunError ? (
        <div className="rounded border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-xs text-[var(--agentx-danger)]">
          {rerunError}
        </div>
      ) : null}
    </div>
  );
}

function failureTitle(stage: string) {
  if (stage === "coverage_plan_generating") return "Coverage Plan Generation Failed";
  if (stage === "coverage_plan_confirming") return "Coverage Plan Save Failed";
  if (stage === "dag_plan_generating") return "DAG Plan Generation Failed";
  if (stage === "dag_plan_confirming") return "DAG Plan Validation Failed";
  if (stage === "research_running") return "Run Failed";
  if (stage === "report_generating") return "Report Generation Failed";
  if (stage === "verifier") return "Verifier Failed";
  return "Research Failed";
}

function failureHelpText(stage: string) {
  if (stage === "coverage_plan_generating") return "Retry generation, edit the question, or cancel this session.";
  if (stage === "coverage_plan_confirming") return "The latest Coverage draft could not be saved or confirmed. Retry save before continuing.";
  if (stage === "dag_plan_generating") return "Retry DAG generation from the current Coverage Plan, or reopen Coverage Plan review.";
  if (stage === "dag_plan_confirming") return "Review the validation error, then retry after the draft is corrected.";
  if (stage === "research_running") return "Open the run details to inspect failed tasks or start a targeted rerun.";
  if (stage === "report_generating") return "Retry report generation or inspect the completed research run.";
  if (stage === "verifier") return "The report can remain available while verifier recovery runs separately.";
  return "Use the recovery actions below to continue this research session.";
}

function GeneratingPanel({ label, subLabel }: { label: string; subLabel?: string }) {
  return (
    <div className="agentx-panel">
      <div className="agentx-panel-header px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-[var(--agentx-accent)]">Current stage</p>
            <h2 className="mt-1 text-lg font-semibold text-[var(--agentx-ink)]">Generating {label}...</h2>
            <p className="mt-1 text-sm leading-6 text-[var(--agentx-ink-muted)]">
              {subLabel || "The backend worker is preparing the next review step."}
            </p>
          </div>
          <ProcessStatusBadge status="generating" label={`Generating ${label}`} />
        </div>
      </div>
      <div className="space-y-5 p-5">
        <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-4">
          <ProcessProgressBar indeterminate />
          <div className="mt-3 grid gap-3 sm:grid-cols-3">
            <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
              <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Stage</div>
              <div className="mt-1 text-sm font-semibold text-[var(--agentx-ink)]">{label}</div>
            </div>
            <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
              <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Control</div>
              <div className="mt-1 text-sm font-semibold text-[var(--agentx-ink)]">Backend-owned</div>
            </div>
            <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
              <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Next</div>
              <div className="mt-1 text-sm font-semibold text-[var(--agentx-ink)]">Review draft</div>
            </div>
          </div>
        </div>
        <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-4 py-3 text-sm text-[var(--agentx-ink-muted)]">
          Worker heartbeat: waiting for the next session state.
        </div>
      </div>
    </div>
  );
}

function formatCoverageGenerationMethod(method?: string) {
  if (method === "llm_draft") return "LLM draft";
  if (method === "llm_revision") return "LLM revision";
  if (method === "system_draft") return "System draft";
  if (method === "manual") return "Manual";
  return method || "";
}

export function CoveragePlanReviewPanel({ items, review, generationMethod, generationMetadata, onConfirm, onSave, pendingConfirm, pendingSave }: {
  items: CoverageItem[];
  review: ReviewWindow;
  generationMethod?: string;
  generationMetadata?: Record<string, unknown>;
  onConfirm: () => void;
  onSave: (items: CoverageItem[]) => Promise<void>;
  pendingConfirm: boolean;
  pendingSave: boolean;
}) {
  const [editedItems, setEditedItems] = useState<CoverageItem[]>(items);
  const [dirty, setDirty] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [localSaving, setLocalSaving] = useState(false);
  const editRevisionRef = useRef(0);
  const saving = pendingSave || localSaving;
  const generationLabel = formatCoverageGenerationMethod(generationMethod);
  const generationModel = typeof generationMetadata?.model === "string" ? generationMetadata.model : "";

  useEffect(() => {
    editRevisionRef.current += 1;
    setEditedItems(items);
    setDirty(false);
    setSaveError(null);
  }, [items]);

  const updateItem = (idx: number, field: string, value: string) => {
    editRevisionRef.current += 1;
    const updated = [...editedItems];
    updated[idx] = { ...updated[idx], [field]: value };
    setEditedItems(updated);
    setDirty(true);
    setSaveError(null);
  };

  const saveDraft = useCallback(async () => {
    if (!dirty) return true;
    const saveRevision = editRevisionRef.current;
    try {
      setSaveError(null);
      setLocalSaving(true);
      await onSave(editedItems);
      if (editRevisionRef.current !== saveRevision) {
        return false;
      }
      setDirty(false);
      return true;
    } catch (error) {
      if (editRevisionRef.current === saveRevision) {
        setSaveError((error as Error)?.message || "Save failed");
      }
      return false;
    } finally {
      setLocalSaving(false);
    }
  }, [dirty, editedItems, onSave]);

  useEffect(() => {
    if (!dirty) return;
    const timeout = window.setTimeout(() => {
      void saveDraft();
    }, 1000);
    return () => window.clearTimeout(timeout);
  }, [dirty, editedItems, saveDraft]);

  const handleSave = () => {
    void saveDraft();
  };

  const handleConfirm = async () => {
    const saved = await saveDraft();
    if (saved) onConfirm();
  };

  return (
    <div className="agentx-panel">
      <div className="agentx-panel-header px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-[var(--agentx-ink)]">Coverage Plan Review</h2>
            <p className="mt-1 text-sm leading-6 text-[var(--agentx-ink-muted)]">
              Review coverage questions and evidence expectations before DAG planning.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <SaveStatePill dirty={dirty} saving={saving} error={saveError} />
            {generationLabel ? (
              <span className="inline-flex items-center gap-1 rounded-md border border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-accent)]" title={generationModel || undefined}>
                <Sparkles className="h-3.5 w-3.5" />
                {generationLabel}{generationModel ? ` · ${generationModel}` : ""}
              </span>
            ) : null}
            <span className="rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-data)]">
              Backend auto-confirm
            </span>
            <span className="text-sm text-[var(--agentx-ink-muted)]">Auto-confirm in</span>
            <AutoConfirmCountdown deadlineAt={review.deadlineAt} />
          </div>
        </div>
      </div>
      <div className="space-y-3 p-4">
        {editedItems.map((item, idx) => (
          <div key={item.coverageItemId || item.itemKey || idx} className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-4 transition hover:border-[var(--agentx-accent)] hover:bg-[var(--agentx-accent-soft)]">
            <div className="flex flex-wrap items-start gap-3">
              <div className="rounded-md bg-[var(--agentx-data-soft)] px-2 py-1 font-mono text-xs font-semibold text-[var(--agentx-data)]">
                C{idx + 1}
              </div>
              <div className="min-w-0 flex-1">
                <input
                  className="w-full border-b border-[var(--agentx-border)] bg-transparent pb-2 text-base font-semibold text-[var(--agentx-ink)] focus:border-[var(--agentx-accent)] focus:outline-none"
                  value={item.title}
                  onChange={(e) => updateItem(idx, "title", e.target.value)}
                  placeholder="Coverage item title"
                />
                <textarea
                  aria-label={`Evidence scope for ${item.title || `coverage item ${idx + 1}`}`}
                  className="mt-3 w-full rounded-[7px] border border-dashed border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-sm leading-6 text-[var(--agentx-ink-muted)] placeholder:text-[var(--agentx-ink-faint)] focus:border-[var(--agentx-accent)] focus:bg-[var(--agentx-surface)] focus:outline-none focus:ring-2 focus:ring-[rgb(15_118_110_/_0.14)]"
                  rows={2}
                  value={item.description}
                  onChange={(e) => updateItem(idx, "description", e.target.value)}
                  placeholder="Add the evidence scope, comparison target, or source expectation for this coverage item."
                />
              </div>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2 pl-0 sm:pl-12">
              <span className="agentx-chip px-2 py-0.5">{item.priority}</span>
              <span className="agentx-chip px-2 py-0.5">{item.category}</span>
              <span className="agentx-chip px-2 py-0.5">{item.evidenceCount} evidence</span>
            </div>
          </div>
        ))}
        {saveError && (
          <div className="rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-sm text-[var(--agentx-danger)]">
            Save failed: {saveError}
          </div>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-5 py-4">
        <div className="text-xs text-[var(--agentx-ink-muted)]">
          Confirm forces one final save. Failed saves keep the review editable.
        </div>
        <div className="flex items-center gap-2">
        <button onClick={handleSave} disabled={!dirty || saving} className="inline-flex items-center gap-2 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-2 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)] disabled:opacity-50">
          <Save className="h-4 w-4" />
          {saving ? "Saving..." : dirty ? "Save Draft" : "Saved"}
        </button>
        <button onClick={handleConfirm} disabled={pendingConfirm || saving} className="rounded-md bg-[var(--agentx-primary)] px-4 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-accent)] disabled:opacity-50">
          {pendingConfirm ? "Confirming..." : "Confirm and Continue"}
        </button>
        </div>
      </div>
    </div>
  );
}

export function DAGPlanReviewPanel({ tasks, review, onConfirm, onSave, pendingConfirm, pendingSave }: {
  tasks: DAGTask[];
  review: ReviewWindow;
  onConfirm: () => void;
  onSave: (tasks: DAGTask[]) => Promise<void>;
  pendingConfirm: boolean;
  pendingSave: boolean;
}) {
  const [editedTasks, setEditedTasks] = useState<DAGTask[]>(tasks);
  const [dirty, setDirty] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [localSaving, setLocalSaving] = useState(false);
  const editRevisionRef = useRef(0);
  const saving = pendingSave || localSaving;

  useEffect(() => {
    editRevisionRef.current += 1;
    setEditedTasks(tasks);
    setDirty(false);
    setSaveError(null);
  }, [tasks]);

  const updateTask = (idx: number, field: string, value: string) => {
    editRevisionRef.current += 1;
    const updated = [...editedTasks];
    updated[idx] = { ...updated[idx], [field]: value };
    setEditedTasks(updated);
    setDirty(true);
    setSaveError(null);
  };

  const saveDraft = useCallback(async () => {
    if (!dirty) return true;
    const saveRevision = editRevisionRef.current;
    try {
      setSaveError(null);
      setLocalSaving(true);
      await onSave(editedTasks);
      if (editRevisionRef.current !== saveRevision) {
        return false;
      }
      setDirty(false);
      return true;
    } catch (error) {
      if (editRevisionRef.current === saveRevision) {
        setSaveError((error as Error)?.message || "Save failed");
      }
      return false;
    } finally {
      setLocalSaving(false);
    }
  }, [dirty, editedTasks, onSave]);

  useEffect(() => {
    if (!dirty) return;
    const timeout = window.setTimeout(() => {
      void saveDraft();
    }, 1000);
    return () => window.clearTimeout(timeout);
  }, [dirty, editedTasks, saveDraft]);

  const handleSave = () => {
    void saveDraft();
  };

  const handleConfirm = async () => {
    const saved = await saveDraft();
    if (saved) onConfirm();
  };

  return (
    <div className="agentx-panel">
      <div className="agentx-panel-header px-5 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-[var(--agentx-ink)]">DAG Plan Review</h2>
            <p className="mt-1 text-sm text-[var(--agentx-ink-muted)]">
              Check task dependencies and expected outputs before starting research.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <SaveStatePill dirty={dirty} saving={saving} error={saveError} />
            <span className="rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-data)]">
              Backend auto-confirm
            </span>
            <span className="text-sm text-[var(--agentx-ink-muted)]">Auto-confirm in</span>
            <AutoConfirmCountdown deadlineAt={review.deadlineAt} />
          </div>
        </div>
      </div>
      <div className="space-y-4 p-5">
      <DAGTaskGraph tasks={editedTasks} />
      <div className="space-y-3">
        {editedTasks.map((task, idx) => (
          <div key={task.taskId || idx} className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-4 transition hover:border-[var(--agentx-accent)] hover:bg-[var(--agentx-accent-soft)]">
            <div className="flex items-center gap-2">
              <span className="rounded-md bg-[var(--agentx-data-soft)] px-2 py-1 font-mono text-xs font-semibold text-[var(--agentx-data)]">{task.taskId || `T${idx+1}`}</span>
              <input
                className="min-w-0 flex-1 border-b border-[var(--agentx-border)] bg-transparent pb-1 text-sm font-semibold text-[var(--agentx-ink)] focus:border-[var(--agentx-accent)] focus:outline-none"
                value={task.title}
                onChange={(e) => updateTask(idx, "title", e.target.value)}
                placeholder="Task title"
              />
              <select
                className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1 text-xs font-medium text-[var(--agentx-ink-muted)] focus:border-[var(--agentx-accent)] focus:outline-none"
                value={task.priority}
                onChange={(e) => updateTask(idx, "priority", e.target.value)}
                aria-label={`Priority for ${task.taskId || `task ${idx + 1}`}`}
              >
                <option value="high">high</option>
                <option value="medium">medium</option>
                <option value="low">low</option>
              </select>
            </div>
            <textarea
              className="mt-2 w-full rounded-md border border-transparent bg-transparent px-0 py-1 text-sm leading-6 text-[var(--agentx-ink-muted)] focus:border-[var(--agentx-border)] focus:bg-[var(--agentx-surface)] focus:px-2 focus:outline-none"
              rows={2}
              value={task.description}
              onChange={(e) => updateTask(idx, "description", e.target.value)}
              placeholder="Task description"
            />
            <textarea
              className="mt-2 w-full rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 text-sm text-[var(--agentx-ink-muted)] focus:border-[var(--agentx-accent)] focus:outline-none"
              rows={2}
              value={task.expectedOutput}
              onChange={(e) => updateTask(idx, "expectedOutput", e.target.value)}
              placeholder="Expected output"
            />
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-[var(--agentx-ink-muted)]">
              <span className="agentx-chip px-2 py-0.5">type: {task.taskType}</span>
              <span className="agentx-chip px-2 py-0.5">depends: {task.dependsOn.length > 0 ? task.dependsOn.join(", ") : "none"}</span>
              <span className="agentx-chip px-2 py-0.5">coverage: {task.coverageIds.length > 0 ? task.coverageIds.join(", ") : "none"}</span>
            </div>
          </div>
        ))}
        {saveError && (
          <div className="rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-sm text-[var(--agentx-danger)]">
            Save failed: {saveError}
          </div>
        )}
      </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-5 py-4">
        <div className="text-xs text-[var(--agentx-ink-muted)]">
          Confirm validates the DAG before starting research.
        </div>
        <div className="flex items-center gap-2">
        <button onClick={handleSave} disabled={!dirty || saving} className="inline-flex items-center gap-2 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-2 text-sm font-medium text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)] disabled:opacity-50">
          <Save className="h-4 w-4" />
          {saving ? "Saving..." : dirty ? "Save Draft" : "Saved"}
        </button>
        <button onClick={handleConfirm} disabled={pendingConfirm || saving} className="rounded-md bg-[var(--agentx-primary)] px-4 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-accent)] disabled:opacity-50">
          {pendingConfirm ? "Confirming..." : "Confirm and Start Research"}
        </button>
        </div>
      </div>
    </div>
  );
}

function SaveStatePill({
  dirty,
  saving,
  error,
}: {
  dirty: boolean;
  saving: boolean;
  error: string | null;
}) {
  if (error) {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-danger)]">
        <AlertCircle className="h-3.5 w-3.5" />
        Save failed
      </span>
    );
  }
  if (saving) {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-data)]">
        <Save className="h-3.5 w-3.5" />
        Saving
      </span>
    );
  }
  if (dirty) {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-warning)]">
        <Save className="h-3.5 w-3.5" />
        Unsaved edits
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-accent)]">
      <CheckCircle2 className="h-3.5 w-3.5" />
      Saved
    </span>
  );
}

function DAGTaskGraph({ tasks }: { tasks: DAGTask[] }) {
  const taskIds = new Set(tasks.map((task, index) => task.taskId || `T${index + 1}`));
  const edges = tasks.flatMap((task, index) => {
    const target = task.taskId || `T${index + 1}`;
    return task.dependsOn.map((source) => ({ source, target, knownSource: taskIds.has(source) }));
  });

  return (
    <section className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-4">
      <div className="flex items-center gap-2">
        <GitBranch className="h-4 w-4 text-[var(--agentx-data)]" />
        <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Task Graph</h3>
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {tasks.map((task, index) => {
          const taskId = task.taskId || `T${index + 1}`;
          return (
            <div key={`${taskId}-${index}`} className="min-h-[124px] rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-semibold text-[var(--agentx-data)]">{taskId}</span>
                <ProcessStatusBadge status={task.status || "pending"} />
              </div>
              <div className="mt-2 line-clamp-2 text-sm font-medium text-[var(--agentx-ink)]">{task.title || "Untitled task"}</div>
              <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-[var(--agentx-ink-muted)]">
                <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5">priority: {task.priority || "medium"}</span>
                <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5">
                  depends: {task.dependsOn.length ? task.dependsOn.join(", ") : "none"}
                </span>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-[var(--agentx-data)]">
                {task.coverageIds.length > 0 ? (
                  task.coverageIds.map((coverageId) => (
                    <span key={`${taskId}-${coverageId}`} className="rounded bg-[var(--agentx-data-soft)] px-1.5 py-0.5">
                      coverage: {coverageId}
                    </span>
                  ))
                ) : (
                  <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5 text-[var(--agentx-ink-muted)]">coverage: none</span>
                )}
              </div>
            </div>
          );
        })}
      </div>
      <div className="mt-3 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3">
        <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Dependencies</div>
        {edges.length === 0 ? (
          <div className="mt-2 text-sm text-[var(--agentx-ink-muted)]">No dependencies</div>
        ) : (
          <div className="mt-2 flex flex-wrap gap-2">
            {edges.map((edge, index) => (
              <span
                key={`${edge.source}-${edge.target}-${index}`}
                className={`rounded-md px-2 py-1 font-mono text-xs ${
                  edge.knownSource ? "bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]" : "bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]"
                }`}
              >
                {edge.source} -&gt; {edge.target}
              </span>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

export function ResearchRunningPanel({ runId, runStatus, runDetail, workspaceId, onOpenFullDetails }: {
  runId: string;
  runStatus: string;
  runDetail: ResearchRunDetail;
  workspaceId: string;
  onOpenFullDetails: () => void;
}) {
  const coverageItems = runDetail.coverageItems.slice(0, 6);
  const taskItems = runDetail.taskItems.slice(0, 8);
  const events = runDetail.events.slice(0, 6);
  const artifacts = runDetail.artifacts;
  const completedTasks = taskItems.filter((task) => ["success", "completed", "SUCCESS"].includes(task.status)).length;

  return (
    <div className="agentx-panel space-y-5 p-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="h-6 w-6 animate-spin rounded-full border-4 border-[var(--agentx-data-soft)] border-t-[var(--agentx-data)]" />
          <div>
            <h2 className="text-lg font-semibold text-[var(--agentx-ink)]">Research Running</h2>
            <p className="text-xs text-[var(--agentx-ink-muted)]">Workspace {workspaceId.slice(0, 8)} · Run <span className="font-mono">{runId.slice(0, 16)}</span></p>
          </div>
        </div>
        <ProcessStatusBadge status={runStatus} />
      </div>

      <div className="grid gap-3 sm:grid-cols-4">
        <MetricTile label="Coverage" value={coverageItems.length} />
        <MetricTile label="Tasks" value={taskItems.length} helper={taskItems.length ? `${completedTasks} done` : undefined} />
        <MetricTile label="Evidence" value={runDetail.evidenceTotal} />
        <MetricTile label="Artifacts" value={artifacts.length} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="rounded-md border border-[var(--agentx-border)]">
          <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-4 py-3 text-sm font-semibold text-[var(--agentx-ink)]">DAG Tasks</div>
          <div className="divide-y divide-[var(--agentx-border)]">
            {taskItems.length === 0 && <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">Task progress will appear here once the run writes artifacts.</div>}
            {taskItems.map((task) => (
              <div key={task.taskId} className="flex items-center justify-between gap-3 px-4 py-3">
                <div className="min-w-0">
                  <div className="font-mono text-xs text-[var(--agentx-ink-muted)]">{task.taskId}</div>
                  <div className="mt-1 truncate text-xs text-[var(--agentx-ink-muted)]">
                    {task.coverageIds.length > 0 ? task.coverageIds.join(", ") : "No coverage link"}
                  </div>
                </div>
                <ProcessStatusBadge status={task.status} />
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-md border border-[var(--agentx-border)]">
          <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-4 py-3 text-sm font-semibold text-[var(--agentx-ink)]">Recent Events</div>
          <div className="divide-y divide-[var(--agentx-border)]">
            {events.length === 0 && <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">No run events recorded yet.</div>}
            {events.map((event) => (
              <div key={event.eventId} className="px-4 py-3 text-sm">
                <div className="font-medium text-[var(--agentx-ink)]">{event.eventType}</div>
                <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{event.createdAt.slice(0, 19)}</div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {coverageItems.length > 0 && (
        <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-4">
          <div className="mb-3 text-sm font-semibold text-[var(--agentx-ink)]">Coverage Progress</div>
          <div className="grid gap-2 md:grid-cols-2">
            {coverageItems.map((item) => (
              <div key={item.coverageItemId || item.itemKey} className="rounded border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="truncate text-sm font-medium text-[var(--agentx-ink)]">{item.title || item.itemKey}</div>
                  <ProcessStatusBadge status={item.status} />
                </div>
                <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{item.evidenceCount} evidence item(s)</div>
              </div>
            ))}
          </div>
        </div>
      )}

      <button onClick={onOpenFullDetails} className="rounded-md bg-[var(--agentx-primary)] px-4 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-accent)]">
        Open Full Run Details
      </button>
    </div>
  );
}

function MetricTile({ label, value, helper }: { label: string; value: number; helper?: string }) {
  return (
    <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-3">
      <div className="text-xs font-medium text-[var(--agentx-ink-muted)]">{label}</div>
      <div className="mt-1 text-xl font-semibold text-[var(--agentx-ink)]">{value}</div>
      {helper && <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{helper}</div>}
    </div>
  );
}

export function ReportProcessingPanel({
  reportId,
  reportStatus,
  reportDetail,
  rootRunId,
  coverageItems,
  workspaceId,
  pendingCoverageRerun,
  onStartCoverageRerun,
  onOpenFullReport,
}: {
  reportId: string;
  reportStatus: string;
  reportDetail: ReportDetail;
  rootRunId: string;
  coverageItems: CoverageItem[];
  workspaceId: string;
  pendingCoverageRerun: boolean;
  onStartCoverageRerun: (targetCoverageIds: string[]) => Promise<string | undefined>;
  onOpenFullReport: () => void;
}) {
  const { openEvidence } = useEvidenceDrawer();
  const [rerunError, setRerunError] = useState<string | null>(null);
  const citations = reportDetail.citations.slice(0, 12);
  const verifications = reportDetail.verificationRuns.slice(0, 4);
  const coverageIssueCount = reportDetail.coverageWeak + reportDetail.coverageMissing + reportDetail.coveragePending;
  const targetCoverageItems = coverageItems.filter((item) => {
    const normalized = item.status.toLowerCase();
    return (
      ["weak", "missing", "pending", "contradicted", "failed"].includes(normalized)
      || item.evidenceCount <= 0
    );
  });
  const targetCoverageIds = Array.from(
    new Set(
      targetCoverageItems
        .map((item) => item.coverageItemId || item.itemKey)
        .filter(Boolean),
    ),
  );

  const openCitation = (citationKey: string) => {
    openEvidence(workspaceId, {
      kind: "report_citation",
      reportVersionId: reportId,
      citationKey,
    });
  };

  const startCoverageRerun = async () => {
    if (targetCoverageIds.length === 0) return;
    try {
      setRerunError(null);
      await onStartCoverageRerun(targetCoverageIds);
    } catch (error) {
      setRerunError((error as Error)?.message || "Targeted rerun failed");
    }
  };

  return (
    <div className="agentx-panel space-y-5 p-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-[var(--agentx-ink)]">Report Processing</h2>
          <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Report <span className="font-mono">{reportId.slice(0, 16)}</span></p>
        </div>
        <ProcessStatusBadge status={reportDetail.reportStatus || reportStatus} />
      </div>

      <div className="grid gap-3 sm:grid-cols-4">
        <MetricTile label="Citations" value={reportDetail.citationCount} />
        <MetricTile label="Evidence" value={reportDetail.evidenceTotal} />
        <MetricTile label="Coverage" value={reportDetail.coverageCovered} helper={`${reportDetail.coverageTotal} total`} />
        <MetricTile label="Verifier" value={verifications.length} />
      </div>

      {(coverageIssueCount > 0 || targetCoverageItems.length > 0) && (
        <div className="rounded-md border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="text-sm font-semibold text-[var(--agentx-warning)]">Coverage needs attention</div>
              <div className="mt-1 text-xs text-[var(--agentx-warning)]">
                {reportDetail.coverageWeak} weak · {reportDetail.coverageMissing} missing · {reportDetail.coveragePending} pending
              </div>
              {targetCoverageItems.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {targetCoverageItems.slice(0, 6).map((item) => (
                    <span key={item.coverageItemId || item.itemKey} className="rounded bg-[var(--agentx-surface)] px-2 py-0.5 text-xs text-[var(--agentx-warning)]">
                      {item.title || item.itemKey}
                    </span>
                  ))}
                </div>
              ) : (
                <p className="mt-2 text-xs text-[var(--agentx-warning)]">
                  No coverage item ids were available in this view yet.
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={() => void startCoverageRerun()}
              disabled={!rootRunId || targetCoverageIds.length === 0 || pendingCoverageRerun}
              className="rounded-md bg-[var(--agentx-warning)] px-3 py-2 text-xs font-medium text-white hover:brightness-95 disabled:opacity-50"
            >
              {pendingCoverageRerun ? "Starting rerun..." : "Start Targeted Rerun"}
            </button>
          </div>
          {rerunError ? (
            <div className="mt-3 rounded border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-xs text-[var(--agentx-danger)]">
              {rerunError}
            </div>
          ) : null}
        </div>
      )}

      {citations.length > 0 && (
        <div>
          <div className="mb-2 text-sm font-semibold text-[var(--agentx-ink)]">Citation Map</div>
          <div className="flex flex-wrap gap-2">
            {citations.map((citation, index) => (
              <button
                key={`${citation.marker || citation.citationKey || index}-${index}`}
                type="button"
                onClick={() => openCitation(citation.citationKey || String(index + 1))}
                className="rounded-md border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-data)] hover:bg-[var(--agentx-primary-soft)]"
              >
                {citation.marker || citation.citationKey || `Citation ${index + 1}`}
              </button>
            ))}
          </div>
        </div>
      )}

      <article className="prose prose-sm max-w-none rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-5">
        {reportDetail.finalReport ? (
          <MarkdownContent>{reportDetail.finalReport}</MarkdownContent>
        ) : (
          <p className="text-[var(--agentx-ink-muted)]">Report content is being materialized.</p>
        )}
      </article>

      {verifications.length > 0 && (
        <div className="rounded-md border border-[var(--agentx-border)]">
          <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-4 py-3 text-sm font-semibold text-[var(--agentx-ink)]">Verifier Summary</div>
          <div className="divide-y divide-[var(--agentx-border)]">
            {verifications.map((verification) => (
              <div key={verification.verificationRunId} className="flex items-center justify-between px-4 py-3 text-sm">
                <div>
                  <div className="font-medium text-[var(--agentx-ink)]">{verification.verifierMode}</div>
                  <div className="text-xs text-[var(--agentx-ink-muted)]">{verification.findingCount} finding(s)</div>
                </div>
                <ProcessStatusBadge status={verification.status} />
              </div>
            ))}
          </div>
        </div>
      )}

      {reportId ? (
        <div id="report-followup-panel">
          <ReportFollowupPanel
            workspaceId={workspaceId}
            reportVersionId={reportId}
            followupContexts={reportDetail.followupContexts}
          />
        </div>
      ) : null}

      <button onClick={onOpenFullReport} className="rounded-md bg-[var(--agentx-primary)] px-4 py-2 text-sm font-medium text-white hover:bg-[var(--agentx-accent)]">
        Open Full Report
      </button>
    </div>
  );
}

function QuestionInput({
  workspaceId,
  onSubmit,
  pending,
}: {
  workspaceId: string;
  onSubmit: (input: CreateResearchSessionInput) => void;
  pending: boolean;
}) {
  const [question, setQuestion] = useState("");
  const [depth, setDepth] = useState<CreateResearchSessionInput["depth"]>("deep");
  const [reviewMode, setReviewMode] = useState<CreateResearchSessionInput["review_mode"]>("guided");
  const [sourceScope, setSourceScope] = useState<CreateResearchSessionInput["source_scope"]>("web_for_gaps");
  const [baseModel, setBaseModel] = useState("deepseek:deepseek-v4-flash");
  const [sourceScopeMode, setSourceScopeMode] = useState("all_ready");
  const [selectedSourceIds, setSelectedSourceIds] = useState<string[]>([]);
  const sourceOptionsQuery = useResearchSourceOptions(workspaceId);
  const modelRoutesQuery = useModelRouteDefaults();
  const readySources = sourceOptionsQuery.data.filter((source) => source.ready);
  const readySourceIds = readySources.map((source) => source.id);
  const readySourceKey = readySourceIds.join("|");
  const selectedCount = sourceScopeMode === "explicit" ? selectedSourceIds.length : readySources.length;
  const externalSearchEnabled = sourceScope === "workspace_web" || sourceScope === "web_for_gaps";
  const sourceScopeLabel = {
    workspace_only: "Workspace Only",
    workspace_web: "Workspace + Web",
    web_for_gaps: "Web For Gaps",
  }[sourceScope ?? "web_for_gaps"];
  const sourceScopeDetail = {
    workspace_only: "Use only ready workspace evidence. No web fallback.",
    workspace_web: "Use workspace evidence and allow external web discovery.",
    web_for_gaps: "Start from workspace evidence, then use web search for coverage gaps.",
  }[sourceScope ?? "web_for_gaps"];
  const workspaceSourceSetLabel = sourceScopeMode === "explicit"
    ? "Specific sources"
    : "All ready sources";
  const explicitSelectionEmpty = sourceScopeMode === "explicit" && selectedSourceIds.length === 0;
  const workspaceOnlyWithoutSources = sourceScope === "workspace_only" && selectedCount === 0;
  const startDisabledReason = !question.trim()
    ? "Enter a research question."
    : pending
      ? "Research session is starting."
      : explicitSelectionEmpty
        ? "Select at least one ready workspace source, or switch to all ready sources."
        : workspaceOnlyWithoutSources
          ? "Workspace-only research needs at least one ready source. Upload a source or allow web search."
          : null;
  const defaultBaseModel = modelRoutesQuery.data?.defaultBaseModel ?? "deepseek:deepseek-v4-flash";
  const configuredModels = (modelRoutesQuery.data?.catalog ?? []).filter((model) => (
    model.configured || model.status === "available"
  ));
  const modelOptions = configuredModels.length > 0
    ? configuredModels
    : [{ model: defaultBaseModel, provider: "default", status: "default", configured: true }];
  const fallbackBaseModel = modelOptions[0]?.model ?? defaultBaseModel;
  const normalizedBaseModel = modelOptions.some((model) => model.model === baseModel)
    ? baseModel
    : fallbackBaseModel;
  useEffect(() => {
    if (defaultBaseModel && baseModel === "deepseek:deepseek-v4-flash") {
      setBaseModel(fallbackBaseModel);
    }
  }, [baseModel, defaultBaseModel, fallbackBaseModel]);
  useEffect(() => {
    const readyIds = new Set(readySourceIds);
    setSelectedSourceIds((current) => {
      const next = current.filter((id) => readyIds.has(id));
      return next.length === current.length ? current : next;
    });
  }, [readySourceKey]);
  const selectSpecificSources = () => {
    setSourceScopeMode("explicit");
    setSelectedSourceIds((current) => (
      current.length > 0 ? current : readySourceIds
    ));
  };
  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (startDisabledReason) return;
    onSubmit({
      question: question.trim(),
      depth,
      review_mode: reviewMode,
      source_scope: sourceScope,
      model_matrix: {
        base_model: normalizedBaseModel,
        route_overrides: {},
      },
      source_scope_mode: sourceScopeMode,
      selected_workspace_source_ids: sourceScopeMode === "explicit" ? selectedSourceIds : [],
      allow_external_search: externalSearchEnabled,
    });
  };
  return (
    <div className="mx-auto grid max-w-[1320px] gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
      <form onSubmit={handleSubmit} className="agentx-panel">
        <div className="agentx-panel-header px-6 py-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex min-w-0 items-center gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[8px] bg-[var(--agentx-primary)] text-white shadow-[var(--agentx-shadow-tight)]">
              <Sparkles className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--agentx-accent)]">Open research ledger</p>
                <h1 className="text-2xl font-semibold tracking-tight text-[var(--agentx-ink)]">Ask a research question</h1>
                <p className="mt-1 max-w-2xl text-sm leading-6 text-[var(--agentx-ink-muted)]">
                  Define the run contract before AgentX builds coverage, DAG tasks, evidence, report, and verification traces.
                </p>
              </div>
            </div>
            <div className="grid grid-cols-3 gap-2 text-center text-xs">
              <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1.5">
                <div className="font-mono font-semibold text-[var(--agentx-ink)]">{readySources.length}</div>
                <div className="text-[var(--agentx-ink-faint)]">ready</div>
              </div>
              <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1.5">
                <div className="font-mono font-semibold text-[var(--agentx-ink)]">{selectedCount}</div>
                <div className="text-[var(--agentx-ink-faint)]">scoped</div>
              </div>
              <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1.5">
                <div className="font-mono font-semibold text-[var(--agentx-ink)]">{externalSearchEnabled ? "on" : "off"}</div>
                <div className="text-[var(--agentx-ink-faint)]">web</div>
              </div>
            </div>
          </div>
        </div>
        <div className="space-y-5 p-6">
          <textarea
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="What would you like to research?"
            rows={5}
            className="agentx-input min-h-36 px-4 py-3 text-base leading-7 placeholder:text-[var(--agentx-ink-faint)]"
          />

          <div className="grid gap-3 md:grid-cols-5">
            <RunChainStep icon={<MessageSquare className="h-4 w-4" />} label="Question" value={question.trim() ? "ready" : "missing"} />
            <RunChainStep icon={<Database className="h-4 w-4" />} label="Sources" value={workspaceSourceSetLabel} />
            <RunChainStep icon={<Globe2 className="h-4 w-4" />} label="Web" value={sourceScopeLabel} />
            <RunChainStep icon={<ListChecks className="h-4 w-4" />} label="Review" value={reviewMode ?? "guided"} />
            <RunChainStep icon={<ShieldCheck className="h-4 w-4" />} label="Verify" value={(depth ?? "deep").replace("verified_", "")} />
          </div>

          <div className="grid gap-3 md:grid-cols-4">
            <label className="block">
              <span className="agentx-field-label">Depth</span>
              <select
                value={depth}
                onChange={(event) => setDepth(event.target.value as CreateResearchSessionInput["depth"])}
                className="agentx-input mt-1 px-3 py-2 text-sm"
              >
                <option value="deep">Deep</option>
                <option value="verified_lite">Verified Lite</option>
                <option value="verified_standard">Verified Standard</option>
                <option value="verified_full">Verified Full</option>
              </select>
            </label>
            <label className="block">
              <span className="agentx-field-label">Review mode</span>
              <select
                value={reviewMode}
                onChange={(event) => setReviewMode(event.target.value as CreateResearchSessionInput["review_mode"])}
                className="agentx-input mt-1 px-3 py-2 text-sm"
              >
                <option value="guided">Guided</option>
                <option value="auto">Auto</option>
              </select>
            </label>
            <label className="block">
              <span className="agentx-field-label">Web policy</span>
              <select
                aria-label="Source scope"
                value={sourceScope}
                onChange={(event) => setSourceScope(event.target.value as CreateResearchSessionInput["source_scope"])}
                className="agentx-input mt-1 px-3 py-2 text-sm"
              >
                <option value="workspace_only">Workspace Only</option>
                <option value="workspace_web">Workspace + Web</option>
                <option value="web_for_gaps">Web For Gaps</option>
              </select>
              <span className="mt-1 block text-[11px] leading-4 text-[var(--agentx-ink-muted)]">{sourceScopeDetail}</span>
            </label>
            <label className="block">
              <span className="agentx-field-label">Base model</span>
              <select
                value={normalizedBaseModel}
                onChange={(event) => setBaseModel(event.target.value)}
                className="agentx-input mt-1 px-3 py-2 text-sm"
              >
                {modelOptions.map((model) => (
                  <option key={model.model} value={model.model}>
                    {model.model}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <SourceScopeOption
              active={sourceScopeMode === "all_ready"}
              icon={<ShieldCheck className="h-4 w-4" />}
              title="All ready workspace sources"
              description={`${readySources.length} ready workspace source${readySources.length === 1 ? "" : "s"}`}
              tone="emerald"
              onClick={() => setSourceScopeMode("all_ready")}
            />
            <SourceScopeOption
              active={sourceScopeMode === "explicit"}
              icon={<Search className="h-4 w-4" />}
              title="Selected workspace sources"
              description="Select a subset before running"
              tone="sky"
              onClick={selectSpecificSources}
            />
          </div>
          {readySources.length === 0 && (
            <div className="rounded-[7px] border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-3 py-2 text-sm leading-6 text-[var(--agentx-warning)]">
              No ready workspace sources are available. You can still run with web search, or{" "}
              <Link className="font-semibold underline underline-offset-2" to={`/workspaces/${workspaceId}/sources`}>
                upload sources
              </Link>{" "}
              before using workspace-only research.
            </div>
          )}
          {sourceScopeMode === "explicit" && (
            <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-3">
              <div className="mb-2 text-xs font-semibold text-[var(--agentx-ink-muted)]">Sources included in this run</div>
              <div className="max-h-44 space-y-2 overflow-y-auto">
                {readySources.length === 0 && <div className="text-sm text-[var(--agentx-ink-muted)]">No ready sources available yet.</div>}
                {readySources.map((source) => {
                  const id = source.id;
                  return (
                    <label key={id} className="flex items-center gap-2 rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 text-sm shadow-[var(--agentx-shadow-tight)]">
                      <input
                        type="checkbox"
                        checked={selectedSourceIds.includes(id)}
                        onChange={(event) => {
                          setSelectedSourceIds((current) =>
                            event.target.checked
                              ? [...current, id]
                              : current.filter((item) => item !== id),
                          );
                        }}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate">{source.title}</span>
                        <span className="block text-xs text-[var(--agentx-ink-muted)]">{source.sourceType} · {source.chunkCount} chunk{source.chunkCount === 1 ? "" : "s"}</span>
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--agentx-border)] pt-4">
            <div className="max-w-xl text-xs leading-5 text-[var(--agentx-ink-muted)]">
              <span className="font-semibold text-[var(--agentx-ink)]">
                {`${selectedCount} workspace source${selectedCount === 1 ? "" : "s"} in scope`}
              </span>
              <span> · {sourceScopeDetail}</span>
              {startDisabledReason ? (
                <div className="mt-1 text-[var(--agentx-warning)]" id="research-start-disabled-reason">
                  {startDisabledReason}
                </div>
              ) : null}
            </div>
            <ActionButton
              type="submit"
              disabled={Boolean(startDisabledReason)}
              aria-describedby={startDisabledReason ? "research-start-disabled-reason" : undefined}
              variant="primary"
              icon={ArrowRight}
            >
              {pending ? "Starting..." : "Start Research"}
            </ActionButton>
          </div>
        </div>
      </form>
      <aside className="space-y-3">
        <div className="agentx-panel p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-[var(--agentx-ink)]">
            <Database className="h-4 w-4 text-[var(--agentx-accent)]" />
            Workspace Knowledge
          </div>
          <div className="mt-4 grid grid-cols-2 gap-3 text-sm">
            <MetricBox label="Ready" value={readySources.length} />
            <MetricBox label="Selected" value={sourceScopeMode === "explicit" ? selectedSourceIds.length : "-"} />
          </div>
        </div>
        <div className="agentx-panel p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-[var(--agentx-ink)]">
            <ShieldCheck className="h-4 w-4 text-[var(--agentx-data)]" />
            Source Routing
          </div>
          <div className="mt-4 space-y-2 text-xs">
            <PolicyRow label="Web policy" value={sourceScopeLabel} />
            <PolicyRow label="Workspace set" value={workspaceSourceSetLabel} />
            <PolicyRow label="External search" value={externalSearchEnabled ? "Allowed" : "Blocked"} />
          </div>
        </div>
        <div className="agentx-panel p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-[var(--agentx-ink)]">
            <Timer className="h-4 w-4 text-[var(--agentx-warning)]" />
            Review Windows
          </div>
          <div className="mt-4 grid grid-cols-2 gap-3 text-sm">
            <MetricBox label="Coverage" value={reviewMode === "auto" ? "0s" : "60s"} />
            <MetricBox label="DAG" value={reviewMode === "auto" ? "0s" : "60s"} />
          </div>
        </div>
      </aside>
    </div>
  );
}

function RunChainStep({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div className="agentx-command-step">
      <div className="flex items-center gap-2 text-[var(--agentx-accent)]">
        {icon}
        <span className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[var(--agentx-ink-faint)]">{label}</span>
      </div>
      <div className="mt-2 truncate text-sm font-semibold text-[var(--agentx-ink)]">{value}</div>
    </div>
  );
}

function MetricBox({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
      <div className="font-mono text-lg font-semibold text-[var(--agentx-ink)]">{value}</div>
      <div className="text-xs text-[var(--agentx-ink-muted)]">{label}</div>
    </div>
  );
}

function PolicyRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="agentx-kv-row">
      <span className="text-[var(--agentx-ink-muted)]">{label}</span>
      <span className="max-w-[160px] truncate font-semibold text-[var(--agentx-ink)]">{value}</span>
    </div>
  );
}

function SourceScopeOption({
  active,
  icon,
  title,
  description,
  tone,
  onClick,
}: {
  active: boolean;
  icon: React.ReactNode;
  title: string;
  description: string;
  tone: "emerald" | "sky" | "amber";
  onClick: () => void;
}) {
  const activeClass = {
    emerald: "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)]",
    sky: "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)]",
    amber: "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)]",
  }[tone];
  const iconClass = active
    ? {
      emerald: "bg-[var(--agentx-accent)] text-white",
      sky: "bg-[var(--agentx-data)] text-white",
      amber: "bg-[var(--agentx-warning)] text-white",
    }[tone]
    : "bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]";
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-[8px] border p-3 text-left transition ${active ? activeClass : "border-[var(--agentx-border)] bg-[var(--agentx-surface)] hover:bg-[var(--agentx-primary-soft)]"}`}
    >
      <div className={`mb-2 inline-flex rounded p-1 ${iconClass}`}>{icon}</div>
      <div className="text-sm font-semibold text-[var(--agentx-ink)]">{title}</div>
      <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{description}</div>
    </button>
  );
}

function formatSessionDate(value: string) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.slice(0, 19).replace("T", " ");
  return date.toLocaleString();
}

function RecentResearchSessions({
  workspaceId,
  sessions,
  loading,
  error,
}: {
  workspaceId: string;
  sessions: ResearchSessionSummary[];
  loading: boolean;
  error: Error | null;
}) {
  const recent = sessions.slice(0, 6);
  return (
    <section className="mx-auto max-w-[1320px]">
      <div className="agentx-panel">
        <div className="agentx-panel-header flex flex-wrap items-center justify-between gap-3 px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Recent Research Sessions</h2>
            <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Resume previous research flows from this workspace.</p>
          </div>
          <ActionRouterLink
            to={`/workspaces/${workspaceId}/history`}
            size="sm"
          >
            Open History
          </ActionRouterLink>
        </div>

        {loading ? (
          <div className="px-5 py-6 text-sm text-[var(--agentx-ink-muted)]">Loading recent sessions...</div>
        ) : error ? (
          <div className="px-5 py-6 text-sm text-[var(--agentx-danger)]">Recent sessions could not be loaded.</div>
        ) : recent.length === 0 ? (
          <div className="px-5 py-6 text-sm text-[var(--agentx-ink-muted)]">No previous research sessions yet.</div>
        ) : (
          <div className="divide-y divide-[var(--agentx-border)]">
            {recent.map((session) => (
              <div key={session.researchSessionId} className="grid gap-3 px-5 py-4 text-sm md:grid-cols-[minmax(0,1fr)_auto]">
                <div className="min-w-0">
                  <Link
                    to={`/workspaces/${workspaceId}/research/${session.researchSessionId}`}
                    className="agentx-link"
                  >
                    {session.question || session.title || session.researchSessionId}
                  </Link>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-[var(--agentx-ink-muted)]">
                    <span>{formatSessionDate(session.createdAt)}</span>
                    {session.reportVersionId ? (
                      <Link
                        to={`/workspaces/${workspaceId}/reports/${session.reportVersionId}`}
                        className="agentx-link"
                      >
                        Report
                      </Link>
                    ) : null}
                    {session.researchRunId ? (
                      <Link
                        to={`/workspaces/${workspaceId}/runs/${session.researchRunId}`}
                        className="agentx-link"
                      >
                        Run
                      </Link>
                    ) : null}
                  </div>
                </div>
                <div className="flex items-center md:justify-end">
                  <ProcessStatusBadge status={session.status} />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

export function ResearchAssistantPanel({
  workspaceId,
  sessionId,
  status,
  data,
  onAddCoverageItem,
  onAddDAGTask,
}: {
  workspaceId: string;
  sessionId?: string;
  status: string;
  data: ResearchSessionView;
  onAddCoverageItem: (item: CoverageItem) => Promise<void>;
  onAddDAGTask: (task: DAGTask) => Promise<void>;
}) {
  const { openEvidence } = useEvidenceDrawer();
  const [activeTab, setActiveTab] = useState<"assistant" | "logs" | "summary">("assistant");
  const [message, setMessage] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingActionKey, setPendingActionKey] = useState<string | null>(null);
  const conversation = useResearchAssistantConversation(workspaceId, sessionId);
  const sendMessage = useSendResearchAssistantMessage(workspaceId, sessionId);
  const messages = conversation.data?.messages ?? [];
  const coverageCount = data.coverageItems.length;
  const dagCount = data.dagTasks.length;

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const value = message.trim();
    if (!value) return;
    sendMessage.mutate(value, {
      onSuccess: () => setMessage(""),
    });
  };

  const handleAction = async (action: AssistantAction, key: string) => {
    try {
      setActionError(null);
      setPendingActionKey(key);
      if (action.actionType === "add_to_coverage_plan") {
        await onAddCoverageItem(mapAssistantActionToCoverageItem(action, data.coverageItems.length));
      } else if (action.actionType === "add_to_dag_plan") {
        await onAddDAGTask(mapAssistantActionToDAGTask(action, data.dagTasks.length));
      } else if (action.actionType === "open_evidence") {
        const target = mapAssistantActionToEvidenceTarget(action, data.reportVersionId);
        if (!target) throw new Error("Evidence action is missing a resolvable target");
        openEvidence(workspaceId, target);
      } else if (action.actionType === "ask_report_followup") {
        const target = document.getElementById("report-followup-panel");
        if (!target) throw new Error("Report follow-up is available after report processing");
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      } else {
        throw new Error(`Unsupported assistant action: ${action.actionType}`);
      }
    } catch (error) {
      setActionError((error as Error)?.message || "Assistant action failed");
    } finally {
      setPendingActionKey(null);
    }
  };

  return (
    <aside className="agentx-panel">
      <div className="agentx-panel-header p-4">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-[var(--agentx-data)]" />
          <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Research Context</h2>
        </div>
        <p className="mt-1 text-xs leading-5 text-[var(--agentx-ink-muted)]">Scoped to this session and current stage.</p>
      </div>
      <div className="grid grid-cols-3 border-b border-[var(--agentx-border)] p-2 text-xs font-medium">
        <button
          type="button"
          onClick={() => setActiveTab("assistant")}
          className={`min-h-9 rounded-md px-2 py-1.5 ${activeTab === "assistant" ? "bg-[var(--agentx-primary)] text-white" : "text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]"}`}
        >
          Assistant
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("logs")}
          className={`min-h-9 rounded-md px-2 py-1.5 ${activeTab === "logs" ? "bg-[var(--agentx-primary)] text-white" : "text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]"}`}
        >
          Logs
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("summary")}
          className={`min-h-9 rounded-md px-2 py-1.5 ${activeTab === "summary" ? "bg-[var(--agentx-primary)] text-white" : "text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]"}`}
        >
          Summary
        </button>
      </div>
      <div className="grid grid-cols-3 gap-2 border-b border-[var(--agentx-border)] p-3 text-center text-xs">
        <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-2"><div className="truncate font-semibold text-[var(--agentx-ink)]">{status || "new"}</div><div className="text-[var(--agentx-ink-muted)]">stage</div></div>
        <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-2"><div className="font-semibold text-[var(--agentx-ink)]">{coverageCount}</div><div className="text-[var(--agentx-ink-muted)]">coverage</div></div>
        <div className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-2"><div className="font-semibold text-[var(--agentx-ink)]">{dagCount}</div><div className="text-[var(--agentx-ink-muted)]">tasks</div></div>
      </div>
      {activeTab === "assistant" && (
        <>
          <div className="max-h-80 space-y-3 overflow-y-auto p-4">
            {conversation.isLoading && <div className="text-sm text-[var(--agentx-ink-muted)]">Loading assistant...</div>}
            {!conversation.isLoading && messages.length === 0 && (
              <div className="rounded-[7px] border border-dashed border-[var(--agentx-border-strong)] bg-[var(--agentx-surface-subtle)] p-3 text-sm leading-6 text-[var(--agentx-ink-muted)]">
                Ask for clarification, evidence pointers, or suggestions for the current plan. Suggestions will not modify the flow automatically.
              </div>
            )}
            {messages.map((item: AssistantMessage) => (
              <div key={item.messageId} className={`rounded-[8px] border p-3 text-sm ${item.role === "user" ? "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]" : "border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink)]"}`}>
                <div className="mb-1 text-xs font-semibold uppercase text-[var(--agentx-ink-faint)]">{item.role}</div>
                <div className="whitespace-pre-wrap leading-6">{item.content}</div>
                {item.role === "assistant" && item.suggestedActions.length > 0 ? (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {item.suggestedActions.map((action, index) => {
                      const key = `${item.messageId}-${action.actionType}-${index}`;
                      return (
                        <button
                          key={key}
                          type="button"
                          onClick={() => void handleAction(action, key)}
                          disabled={pendingActionKey === key}
                          className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2.5 py-1 text-xs font-medium text-[var(--agentx-data)] hover:bg-[var(--agentx-data-soft)] disabled:opacity-50"
                        >
                          {pendingActionKey === key ? "Applying..." : action.label}
                        </button>
                      );
                    })}
                  </div>
                ) : null}
              </div>
            ))}
            {actionError ? (
              <div className="rounded-md border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-xs text-[var(--agentx-danger)]">
                {actionError}
              </div>
            ) : null}
          </div>
          <form onSubmit={submit} className="border-t border-[var(--agentx-border)] p-3">
            <textarea
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              rows={3}
              placeholder="Ask about this research session..."
              className="agentx-input px-3 py-2 text-sm"
            />
            <ActionButton
              type="submit"
              disabled={!message.trim() || sendMessage.isPending}
              variant="primary"
              className="mt-2 w-full"
            >
              {sendMessage.isPending ? "Sending..." : "Send"}
            </ActionButton>
          </form>
        </>
      )}
      {activeTab === "logs" && <ResearchProcessLog events={data.events} errors={data.errors} />}
      {activeTab === "summary" && (
        <ResearchContextSummary data={data} coverageCount={coverageCount} dagCount={dagCount} />
      )}
    </aside>
  );
}

function ResearchProcessLog({
  events,
  errors,
}: {
  events: ProcessEvent[];
  errors: ProcessEvent[];
}) {
  return <ProcessLogDrawer events={events} errors={errors} />;
}

function ResearchContextSummary({
  data,
  coverageCount,
  dagCount,
}: {
  data: ResearchSessionView;
  coverageCount: number;
  dagCount: number;
}) {
  const runId = data.researchRunId;
  const reportId = data.reportVersionId;
  const scopeMode = data.sourceScopeMode;
  const allowExternal = data.allowExternalSearch;
  return (
    <div className="space-y-3 p-4 text-sm">
      <div className="rounded-[8px] border border-[var(--agentx-border)] p-3">
        <div className="flex items-center gap-2 font-medium text-[var(--agentx-ink)]">
          <ListChecks className="h-4 w-4 text-[var(--agentx-data)]" />
          Session Objects
        </div>
        <dl className="mt-3 space-y-2 text-xs">
          <div className="flex justify-between gap-3"><dt className="text-[var(--agentx-ink-muted)]">Coverage items</dt><dd className="font-medium">{coverageCount}</dd></div>
          <div className="flex justify-between gap-3"><dt className="text-[var(--agentx-ink-muted)]">DAG tasks</dt><dd className="font-medium">{dagCount}</dd></div>
          <div className="flex justify-between gap-3"><dt className="text-[var(--agentx-ink-muted)]">Run</dt><dd className="max-w-[180px] truncate font-mono">{runId || "-"}</dd></div>
          <div className="flex justify-between gap-3"><dt className="text-[var(--agentx-ink-muted)]">Report</dt><dd className="max-w-[180px] truncate font-mono">{reportId || "-"}</dd></div>
        </dl>
      </div>
      <div className="rounded-[8px] border border-[var(--agentx-border)] p-3">
        <div className="font-medium text-[var(--agentx-ink)]">Source Policy</div>
        <dl className="mt-3 space-y-2 text-xs">
          <div className="flex justify-between gap-3"><dt className="text-[var(--agentx-ink-muted)]">Scope</dt><dd className="font-medium">{scopeMode}</dd></div>
          <div className="flex justify-between gap-3"><dt className="text-[var(--agentx-ink-muted)]">External search</dt><dd className="font-medium">{allowExternal ? "allowed" : "off"}</dd></div>
        </dl>
      </div>
    </div>
  );
}
