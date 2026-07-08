type AuditArtifact = {
  name?: string;
  status?: string;
  summary?: Record<string, unknown>;
  raw_path?: string;
  rawPath?: string;
  raw_url?: string;
  rawUrl?: string;
  message?: string;
};

const AUDIT_ITEMS = [
  ["canonical_effective_config", "Run Config"],
  ["resolved_model_matrix", "Model Matrix"],
  ["run_manifest", "Run Manifest"],
  ["artifact_manifest", "Artifact Manifest"],
  ["budget_trace", "Budget Trace"],
  ["coverage_trace", "Coverage Trace"],
  ["coverage_evidence_pack", "Coverage Evidence"],
  ["retrieval_trace", "Retrieval Trace"],
  ["retrieval_broker_trace", "Retrieval Broker"],
  ["source_routing_trace", "Source Routing"],
  ["provider_health_trace", "Provider Health"],
  ["provider_error_trace", "Provider Errors"],
  ["fallback_trace", "Fallback Trace"],
  ["gap_retrieval_trace", "Gap Retrieval"],
  ["gap_repair_summary", "Gap Repair"],
  ["synthesis_trace", "Synthesis Trace"],
  ["writer_argument_input", "Writer Input"],
  ["writer_trace", "Writer Trace"],
  ["claim_evidence_outline", "Claim Outline"],
  ["claim_evidence_bindings", "Claim Bindings"],
  ["citation_render_trace", "Citation Trace"],
  ["red_blue_audit", "Red-Blue Audit"],
  ["active_search_trace", "Active Search Trace"],
  ["iterative_retrieval_trace", "Iterative Retrieval Trace"],
] as const;

function compactValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "none";
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) return `${value.length} item${value.length === 1 ? "" : "s"}`;
  if (typeof value === "object") return "available";
  return String(value);
}

const SUMMARY_KEY_PRIORITY: Record<string, string[]> = {
  red_blue_audit: [
    "status",
    "red_blue_mode",
    "total_claims",
    "bound",
    "unsupported_claim_rate",
    "binding_method_counts",
    "latency_seconds",
    "active_search_count",
  ],
  claim_evidence_bindings: [
    "binding_count",
    "bound",
    "no_support",
    "retrieval_error",
    "binding_method_counts",
  ],
};

function summaryEntries(
  artifactKey: string,
  summary: Record<string, unknown> | undefined,
) {
  const entries = Object.entries(summary ?? {});
  const priority = SUMMARY_KEY_PRIORITY[artifactKey] ?? [];
  if (priority.length === 0) return entries.slice(0, 6);
  const byKey = new Map(entries);
  const selected: Array<[string, unknown]> = [];
  for (const key of priority) {
    if (byKey.has(key)) {
      selected.push([key, byKey.get(key)]);
      byKey.delete(key);
    }
  }
  for (const entry of byKey.entries()) {
    if (selected.length >= 8) break;
    selected.push(entry);
  }
  return selected;
}

export function AuditPanel({
  audit,
  title = "Audit",
}: {
  audit: Record<string, AuditArtifact | undefined>;
  title?: string;
}) {
  const items = AUDIT_ITEMS.map(([key, label]) => {
    const artifact = audit?.[key];
    const status = String(artifact?.status ?? "not_available");
    return {
      key,
      label,
      artifact,
      status,
      rawPath: String(artifact?.raw_path ?? artifact?.rawPath ?? ""),
      rawUrl: String(artifact?.raw_url ?? artifact?.rawUrl ?? ""),
      entries: summaryEntries(key, artifact?.summary),
    };
  });
  const availableItems = items.filter((item) => item.status === "present" || item.rawPath || item.rawUrl || item.entries.length > 0);
  const availableKeys = new Set(availableItems.map((item) => item.key));
  const missingItems = items.filter((item) => !availableKeys.has(item.key));

  const renderItem = (item: (typeof items)[number]) => (
    <div key={item.key} className="p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-sm font-medium text-[var(--agentx-ink)]">{item.label}</div>
          {item.rawUrl ? (
            <a
              className="agentx-link mt-1 inline-flex text-xs"
              href={item.rawUrl}
              target="_blank"
              rel="noreferrer"
            >
              Open raw artifact
            </a>
          ) : null}
          {item.rawPath ? (
            <div className="mt-1 break-all font-mono text-[11px] text-[var(--agentx-ink-muted)]">
              {item.rawPath}
            </div>
          ) : null}
        </div>
        <span
          className={`rounded px-2 py-0.5 text-xs font-medium ${
            item.status === "present"
              ? "border border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-accent)]"
              : "border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink-muted)]"
          }`}
        >
          {item.status}
        </span>
      </div>
      {item.entries.length > 0 ? (
        <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
          {item.entries.map(([entryKey, value]) => (
            <div key={entryKey} className="min-w-0">
              <dt className="truncate text-[var(--agentx-ink-muted)]">{entryKey}</dt>
              <dd className="truncate font-medium text-[var(--agentx-ink)]">
                {compactValue(value)}
              </dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-3 text-xs text-[var(--agentx-ink-muted)]">
          {item.artifact?.message || "No summary available."}
        </p>
      )}
    </div>
  );

  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header flex flex-wrap items-start justify-between gap-3 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">{title}</h2>
          <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
            {availableItems.length} available · {missingItems.length} not materialized
          </p>
        </div>
      </div>
      {availableItems.length > 0 ? (
        <div className="grid gap-0 divide-y divide-[var(--agentx-border)] md:grid-cols-2 md:divide-x md:divide-y-0 xl:grid-cols-3">
          {availableItems.map(renderItem)}
        </div>
      ) : (
        <div className="px-4 py-4 text-sm text-[var(--agentx-ink-muted)]">
          No audit artifacts have been materialized for this view yet.
        </div>
      )}
      {missingItems.length > 0 ? (
        <details className="border-t border-[var(--agentx-border)] px-4 py-3">
          <summary className="cursor-pointer text-xs font-semibold uppercase tracking-[0.14em] text-[var(--agentx-ink-muted)]">
            Show {missingItems.length} unavailable artifact{missingItems.length === 1 ? "" : "s"}
          </summary>
          <div className="mt-3 flex flex-wrap gap-2">
            {missingItems.map((item) => (
              <span key={item.key} className="agentx-chip px-2 py-1">
                {item.label}
              </span>
            ))}
          </div>
        </details>
      ) : null}
    </section>
  );
}
