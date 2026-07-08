import { Link } from "react-router-dom";
import { ActionButton } from "@/shared/ui/Primitives";

type RunDetailRepairPanelProps = {
  workspaceId?: string;
  runId?: string;
  coverageItems: Record<string, unknown>[];
  taskItems: Record<string, unknown>[];
  availableCoverageIds: string[];
  availableTaskIds: string[];
  selectedCoverageRerunIds: Record<string, boolean>;
  selectedCoverageIds: string[];
  isRerunOptionsLoading: boolean;
  isCoverageRerunPending: boolean;
  isTaskRerunPending: boolean;
  repairMessage: string | null;
  repairMergeSummaries: Record<string, unknown>[];
  isRootRun: boolean;
  lineage: Record<string, unknown>;
  children: Record<string, unknown>[];
  isChildrenLoading: boolean;
  onToggleCoverage: (coverageId: string, checked: boolean) => void;
  onStartCoverageRerun: (coverageIds: string[]) => void;
  onStartTaskRerun: (taskIds: string[]) => void;
};

export function RunDetailRepairPanel({
  workspaceId,
  runId,
  coverageItems,
  taskItems,
  availableCoverageIds,
  availableTaskIds,
  selectedCoverageRerunIds,
  selectedCoverageIds,
  isRerunOptionsLoading,
  isCoverageRerunPending,
  isTaskRerunPending,
  repairMessage,
  repairMergeSummaries,
  isRootRun,
  lineage,
  children,
  isChildrenLoading,
  onToggleCoverage,
  onStartCoverageRerun,
  onStartTaskRerun,
}: RunDetailRepairPanelProps) {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <CoverageRerunPanel
          coverageItems={coverageItems}
          availableCoverageIds={availableCoverageIds}
          selectedCoverageRerunIds={selectedCoverageRerunIds}
          selectedCoverageIds={selectedCoverageIds}
          isLoading={isRerunOptionsLoading}
          isPending={isCoverageRerunPending}
          onToggleCoverage={onToggleCoverage}
          onStartCoverageRerun={onStartCoverageRerun}
        />
        <TaskRerunPanel
          taskItems={taskItems}
          availableTaskIds={availableTaskIds}
          isPending={isTaskRerunPending}
          onStartTaskRerun={onStartTaskRerun}
        />
      </div>

      {repairMessage ? (
        <div className="rounded-[8px] border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-4 py-3 text-sm text-[var(--agentx-ink-muted)] shadow-[var(--agentx-shadow-tight)]">{repairMessage}</div>
      ) : null}

      <RepairMergeSummaryPanel summaries={repairMergeSummaries} workspaceId={workspaceId} />

      <ChildrenLineagePanel
        workspaceId={workspaceId}
        runId={runId}
        isRootRun={isRootRun}
        lineage={lineage}
        children={children}
        isChildrenLoading={isChildrenLoading}
      />
    </div>
  );
}

function CoverageRerunPanel({
  coverageItems,
  availableCoverageIds,
  selectedCoverageRerunIds,
  selectedCoverageIds,
  isLoading,
  isPending,
  onToggleCoverage,
  onStartCoverageRerun,
}: Pick<
  RunDetailRepairPanelProps,
  | "coverageItems"
  | "availableCoverageIds"
  | "selectedCoverageRerunIds"
  | "selectedCoverageIds"
  | "onToggleCoverage"
  | "onStartCoverageRerun"
> & {
  isLoading: boolean;
  isPending: boolean;
}) {
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Coverage Rerun</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Create a child run for selected coverage targets.</p>
      </div>
      <div className="p-4">
        {isLoading ? <div className="text-sm text-[var(--agentx-ink-muted)]">Loading rerun options...</div> : null}
        {availableCoverageIds.length === 0 ? (
          <div className="text-sm text-[var(--agentx-ink-muted)]">No coverage targets are available for rerun.</div>
        ) : (
          <div className="space-y-2">
            {availableCoverageIds.map((coverageId) => {
              const coverage = coverageItems.find((item) =>
                String(item.coverage_item_id ?? item.item_key ?? "") === coverageId
              );
              return (
                <label key={coverageId} className="flex items-start gap-2 rounded-[7px] border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-sm">
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={Boolean(selectedCoverageRerunIds[coverageId])}
                    onChange={(event) => onToggleCoverage(coverageId, event.target.checked)}
                  />
                  <span>
                    <span className="block font-medium text-[var(--agentx-ink)]">{String(coverage?.title ?? coverageId)}</span>
                    <span className="block font-mono text-xs text-[var(--agentx-ink-muted)]">{coverageId}</span>
                  </span>
                </label>
              );
            })}
            <ActionButton
              type="button"
              disabled={selectedCoverageIds.length === 0 || isPending}
              onClick={() => onStartCoverageRerun(selectedCoverageIds)}
              variant="primary"
            >
              {isPending ? "Starting..." : `Rerun Coverage (${selectedCoverageIds.length})`}
            </ActionButton>
          </div>
        )}
      </div>
    </section>
  );
}

function TaskRerunPanel({
  taskItems,
  availableTaskIds,
  isPending,
  onStartTaskRerun,
}: Pick<RunDetailRepairPanelProps, "taskItems" | "availableTaskIds" | "onStartTaskRerun"> & {
  isPending: boolean;
}) {
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Task Rerun</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Rerun a DAG task as a child run.</p>
      </div>
      <div className="divide-y divide-[var(--agentx-border)]">
        {availableTaskIds.length === 0 ? (
          <div className="p-4 text-sm text-[var(--agentx-ink-muted)]">No task targets are available for rerun.</div>
        ) : null}
        {availableTaskIds.map((taskId) => {
          const task = taskItems.find((item) => String(item.task_id ?? "") === taskId);
          return (
            <div key={taskId} className="flex items-center justify-between gap-3 p-4 text-sm">
              <div>
                <div className="font-mono text-xs font-semibold text-[var(--agentx-ink)]">{taskId}</div>
                <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{String(task?.status ?? "available")}</div>
              </div>
              <ActionButton
                type="button"
                disabled={isPending}
                onClick={() => onStartTaskRerun([taskId])}
                size="sm"
              >
                Rerun
              </ActionButton>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function ChildrenLineagePanel({
  workspaceId,
  runId,
  isRootRun,
  lineage,
  children,
  isChildrenLoading,
}: Pick<
  RunDetailRepairPanelProps,
  "workspaceId" | "runId" | "isRootRun" | "lineage" | "children" | "isChildrenLoading"
>) {
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Children And Lineage</h2>
      </div>
      <div className="grid gap-4 p-4 lg:grid-cols-2">
        <div>
          <div className="text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Lineage</div>
          {isRootRun ? (
            <div className="mt-2 text-sm text-[var(--agentx-ink-muted)]">Root run. Child runs are listed separately.</div>
          ) : lineage.unavailable ? (
            <div className="mt-2 text-sm text-[var(--agentx-ink-muted)]">Lineage is not recorded for this root run.</div>
          ) : (
            <dl className="mt-2 space-y-2 text-sm">
              <div><dt className="text-xs text-[var(--agentx-ink-muted)]">Root</dt><dd className="font-mono text-xs">{String(lineage.root_run_id ?? runId)}</dd></div>
              <div><dt className="text-xs text-[var(--agentx-ink-muted)]">Parent</dt><dd className="font-mono text-xs">{String(lineage.parent_run_id ?? "-")}</dd></div>
              <div><dt className="text-xs text-[var(--agentx-ink-muted)]">Depth</dt><dd>{String(lineage.lineage_depth ?? 0)}</dd></div>
            </dl>
          )}
        </div>
        <div>
          <div className="text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Child Runs</div>
          <div className="mt-2 space-y-2">
            {isChildrenLoading ? <div className="text-sm text-[var(--agentx-ink-muted)]">Loading child runs...</div> : null}
            {children.length === 0 ? <div className="text-sm text-[var(--agentx-ink-muted)]">No child runs yet.</div> : null}
            {children.map((child) => (
              <Link
                key={String(child.child_run_id)}
                to={`/workspaces/${workspaceId}/runs/${String(child.child_run_id)}`}
                className="block rounded border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-sm hover:bg-[var(--agentx-primary-soft)]"
              >
                <div className="font-mono text-xs font-semibold text-[var(--agentx-data)]">{String(child.child_run_id)}</div>
                <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                  {String(child.relation_type)} · {String(child.created_at ?? "").slice(0, 19)}
                </div>
              </Link>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

function RepairMergeSummaryPanel({
  summaries,
  workspaceId,
}: {
  summaries: Record<string, unknown>[];
  workspaceId: string | undefined;
}) {
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Repair Merge Summary</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
          Child-run repair summaries comparing parent and child source, evidence, coverage, claim, and citation counts.
        </p>
      </div>
      <div className="divide-y divide-[var(--agentx-border)]">
        {summaries.length === 0 ? (
          <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">No repair merge summary has been rebuilt for this run.</div>
        ) : null}
        {summaries.map((summary, index) => {
          const childRunId = String(summary.child_run_id ?? "");
          const warnings = stringArray(summary.warnings);
          return (
            <div key={String(summary.repair_summary_id ?? `${childRunId}:${index}`)} className="p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-[var(--agentx-ink)]">{childRunId || "child run"}</span>
                    <DecisionPill value={String(summary.child_status ?? "unknown")} />
                    {summary.verifier_rerun_recommended ? (
                      <span className="rounded border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-2 py-0.5 text-xs font-medium text-[var(--agentx-warning)]">verifier rerun recommended</span>
                    ) : null}
                  </div>
                  <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                    {String(summary.relation_type ?? "repair")} · {String(summary.report_staleness_status ?? "unknown")}
                  </div>
                  {summary.repair_reason ? (
                    <div className="mt-2 text-sm text-[var(--agentx-ink-muted)]">{String(summary.repair_reason)}</div>
                  ) : null}
                </div>
                {workspaceId && childRunId ? (
                  <Link className="agentx-link text-xs" to={`/workspaces/${workspaceId}/runs/${childRunId}`}>
                    Open child run
                  </Link>
                ) : null}
              </div>
              <div className="mt-4 grid gap-3 md:grid-cols-5">
                <RepairDelta label="Sources" delta={summary.source_delta} />
                <RepairDelta label="Evidence" delta={summary.evidence_delta} />
                <RepairDelta label="Coverage" delta={summary.coverage_delta} />
                <RepairDelta label="Claims" delta={summary.claim_delta} />
                <RepairDelta label="Citations" delta={summary.citation_delta} />
              </div>
              <div className="mt-3 flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
                {stringArray(summary.target_coverage_ids).length ? <span>coverage: {stringArray(summary.target_coverage_ids).join(", ")}</span> : null}
                {stringArray(summary.source_task_ids).length ? <span>tasks: {stringArray(summary.source_task_ids).join(", ")}</span> : null}
              </div>
              {warnings.length ? (
                <div className="mt-3 rounded border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-3 py-2 text-xs text-[var(--agentx-warning)]">{warnings.join(", ")}</div>
              ) : null}
            </div>
          );
        })}
      </div>
    </section>
  );
}

function RepairDelta({ label, delta }: { label: string; delta: unknown }) {
  const value = delta && typeof delta === "object" && !Array.isArray(delta)
    ? delta as Record<string, unknown>
    : {};
  const deltaValue = Number(value.delta ?? 0);
  const tone = deltaValue > 0 ? "text-[var(--agentx-accent)]" : deltaValue < 0 ? "text-[var(--agentx-danger)]" : "text-[var(--agentx-ink-muted)]";
  return (
    <div className="border-l border-[var(--agentx-border)] pl-3">
      <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">{label}</div>
      <div className={`mt-1 text-sm font-semibold ${tone}`}>
        {deltaValue > 0 ? "+" : ""}{deltaValue}
      </div>
      <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
        {String(value.parent ?? 0)} {"->"} {String(value.child ?? 0)}
      </div>
    </div>
  );
}

function DecisionPill({ value }: { value: string }) {
  const tone = value === "accepted"
    ? "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]"
    : value === "rejected" || value === "fetch_failed"
      ? "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]"
      : "border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]";
  return <span className={`inline-flex rounded-full border px-2 py-0.5 text-xs font-medium ${tone}`}>{value}</span>;
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.map((item) => String(item)).filter(Boolean)
    : [];
}
