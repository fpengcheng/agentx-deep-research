import { useMemo, useState } from "react";
import { MarkdownContent } from "@/shared/markdown/MarkdownContent";

type RunEvidenceGraphPanelProps = {
  graph: Record<string, unknown>;
  sourceItems: Record<string, unknown>[];
  claimEvidenceItems: Record<string, unknown>[];
  citationEvidenceItems: Record<string, unknown>[];
};

type EvidenceMapSource = {
  id: string;
  title: string;
  domain: string;
  origin: string;
  evidenceCount: number;
  citationCount: number;
};

type EvidenceMapGroup = {
  id: string;
  sourceCount: number;
  evidenceCount: number;
  citationCount: number;
  sources: EvidenceMapSource[];
};

type SourceEvidenceGroup = {
  id: string;
  title: string;
  domain: string;
  origin: string;
  evidenceCount: number;
  citationCount: number;
  claimCount: number;
  taskIds: string[];
  coverageIds: string[];
};

type VisualGraphNodeType = "source" | "claim" | "citation";

type VisualGraphNode = {
  id: string;
  type: VisualGraphNodeType;
  title: string;
  detail: string;
  tone: "neutral" | "success" | "warning" | "danger" | "info";
  x: number;
  y: number;
};

type VisualGraphEdge = {
  id: string;
  from: string;
  to: string;
  relation: string;
};

type VisualGraph = {
  nodes: VisualGraphNode[];
  edges: VisualGraphEdge[];
  height: number;
};

type EvidenceGraphFilter = "all" | "verified" | "cited" | "issues";

export function RunEvidenceGraphPanel({
  graph,
  sourceItems,
  claimEvidenceItems,
  citationEvidenceItems,
}: RunEvidenceGraphPanelProps) {
  const evidenceMap = buildEvidenceMap(sourceItems);
  const sourceEvidenceMap = buildSourceEvidenceMap(sourceItems, claimEvidenceItems);
  const [filter, setFilter] = useState<EvidenceGraphFilter>("all");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const visualGraph = useMemo(
    () => buildVisualEvidenceGraph(sourceItems, claimEvidenceItems, citationEvidenceItems, filter),
    [sourceItems, claimEvidenceItems, citationEvidenceItems, filter],
  );
  const selectedNode = visualGraph.nodes.find((node) => node.id === selectedNodeId) ?? null;
  const selectedEdges = selectedNode
    ? visualGraph.edges.filter((edge) => edge.from === selectedNode.id || edge.to === selectedNode.id)
    : [];

  return (
    <div className="space-y-4">
      <EvidencePathway />
      <EvidenceGraphContractPanel graph={graph} />
      <InteractiveEvidenceGraphPanel
        graph={visualGraph}
        filter={filter}
        onFilterChange={(nextFilter) => {
          setFilter(nextFilter);
          setSelectedNodeId(null);
        }}
        selectedNodeId={selectedNodeId}
        onSelectNode={setSelectedNodeId}
        selectedNode={selectedNode}
        selectedEdges={selectedEdges}
      />
      <div className="grid gap-4 lg:grid-cols-2">
        <EvidenceMapPanel
          title="Coverage Evidence Map"
          emptyLabel="No coverage-to-source bindings are available for this run."
          groups={evidenceMap.coverage}
        />
        <EvidenceMapPanel
          title="Task Evidence Map"
          emptyLabel="No task-to-source bindings are available for this run."
          groups={evidenceMap.tasks}
        />
      </div>
      <SourceEvidenceMapPanel groups={sourceEvidenceMap} />
      <div className="grid gap-4 lg:grid-cols-2">
        <ClaimEvidenceMapPanel items={claimEvidenceItems} />
        <CitationEvidenceMapPanel items={citationEvidenceItems} />
      </div>
    </div>
  );
}

function InteractiveEvidenceGraphPanel({
  graph,
  filter,
  onFilterChange,
  selectedNodeId,
  onSelectNode,
  selectedNode,
  selectedEdges,
}: {
  graph: VisualGraph;
  filter: EvidenceGraphFilter;
  onFilterChange: (filter: EvidenceGraphFilter) => void;
  selectedNodeId: string | null;
  onSelectNode: (id: string | null) => void;
  selectedNode: VisualGraphNode | null;
  selectedEdges: VisualGraphEdge[];
}) {
  const filters: Array<{ id: EvidenceGraphFilter; label: string }> = [
    { id: "all", label: "All" },
    { id: "verified", label: "Verified" },
    { id: "cited", label: "Cited" },
    { id: "issues", label: "Issues" },
  ];
  const edgeIsSelected = (edge: VisualGraphEdge) =>
    !selectedNodeId || edge.from === selectedNodeId || edge.to === selectedNodeId;

  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header flex flex-wrap items-start justify-between gap-3 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Interactive Evidence Graph</h2>
          <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
            Click a source, claim, or citation node to inspect the connected evidence path.
          </p>
        </div>
        <div className="flex flex-wrap gap-1">
          {filters.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => onFilterChange(item.id)}
              className={`rounded-md px-2.5 py-1.5 text-xs font-medium ${
                filter === item.id
                  ? "bg-[var(--agentx-primary)] text-white"
                  : "border border-[var(--agentx-border)] bg-[var(--agentx-surface)] text-[var(--agentx-ink-muted)] hover:bg-[var(--agentx-primary-soft)] hover:text-[var(--agentx-primary)]"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>
      {graph.nodes.length === 0 ? (
        <div className="px-4 py-8 text-sm text-[var(--agentx-ink-muted)]">
          No graph nodes match the current filter.
        </div>
      ) : (
        <div className="grid min-w-0 gap-0 lg:grid-cols-[minmax(0,1fr)_320px]">
          <div className="min-w-0 overflow-x-auto border-b border-[var(--agentx-border)] [contain:paint] lg:border-b-0 lg:border-r">
            <svg
              role="img"
              aria-label="Evidence graph visualization"
              viewBox={`0 0 880 ${graph.height}`}
              className="h-auto min-w-[760px] bg-[var(--agentx-surface-subtle)]"
            >
              <defs>
                <marker id="evidence-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M0,0 L8,4 L0,8 Z" fill="#8fa094" />
                </marker>
              </defs>
              <text x="70" y="30" className="fill-[var(--agentx-ink-muted)] text-[12px] font-semibold uppercase">Sources</text>
              <text x="380" y="30" className="fill-[var(--agentx-ink-muted)] text-[12px] font-semibold uppercase">Claims</text>
              <text x="690" y="30" className="fill-[var(--agentx-ink-muted)] text-[12px] font-semibold uppercase">Citations</text>
              {graph.edges.map((edge) => {
                const from = graph.nodes.find((node) => node.id === edge.from);
                const to = graph.nodes.find((node) => node.id === edge.to);
                if (!from || !to) return null;
                const selected = edgeIsSelected(edge);
                return (
                  <line
                    key={edge.id}
                    x1={from.x + 96}
                    y1={from.y}
                    x2={to.x - 96}
                    y2={to.y}
                    stroke={selected ? "#0f766e" : "#8fa094"}
                    strokeWidth={selected ? 2.5 : 1.5}
                    strokeOpacity={selected ? 0.95 : 0.45}
                    markerEnd="url(#evidence-arrow)"
                  />
                );
              })}
              {graph.nodes.map((node) => {
                const selected = selectedNodeId === node.id;
                return (
                  <g
                    key={node.id}
                    role="button"
                    tabIndex={0}
                    aria-label={`${node.type}: ${node.title}`}
                    onClick={() => onSelectNode(selected ? null : node.id)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        onSelectNode(selected ? null : node.id);
                      }
                    }}
                    className="cursor-pointer outline-none"
                  >
                    <rect
                      x={node.x - 96}
                      y={node.y - 28}
                      width="192"
                      height="56"
                      rx="8"
                      fill={nodeFill(node.tone)}
                      stroke={selected ? "#123d3a" : nodeStroke(node.tone)}
                      strokeWidth={selected ? 2.5 : 1.2}
                    />
                    <text x={node.x - 82} y={node.y - 7} className="fill-[var(--agentx-ink)] text-[12px] font-semibold">
                      {truncateText(node.title, 26)}
                    </text>
                    <text x={node.x - 82} y={node.y + 13} className="fill-[var(--agentx-ink-muted)] text-[11px]">
                      {truncateText(node.detail, 31)}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
          <aside className="min-w-0 bg-[var(--agentx-surface)] p-4">
            <h3 className="text-sm font-semibold text-[var(--agentx-ink)]">Selected Evidence Path</h3>
            {selectedNode ? (
              <div className="mt-3 space-y-3">
                <div className={`rounded-md border px-3 py-2 text-sm ${nodePanelTone(selectedNode.tone)}`}>
                  <div className="text-xs font-semibold uppercase">{selectedNode.type}</div>
                  <div className="mt-1 font-medium">{selectedNode.title}</div>
                  <div className="mt-1 text-xs opacity-80">{selectedNode.detail}</div>
                </div>
                <div>
                  <div className="text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Connected Edges</div>
                  <div className="mt-2 space-y-2">
                    {selectedEdges.length === 0 ? (
                      <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs text-[var(--agentx-ink-muted)]">
                        No direct edges for this node.
                      </div>
                    ) : (
                      selectedEdges.map((edge) => {
                        const otherNodeId = edge.from === selectedNode.id ? edge.to : edge.from;
                        const otherNode = graph.nodes.find((node) => node.id === otherNodeId);
                        return (
                          <button
                            key={edge.id}
                            type="button"
                            onClick={() => onSelectNode(otherNodeId)}
                            className="block w-full rounded-md border border-[var(--agentx-border)] px-3 py-2 text-left text-xs hover:bg-[var(--agentx-surface-subtle)]"
                          >
                            <div className="font-mono text-[var(--agentx-ink)]">{edge.relation}</div>
                            <div className="mt-1 truncate text-[var(--agentx-ink-muted)]">{otherNode?.title ?? otherNodeId}</div>
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>
              </div>
            ) : (
              <div className="mt-3 rounded-md border border-dashed border-[var(--agentx-border-strong)] px-3 py-6 text-sm text-[var(--agentx-ink-muted)]">
                Select a graph node to inspect its local evidence path.
              </div>
            )}
          </aside>
        </div>
      )}
    </section>
  );
}

function EvidencePathway() {
  const steps = ["source", "document", "chunk", "task", "coverage", "claim", "citation"];
  return (
    <section className="agentx-panel p-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Evidence Trace Path</h2>
          <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
            The intended AgentX traceability path from discovered evidence to report citations.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {steps.map((step, index) => (
            <div key={step} className="flex items-center gap-2">
              <span className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-2.5 py-1.5 text-xs font-medium text-[var(--agentx-ink)]">
                {step}
              </span>
              {index < steps.length - 1 ? <span className="text-xs text-[var(--agentx-ink-faint)]">→</span> : null}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function EvidenceGraphContractPanel({ graph }: { graph: Record<string, unknown> }) {
  const nodeCount = Number(graph.node_count ?? 0);
  const edgeCount = Number(graph.edge_count ?? 0);
  const relationCounts = sortedCountEntries(graph.relation_counts);
  const nodeTypeCounts = sortedCountEntries(graph.node_type_counts);
  const warnings = stringArray(graph.warnings);
  const edges = arrayRecords(graph.edges);
  const proofRelations = [
    "document_chunk",
    "task_used_source",
    "coverage_used_source",
    "claim_primary_evidence",
    "claim_supporting_evidence",
    "claim_context_evidence",
    "claim_structured_evidence",
    "claim_contradicting_evidence",
    "claim_supported_by_chunk",
    "claim_supported_by_source",
    "citation_belongs_to_claim",
    "citation_anchors_primary_chunk",
    "citation_related_supporting_chunk",
    "citation_related_context_chunk",
    "citation_resolves_to_chunk",
    "citation_resolves_to_document",
    "citation_resolves_to_source",
  ];
  const visibleRelations = relationCounts.filter((item) => proofRelations.includes(item.key));
  const sampleEdges = edges
    .filter((edge) => proofRelations.includes(String(edge.relation ?? "")))
    .slice(0, 8);

  return (
    <section className="agentx-panel min-w-0">
      <div className="agentx-panel-header px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Evidence Graph Contract</h2>
            <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
              Traceability graph rebuilt from run sources, evidence chunks, coverage, tasks, claims, and citations.
            </p>
          </div>
          <div className="flex gap-2 text-xs text-[var(--agentx-ink-muted)]">
            <span className="rounded border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1">{nodeCount} nodes</span>
            <span className="rounded border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1">{edgeCount} edges</span>
          </div>
        </div>
      </div>
      {edgeCount === 0 ? (
        <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">No evidence graph edges are available for this run.</div>
      ) : (
        <div className="grid min-w-0 gap-4 p-4 lg:grid-cols-[1.2fr_0.8fr]">
          <div className="min-w-0">
            <h3 className="text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Required Relations</h3>
            <div className="mt-2 grid min-w-0 gap-2 sm:grid-cols-2">
              {visibleRelations.map((item, index) => (
                <div key={`${item.key}:${item.count}:${index}`} className="min-w-0 rounded border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
                  <div className="truncate font-mono text-xs font-medium text-[var(--agentx-ink)]">{item.key}</div>
                  <div className="mt-1 text-xs text-[var(--agentx-ink-muted)]">{item.count} edges</div>
                </div>
              ))}
              {visibleRelations.length === 0 ? (
                <div className="rounded border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-3 py-2 text-xs text-[var(--agentx-warning)]">
                  No claim/citation/source relation counts were returned.
                </div>
              ) : null}
            </div>
          </div>
          <div className="min-w-0">
            <h3 className="text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Node Types</h3>
            <div className="mt-2 flex flex-wrap gap-2">
              {nodeTypeCounts.map((item, index) => (
                <span key={`${item.key}:${item.count}:${index}`} className="rounded border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1 text-xs text-[var(--agentx-ink-muted)]">
                  {item.key}: {item.count}
                </span>
              ))}
            </div>
            {warnings.length ? (
              <div className="mt-3 rounded border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-3 py-2 text-xs text-[var(--agentx-warning)]">
                {warnings.join(", ")}
              </div>
            ) : null}
          </div>
          <div className="min-w-0 lg:col-span-2">
            <h3 className="text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Sample Edges</h3>
            <div className="mt-2 overflow-x-auto">
              <table className="agentx-table text-left text-xs">
                <thead>
                  <tr>
                    <th className="px-3 py-2">Relation</th>
                    <th className="px-3 py-2">From</th>
                    <th className="px-3 py-2">To</th>
                  </tr>
                </thead>
                <tbody>
                  {sampleEdges.length === 0 ? (
                    <tr><td colSpan={3} className="px-3 py-4 text-center text-[var(--agentx-ink-muted)]">No sample proof edges were returned.</td></tr>
                  ) : null}
                  {sampleEdges.map((edge, index) => {
                    const relation = String(edge.relation ?? "relation");
                    const fromType = String(edge.from_type ?? "node");
                    const fromId = String(edge.from_id ?? "");
                    const toType = String(edge.to_type ?? "node");
                    const toId = String(edge.to_id ?? "");
                    return (
                      <tr key={`${relation}:${fromType}:${fromId}:${toType}:${toId}:${index}`}>
                        <td className="px-3 py-2 font-mono text-[var(--agentx-ink)]">{relation}</td>
                        <td className="max-w-[280px] truncate px-3 py-2 text-[var(--agentx-ink-muted)]">{fromType}:{fromId}</td>
                        <td className="max-w-[280px] truncate px-3 py-2 text-[var(--agentx-ink-muted)]">{toType}:{toId}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

function EvidenceMapPanel({
  title,
  groups,
  emptyLabel,
}: {
  title: string;
  groups: EvidenceMapGroup[];
  emptyLabel: string;
}) {
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">{title}</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Aggregated from the run source bindings returned by the evidence store.</p>
      </div>
      <div className="divide-y divide-[var(--agentx-border)]">
        {groups.length === 0 ? <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">{emptyLabel}</div> : null}
        {groups.map((group, groupIndex) => (
          <div key={`${group.id}:${groupIndex}`} className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="font-mono text-sm font-semibold text-[var(--agentx-ink)]">{group.id}</div>
              <div className="flex gap-2 text-xs text-[var(--agentx-ink-muted)]">
                <span>{group.sourceCount} sources</span>
                <span>{group.evidenceCount} evidence</span>
                <span>{group.citationCount} citations</span>
              </div>
            </div>
            <div className="mt-3 space-y-2">
              {group.sources.slice(0, 6).map((source, sourceIndex) => (
                <div key={`${group.id}:${source.id}:${sourceIndex}`} className="rounded border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
                  <div className="truncate text-sm font-medium text-[var(--agentx-ink)]">{source.title}</div>
                  <div className="mt-1 flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
                    {source.domain ? <span>{source.domain}</span> : null}
                    <span>{source.origin}</span>
                    <span>{source.evidenceCount} evidence</span>
                    <span>{source.citationCount} citations</span>
                  </div>
                </div>
              ))}
              {group.sources.length > 6 ? (
                <div className="text-xs text-[var(--agentx-ink-muted)]">+{group.sources.length - 6} more sources</div>
              ) : null}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function SourceEvidenceMapPanel({ groups }: { groups: SourceEvidenceGroup[] }) {
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Source Evidence Map</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Run sources grouped with task, coverage, claim, and citation counts.</p>
      </div>
      <div className="divide-y divide-[var(--agentx-border)]">
        {groups.length === 0 ? <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">No source evidence bindings are available for this run.</div> : null}
        {groups.slice(0, 12).map((group, groupIndex) => (
          <div key={`${group.id}:${groupIndex}`} className="p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold text-[var(--agentx-ink)]">{group.title}</div>
                <div className="mt-1 flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
                  {group.domain ? <span>{group.domain}</span> : null}
                  <span>{group.origin}</span>
                  <span>{group.evidenceCount} evidence</span>
                  <span>{group.claimCount} claims</span>
                  <span>{group.citationCount} citations</span>
                </div>
              </div>
            </div>
            <div className="mt-3 flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
              {group.taskIds.length ? <span className="agentx-chip px-2 py-1">tasks: {group.taskIds.join(", ")}</span> : null}
              {group.coverageIds.length ? <span className="agentx-chip px-2 py-1">coverage: {group.coverageIds.join(", ")}</span> : null}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function ClaimEvidenceMapPanel({ items }: { items: Record<string, unknown>[] }) {
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Claim Evidence Map</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Claims resolved from the claim evidence outline and mapped back to run sources.</p>
      </div>
      <div className="divide-y divide-[var(--agentx-border)]">
        {items.length === 0 ? <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">No claim-to-source bindings are available for this run.</div> : null}
        {items.map((item, itemIndex) => {
          const claimId = String(item.claim_id ?? item.claim_text ?? `claim-${itemIndex}`);
          const sources = mergeSourceRecords(arrayRecords(item.sources));
          const metadata = objectRecord(item.metadata);
          const bindingMethodCounts = sortedCountEntries(metadata.binding_method_counts);
          const primaryBindingMethod = String(metadata.primary_binding_method ?? bindingMethodCounts[0]?.key ?? "");
          return (
            <div key={`${claimId}:${itemIndex}`} className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="font-mono text-sm font-semibold text-[var(--agentx-ink)]">{String(item.claim_id ?? "claim")}</div>
                <div className="flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
                  <span className="agentx-chip px-2 py-1">{String(item.action ?? "unknown")}</span>
                  {primaryBindingMethod ? <span className="agentx-chip px-2 py-1">{primaryBindingMethod}</span> : null}
                  <span>{sources.length} sources</span>
                  <span>{stringArray(item.evidence_ids).length} evidence</span>
                  <span>{stringArray(item.chunk_ids).length} chunks</span>
                  <span>{String(item.supporting_source_count ?? 0)} supporting</span>
                  <span>{String(item.contradicting_source_count ?? 0)} contradicting</span>
                  <span>{String(item.insufficient_source_count ?? 0)} insufficient</span>
                  {item.red_blue_flagged ? <span className="font-medium text-[var(--agentx-danger)]">red-blue flagged</span> : null}
                </div>
              </div>
              <div className="mt-3 line-clamp-3 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-sm text-[var(--agentx-ink)] [&_.katex-display]:my-0 [&_p]:my-0">
                <MarkdownContent autoMath>{String(item.claim_text ?? "")}</MarkdownContent>
              </div>
              <div className="mt-3 space-y-2">
                {sources.slice(0, 4).map((source, sourceIndex) => (
                  <div key={sourceRelationKey(source, claimId, sourceIndex)} className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
                    <div className="truncate text-sm font-medium text-[var(--agentx-ink)]">{String(source.title ?? source.url ?? "Untitled source")}</div>
                    <div className="mt-1 flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
                      {source.domain ? <span>{String(source.domain)}</span> : null}
                      <span>{String(source.source_origin ?? "unknown")}</span>
                      <span>{String(source.evidence_count ?? 0)} evidence</span>
                      {source.support_label ? <span>{String(source.support_label)}</span> : null}
                      {source.binding_method ? <span>{String(source.binding_method)}</span> : null}
                      {source.support_score !== undefined && source.support_score !== null ? <span>score {Number(source.support_score).toFixed(2)}</span> : null}
                      {source.verified ? <span className="font-medium text-[var(--agentx-accent)]">verified</span> : null}
                    </div>
                    {stringArray(source.chunk_ids).length ? (
                      <div className="mt-1 line-clamp-2 text-xs text-[var(--agentx-ink-muted)]">chunks: {stringArray(source.chunk_ids).join(", ")}</div>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function CitationEvidenceMapPanel({ items }: { items: Record<string, unknown>[] }) {
  return (
    <section className="agentx-panel">
      <div className="agentx-panel-header px-4 py-3">
        <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Citation Evidence Map</h2>
        <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">Citation bindings parsed from the citation render trace.</p>
      </div>
      <div className="divide-y divide-[var(--agentx-border)]">
        {items.length === 0 ? <div className="px-4 py-6 text-sm text-[var(--agentx-ink-muted)]">No citation-to-source bindings are available for this run.</div> : null}
        {items.map((item, itemIndex) => {
          const citationKey = String(item.citation_key ?? `citation-${itemIndex}`);
          const sources = mergeSourceRecords(arrayRecords(item.sources));
          return (
            <div key={`${citationKey}:${itemIndex}`} className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="font-mono text-sm font-semibold text-[var(--agentx-ink)]">{citationKey}</div>
                <div className="flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
                  <span>{sources.length} sources</span>
                  <span>{stringArray(item.chunk_ids).length} chunks</span>
                  <span>{stringArray(item.document_ids).length} documents</span>
                </div>
              </div>
              <div className="mt-3 space-y-2">
                {sources.map((source, sourceIndex) => (
                  <div key={sourceRelationKey(source, citationKey, sourceIndex)} className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
                    <div className="truncate text-sm font-medium text-[var(--agentx-ink)]">{String(source.title ?? source.url ?? "Untitled source")}</div>
                    <div className="mt-1 flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
                      <span>{String(source.domain ?? source.source_origin ?? "unknown")}</span>
                      {stringArray(source.chunk_ids).length ? <span>chunks: {stringArray(source.chunk_ids).join(", ")}</span> : null}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function buildEvidenceMap(sourceItems: Record<string, unknown>[]) {
  const coverage = new Map<string, EvidenceMapGroup>();
  const tasks = new Map<string, EvidenceMapGroup>();
  for (const source of sourceItems) {
    const sourceRef: EvidenceMapSource = {
      id: String(source.run_source_id ?? source.url ?? source.title ?? "source"),
      title: String(source.title ?? source.url ?? "Untitled source"),
      domain: String(source.domain ?? ""),
      origin: String(source.source_origin ?? "unknown"),
      evidenceCount: Number(source.evidence_count ?? 0),
      citationCount: Number(source.citation_count ?? 0),
    };
    for (const coverageId of stringArray(source.coverage_ids)) {
      addEvidenceMapSource(coverage, coverageId, sourceRef);
    }
    for (const taskId of stringArray(source.task_ids)) {
      addEvidenceMapSource(tasks, taskId, sourceRef);
    }
  }
  return {
    coverage: Array.from(coverage.values()).sort(sortEvidenceMapGroups),
    tasks: Array.from(tasks.values()).sort(sortEvidenceMapGroups),
  };
}

function buildSourceEvidenceMap(
  sourceItems: Record<string, unknown>[],
  claimEvidenceItems: Record<string, unknown>[],
): SourceEvidenceGroup[] {
  const groups = new Map<string, SourceEvidenceGroup>();
  for (const source of sourceItems) {
    const id = String(source.run_source_id ?? source.url ?? source.title ?? "source");
    groups.set(id, {
      id,
      title: String(source.title ?? source.url ?? "Untitled source"),
      domain: String(source.domain ?? ""),
      origin: String(source.source_origin ?? "unknown"),
      evidenceCount: Number(source.evidence_count ?? 0),
      citationCount: Number(source.citation_count ?? 0),
      claimCount: 0,
      taskIds: stringArray(source.task_ids),
      coverageIds: stringArray(source.coverage_ids),
    });
  }
  for (const claim of claimEvidenceItems) {
    for (const source of arrayRecords(claim.sources)) {
      const id = String(source.run_source_id ?? source.url ?? source.title ?? "source");
      const group = groups.get(id) ?? {
        id,
        title: String(source.title ?? source.url ?? "Untitled source"),
        domain: String(source.domain ?? ""),
        origin: String(source.source_origin ?? "unknown"),
        evidenceCount: 0,
        citationCount: Number(source.citation_count ?? 0),
        claimCount: 0,
        taskIds: [],
        coverageIds: [],
      };
      group.claimCount += 1;
      groups.set(id, group);
    }
  }
  return Array.from(groups.values()).sort((a, b) =>
    b.claimCount - a.claimCount
    || b.evidenceCount - a.evidenceCount
    || a.title.localeCompare(b.title)
  );
}

function addEvidenceMapSource(
  groups: Map<string, EvidenceMapGroup>,
  id: string,
  source: EvidenceMapSource,
) {
  const group = groups.get(id) ?? {
    id,
    sourceCount: 0,
    evidenceCount: 0,
    citationCount: 0,
    sources: [],
  };
  if (!group.sources.some((item) => item.id === source.id)) {
    group.sources.push(source);
    group.sourceCount += 1;
    group.evidenceCount += source.evidenceCount;
    group.citationCount += source.citationCount;
  }
  groups.set(id, group);
}

function sortEvidenceMapGroups(a: EvidenceMapGroup, b: EvidenceMapGroup) {
  return b.evidenceCount - a.evidenceCount || a.id.localeCompare(b.id);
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

function sourceRelationKey(
  source: Record<string, unknown>,
  relationId: string,
  index: number,
) {
  const sourceId = String(source.run_source_id ?? source.url ?? source.title ?? "source");
  const chunkKey = stringArray(source.chunk_ids).slice(0, 3).join(",");
  const evidenceKey = stringArray(source.evidence_ids).slice(0, 3).join(",");
  return `${relationId}:${sourceId}:${String(source.support_label ?? "")}:${String(source.binding_method ?? "")}:${chunkKey}:${evidenceKey}:${index}`;
}

function mergeSourceRecords(sources: Record<string, unknown>[]) {
  const merged = new Map<string, Record<string, unknown>>();
  for (const source of sources) {
    const sourceId = String(source.run_source_id ?? source.url ?? source.title ?? "source");
    const supportLabel = String(source.support_label ?? "");
    const bindingMethod = String(source.binding_method ?? "");
    const key = `${sourceId}:${supportLabel}:${bindingMethod}`;
    const current = merged.get(key);
    if (!current) {
      merged.set(key, { ...source });
      continue;
    }

    const chunkIds = Array.from(new Set([
      ...stringArray(current.chunk_ids),
      ...stringArray(source.chunk_ids),
    ]));
    const evidenceIds = Array.from(new Set([
      ...stringArray(current.evidence_ids),
      ...stringArray(source.evidence_ids),
    ]));
    merged.set(key, {
      ...current,
      title: current.title || source.title,
      domain: current.domain || source.domain,
      url: current.url || source.url,
      source_origin: current.source_origin || source.source_origin,
      source_family: current.source_family || source.source_family,
      chunk_ids: chunkIds,
      evidence_ids: evidenceIds,
      evidence_count: Math.max(Number(current.evidence_count ?? 0), Number(source.evidence_count ?? 0)),
      citation_count: Math.max(Number(current.citation_count ?? 0), Number(source.citation_count ?? 0)),
      support_score: current.support_score ?? source.support_score,
      binding_method: current.binding_method || source.binding_method,
      rationale: current.rationale || source.rationale,
      verified: Boolean(current.verified || source.verified),
    });
  }
  return Array.from(merged.values());
}

function buildVisualEvidenceGraph(
  sourceItems: Record<string, unknown>[],
  claimEvidenceItems: Record<string, unknown>[],
  citationEvidenceItems: Record<string, unknown>[],
  filter: EvidenceGraphFilter,
): VisualGraph {
  const sourceCandidates = sourceItems.filter((source) => {
    if (filter === "verified") return Boolean(source.verified);
    if (filter === "cited") return Number(source.citation_count ?? 0) > 0;
    if (filter === "issues") return false;
    return true;
  });
  const claimCandidates = claimEvidenceItems.filter((claim) => {
    if (filter === "verified") {
      return arrayRecords(claim.sources).some((source) => Boolean(source.verified));
    }
    if (filter === "cited") {
      return stringArray(claim.chunk_ids).length > 0 || arrayRecords(claim.sources).some((source) => stringArray(source.chunk_ids).length > 0);
    }
    if (filter === "issues") {
      return Number(claim.contradicting_source_count ?? 0) > 0
        || Number(claim.insufficient_source_count ?? 0) > 0
        || Boolean(claim.red_blue_flagged)
        || String(claim.action ?? "").toLowerCase().includes("revise");
    }
    return true;
  });
  const citationCandidates = citationEvidenceItems.filter((citation) => {
    if (filter === "verified") return false;
    if (filter === "cited") return true;
    if (filter === "issues") {
      return stringArray(citation.chunk_ids).length === 0
        && stringArray(citation.document_ids).length === 0
        && arrayRecords(citation.sources).length === 0;
    }
    return true;
  });

  const nodes: VisualGraphNode[] = [];
  const edges: VisualGraphEdge[] = [];
  const sourceNodeIds = new Map<string, string>();
  const claimNodeIds = new Map<string, string>();
  const citationNodeIds = new Map<string, string>();
  const selectedSources = sourceCandidates.slice(0, 8);
  const selectedClaims = claimCandidates.slice(0, 8);
  const selectedCitations = citationCandidates.slice(0, 8);
  const rowGap = 78;
  const height = Math.max(selectedSources.length, selectedClaims.length, selectedCitations.length, 1) * rowGap + 80;

  selectedSources.forEach((source, index) => {
    const sourceId = visualSourceId(source);
    const nodeId = `source:${sourceId}`;
    sourceNodeIds.set(sourceId, nodeId);
    nodes.push({
      id: nodeId,
      type: "source",
      title: String(source.title ?? source.url ?? "Untitled source"),
      detail: `${String(source.source_origin ?? "unknown")} · ${Number(source.evidence_count ?? 0)} evidence · ${Number(source.citation_count ?? 0)} citations`,
      tone: Boolean(source.verified) ? "success" : Number(source.citation_count ?? 0) > 0 ? "info" : "neutral",
      x: 130,
      y: 72 + index * rowGap,
    });
  });

  selectedClaims.forEach((claim, index) => {
    const claimId = String(claim.claim_id ?? claim.claim_text ?? `claim-${index}`);
    const nodeId = `claim:${claimId}`;
    claimNodeIds.set(claimId, nodeId);
    const contradicting = Number(claim.contradicting_source_count ?? 0);
    const insufficient = Number(claim.insufficient_source_count ?? 0);
    nodes.push({
      id: nodeId,
      type: "claim",
      title: String(claim.claim_id ?? `claim-${index + 1}`),
      detail: `${stringArray(claim.primary_chunk_ids).length || stringArray(claim.chunk_ids).length} primary · ${stringArray(claim.supporting_chunk_ids).length} support · ${truncateText(String(claim.claim_text ?? ""), 34)}`,
      tone: contradicting > 0 ? "danger" : insufficient > 0 ? "warning" : "success",
      x: 440,
      y: 72 + index * rowGap,
    });
  });

  selectedCitations.forEach((citation, index) => {
    const citationKey = String(citation.citation_key ?? citation.marker ?? `citation-${index}`);
    const nodeId = `citation:${citationKey}`;
    citationNodeIds.set(citationKey, nodeId);
    nodes.push({
      id: nodeId,
      type: "citation",
      title: String(citation.marker ?? citationKey),
      detail: `anchor ${stringArray(citation.chunk_ids).length} · support ${stringArray(citation.supporting_chunk_ids).length} · docs ${stringArray(citation.document_ids).length}`,
      tone: stringArray(citation.chunk_ids).length > 0 ? "info" : "warning",
      x: 750,
      y: 72 + index * rowGap,
    });
  });

  selectedClaims.forEach((claim, claimIndex) => {
    const claimId = String(claim.claim_id ?? claim.claim_text ?? `claim-${claimIndex}`);
    const claimNodeId = claimNodeIds.get(claimId);
    if (!claimNodeId) return;
    for (const source of arrayRecords(claim.sources)) {
      const sourceNodeId = sourceNodeIds.get(visualSourceId(source));
      if (sourceNodeId) {
        edges.push({
          id: `${sourceNodeId}->${claimNodeId}`,
          from: sourceNodeId,
          to: claimNodeId,
          relation: String(source.support_label ?? "supports_claim"),
        });
      }
    }
  });

  selectedCitations.forEach((citation, citationIndex) => {
    const citationKey = String(citation.citation_key ?? citation.marker ?? `citation-${citationIndex}`);
    const citationNodeId = citationNodeIds.get(citationKey);
    if (!citationNodeId) return;
    const citationChunks = new Set(stringArray(citation.chunk_ids));
    const citationSources = new Set(arrayRecords(citation.sources).map(visualSourceId));
    for (const [claimId, claimNodeId] of claimNodeIds.entries()) {
      const claim = selectedClaims.find((item, itemIndex) =>
        String(item.claim_id ?? item.claim_text ?? `claim-${itemIndex}`) === claimId
      );
      if (!claim) continue;
      const claimChunks = new Set([
        ...stringArray(claim.chunk_ids),
        ...arrayRecords(claim.sources).flatMap((source) => stringArray(source.chunk_ids)),
      ]);
      const claimSources = new Set(arrayRecords(claim.sources).map(visualSourceId));
      const sharesChunk = Array.from(citationChunks).some((chunkId) => claimChunks.has(chunkId));
      const sharesSource = Array.from(citationSources).some((sourceId) => claimSources.has(sourceId));
      if (sharesChunk || sharesSource) {
        edges.push({
          id: `${claimNodeId}->${citationNodeId}`,
          from: claimNodeId,
          to: citationNodeId,
          relation: sharesChunk ? "claim_cited_by_chunk" : "claim_cited_by_source",
        });
      }
    }
    if (!edges.some((edge) => edge.to === citationNodeId)) {
      for (const sourceId of citationSources) {
        const sourceNodeId = sourceNodeIds.get(sourceId);
        if (sourceNodeId) {
          edges.push({
            id: `${sourceNodeId}->${citationNodeId}`,
            from: sourceNodeId,
            to: citationNodeId,
            relation: "source_cited_directly",
          });
        }
      }
    }
  });

  return {
    nodes,
    edges: dedupeVisualEdges(edges),
    height,
  };
}

function visualSourceId(source: Record<string, unknown>) {
  return String(source.run_source_id ?? source.url ?? source.title ?? source.document_id ?? "source");
}

function dedupeVisualEdges(edges: VisualGraphEdge[]) {
  const seen = new Set<string>();
  return edges.filter((edge) => {
    const key = `${edge.from}:${edge.to}:${edge.relation}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function truncateText(value: string, maxLength: number) {
  return value.length > maxLength ? `${value.slice(0, maxLength - 1)}...` : value;
}

function nodeFill(tone: VisualGraphNode["tone"]) {
  if (tone === "success") return "#d9eee8";
  if (tone === "warning") return "#f2dfb8";
  if (tone === "danger") return "#f6d8d4";
  if (tone === "info") return "#dbe9f0";
  return "#fffdf8";
}

function nodeStroke(tone: VisualGraphNode["tone"]) {
  if (tone === "success") return "#0f766e";
  if (tone === "warning") return "#9a5a12";
  if (tone === "danger") return "#b42318";
  if (tone === "info") return "#264b66";
  return "#8fa094";
}

function nodePanelTone(tone: VisualGraphNode["tone"]) {
  if (tone === "success") return "border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] text-[var(--agentx-primary)]";
  if (tone === "warning") return "border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] text-[var(--agentx-warning)]";
  if (tone === "danger") return "border-[var(--agentx-danger)] bg-[var(--agentx-danger-soft)] text-[var(--agentx-danger)]";
  if (tone === "info") return "border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] text-[var(--agentx-data)]";
  return "border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink)]";
}
