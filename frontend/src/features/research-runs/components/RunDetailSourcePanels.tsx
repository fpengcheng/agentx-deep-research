type DiscoveryPanelProps = {
  discoveryItems: Record<string, unknown>[];
  discoverySummary: Record<string, unknown>;
  sourceScopeEnforcement: Record<string, unknown>;
  sourceRouteItems: Record<string, unknown>[];
  pagination?: Record<string, unknown> | null;
  onPageChange?: (offset: number) => void;
};

type SourceLifecyclePanelProps = {
  items: Record<string, unknown>[];
  pagination?: Record<string, unknown> | null;
  onPageChange?: (offset: number) => void;
};

type RunSourcesPanelProps = {
  sourceItems: Record<string, unknown>[];
  sourceSummary: Record<string, unknown>;
  selectedRunSourceIds: Record<string, boolean>;
  selectedSourceIds: string[];
  promotionMessages: Record<string, string>;
  batchSaving: boolean;
  savingRunSourceId: string | undefined;
  isSavingRunSource: boolean;
  citedPromotableCount: number;
  officialAcademicPromotableCount: number;
  citationSafePromotableCount: number;
  verifiedPromotableCount: number;
  pagination?: Record<string, unknown> | null;
  onPageChange?: (offset: number) => void;
  onToggleSource: (sourceId: string, checked: boolean) => void;
  onSaveSource: (source: Record<string, unknown>) => void;
  onSaveBatch: (mode: string, runSourceIds?: string[]) => void;
};

export function RunDiscoveryPanel({
  discoveryItems,
  discoverySummary,
  sourceScopeEnforcement,
  sourceRouteItems,
  pagination,
  onPageChange,
}: DiscoveryPanelProps) {
  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-5">
        <SourceMetric label="Discovered" value={discoverySummary.total ?? discoveryItems.length} />
        <SourceMetric label="Accepted" value={discoverySummary.accepted ?? 0} />
        <SourceMetric label="External" value={discoverySummary.external ?? 0} />
        <SourceMetric label="Workspace" value={discoverySummary.workspace ?? 0} />
        <SourceMetric label="Fetch Failed" value={discoverySummary.fetch_failed ?? 0} />
      </div>
      <SourceScopeEnforcementPanel summary={sourceScopeEnforcement} />
      <SourceRoutingPanel routes={sourceRouteItems} />
      <DiscoveredSourcesTable discoveryItems={discoveryItems} />
      <PaginationControls pagination={pagination} onPageChange={onPageChange} />
    </div>
  );
}

export function RunSourceLifecyclePanel({ items, pagination, onPageChange }: SourceLifecyclePanelProps) {
  const rebuiltCount = items.filter((item) => String(item.sync_source ?? "") === "read_model_rebuild").length;
  const liveCount = items.filter((item) => String(item.sync_source ?? "") === "live_execution").length;
  return (
    <section className="space-y-4">
      <div className="grid gap-3 md:grid-cols-5">
        <SourceMetric label="Lifecycle Events" value={items.length} />
        <SourceMetric label="Discovery" value={items.filter((item) => String(item.event_type ?? "") === "discovered").length} />
        <SourceMetric label="Evidence" value={items.filter((item) => String(item.event_stage ?? "") === "run_evidence").length} />
        <SourceMetric label="Live" value={liveCount} />
        <SourceMetric label="Rebuilt" value={rebuiltCount} />
      </div>
      <div className="agentx-panel">
        <div className="agentx-panel-header px-4 py-3">
          <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Source Lifecycle Timeline</h2>
          <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
            Event-backed source history for discovery, source decisions, evidence construction, citation, verification, and promotion.
          </p>
          {rebuiltCount > 0 ? (
            <p className="mt-1 text-xs font-medium text-[var(--agentx-warning)]">
              Some events were rebuilt from read models for historical runs, not emitted live by the execution layer.
            </p>
          ) : null}
        </div>
        <div className="overflow-x-auto">
          <table className="agentx-table min-w-[1180px] text-left text-sm">
            <thead>
              <tr>
                <th className="px-4 py-3">Event</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Provider</th>
                <th className="px-4 py-3">Task</th>
                <th className="px-4 py-3">Coverage</th>
                <th className="px-4 py-3">Claim</th>
                <th className="px-4 py-3">Document</th>
                <th className="px-4 py-3">Reason</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">
                    Source lifecycle events have not been rebuilt for this run.
                  </td>
                </tr>
              ) : null}
              {items.map((item, index) => {
                const url = item.url ? String(item.url) : "";
                const coverageIds = stringArray(item.coverage_ids);
                const title = String(item.title ?? item.domain ?? url ?? item.run_source_id ?? item.candidate_source_id ?? "Source event");
                return (
                  <tr key={String(item.event_id ?? `${item.event_type ?? "event"}:${index}`)}>
                    <td className="px-4 py-3">
                      <div className="font-medium text-[var(--agentx-ink)]">{String(item.event_type ?? "event")}</div>
                      <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{String(item.event_stage ?? "-")}</div>
                    </td>
                    <td className="px-4 py-3">
                      <DecisionPill value={String(item.event_status ?? "unknown")} />
                    </td>
                    <td className="max-w-[280px] px-4 py-3">
                      <div className="truncate font-medium text-[var(--agentx-ink)]">{title}</div>
                      <div className="mt-1 truncate text-xs text-[var(--agentx-ink-muted)]">{String(item.domain ?? url ?? "")}</div>
                    </td>
                    <td className="px-4 py-3 text-xs">{String(item.provider ?? "-")}</td>
                    <td className="px-4 py-3 font-mono text-xs">{String(item.task_id ?? "-")}</td>
                    <td className="px-4 py-3 text-xs">{coverageIds.length ? coverageIds.join(", ") : "-"}</td>
                    <td className="px-4 py-3 font-mono text-xs">{String(item.claim_id ?? "-")}</td>
                    <td className="px-4 py-3 font-mono text-xs">{String(item.document_id ?? item.chunk_id ?? "-")}</td>
                    <td className="max-w-[260px] px-4 py-3 text-xs">
                      <div className="line-clamp-2">{String(item.reason_code ?? item.message ?? item.sync_source ?? "-")}</div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
      <PaginationControls pagination={pagination} onPageChange={onPageChange} />
    </section>
  );
}

export function RunSourcesPanel({
  sourceItems,
  sourceSummary,
  selectedRunSourceIds,
  selectedSourceIds,
  promotionMessages,
  batchSaving,
  savingRunSourceId,
  isSavingRunSource,
  citedPromotableCount,
  officialAcademicPromotableCount,
  citationSafePromotableCount,
  verifiedPromotableCount,
  pagination,
  onPageChange,
  onToggleSource,
  onSaveSource,
  onSaveBatch,
}: RunSourcesPanelProps) {
  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-6">
        <SourceMetric label="Total" value={sourceSummary.total ?? sourceItems.length} />
        <SourceMetric label="External" value={sourceSummary.external ?? 0} />
        <SourceMetric label="Workspace" value={sourceSummary.workspace ?? 0} />
        <SourceMetric label="Cited" value={sourceSummary.cited ?? 0} />
        <SourceMetric label="Full Text" value={sourceSummary.fulltext ?? 0} />
        <SourceMetric label="Verified" value={sourceSummary.verified ?? 0} />
      </div>
      <PromotionQueue
        selectedSourceIds={selectedSourceIds}
        batchSaving={batchSaving}
        citedPromotableCount={citedPromotableCount}
        officialAcademicPromotableCount={officialAcademicPromotableCount}
        citationSafePromotableCount={citationSafePromotableCount}
        verifiedPromotableCount={verifiedPromotableCount}
        batchMessage={promotionMessages.__batch}
        onSaveBatch={onSaveBatch}
      />
      <RunSourcesTable
        sourceItems={sourceItems}
        selectedRunSourceIds={selectedRunSourceIds}
        promotionMessages={promotionMessages}
        batchSaving={batchSaving}
        savingRunSourceId={savingRunSourceId}
        isSavingRunSource={isSavingRunSource}
        onToggleSource={onToggleSource}
        onSaveSource={onSaveSource}
      />
      <PaginationControls pagination={pagination} onPageChange={onPageChange} />
    </div>
  );
}

function PaginationControls({
  pagination,
  onPageChange,
}: {
  pagination?: Record<string, unknown> | null;
  onPageChange?: (offset: number) => void;
}) {
  if (!pagination || !onPageChange) return null;
  const limit = Number(pagination.limit ?? 50);
  const offset = Number(pagination.offset ?? 0);
  const total = Number(pagination.total ?? 0);
  const hasMore = Boolean(pagination.has_more ?? pagination.hasMore);
  if (total <= limit && offset === 0) return null;
  return (
    <div className="agentx-panel flex flex-wrap items-center justify-end gap-2 px-4 py-3 text-xs text-[var(--agentx-ink-muted)]">
      <button
        type="button"
        className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1 disabled:cursor-not-allowed disabled:text-[var(--agentx-ink-faint)]"
        disabled={offset <= 0}
        onClick={() => onPageChange(Math.max(0, offset - limit))}
      >
        Prev
      </button>
      <span>{total === 0 ? "0 of 0" : `${offset + 1}-${Math.min(offset + limit, total)} of ${total}`}</span>
      <button
        type="button"
        className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1 disabled:cursor-not-allowed disabled:text-[var(--agentx-ink-faint)]"
        disabled={!hasMore}
        onClick={() => onPageChange(offset + limit)}
      >
        Next
      </button>
    </div>
  );
}

function DiscoveredSourcesTable({ discoveryItems }: { discoveryItems: Record<string, unknown>[] }) {
  return (
    <div className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Discovered Sources</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
          Candidate sources and provider diagnostics observed during retrieval, including accepted and failed discovery attempts.
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="agentx-table min-w-[1220px] text-left text-sm">
          <thead>
            <tr>
              <th className="px-4 py-3">Candidate</th>
              <th className="px-4 py-3">Stage</th>
              <th className="px-4 py-3">Query</th>
              <th className="px-4 py-3">Provider</th>
              <th className="px-4 py-3">Rank</th>
              <th className="px-4 py-3">Decision</th>
              <th className="px-4 py-3">Origin</th>
              <th className="px-4 py-3">Task</th>
              <th className="px-4 py-3">Claim</th>
              <th className="px-4 py-3">Coverage</th>
              <th className="px-4 py-3">Fetch</th>
            </tr>
          </thead>
          <tbody>
            {discoveryItems.length === 0 ? (
              <tr>
                <td colSpan={11} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">
                  Discovery trace is not available for this attempt.
                </td>
              </tr>
            ) : null}
            {discoveryItems.map((item) => {
              const coverageIds = stringArray(item.coverage_ids);
              const url = item.url ? String(item.url) : "";
              return (
                <tr key={String(item.candidate_source_id ?? item.url ?? `candidate-${url}`)}>
                  <td className="max-w-[260px] px-4 py-3">
                    <div className="truncate font-medium text-[var(--agentx-ink)]">{String(item.title ?? url ?? "Untitled candidate")}</div>
                    <div className="mt-1 truncate text-xs text-[var(--agentx-ink-muted)]">{String(item.domain ?? url ?? "")}</div>
                  </td>
                  <td className="px-4 py-3 text-xs">{String(item.discovery_stage ?? "dag_research")}</td>
                  <td className="max-w-[260px] px-4 py-3 text-xs">
                    <div className="line-clamp-2">{String(item.query ?? "-")}</div>
                  </td>
                  <td className="px-4 py-3 text-xs">{String(item.provider ?? "-")}</td>
                  <td className="px-4 py-3">{String(item.rank ?? "-")}</td>
                  <td className="px-4 py-3">
                    <DecisionPill value={String(item.decision ?? "unknown")} />
                  </td>
                  <td className="px-4 py-3">
                    <SourcePill value={String(item.source_origin ?? "unknown")} />
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{String(item.task_id ?? "-")}</td>
                  <td className="px-4 py-3 font-mono text-xs">{String(item.claim_id ?? "-")}</td>
                  <td className="px-4 py-3 text-xs">{coverageIds.length ? coverageIds.join(", ") : "-"}</td>
                  <td className="px-4 py-3 text-xs">{String(item.fetch_status ?? "-")}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function PromotionQueue({
  selectedSourceIds,
  batchSaving,
  citedPromotableCount,
  officialAcademicPromotableCount,
  citationSafePromotableCount,
  verifiedPromotableCount,
  batchMessage,
  onSaveBatch,
}: {
  selectedSourceIds: string[];
  batchSaving: boolean;
  citedPromotableCount: number;
  officialAcademicPromotableCount: number;
  citationSafePromotableCount: number;
  verifiedPromotableCount: number;
  batchMessage?: string;
  onSaveBatch: (mode: string, runSourceIds?: string[]) => void;
}) {
  return (
    <div className="agentx-panel p-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Promotion Queue</h2>
          <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
            Save high-value run sources into the workspace library without automatically importing every discovered web result.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <PromotionButton
            label={`Save selected (${selectedSourceIds.length})`}
            tone="neutral"
            disabled={selectedSourceIds.length === 0 || batchSaving}
            onClick={() => onSaveBatch("selected", selectedSourceIds)}
          />
          <PromotionButton
            label={`Save cited (${citedPromotableCount})`}
            tone="blue"
            disabled={citedPromotableCount === 0 || batchSaving}
            onClick={() => onSaveBatch("cited")}
          />
          <PromotionButton
            label={`Save official/academic (${officialAcademicPromotableCount})`}
            tone="emerald"
            disabled={officialAcademicPromotableCount === 0 || batchSaving}
            onClick={() => onSaveBatch("official_academic")}
          />
          <PromotionButton
            label={`Save citation-safe (${citationSafePromotableCount})`}
            tone="purple"
            disabled={citationSafePromotableCount === 0 || batchSaving}
            onClick={() => onSaveBatch("citation_safe")}
          />
          <PromotionButton
            label={`Save verified (${verifiedPromotableCount})`}
            tone="rose"
            disabled={verifiedPromotableCount === 0 || batchSaving}
            onClick={() => onSaveBatch("verified")}
          />
        </div>
      </div>
      {batchMessage ? (
        <div className="mt-3 text-xs text-[var(--agentx-ink-muted)]">{batchMessage}</div>
      ) : null}
    </div>
  );
}

function PromotionButton({
  label,
  tone,
  disabled,
  onClick,
}: {
  label: string;
  tone: "neutral" | "blue" | "emerald" | "purple" | "rose";
  disabled: boolean;
  onClick: () => void;
}) {
  const toneClass = {
    neutral: "border-[var(--agentx-border)] text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-surface-subtle)]",
    blue: "border-[var(--agentx-data)] text-[var(--agentx-data)] hover:bg-[var(--agentx-data-soft)]",
    emerald: "border-[var(--agentx-accent)] text-[var(--agentx-accent)] hover:bg-[var(--agentx-accent-soft)]",
    purple: "border-[var(--agentx-data)] text-[var(--agentx-data)] hover:bg-[var(--agentx-data-soft)]",
    rose: "border-[var(--agentx-danger)] text-[var(--agentx-danger)] hover:bg-[var(--agentx-danger-soft)]",
  }[tone];
  return (
    <button
      className={`rounded-md border bg-[var(--agentx-surface)] px-3 py-1.5 text-xs font-medium disabled:cursor-not-allowed disabled:border-[var(--agentx-border)] disabled:text-[var(--agentx-ink-faint)] ${toneClass}`}
      disabled={disabled}
      onClick={onClick}
    >
      {label}
    </button>
  );
}

function RunSourcesTable({
  sourceItems,
  selectedRunSourceIds,
  promotionMessages,
  batchSaving,
  savingRunSourceId,
  isSavingRunSource,
  onToggleSource,
  onSaveSource,
}: Pick<
  RunSourcesPanelProps,
  | "sourceItems"
  | "selectedRunSourceIds"
  | "promotionMessages"
  | "batchSaving"
  | "savingRunSourceId"
  | "isSavingRunSource"
  | "onToggleSource"
  | "onSaveSource"
>) {
  return (
    <div className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Run Sources</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
          Sources actually captured by this run evidence store. Snippet sources are shown when full-text documents were not persisted.
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="agentx-table min-w-[1060px] text-left text-sm">
          <thead>
            <tr>
              <th className="px-4 py-3">Select</th>
              <th className="px-4 py-3">Source</th>
              <th className="px-4 py-3">Origin</th>
              <th className="px-4 py-3">Family</th>
              <th className="px-4 py-3">Evidence</th>
              <th className="px-4 py-3">Citations</th>
              <th className="px-4 py-3">Tasks</th>
              <th className="px-4 py-3">Coverage</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Save</th>
            </tr>
          </thead>
          <tbody>
            {sourceItems.length === 0 ? (
              <tr>
                <td colSpan={10} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">
                  Run source detail is not available for this attempt.
                </td>
              </tr>
            ) : null}
            {sourceItems.map((source) => {
              const id = String(source.run_source_id ?? source.document_id ?? source.url ?? `source-${String(source.title ?? "")}`);
              const taskIds = stringArray(source.task_ids);
              const coverageIds = stringArray(source.coverage_ids);
              const url = source.url ? String(source.url) : "";
              const promotionStatus = String(source.promotion_status ?? "not_promoted");
              const isPromoted = promotionStatus === "promoted";
              const isSaving = isSavingRunSource && savingRunSourceId === id;
              const message = promotionMessages[id];
              const selectable = Boolean(url) && !isPromoted;
              return (
                <tr key={id}>
                  <td className="px-4 py-3">
                    <input
                      type="checkbox"
                      aria-label={`Select ${String(source.title ?? url ?? "source")}`}
                      checked={Boolean(selectedRunSourceIds[id])}
                      disabled={!selectable || batchSaving}
                      onChange={(event) => onToggleSource(id, event.target.checked)}
                    />
                  </td>
                  <td className="max-w-[320px] px-4 py-3">
                    <div className="truncate font-medium text-[var(--agentx-ink)]">{String(source.title ?? url ?? "Untitled source")}</div>
                    <div className="mt-1 truncate text-xs text-[var(--agentx-ink-muted)]">{String(source.domain ?? url ?? "")}</div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {source.citation_safe ? <span className="rounded border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--agentx-data)]">citation-safe</span> : null}
                      {source.verified ? <span className="rounded border border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--agentx-accent)]">verified</span> : null}
                    </div>
                    {url ? (
                      <a className="agentx-link mt-1 inline-block truncate text-xs" href={url} target="_blank" rel="noreferrer">
                        Open original
                      </a>
                    ) : null}
                  </td>
                  <td className="px-4 py-3">
                    <SourcePill value={String(source.source_origin ?? "unknown")} />
                  </td>
                  <td className="px-4 py-3 text-xs">{String(source.source_family ?? "-")}</td>
                  <td className="px-4 py-3">
                    <div>{String(source.evidence_count ?? 0)}</div>
                    <div className="text-xs text-[var(--agentx-ink-muted)]">{String(source.chunk_count ?? 0)} chunks</div>
                  </td>
                  <td className="px-4 py-3">{String(source.citation_count ?? 0)}</td>
                  <td className="px-4 py-3 text-xs">{taskIds.length ? taskIds.join(", ") : "-"}</td>
                  <td className="px-4 py-3 text-xs">{coverageIds.length ? coverageIds.join(", ") : "-"}</td>
                  <td className="px-4 py-3 text-xs">
                    <div>{String(source.fetch_status ?? "unknown")}</div>
                    <div className="text-[var(--agentx-ink-muted)]">{String(source.parse_status ?? "unknown")}</div>
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <button
                      className="rounded-md border border-[var(--agentx-data)] px-2 py-1 font-medium text-[var(--agentx-data)] hover:bg-[var(--agentx-data-soft)] disabled:cursor-not-allowed disabled:border-[var(--agentx-border)] disabled:text-[var(--agentx-ink-faint)]"
                      disabled={!url || isPromoted || isSaving}
                      onClick={() => onSaveSource(source)}
                    >
                      {isPromoted ? "Saved" : isSaving ? "Saving" : "Save"}
                    </button>
                    {message ? (
                      <div className="mt-1 max-w-[140px] text-[var(--agentx-ink-muted)]">{message}</div>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function SourceScopeEnforcementPanel({ summary }: { summary: Record<string, unknown> }) {
  const warnings = stringArray(summary.warnings);
  const allowed = stringArray(summary.allowed_source_families);
  const excluded = stringArray(summary.excluded_source_families);
  const routeCount = Number(summary.route_count ?? 0);
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Source Scope Enforcement</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
          Summary of configured source scope, routing execution, external-search suppression, and policy rejections.
        </p>
      </div>
      {routeCount === 0 ? (
        <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">Source scope enforcement trace is not available for this attempt.</div>
      ) : (
        <div className="p-4">
          <div className="grid gap-3 md:grid-cols-4">
            <SourceScopeStat label="Scope" value={summary.source_scope ?? "-"} />
            <SourceScopeStat label="Mode" value={summary.source_mode ?? "-"} />
            <SourceScopeStat label="Routes" value={routeCount} />
            <SourceScopeStat label="External Invoked" value={summary.external_invoked_route_count ?? 0} />
          </div>
          <div className="mt-4 grid gap-3 md:grid-cols-4">
            <SourceScopeStat label="External Suppressed" value={summary.external_suppressed_route_count ?? 0} />
            <SourceScopeStat label="Workspace Results" value={summary.workspace_result_count ?? 0} />
            <SourceScopeStat label="Policy Blocked" value={summary.policy_blocked_candidate_count ?? 0} />
            <SourceScopeStat label="Rejected/Duplicate" value={`${String(summary.rejected_candidate_count ?? 0)}/${String(summary.duplicate_candidate_count ?? 0)}`} />
          </div>
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs text-[var(--agentx-ink-muted)]">
              <div className="font-medium text-[var(--agentx-ink)]">Allowed families</div>
              <div className="mt-1">{allowed.length ? allowed.join(", ") : "-"}</div>
            </div>
            <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs text-[var(--agentx-ink-muted)]">
              <div className="font-medium text-[var(--agentx-ink)]">Excluded families</div>
              <div className="mt-1">{excluded.length ? excluded.join(", ") : "-"}</div>
            </div>
          </div>
          {warnings.length ? (
            <div className="mt-3 rounded-md border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-3 py-2 text-xs text-[var(--agentx-warning)]">
              {warnings.join(", ")}
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}

function SourceRoutingPanel({ routes }: { routes: Record<string, unknown>[] }) {
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Source Routing Decisions</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Routing choices recorded before candidates were accepted into run evidence.</p>
      </div>
      <div className="overflow-x-auto">
        <table className="agentx-table min-w-[1120px] text-left text-sm">
          <thead>
            <tr>
              <th className="px-4 py-3">Query</th>
              <th className="px-4 py-3">Task</th>
              <th className="px-4 py-3">Mode</th>
              <th className="px-4 py-3">Workspace</th>
              <th className="px-4 py-3">External</th>
              <th className="px-4 py-3">Strategy</th>
              <th className="px-4 py-3">Families</th>
              <th className="px-4 py-3">Latency</th>
            </tr>
          </thead>
          <tbody>
            {routes.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-4 py-6 text-center text-[var(--agentx-ink-muted)]">
                  Source routing trace is not available for this attempt.
                </td>
              </tr>
            ) : null}
            {routes.map((route) => {
              const allowed = stringArray(route.allowed_source_families);
              const excluded = stringArray(route.excluded_source_families);
              return (
                <tr key={String(route.route_id ?? `${route.task_id ?? "route"}:${route.query ?? ""}`)}>
                  <td className="max-w-[280px] px-4 py-3 text-xs">
                    <div className="line-clamp-2">{String(route.query ?? "-")}</div>
                    <div className="mt-1 text-[var(--agentx-ink-muted)]">{stringArray(route.coverage_ids).join(", ") || "-"}</div>
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{String(route.task_id ?? "-")}</td>
                  <td className="px-4 py-3 text-xs">{String(route.source_mode ?? "-")}</td>
                  <td className="px-4 py-3 text-xs">
                    <div>{route.workspace_allowed ? "allowed" : "not allowed"}</div>
                    <div className="text-[var(--agentx-ink-muted)]">{String(route.workspace_result_count ?? 0)} results</div>
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <div>{route.external_allowed ? "allowed" : "not allowed"}</div>
                    <div className={route.external_invoked ? "font-medium text-[var(--agentx-accent)]" : "text-[var(--agentx-ink-muted)]"}>
                      {route.external_invoked ? "invoked" : "not invoked"}
                    </div>
                    <div className="text-[var(--agentx-ink-muted)]">{String(route.final_result_count ?? 0)} final</div>
                  </td>
                  <td className="max-w-[180px] px-4 py-3 text-xs">
                    <div className="line-clamp-2">{String(route.external_strategy ?? "-")}</div>
                  </td>
                  <td className="max-w-[260px] px-4 py-3 text-xs">
                    <div className="line-clamp-2">allowed: {allowed.join(", ") || "-"}</div>
                    <div className="mt-1 line-clamp-2 text-[var(--agentx-ink-muted)]">excluded: {excluded.join(", ") || "-"}</div>
                  </td>
                  <td className="px-4 py-3 text-xs">{route.latency_ms ? `${Number(route.latency_ms).toFixed(0)} ms` : "-"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function SourceMetric({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
      <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">{label}</div>
      <div className="mt-1 text-lg font-semibold text-[var(--agentx-ink)]">{String(value ?? 0)}</div>
    </div>
  );
}

function SourceScopeStat({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="border-l border-[var(--agentx-border-strong)] pl-3">
      <div className="text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">{label}</div>
      <div className="mt-1 truncate text-sm font-semibold text-[var(--agentx-ink)]">{String(value ?? "-")}</div>
    </div>
  );
}

function SourcePill({ value }: { value: string }) {
  const tone = value === "workspace"
    ? "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]"
    : value === "external_web"
      ? "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]"
      : "border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]";
  return <span className={`inline-flex rounded-full border px-2 py-0.5 text-xs font-medium ${tone}`}>{value}</span>;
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
