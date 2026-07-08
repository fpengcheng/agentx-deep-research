import {
  Archive,
  ClipboardList,
  Database,
  FileText,
  GitBranch,
  Network,
  PlayCircle,
  Quote,
  ShieldCheck,
} from "lucide-react";
import { ActionButton, ActionRouterLink, MetricCard, SectionCard } from "@/shared/ui/Primitives";
import { ProcessStatusBadge } from "@/shared/ui/ProcessStatus";

type RunDetailOverviewProps = {
  workspaceId?: string;
  runId?: string;
  run: Record<string, unknown>;
  reportVersions: Record<string, unknown>[];
  sessionId: string;
  snapshotId: string;
  isRootRun: boolean;
  coverageCount: number;
  taskCount: number;
  runSourceTotal: number;
  claimCount: number;
  citationCount: number;
  evidenceGraphEdges: number;
  artifactStatus: string;
  artifactCount: number;
  hasVerifierFindings: boolean;
  auditPanelCount: number;
  verificationSummary: Record<string, unknown>;
  onGenerateReport: () => void;
  isGeneratingReport: boolean;
};

export function RunDetailOverview({
  workspaceId,
  runId,
  run,
  reportVersions,
  sessionId,
  snapshotId,
  isRootRun,
  coverageCount,
  taskCount,
  runSourceTotal,
  claimCount,
  citationCount,
  evidenceGraphEdges,
  artifactStatus,
  artifactCount,
  hasVerifierFindings,
  auditPanelCount,
  verificationSummary,
  onGenerateReport,
  isGeneratingReport,
}: RunDetailOverviewProps) {
  return (
    <>
      <RunHeader
        workspaceId={workspaceId}
        runId={runId}
        run={run}
        reportVersions={reportVersions}
        sessionId={sessionId}
        isRootRun={isRootRun}
        onGenerateReport={onGenerateReport}
        isGeneratingReport={isGeneratingReport}
      />

      <RunLineagePanel
        workspaceId={workspaceId}
        run={run}
        reportVersions={reportVersions}
        sessionId={sessionId}
        snapshotId={snapshotId}
      />

      <RunMetricStrip
        coverageCount={coverageCount}
        taskCount={taskCount}
        runSourceTotal={runSourceTotal}
        claimCount={claimCount}
        citationCount={citationCount}
        evidenceGraphEdges={evidenceGraphEdges}
      />

      <RunHealthSummary
        artifactStatus={artifactStatus}
        artifactCount={artifactCount}
        evidenceGraphEdges={evidenceGraphEdges}
        hasVerifierFindings={hasVerifierFindings}
        auditPanelCount={auditPanelCount}
      />

      <RunVerifierSummary verificationSummary={verificationSummary} />
    </>
  );
}

function RunHeader({
  workspaceId,
  runId,
  run,
  reportVersions,
  sessionId,
  isRootRun,
  onGenerateReport,
  isGeneratingReport,
}: Pick<
  RunDetailOverviewProps,
  | "workspaceId"
  | "runId"
  | "run"
  | "reportVersions"
  | "sessionId"
  | "isRootRun"
  | "onGenerateReport"
  | "isGeneratingReport"
>) {
  return (
    <div className="agentx-panel px-4 py-4">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight text-[var(--agentx-ink)]">Research Run</h1>
            <ProcessStatusBadge status={String(run.status)} />
          </div>
          <div className="mt-2 break-all font-mono text-xs text-[var(--agentx-ink-muted)]">
            {String(run.research_run_id ?? runId)}
          </div>
          <div className="mt-3 flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
            <span className="agentx-chip px-2 py-1">
              Profile: {String(run.rag_profile ?? "unknown")}
            </span>
            <span className="agentx-chip px-2 py-1">
              Depth: {String(run.depth ?? "unknown")}
            </span>
            <span className="agentx-chip px-2 py-1">
              {isRootRun ? "Root run" : "Child run"}
            </span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {sessionId ? (
            <ActionRouterLink
              to={`/workspaces/${workspaceId}/research/${sessionId}`}
              icon={PlayCircle}
              variant="primary"
            >
              Open Research Flow
            </ActionRouterLink>
          ) : null}
          {reportVersions.map((rv) => (
            <ActionRouterLink
              key={String(rv.report_version_id)}
              to={`/workspaces/${workspaceId}/reports/${String(rv.report_version_id)}`}
              icon={FileText}
              variant="success"
            >
              View Report
            </ActionRouterLink>
          ))}
          {run.status === "completed" && reportVersions.length === 0 ? (
            <ActionButton
              icon={FileText}
              variant="primary"
              onClick={onGenerateReport}
              disabled={isGeneratingReport}
            >
              Generate Report
            </ActionButton>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function RunLineagePanel({
  workspaceId,
  run,
  reportVersions,
  sessionId,
  snapshotId,
}: Pick<
  RunDetailOverviewProps,
  "workspaceId" | "run" | "reportVersions" | "sessionId" | "snapshotId"
>) {
  return (
    <SectionCard
      title="Lineage"
      description="Research session, snapshot, and generated report links for this run."
    >
      <div className="grid min-w-0 gap-3 p-4 text-sm md:grid-cols-3">
        <div className="min-w-0">
          <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Research</div>
          {sessionId ? (
            <ActionRouterLink
              size="sm"
              variant="ghost"
              className="mt-1 max-w-full justify-start px-0"
              to={`/workspaces/${workspaceId}/research/${sessionId}`}
            >
              {String(run.research_session_question ?? sessionId)}
            </ActionRouterLink>
          ) : (
            <div className="mt-1 text-[var(--agentx-ink-muted)]">Manual run</div>
          )}
        </div>
        <div className="min-w-0">
          <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Snapshot</div>
          <div className="mt-1 truncate font-mono text-xs text-[var(--agentx-ink)]">
            {snapshotId || "No snapshot"}
          </div>
        </div>
        <div className="min-w-0">
          <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">Reports</div>
          {reportVersions.length > 0 ? (
            <div className="mt-1 flex min-w-0 flex-wrap gap-2">
              {reportVersions.map((rv) => (
                <ActionRouterLink
                  key={String(rv.report_version_id)}
                  to={`/workspaces/${workspaceId}/reports/${String(rv.report_version_id)}`}
                  size="sm"
                  variant="secondary"
                  className="font-mono"
                >
                  {String(rv.report_version_id).slice(0, 12)}...
                </ActionRouterLink>
              ))}
            </div>
          ) : (
            <div className="mt-1 text-[var(--agentx-ink-muted)]">No report yet</div>
          )}
        </div>
      </div>
    </SectionCard>
  );
}

function RunMetricStrip({
  coverageCount,
  taskCount,
  runSourceTotal,
  claimCount,
  citationCount,
  evidenceGraphEdges,
}: Pick<
  RunDetailOverviewProps,
  | "coverageCount"
  | "taskCount"
  | "runSourceTotal"
  | "claimCount"
  | "citationCount"
  | "evidenceGraphEdges"
>) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
      <MetricCard label="Coverage" value={coverageCount} icon={ClipboardList} detail="planned items" />
      <MetricCard label="DAG Tasks" value={taskCount} icon={GitBranch} detail="execution units" />
      <MetricCard label="Run Sources" value={runSourceTotal} icon={Database} detail="ingested evidence" />
      <MetricCard label="Claims" value={claimCount} icon={Quote} detail="claim bindings" />
      <MetricCard label="Citations" value={citationCount} icon={FileText} detail="report refs" />
      <MetricCard label="Graph Edges" value={evidenceGraphEdges} icon={Network} detail="evidence links" />
    </div>
  );
}

function RunHealthSummary({
  artifactStatus,
  artifactCount,
  evidenceGraphEdges,
  hasVerifierFindings,
  auditPanelCount,
}: Pick<
  RunDetailOverviewProps,
  | "artifactStatus"
  | "artifactCount"
  | "evidenceGraphEdges"
  | "hasVerifierFindings"
  | "auditPanelCount"
>) {
  return (
    <div className="grid gap-3 md:grid-cols-3">
      <MetricCard
        label="Artifact Contract"
        value={artifactStatus}
        icon={Archive}
        tone={artifactStatus === "pass" || artifactStatus === "available" ? "success" : artifactStatus === "missing" ? "warning" : "neutral"}
        detail={`${artifactCount} artifacts`}
      />
      <MetricCard
        label="Evidence Graph"
        value={evidenceGraphEdges > 0 ? "connected" : "missing"}
        icon={Network}
        tone={evidenceGraphEdges > 0 ? "success" : "warning"}
        detail={`${evidenceGraphEdges} edges`}
      />
      <MetricCard
        label="Verification"
        value={hasVerifierFindings ? "available" : "not available"}
        icon={ShieldCheck}
        tone={hasVerifierFindings ? "success" : "neutral"}
        detail={`${auditPanelCount} audit panels`}
      />
    </div>
  );
}

function RunVerifierSummary({
  verificationSummary,
}: {
  verificationSummary: Record<string, unknown>;
}) {
  const bindingMethodCounts = sortedCountEntries(verificationSummary.binding_method_counts);
  const embeddingProviderCounts = sortedCountEntries(verificationSummary.embedding_provider_counts);
  const supportLabelCounts = sortedCountEntries(verificationSummary.support_label_counts);
  const totalClaims = Number(verificationSummary.total_claims ?? 0);
  const boundClaims = Number(verificationSummary.bound_claims ?? 0);
  const claimSupportCount = Number(verificationSummary.claim_support_count ?? 0);
  const claimRetrievalEvents = Number(verificationSummary.claim_retrieval_event_count ?? 0);
  const mockEmbeddingCount = Number(verificationSummary.mock_embedding_count ?? 0);
  const maxChunkChars = verificationSummary.max_chunk_chars === null || verificationSummary.max_chunk_chars === undefined
    ? null
    : Number(verificationSummary.max_chunk_chars);
  const unsupportedRate = verificationSummary.unsupported_claim_rate === null || verificationSummary.unsupported_claim_rate === undefined
    ? null
    : Number(verificationSummary.unsupported_claim_rate);
  const hasSummary = totalClaims > 0
    || claimSupportCount > 0
    || bindingMethodCounts.length > 0
    || embeddingProviderCounts.length > 0;

  if (!hasSummary) return null;

  return (
    <SectionCard
      title="Verifier Retrieval"
      description="Red-Blue claim binding, bounded dense rerank, and embedding health for this run."
    >
      <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Claim Binding"
          value={totalClaims > 0 ? `${boundClaims}/${totalClaims}` : boundClaims}
          icon={ShieldCheck}
          tone={totalClaims > 0 && boundClaims === totalClaims ? "success" : "warning"}
          detail={`${claimSupportCount} support rows`}
        />
        <MetricCard
          label="Binding Method"
          value={bindingMethodCounts[0]?.key ?? "none"}
          icon={Quote}
          tone={bindingMethodCounts.some((item) => item.key === "candidate_dense_rerank") ? "success" : "neutral"}
          detail={formatCountEntries(bindingMethodCounts)}
        />
        <MetricCard
          label="Embeddings"
          value={mockEmbeddingCount === 0 ? "real" : "mock present"}
          icon={Database}
          tone={mockEmbeddingCount === 0 ? "success" : "danger"}
          detail={formatCountEntries(embeddingProviderCounts)}
        />
        <MetricCard
          label="Verifier Bounds"
          value={maxChunkChars ? `${maxChunkChars}` : "unknown"}
          icon={Network}
          tone={maxChunkChars && maxChunkChars > 30000 ? "warning" : "success"}
          detail={`${claimRetrievalEvents} claim retrieval events`}
        />
      </div>
      <div className="grid gap-3 border-t border-[var(--agentx-border)] px-4 py-3 text-xs text-[var(--agentx-ink-muted)] md:grid-cols-3">
        <SummaryLine label="Red-Blue status" value={String(verificationSummary.status ?? "unknown")} />
        <SummaryLine label="Mode" value={String(verificationSummary.red_blue_mode ?? "unknown")} />
        <SummaryLine
          label="Unsupported"
          value={unsupportedRate === null ? "unknown" : `${Math.round(unsupportedRate * 1000) / 10}%`}
        />
        <SummaryLine label="Support labels" value={formatCountEntries(supportLabelCounts)} />
        <SummaryLine
          label="Latency"
          value={verificationSummary.latency_seconds === null || verificationSummary.latency_seconds === undefined
            ? "unknown"
            : `${Number(verificationSummary.latency_seconds).toFixed(1)}s`}
        />
        <SummaryLine label="Mock embeddings" value={String(mockEmbeddingCount)} />
      </div>
    </SectionCard>
  );
}

function SummaryLine({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <div className="font-medium uppercase text-[var(--agentx-ink-muted)]">{label}</div>
      <div className="mt-1 truncate text-[var(--agentx-ink)]">{value || "none"}</div>
    </div>
  );
}

function objectRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function sortedCountEntries(value: unknown) {
  return Object.entries(objectRecord(value))
    .map(([key, count]) => ({ key, count: Number(count ?? 0) }))
    .filter((item) => item.key)
    .sort((a, b) => b.count - a.count || a.key.localeCompare(b.key));
}

function formatCountEntries(entries: Array<{ key: string; count: number }>) {
  if (entries.length === 0) return "none";
  return entries.slice(0, 2).map((item) => `${item.key} ${item.count}`).join(", ");
}
