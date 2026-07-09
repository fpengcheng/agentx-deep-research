import { useEffect, useState, type ReactNode } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  Archive,
  BarChart3,
  ClipboardList,
  Database,
  GitBranch,
  History,
  Layers3,
  Network,
  PlayCircle,
  Search,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import {
  useResearchRunArtifacts,
  useResearchRunAudit,
  useResearchRunCoverage,
  useResearchRunDiscovery,
  useResearchRunEvents,
  useResearchRunEvidenceMap,
  useResearchRunEvidenceMapSummary,
  useResearchRunOverview,
  useResearchRunSourceLifecycle,
  useResearchRunSources,
  useResearchRunTasks,
  useRunArtifactDetail,
  useRunChildren,
  useRunLineage,
  useRunRerunOptions,
} from "@/features/research-runs/api";
import {
  useCreateCoverageRerun,
  useCreateTaskRerun,
  usePromoteRunSource,
  usePromoteRunSourcesBatch,
} from "@/features/research-runs/mutations";
import { useRunModelRoutes } from "@/features/model-routes/api";
import { useGenerateReport } from "@/features/reports/mutations";
import { RunEvidenceGraphPanel } from "@/features/research-runs/components/RunDetailEvidenceGraph";
import { RunCoveragePanel, RunTaskPanel } from "@/features/research-runs/components/RunDetailExecutionPanels";
import { RunDetailOverview } from "@/features/research-runs/components/RunDetailOverview";
import { RunDetailRepairPanel } from "@/features/research-runs/components/RunDetailRepairPanel";
import { RunDiscoveryPanel, RunSourceLifecyclePanel, RunSourcesPanel } from "@/features/research-runs/components/RunDetailSourcePanels";
import { RunEvidenceChunksPanel } from "@/features/research-runs/components/RunEvidenceChunksPanel";
import { apiBaseUrl } from "@/shared/api/client";
import { useEvidenceDrawer } from "@/widgets/EvidenceDrawer";
import { AuditPanel } from "@/shared/ui/AuditPanel";
import { ErrorState } from "@/shared/ui/ErrorState";
import { LoadingState } from "@/shared/ui/LoadingState";
import { ProcessLogDrawer, ProcessStatusBadge } from "@/shared/ui/ProcessStatus";

type RunDetailTab =
  | "coverage"
  | "tasks"
  | "repair"
  | "contract"
  | "events"
  | "artifacts"
  | "audit"
  | "discovery"
  | "lifecycle"
  | "sources"
  | "evidence_map"
  | "evidence";

type RunTabConfig = { id: RunDetailTab; label: string; icon: typeof ClipboardList };

const RUN_DETAIL_TAB_GROUPS: Array<{
  group: string;
  description: string;
  tabs: RunTabConfig[];
}> = [
  {
    group: "Execution",
    description: "Coverage and DAG task outcomes.",
    tabs: [
      { id: "coverage", label: "Coverage", icon: ClipboardList },
      { id: "tasks", label: "Tasks", icon: GitBranch },
    ],
  },
  {
    group: "Sources",
    description: "Discovery, run sources, and lifecycle.",
    tabs: [
      { id: "discovery", label: "Discovery", icon: Search },
      { id: "sources", label: "Run Sources", icon: Database },
      { id: "lifecycle", label: "Lifecycle", icon: History },
    ],
  },
  {
    group: "Evidence",
    description: "Claim, citation, and chunk evidence.",
    tabs: [
      { id: "evidence_map", label: "Evidence Map", icon: Network },
      { id: "evidence", label: "Chunks", icon: Layers3 },
    ],
  },
  {
    group: "Assurance",
    description: "Repair controls, contracts, artifacts, and logs.",
    tabs: [
      { id: "repair", label: "Repair", icon: Wrench },
      { id: "contract", label: "Contract", icon: ShieldCheck },
      { id: "artifacts", label: "Artifacts", icon: Archive },
      { id: "audit", label: "Audit", icon: BarChart3 },
      { id: "events", label: "Events", icon: PlayCircle },
    ],
  },
];

function normalizeRunEvent(event: Record<string, unknown>) {
  const eventType = String(event.event_type ?? event.eventType ?? "event");
  let payload = event.payload && typeof event.payload === "object" && !Array.isArray(event.payload)
    ? event.payload as Record<string, unknown>
    : {};
  if (Object.keys(payload).length === 0 && typeof event.payload_json === "string") {
    try {
      const parsed = JSON.parse(event.payload_json);
      payload = parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
    } catch {
      payload = {};
    }
  }
  const failed = eventType.includes("failed") || eventType.includes("error");
  const completed = eventType.includes("completed") || eventType.includes("succeeded");
  const message = event.message
    ? String(event.message)
    : eventType.split("_").join(" ");
  const stage = event.phase ?? payload.phase ?? payload.stage;
  return {
    eventId: String(event.event_id ?? event.eventId ?? ""),
    eventType,
    createdAt: String(event.created_at ?? event.createdAt ?? ""),
    message,
    severity: failed ? "error" : "info",
    source: "research_run",
    stage: stage ? String(stage) : completed ? "completed" : failed ? "failed" : undefined,
    payload,
  };
}

function isOfficialOrAcademicSource(source: Record<string, unknown>) {
  const family = String(source.source_family ?? "").toLowerCase();
  const domain = String(source.domain ?? "").toLowerCase();
  return ["official_doc", "company_doc", "peer_reviewed_journal", "academic_preprint"].includes(family)
    || domain.endsWith(".gov")
    || domain.endsWith(".edu")
    || domain.includes("arxiv.org");
}

export function ResearchRunDetailPage() {
  const { workspaceId, runId } = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const overviewQuery = useResearchRunOverview(workspaceId, runId);
  const rerunOptionsQuery = useRunRerunOptions(workspaceId, runId);
  const childrenQuery = useRunChildren(workspaceId, runId);
  const rerunOptionsForLineage = (rerunOptionsQuery.data ?? {}) as Record<string, unknown>;
  const lineageRunId = rerunOptionsForLineage.is_root === false ? runId : undefined;
  const lineageQuery = useRunLineage(workspaceId, lineageRunId);
  const modelRoutesQuery = useRunModelRoutes(runId);
  const { openEvidence } = useEvidenceDrawer();
  const [tab, setTab] = useState<RunDetailTab>("coverage");
  const [promotionMessages, setPromotionMessages] = useState<Record<string, string>>({});
  const [selectedRunSourceIds, setSelectedRunSourceIds] = useState<Record<string, boolean>>({});
  const [selectedCoverageRerunIds, setSelectedCoverageRerunIds] = useState<Record<string, boolean>>({});
  const [repairMessage, setRepairMessage] = useState<string | null>(null);
  const [artifactDetailId, setArtifactDetailId] = useState<string | undefined>();
  const [sourcesOffset, setSourcesOffset] = useState(0);
  const [discoveryOffset, setDiscoveryOffset] = useState(0);
  const [lifecycleOffset, setLifecycleOffset] = useState(0);
  const [loadFullEvidenceMap, setLoadFullEvidenceMap] = useState(false);
  const artifactDetailQuery = useRunArtifactDetail(workspaceId, runId, artifactDetailId);
  const genReport = useGenerateReport(workspaceId!, runId!);
  const promoteSource = usePromoteRunSource(workspaceId!, runId!);
  const promoteSourcesBatch = usePromoteRunSourcesBatch(workspaceId!, runId!);
  const createCoverageRerun = useCreateCoverageRerun(workspaceId, runId);
  const createTaskRerun = useCreateTaskRerun(workspaceId, runId);
  const requestedTab = searchParams.get("tab");
  const requestedChunkId = searchParams.get("chunk") || undefined;
  const needsExecutionData = tab === "coverage" || tab === "tasks" || tab === "repair";
  const coverageQuery = useResearchRunCoverage(workspaceId, runId, needsExecutionData);
  const tasksQuery = useResearchRunTasks(workspaceId, runId, needsExecutionData);
  const sourcesQuery = useResearchRunSources(workspaceId, runId, tab === "sources", 50, sourcesOffset);
  const discoveryQuery = useResearchRunDiscovery(workspaceId, runId, tab === "discovery", 50, discoveryOffset);
  const lifecycleQuery = useResearchRunSourceLifecycle(workspaceId, runId, tab === "lifecycle", 100, lifecycleOffset);
  const evidenceMapSummaryQuery = useResearchRunEvidenceMapSummary(workspaceId, runId, tab === "evidence_map");
  const evidenceMapQuery = useResearchRunEvidenceMap(workspaceId, runId, tab === "evidence_map" && loadFullEvidenceMap);
  const auditQuery = useResearchRunAudit(workspaceId, runId, tab === "audit" || tab === "contract");
  const eventsQuery = useResearchRunEvents(workspaceId, runId, tab === "events");
  const artifactsQuery = useResearchRunArtifacts(workspaceId, runId, tab === "artifacts");

  useEffect(() => {
    if (isRunDetailTab(requestedTab) && requestedTab !== tab) {
      setTab(requestedTab);
    }
  }, [requestedTab, tab]);

  if (overviewQuery.isLoading) return <LoadingState label="Loading research run overview..." />;
  if (overviewQuery.isError) return <ErrorState error={overviewQuery.error} />;

  const overview = overviewQuery.data as Record<string, unknown> | undefined;
  const overviewContract = (overview?.artifact_contract ?? {}) as Record<string, unknown>;
  const runBase = (overview?.run ?? {}) as Record<string, unknown>;
  const run: Record<string, unknown> = {
    ...runBase,
    rag_profile: runBase.rag_profile ?? overviewContract.rag_profile,
    depth: runBase.depth ?? overviewContract.depth,
    red_blue_mode: runBase.red_blue_mode ?? overviewContract.red_blue_mode,
  };
  const counts = (overview?.counts ?? {}) as Record<string, unknown>;
  const reportOverview = (overview?.report ?? {}) as Record<string, unknown>;
  const coverageItems = arrayRecords((coverageQuery.data as Record<string, unknown> | undefined)?.coverage_items);
  const taskItems = arrayRecords((tasksQuery.data as Record<string, unknown> | undefined)?.task_items);
  const events = arrayRecords((eventsQuery.data as Record<string, unknown> | undefined)?.events);
  const artifacts = arrayRecords((artifactsQuery.data as Record<string, unknown> | undefined)?.artifacts);
  const auditData = auditQuery.data as Record<string, unknown> | undefined;
  const audit = (auditData?.audit ?? {}) as Record<string, Record<string, unknown> | undefined>;
  const reportVersions = arrayRecords(reportOverview.report_versions);
  const evidenceItems: Record<string, unknown>[] = [];
  const verificationSummary = (overview?.verification_summary ?? {}) as Record<string, unknown>;
  const sourcesData = sourcesQuery.data as Record<string, unknown> | undefined;
  const sourceItems = arrayRecords(sourcesData?.source_items);
  const sourceSummary = (sourcesData?.source_summary ?? {}) as Record<string, unknown>;
  const discoveryData = discoveryQuery.data as Record<string, unknown> | undefined;
  const discoveryItems = arrayRecords(discoveryData?.discovery_items);
  const discoverySummary = (discoveryData?.discovery_summary ?? {}) as Record<string, unknown>;
  const sourceScopeEnforcement = (discoveryData?.source_scope_enforcement ?? {}) as Record<string, unknown>;
  const sourceRouteItems = arrayRecords(discoveryData?.source_route_items);
  const lifecycleData = lifecycleQuery.data as Record<string, unknown> | undefined;
  const sourceLifecycleTimeline = arrayRecords(lifecycleData?.source_lifecycle_timeline);
  const evidenceMapData = evidenceMapQuery.data as Record<string, unknown> | undefined;
  const claimEvidenceItems = arrayRecords(evidenceMapData?.claim_evidence_items);
  const citationEvidenceItems = arrayRecords(evidenceMapData?.citation_evidence_items);
  const evidenceGraph = (evidenceMapData?.evidence_graph ?? {}) as Record<string, unknown>;
  const artifactContract = (
    auditData?.artifact_contract
    ?? overview?.artifact_contract
    ?? null
  ) as Record<string, unknown> | null;
  const contractWarnings = (auditData?.contract_warnings ?? []) as unknown[];
  const repairMergeSummaries: Record<string, unknown>[] = [];
  const sessionId = String(run.research_session_id ?? "");
  const snapshotId = String(run.snapshot_id ?? "");
  const savingRunSourceId = promoteSource.variables?.runSourceId;
  const batchSaving = promoteSourcesBatch.isPending;
  const selectedSourceIds = Object.keys(selectedRunSourceIds).filter((id) => selectedRunSourceIds[id]);
  const citedPromotableCount = sourceItems.filter((source) => (
    Boolean(source.url)
    && String(source.promotion_status ?? "not_promoted") !== "promoted"
    && Number(source.citation_count ?? 0) > 0
  )).length;
  const officialAcademicPromotableCount = sourceItems.filter((source) => (
    Boolean(source.url)
    && String(source.promotion_status ?? "not_promoted") !== "promoted"
    && Number(source.citation_count ?? 0) > 0
    && isOfficialOrAcademicSource(source)
  )).length;
  const citationSafePromotableCount = sourceItems.filter((source) => (
    Boolean(source.url)
    && String(source.promotion_status ?? "not_promoted") !== "promoted"
    && Number(source.citation_count ?? 0) > 0
    && Boolean(source.citation_safe)
  )).length;
  const verifiedPromotableCount = sourceItems.filter((source) => (
    Boolean(source.url)
    && String(source.promotion_status ?? "not_promoted") !== "promoted"
    && Number(source.citation_count ?? 0) > 0
    && Boolean(source.verified)
  )).length;
  const rerunOptions = (rerunOptionsQuery.data ?? {}) as Record<string, unknown>;
  const children = (childrenQuery.data ?? []) as Record<string, unknown>[];
  const lineage = (lineageQuery.data ?? {}) as Record<string, unknown>;
  const availableCoverageIdsRaw = stringArray(rerunOptions.available_coverage_ids);
  const availableTaskIdsRaw = stringArray(rerunOptions.available_task_ids);
  const fallbackCoverageIds = coverageItems
    .map((item) => String(item.coverage_item_id ?? item.item_key ?? ""))
    .filter(Boolean);
  const fallbackTaskIds = taskItems
    .map((item) => String(item.task_id ?? ""))
    .filter(Boolean);
  const availableCoverageIds = availableCoverageIdsRaw.length > 0
    ? availableCoverageIdsRaw
    : rerunOptions.can_coverage_rerun ? Array.from(new Set(fallbackCoverageIds)) : [];
  const availableTaskIds = availableTaskIdsRaw.length > 0
    ? availableTaskIdsRaw
    : rerunOptions.can_task_rerun ? Array.from(new Set(fallbackTaskIds)) : [];
  const selectedCoverageIds = Object.keys(selectedCoverageRerunIds).filter((id) => selectedCoverageRerunIds[id]);
  const auditEntries = Object.entries(audit).filter(([, value]) => Boolean(value));
  const isRootRun = rerunOptions.is_root !== false;
  const graphEdgeRows = arrayRecords(evidenceGraph.edges);
  const evidenceGraphEdges = Number(evidenceGraph.edge_count ?? (graphEdgeRows.length || counts.graph_edges) ?? 0);
  const runSourceTotal = Number(sourceSummary.total ?? counts.sources ?? sourceItems.length);
  const artifactStatus = String(artifactContract?.status ?? (Number(counts.artifacts ?? 0) > 0 ? "available" : "missing"));
  const hasVerifierFindings = auditEntries.length > 0 || Number(counts.claims ?? 0) > 0 || claimEvidenceItems.some((item) => Boolean(item.verification_status));
  const repairQueryState = {
    isLoading: coverageQuery.isLoading || tasksQuery.isLoading,
    isError: coverageQuery.isError || tasksQuery.isError,
    error: coverageQuery.error || tasksQuery.error,
  };

  const saveRunSource = async (source: Record<string, unknown>) => {
    const runSourceId = String(source.run_source_id ?? "");
    if (!runSourceId) return;
    setPromotionMessages((current) => ({ ...current, [runSourceId]: "Saving..." }));
    try {
      const result = await promoteSource.mutateAsync({
        runSourceId,
        reason: "Saved from run sources table",
      });
      const status = String(result.status ?? "promoted");
      setPromotionMessages((current) => ({
        ...current,
        [runSourceId]: status === "already_promoted" ? "Already saved" : "Saved",
      }));
    } catch (error) {
      setPromotionMessages((current) => ({
        ...current,
        [runSourceId]: error instanceof Error ? error.message : "Save failed",
      }));
    }
  };

  const saveRunSourcesBatch = async (mode: string, runSourceIds: string[] = []) => {
    setPromotionMessages((current) => ({ ...current, __batch: "Saving..." }));
    try {
      const result = await promoteSourcesBatch.mutateAsync({
        mode,
        runSourceIds,
        reason: mode === "selected"
          ? "Saved selected run sources from promotion queue"
          : `Saved run sources by ${mode} promotion rule`,
      });
      const promoted = Number(result.promoted_count ?? 0);
      const already = Number(result.already_promoted_count ?? 0);
      const skipped = Number(result.skipped_count ?? 0);
      const results = Array.isArray(result.results) ? result.results : [];
      setPromotionMessages((current) => {
        const next = { ...current };
        for (const item of results) {
          if (item && typeof item === "object") {
            const row = item as Record<string, unknown>;
            const id = String(row.run_source_id ?? "");
            if (id) {
              next[id] = String(row.status) === "already_promoted" ? "Already saved" : "Saved";
            }
          }
        }
        next.__batch = `Saved ${promoted}, already saved ${already}, skipped ${skipped}`;
        return next;
      });
      setSelectedRunSourceIds({});
    } catch (error) {
      setPromotionMessages((current) => ({
        ...current,
        __batch: error instanceof Error ? error.message : "Batch save failed",
      }));
    }
  };

  const startCoverageRerun = async (coverageIds: string[]) => {
    if (!coverageIds.length) return;
    setRepairMessage("Starting coverage rerun...");
    try {
      const result = await createCoverageRerun.mutateAsync({
        targetCoverageIds: coverageIds,
        reason: "Run detail coverage repair",
      });
      const childRunId = String(result.child_run_id ?? "");
      setRepairMessage(childRunId ? `Created child run ${childRunId}` : "Coverage rerun created");
      setSelectedCoverageRerunIds({});
      if (childRunId) navigate(`/workspaces/${workspaceId}/runs/${childRunId}`);
    } catch (error) {
      setRepairMessage(error instanceof Error ? error.message : "Coverage rerun failed");
    }
  };

  const startTaskRerun = async (taskIds: string[]) => {
    if (!taskIds.length) return;
    setRepairMessage("Starting task rerun...");
    try {
      const result = await createTaskRerun.mutateAsync({
        sourceTaskIds: taskIds,
        reason: "Run detail task repair",
      });
      const childRunId = String(result.child_run_id ?? "");
      setRepairMessage(childRunId ? `Created child run ${childRunId}` : "Task rerun created");
      if (childRunId) navigate(`/workspaces/${workspaceId}/runs/${childRunId}`);
    } catch (error) {
      setRepairMessage(error instanceof Error ? error.message : "Task rerun failed");
    }
  };

  return (
    <div className="space-y-5">
      <RunDetailOverview
        workspaceId={workspaceId}
        runId={runId}
        run={run}
        reportVersions={reportVersions}
        sessionId={sessionId}
        snapshotId={snapshotId}
        isRootRun={isRootRun}
        coverageCount={Number(counts.coverage_items ?? coverageItems.length)}
        taskCount={Number(counts.task_items ?? taskItems.length)}
        runSourceTotal={runSourceTotal}
        claimCount={Number(counts.claims ?? claimEvidenceItems.length)}
        citationCount={Number(counts.citations ?? citationEvidenceItems.length)}
        evidenceGraphEdges={Number(counts.graph_edges ?? evidenceGraphEdges)}
        artifactStatus={artifactStatus}
        artifactCount={Number(counts.artifacts ?? artifacts.length)}
        hasVerifierFindings={hasVerifierFindings}
        auditPanelCount={Number(counts.audit_panels ?? auditEntries.length)}
        verificationSummary={verificationSummary}
        onGenerateReport={() => genReport.mutate()}
        isGeneratingReport={genReport.isPending}
      />

      {run.status === "failed" && (
        <div className="rounded-[8px] border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] p-4 text-sm text-[var(--agentx-danger)]">
          <div className="font-medium">Run failed</div>
          {run.error_code ? <div>Code: {String(run.error_code)}</div> : null}
          {run.error_message ? <div>{String(run.error_message)}</div> : null}
        </div>
      )}

      <RunDetailSectionNav
        groups={RUN_DETAIL_TAB_GROUPS}
        active={tab}
        onChange={setTab}
      />

      <div>
        {tab === "coverage" && (
          <TabQueryState query={coverageQuery} label="Loading coverage...">
            <RunCoveragePanel coverageItems={coverageItems} />
          </TabQueryState>
        )}

        {tab === "tasks" && (
          <TabQueryState query={tasksQuery} label="Loading DAG tasks...">
            <RunTaskPanel
              taskItems={taskItems}
              availableTaskIds={availableTaskIds}
              isTaskRerunPending={createTaskRerun.isPending}
              onStartTaskRerun={(taskIds) => void startTaskRerun(taskIds)}
            />
          </TabQueryState>
        )}

        {tab === "repair" && (
          <TabQueryState query={repairQueryState} label="Loading repair data...">
            <RunDetailRepairPanel
              workspaceId={workspaceId}
              runId={runId}
              coverageItems={coverageItems}
              taskItems={taskItems}
              availableCoverageIds={availableCoverageIds}
              availableTaskIds={availableTaskIds}
              selectedCoverageRerunIds={selectedCoverageRerunIds}
              selectedCoverageIds={selectedCoverageIds}
              isRerunOptionsLoading={rerunOptionsQuery.isLoading}
              isCoverageRerunPending={createCoverageRerun.isPending}
              isTaskRerunPending={createTaskRerun.isPending}
              repairMessage={repairMessage}
              repairMergeSummaries={repairMergeSummaries}
              isRootRun={isRootRun}
              lineage={lineage}
              children={children}
              isChildrenLoading={childrenQuery.isLoading}
              onToggleCoverage={(coverageId, checked) => setSelectedCoverageRerunIds((current) => ({
                ...current,
                [coverageId]: checked,
              }))}
              onStartCoverageRerun={(coverageIds) => void startCoverageRerun(coverageIds)}
              onStartTaskRerun={(taskIds) => void startTaskRerun(taskIds)}
            />
          </TabQueryState>
        )}

        {tab === "contract" && (
          <TabQueryState query={auditQuery} label="Loading run contract...">
          <div className="space-y-4">
            <section className="agentx-panel">
              <div className="agentx-panel-header px-4 py-3">
                <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Artifact Contract</h2>
                <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                  Profile-specific run artifacts required by the AgentX deep research contract.
                </p>
              </div>
              {artifactContract ? (
                <div className="space-y-4 p-4">
                  <div className="grid gap-3 md:grid-cols-4">
                    <SourceMetric label="Status" value={String(artifactContract.status ?? "unknown")} />
                    <SourceMetric label="Depth" value={String(artifactContract.depth ?? "unknown")} />
                    <SourceMetric label="RAG Profile" value={String(artifactContract.rag_profile ?? "unknown")} />
                    <SourceMetric label="Red-Blue" value={String(artifactContract.red_blue_mode ?? "off")} />
                  </div>
                  {contractWarnings.length > 0 ? (
                    <div className="rounded border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-3 py-2 text-xs text-[var(--agentx-warning)]">
                      {contractWarnings.map((warning) => String(warning)).join(" · ")}
                    </div>
                  ) : null}
                  <div className="overflow-x-auto">
                    <table className="agentx-table min-w-[680px] text-left text-sm">
                      <thead>
                        <tr><th className="px-4 py-3">Artifact</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Source</th></tr>
                      </thead>
                      <tbody>
                        {arrayRecords(artifactContract.required_artifacts).map((artifact) => (
                          <tr key={String(artifact.name)}>
                            <td className="px-4 py-3 font-mono text-xs">{String(artifact.name)}</td>
                            <td className="px-4 py-3">{String(artifact.status)}</td>
                            <td className="px-4 py-3 text-xs text-[var(--agentx-ink-muted)]">{String(artifact.source ?? "-")}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : (
                <div className="p-4 text-sm text-[var(--agentx-ink-muted)]">No artifact contract has been built for this run yet.</div>
              )}
            </section>

            <section className="agentx-panel">
              <div className="agentx-panel-header px-4 py-3">
                <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Run Contract</h2>
                <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Resolved model routes and run-level configuration artifacts.</p>
              </div>
              <div className="grid gap-3 p-4 md:grid-cols-4">
                <SourceMetric label="RAG Profile" value={headerValue(run, audit, "rag_profile")} />
                <SourceMetric label="Depth" value={headerValue(run, audit, "depth")} />
                <SourceMetric label="Review" value={headerValue(run, audit, "review_mode")} />
                <SourceMetric label="Source Scope" value={headerValue(run, audit, "source_scope")} />
              </div>
            </section>

            <section className="agentx-panel">
              <div className="agentx-panel-header px-4 py-3">
                <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Resolved Model Routes</h2>
              </div>
              <div className="overflow-x-auto">
                <table className="agentx-table min-w-[760px] text-left text-sm">
                  <thead>
                    <tr><th className="px-4 py-3">Route</th><th className="px-4 py-3">Model</th><th className="px-4 py-3">Source</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Test</th></tr>
                  </thead>
                  <tbody>
                    {modelRoutesQuery.isLoading && <tr><td colSpan={5} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">Loading model routes...</td></tr>}
                    {modelRoutesQuery.isError && <tr><td colSpan={5} className="px-4 py-6 text-center text-[var(--agentx-danger)]">Model routes unavailable.</td></tr>}
                    {arrayRecords((modelRoutesQuery.data as Record<string, unknown> | undefined)?.routes).map((route) => {
                      const test = route.test && typeof route.test === "object" && !Array.isArray(route.test)
                        ? route.test as Record<string, unknown>
                        : {};
                      return (
                        <tr key={String(route.route)}>
                          <td className="px-4 py-3 font-mono text-xs">{String(route.route)}</td>
                          <td className="px-4 py-3">{String(route.model)}</td>
                          <td className="px-4 py-3 text-xs">{String(route.source ?? "-")}</td>
                          <td className="px-4 py-3 text-xs">{String(route.status ?? "-")}</td>
                          <td className="px-4 py-3 text-xs">{String(test.status ?? "-")}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="agentx-panel">
              <div className="agentx-panel-header px-4 py-3">
                <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Raw Audit Artifacts</h2>
              </div>
              <div className="flex flex-wrap gap-2 p-4">
                {auditEntries.length === 0 ? <div className="text-sm text-[var(--agentx-ink-muted)]">No audit artifacts are linked in this run view.</div> : null}
                {auditEntries.map(([key]) => (
                  <a
                    key={key}
                    href={`${apiBaseUrl}/api/workspaces/${workspaceId}/ui/research-runs/${runId}/audit-artifacts/${encodeURIComponent(key)}`}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded border border-[var(--agentx-data)] px-3 py-1.5 text-xs font-medium text-[var(--agentx-data)] hover:bg-[var(--agentx-data-soft)]"
                  >
                    {key}
                  </a>
                ))}
              </div>
            </section>
          </div>
          </TabQueryState>
        )}

        {tab === "events" && (
          <TabQueryState query={eventsQuery} label="Loading run events...">
            <div className="agentx-panel">
              <ProcessLogDrawer
                events={events.map(normalizeRunEvent)}
                emptyLabel="No research run events recorded yet."
              />
            </div>
          </TabQueryState>
        )}

        {tab === "artifacts" && (
          <TabQueryState query={artifactsQuery} label="Loading artifacts...">
            <div className="agentx-panel">
              <table className="agentx-table text-left text-sm">
                <thead><tr><th className="px-4 py-3">Type</th><th className="px-4 py-3">ID</th><th className="px-4 py-3">Created</th></tr></thead>
                <tbody>
                  {artifacts.length === 0 && <tr><td colSpan={3} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">No artifacts yet.</td></tr>}
                  {artifacts.map((a: Record<string, unknown>) => (
                    <tr
                      key={String(a.artifact_id)}
                      className="cursor-pointer"
                      onClick={() => setArtifactDetailId(String(a.artifact_id))}
                    >
                      <td className="px-4 py-3 font-medium">{String(a.artifact_type)}</td>
                      <td className="px-4 py-3 font-mono text-xs">{String(a.artifact_id).slice(0, 16)}...</td>
                      <td className="px-4 py-3 text-xs text-[var(--agentx-ink-muted)]">{String(a.created_at ?? "").slice(0, 10)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </TabQueryState>
        )}

        {tab === "audit" && (
          <TabQueryState query={auditQuery} label="Loading run audit...">
            <AuditPanel audit={audit} title="Run Audit" />
          </TabQueryState>
        )}

        {tab === "discovery" && (
          <TabQueryState query={discoveryQuery} label="Loading discovered sources...">
            <RunDiscoveryPanel
              discoveryItems={discoveryItems}
              discoverySummary={discoverySummary}
              sourceScopeEnforcement={sourceScopeEnforcement}
              sourceRouteItems={sourceRouteItems}
              pagination={(discoveryData?.pagination ?? null) as Record<string, unknown> | null}
              onPageChange={setDiscoveryOffset}
            />
          </TabQueryState>
        )}

        {tab === "lifecycle" && (
          <TabQueryState query={lifecycleQuery} label="Loading source lifecycle...">
            <RunSourceLifecyclePanel
              items={sourceLifecycleTimeline}
              pagination={(lifecycleData?.pagination ?? null) as Record<string, unknown> | null}
              onPageChange={setLifecycleOffset}
            />
          </TabQueryState>
        )}

        {tab === "sources" && (
          <TabQueryState query={sourcesQuery} label="Loading run sources...">
            <RunSourcesPanel
              sourceItems={sourceItems}
              sourceSummary={sourceSummary}
              selectedRunSourceIds={selectedRunSourceIds}
              selectedSourceIds={selectedSourceIds}
              promotionMessages={promotionMessages}
              batchSaving={batchSaving}
              savingRunSourceId={savingRunSourceId}
              isSavingRunSource={promoteSource.isPending}
              citedPromotableCount={citedPromotableCount}
              officialAcademicPromotableCount={officialAcademicPromotableCount}
              citationSafePromotableCount={citationSafePromotableCount}
              verifiedPromotableCount={verifiedPromotableCount}
              pagination={(sourcesData?.pagination ?? null) as Record<string, unknown> | null}
              onPageChange={setSourcesOffset}
              onToggleSource={(sourceId, checked) => {
                setSelectedRunSourceIds((current) => ({
                  ...current,
                  [sourceId]: checked,
                }));
              }}
              onSaveSource={(source) => void saveRunSource(source)}
              onSaveBatch={(mode, runSourceIds) => void saveRunSourcesBatch(mode, runSourceIds)}
            />
          </TabQueryState>
        )}

        {tab === "evidence_map" && (
          loadFullEvidenceMap ? (
            <TabQueryState query={evidenceMapQuery} label="Loading full evidence map...">
              <RunEvidenceGraphPanel
                graph={evidenceGraph}
                sourceItems={arrayRecords(evidenceMapData?.source_items)}
                claimEvidenceItems={claimEvidenceItems}
                citationEvidenceItems={citationEvidenceItems}
              />
            </TabQueryState>
          ) : (
            <TabQueryState query={evidenceMapSummaryQuery} label="Loading evidence map summary...">
              <EvidenceMapSummaryPanel
                summary={(evidenceMapSummaryQuery.data ?? {}) as Record<string, unknown>}
                onLoadFull={() => setLoadFullEvidenceMap(true)}
              />
            </TabQueryState>
          )
        )}

        {tab === "evidence" && (
          <RunEvidenceChunksPanel
            workspaceId={workspaceId}
            runId={runId}
            focusChunkId={requestedChunkId}
            legacyEvidenceItems={evidenceItems}
            onOpenEvidence={(ref) => openEvidence(workspaceId!, { kind: "global_evidence_ref", ref })}
          />
        )}
      </div>
      {artifactDetailId ? (
        <ArtifactDetailDrawer
          artifactId={artifactDetailId}
          query={artifactDetailQuery}
          onClose={() => setArtifactDetailId(undefined)}
        />
      ) : null}
    </div>
  );
}

function isRunDetailTab(value: string | null): value is RunDetailTab {
  return RUN_DETAIL_TAB_GROUPS.some((group) => group.tabs.some((tab) => tab.id === value));
}

function RunDetailSectionNav({
  groups,
  active,
  onChange,
}: {
  groups: typeof RUN_DETAIL_TAB_GROUPS;
  active: RunDetailTab;
  onChange: (tab: RunDetailTab) => void;
}) {
  return (
    <nav className="agentx-panel p-2" aria-label="Research run detail sections">
      <div className="grid gap-2 xl:grid-cols-4">
        {groups.map((group) => (
          <div key={group.group} className="rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-2">
            <div className="px-2 pb-2">
              <div className="text-[11px] font-semibold uppercase tracking-[0.16em] text-[var(--agentx-ink-faint)]">
                {group.group}
              </div>
              <div className="mt-1 text-xs leading-4 text-[var(--agentx-ink-muted)]">
                {group.description}
              </div>
            </div>
            <div className="flex flex-wrap gap-1">
              {group.tabs.map((tab) => {
                const Icon = tab.icon;
                const selected = active === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => onChange(tab.id)}
                    className={`inline-flex min-h-8 cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                      selected
                        ? "bg-[var(--agentx-primary)] text-white shadow-[var(--agentx-shadow-tight)]"
                        : "text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]"
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5 shrink-0" />
                    {tab.label}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </nav>
  );
}

function TabQueryState({
  query,
  label,
  children,
}: {
  query: { isLoading: boolean; isError: boolean; error: unknown };
  label: string;
  children: ReactNode;
}) {
  if (query.isLoading) return <LoadingState label={label} />;
  if (query.isError) return <ErrorState error={query.error} />;
  return <>{children}</>;
}

function EvidenceMapSummaryPanel({
  summary,
  onLoadFull,
}: {
  summary: Record<string, unknown>;
  onLoadFull: () => void;
}) {
  return (
    <div className="space-y-4">
      <section className="agentx-panel p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Evidence Map Summary</h2>
            <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
              Lightweight evidence graph counts. Load the full graph only when you need claim/citation-level inspection.
            </p>
          </div>
          <button
            type="button"
            onClick={onLoadFull}
            className="rounded-md border border-[var(--agentx-primary)] bg-[var(--agentx-primary)] px-3 py-2 text-sm font-medium text-white hover:brightness-95"
          >
            Load full evidence map
          </button>
        </div>
      </section>
      <div className="grid gap-3 md:grid-cols-6">
        <SourceMetric label="Sources" value={summary.source_count ?? 0} />
        <SourceMetric label="Documents" value={summary.document_count ?? 0} />
        <SourceMetric label="Chunks" value={summary.chunk_count ?? 0} />
        <SourceMetric label="Claims" value={summary.claim_count ?? 0} />
        <SourceMetric label="Citations" value={summary.citation_count ?? 0} />
        <SourceMetric label="Edge Estimate" value={summary.edge_count_estimate ?? 0} />
      </div>
    </div>
  );
}

function SourceMetric({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
      <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">{label}</div>
      <div className="mt-1 truncate text-lg font-semibold text-[var(--agentx-ink)]">{String(value ?? 0)}</div>
    </div>
  );
}

function headerValue(
  run: Record<string, unknown>,
  audit: Record<string, Record<string, unknown> | undefined>,
  key: string,
) {
  const direct = run[key];
  if (direct !== undefined && direct !== null && String(direct).length > 0) return direct;
  for (const artifact of Object.values(audit)) {
    if (!artifact) continue;
    const data = artifact.data && typeof artifact.data === "object" && !Array.isArray(artifact.data)
      ? artifact.data as Record<string, unknown>
      : artifact;
    const value = data[key];
    if (value !== undefined && value !== null && String(value).length > 0) return value;
    const config = data.canonical_effective_config && typeof data.canonical_effective_config === "object" && !Array.isArray(data.canonical_effective_config)
      ? data.canonical_effective_config as Record<string, unknown>
      : {};
    const configValue = config[key];
    if (configValue !== undefined && configValue !== null && String(configValue).length > 0) return configValue;
  }
  return "-";
}

function ArtifactDetailDrawer({
  artifactId,
  query,
  onClose,
}: {
  artifactId: string;
  query: {
    isLoading: boolean;
    isError: boolean;
    error: unknown;
    data: unknown;
  };
  onClose: () => void;
}) {
  const artifact = query.data && typeof query.data === "object" && !Array.isArray(query.data)
    ? query.data as Record<string, unknown>
    : {};
  const contentJson = String(artifact.content_json ?? "");
  const contentText = String(artifact.content_text ?? "");
  const metadataJson = String(artifact.metadata_json ?? "");
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30">
      <div className="h-full w-full max-w-3xl overflow-y-auto bg-[var(--agentx-surface)] shadow-xl">
        <div className="agentx-panel-header sticky top-0 flex items-center justify-between px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Artifact Detail</h2>
            <div className="mt-1 font-mono text-xs text-[var(--agentx-ink-muted)]">{artifactId}</div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-[var(--agentx-border)] px-3 py-1.5 text-sm text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]"
          >
            Close
          </button>
        </div>
        <div className="space-y-4 p-5">
          {query.isLoading ? <div className="text-sm text-[var(--agentx-ink-muted)]">Loading artifact...</div> : null}
          {query.isError ? (
            <div className="rounded border border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] px-3 py-2 text-sm text-[var(--agentx-danger)]">
              {query.error instanceof Error ? query.error.message : "Artifact detail unavailable"}
            </div>
          ) : null}
          {!query.isLoading && !query.isError ? (
            <>
              <div className="grid gap-3 md:grid-cols-2">
                <SourceMetric label="Type" value={artifact.artifact_type ?? "-"} />
                <SourceMetric label="Schema" value={artifact.schema_version ?? "-"} />
                <SourceMetric label="Created" value={String(artifact.created_at ?? "-").slice(0, 19)} />
                <SourceMetric label="Checksum" value={artifact.checksum ?? "-"} />
              </div>
              {artifact.file_path ? (
                <div className="rounded border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
                  <div className="text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">File Path</div>
                  <div className="mt-1 break-all font-mono text-xs text-[var(--agentx-ink)]">{String(artifact.file_path)}</div>
                </div>
              ) : null}
              <ArtifactBlock title="Content JSON" value={contentJson} />
              <ArtifactBlock title="Content Text" value={contentText} />
              <ArtifactBlock title="Metadata JSON" value={metadataJson} />
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function ArtifactBlock({ title, value }: { title: string; value: string }) {
  return (
    <section className="rounded border border-[var(--agentx-border)] bg-[var(--agentx-surface)]">
      <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">{title}</div>
      {value ? (
        <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words p-3 text-xs text-[var(--agentx-ink)]">{value}</pre>
      ) : (
        <div className="p-3 text-sm text-[var(--agentx-ink-muted)]">Unavailable</div>
      )}
    </section>
  );
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.map((item) => String(item)).filter(Boolean)
    : [];
}

function arrayRecords(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> =>
        Boolean(item) && typeof item === "object" && !Array.isArray(item)
      )
    : [];
}
