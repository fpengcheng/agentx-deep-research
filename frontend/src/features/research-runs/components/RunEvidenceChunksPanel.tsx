import { Fragment, useEffect, useMemo, useState } from "react";
import { CheckCircle2, FileText, GitBranch, Link2, Search, ShieldCheck } from "lucide-react";
import {
  useResearchRunChunkGraph,
  useResearchRunChunkDetail,
  useResearchRunChunks,
} from "@/features/research-runs/api";
import { PdfPagePreview } from "@/features/chunks/PdfPagePreview";
import type { ChunkDetailView, ChunkListItem } from "@/features/sources/types";
import { ErrorState } from "@/shared/ui/ErrorState";
import { LoadingState } from "@/shared/ui/LoadingState";

type FilterValue = "all" | string;

export function RunEvidenceChunksPanel({
  workspaceId,
  runId,
  focusChunkId,
  legacyEvidenceItems = [],
  onOpenEvidence,
}: {
  workspaceId: string | undefined;
  runId: string | undefined;
  focusChunkId?: string;
  legacyEvidenceItems?: Record<string, unknown>[];
  onOpenEvidence?: (ref: string) => void;
}) {
  const [chunkOffset, setChunkOffset] = useState(0);
  const chunkLimit = 50;
  const chunksQuery = useResearchRunChunks(workspaceId, runId, chunkLimit, chunkOffset);
  const chunks = chunksQuery.data?.chunks ?? [];
  const summary = chunksQuery.data?.summary;
  const pagination = chunksQuery.data?.pagination;
  const [selectedChunkId, setSelectedChunkId] = useState<string | undefined>();
  const [routeFilter, setRouteFilter] = useState<FilterValue>("all");
  const [taskFilter, setTaskFilter] = useState<FilterValue>("all");
  const [claimFilter, setClaimFilter] = useState<FilterValue>("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "verified" | "writer" | "cited">("all");

  useEffect(() => {
    if (focusChunkId && chunks.some((chunk) => chunk.chunkId === focusChunkId)) {
      setSelectedChunkId(focusChunkId);
      return;
    }
    if (!selectedChunkId && chunks[0]?.chunkId) {
      setSelectedChunkId(chunks[0].chunkId);
    }
    if (selectedChunkId && chunks.length > 0 && !chunks.some((chunk) => chunk.chunkId === selectedChunkId)) {
      setSelectedChunkId(chunks[0].chunkId);
    }
  }, [chunks, focusChunkId, selectedChunkId]);

  const routeOptions = useMemo(
    () => Array.from(new Set(chunks.flatMap((chunk) => chunk.retrievalRoutes))).sort(),
    [chunks],
  );
  const taskOptions = useMemo(
    () => Array.from(new Set(chunks.flatMap((chunk) => chunk.taskIds))).sort(),
    [chunks],
  );
  const claimOptions = useMemo(
    () => Array.from(new Set(chunks.flatMap((chunk) => chunk.claimIds))).sort(),
    [chunks],
  );

  const filteredChunks = useMemo(() => chunks.filter((chunk) => {
    if (routeFilter !== "all" && !chunk.retrievalRoutes.includes(routeFilter)) return false;
    if (taskFilter !== "all" && !chunk.taskIds.includes(taskFilter)) return false;
    if (claimFilter !== "all" && !chunk.claimIds.includes(claimFilter)) return false;
    if (statusFilter === "verified" && !chunk.verified) return false;
    if (statusFilter === "writer" && !chunk.selectedForWriter) return false;
    if (statusFilter === "cited" && chunk.citationKeys.length === 0) return false;
    return true;
  }), [chunks, claimFilter, routeFilter, statusFilter, taskFilter]);

  const selectedChunk = chunks.find((chunk) => chunk.chunkId === selectedChunkId);
  const detailQuery = useResearchRunChunkDetail(workspaceId, runId, selectedChunk?.chunkId);

  if (chunksQuery.isLoading) return <LoadingState label="Loading evidence chunks..." />;
  if (chunksQuery.isError) return <ErrorState error={chunksQuery.error} />;

  return (
    <div className="space-y-4">
      <section className="agentx-panel">
        <div className="agentx-panel-header px-4 py-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-[var(--agentx-ink)]">Evidence Chunk Inspector</h2>
              <p className="mt-1 text-xs text-[var(--agentx-ink-muted)]">
                Run-scoped evidence chunks from the active attempt evidence store.
              </p>
            </div>
            <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--agentx-ink-muted)]">
              {chunksQuery.data?.documentCount ?? 0} documents · {pagination?.total ?? chunks.length} chunks
            </div>
          </div>
        </div>

        <div className="grid gap-3 border-b border-[var(--agentx-border)] p-4 md:grid-cols-5">
          <RunChunkMetric label="Chunks" value={summary?.totalChunks ?? chunks.length} icon={FileText} />
          <RunChunkMetric label="Selected" value={chunks.filter((chunk) => chunk.selectedForWriter).length} icon={CheckCircle2} />
          <RunChunkMetric label="Verified" value={chunks.filter((chunk) => chunk.verified).length} icon={ShieldCheck} />
          <RunChunkMetric label="Claims" value={new Set(chunks.flatMap((chunk) => chunk.claimIds)).size} icon={GitBranch} />
          <RunChunkMetric label="Citations" value={new Set(chunks.flatMap((chunk) => chunk.citationKeys)).size} icon={Link2} />
        </div>

        <div className="flex flex-wrap gap-2 border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-4">
          <FilterSelect label="Route" value={routeFilter} values={routeOptions} onChange={setRouteFilter} />
          <FilterSelect label="Task" value={taskFilter} values={taskOptions} onChange={setTaskFilter} />
          <FilterSelect label="Claim" value={claimFilter} values={claimOptions} onChange={setClaimFilter} />
          <label className="agentx-field-label">
            Status
            <select
              className="ml-2 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1 text-xs text-[var(--agentx-ink)]"
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value as "all" | "verified" | "writer" | "cited")}
            >
              <option value="all">all</option>
              <option value="verified">verified</option>
              <option value="writer">selected</option>
              <option value="cited">cited</option>
            </select>
          </label>
          <div className="ml-auto flex items-center gap-2 text-xs text-[var(--agentx-ink-muted)]">
            <button
              type="button"
              className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1 disabled:cursor-not-allowed disabled:text-[var(--agentx-ink-faint)]"
              disabled={chunkOffset <= 0 || chunksQuery.isFetching}
              onClick={() => setChunkOffset((current) => Math.max(0, current - chunkLimit))}
            >
              Prev
            </button>
            <span>
              {pagination ? `${pagination.offset + 1}-${Math.min(pagination.offset + pagination.limit, pagination.total)} of ${pagination.total}` : `${chunks.length} shown`}
            </span>
            <button
              type="button"
              className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1 disabled:cursor-not-allowed disabled:text-[var(--agentx-ink-faint)]"
              disabled={!pagination?.hasMore || chunksQuery.isFetching}
              onClick={() => setChunkOffset((current) => current + chunkLimit)}
            >
              Next
            </button>
          </div>
        </div>

        <div className="grid min-h-[520px] lg:grid-cols-[minmax(0,1fr)_minmax(380px,0.9fr)]">
          <div className="max-h-[760px] overflow-auto border-r border-[var(--agentx-border)]">
            {filteredChunks.length === 0 ? (
              <div className="p-5 text-sm text-[var(--agentx-ink-muted)]">No evidence chunks match this filter.</div>
            ) : (
              <div className="divide-y divide-[var(--agentx-border)]">
                {filteredChunks.map((chunk, index) => (
                  <button
                    key={`${chunk.chunkId}:${chunk.documentId}:${index}`}
                    type="button"
                    onClick={() => setSelectedChunkId(chunk.chunkId)}
                    className={`block w-full px-4 py-3 text-left hover:bg-[var(--agentx-accent-soft)] ${
                      chunk.chunkId === selectedChunk?.chunkId ? "bg-[var(--agentx-accent-soft)]" : ""
                    }`}
                  >
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-mono text-[var(--agentx-ink-muted)]">#{chunk.chunkIndex + 1}</span>
                      <span className="agentx-chip px-1.5 py-0.5">{chunkKindLabel(chunk)}</span>
                      {chunk.finalScore !== null ? <span className="text-[var(--agentx-ink-muted)]">score {chunk.finalScore.toFixed(3)}</span> : null}
                      {chunk.verified ? <span className="rounded bg-[var(--agentx-accent-soft)] px-1.5 py-0.5 font-medium text-[var(--agentx-accent)]">verified</span> : null}
                      {chunk.selectedForWriter ? <span className="rounded bg-[var(--agentx-data-soft)] px-1.5 py-0.5 font-medium text-[var(--agentx-data)]">writer</span> : null}
                      {chunk.citationKeys.length ? <span className="rounded bg-[var(--agentx-warning-soft)] px-1.5 py-0.5 font-medium text-[var(--agentx-warning)]">{chunk.citationKeys.length} citation</span> : null}
                    </div>
                    <div className="mt-2 line-clamp-3 text-sm leading-6 text-[var(--agentx-ink)]">{chunk.textPreview}</div>
                    <div className="mt-2 flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
                      <span className="font-mono">{chunk.chunkId.slice(0, 20)}</span>
                      {chunk.taskIds.length ? <span>tasks: {chunk.taskIds.slice(0, 3).join(", ")}</span> : null}
                      {chunk.claimIds.length ? <span>claims: {chunk.claimIds.slice(0, 3).join(", ")}</span> : null}
                      {chunk.retrievalRoutes.length ? <span>routes: {chunk.retrievalRoutes.slice(0, 3).join(", ")}</span> : null}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="max-h-[760px] overflow-auto p-4">
            {!selectedChunk ? (
              <div className="rounded-md border border-dashed border-[var(--agentx-border-strong)] px-4 py-8 text-sm text-[var(--agentx-ink-muted)]">Select an evidence chunk to inspect.</div>
            ) : detailQuery.isLoading ? (
              <LoadingState label="Loading chunk detail..." />
            ) : detailQuery.isError ? (
              <ErrorState error={detailQuery.error} />
            ) : detailQuery.data ? (
              <RunChunkDetail workspaceId={workspaceId} runId={runId} detail={detailQuery.data} />
            ) : null}
          </div>
        </div>
      </section>

      {legacyEvidenceItems.length > 0 ? (
        <details className="agentx-panel">
          <summary className="cursor-pointer px-4 py-3 text-sm font-semibold text-[var(--agentx-ink)]">
            Legacy Evidence Items
          </summary>
          <div className="overflow-x-auto border-t border-[var(--agentx-border)]">
            <table className="agentx-table min-w-[720px] text-left text-sm">
              <thead>
                <tr><th className="px-4 py-3">Source</th><th className="px-4 py-3">Provider</th><th className="px-4 py-3">Score</th><th className="px-4 py-3">External</th><th className="px-4 py-3">Actions</th></tr>
              </thead>
              <tbody>
                {legacyEvidenceItems.map((ev, index) => (
                  <tr key={String(ev.evidence_id ?? ev.global_evidence_ref ?? `${ev.source_title ?? "evidence-row"}:${index}`)}>
                    <td className="px-4 py-3 text-xs">{String(ev.source_title ?? "").slice(0, 50)}</td>
                    <td className="px-4 py-3 text-xs">{String(ev.provider ?? "")}</td>
                    <td className="px-4 py-3">{String(ev.score ?? "")}</td>
                    <td className="px-4 py-3">{ev.is_external_source ? "Yes" : "No"}</td>
                    <td className="px-4 py-3">
                      {ev.global_evidence_ref && onOpenEvidence ? (
                        <button className="agentx-link text-xs" onClick={() => onOpenEvidence(String(ev.global_evidence_ref))}>Open</button>
                      ) : <span className="text-xs text-[var(--agentx-ink-faint)]">N/A</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ) : null}
    </div>
  );
}

function RunChunkDetail({
  workspaceId,
  runId,
  detail,
}: {
  workspaceId: string | undefined;
  runId: string | undefined;
  detail: ChunkDetailView;
}) {
  const usage = record(detail.metadata.run_usage);
  const chunkFlow = record(detail.metadata.chunk_flow || detail.metadata.chunkFlow);
  const graphQuery = useResearchRunChunkGraph(workspaceId, runId, "chunk", detail.chunk.chunkId);
  return (
    <div className="space-y-4">
      <div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--agentx-ink-muted)]">
          <span className="font-mono">{detail.chunk.chunkId}</span>
          <span>{detail.chunk.tokenCount} tokens</span>
          {detail.chunk.pageRange.length ? <span>pages {detail.chunk.pageRange.join(", ")}</span> : null}
        </div>
        <h3 className="mt-2 text-sm font-semibold text-[var(--agentx-ink)]">{detail.document.title ?? detail.document.documentId}</h3>
        <p className="mt-1 break-words text-xs text-[var(--agentx-ink-muted)]">{detail.document.sourceFamily ?? detail.document.sourceType ?? "source"} · {detail.document.sourceUrl ?? detail.document.documentId}</p>
      </div>

      <section className="rounded-md border border-[var(--agentx-border)]">
        <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Content</div>
        <div className="max-h-80 overflow-auto whitespace-pre-wrap break-words p-3 text-sm leading-6 text-[var(--agentx-ink)]">
          <HighlightedChunkText
            text={detail.markdown || detail.text}
            terms={stringArrayFromUnknown(chunkFlow.highlight_terms || chunkFlow.highlightTerms)}
          />
        </div>
      </section>

      <ChunkFlowPanel flow={chunkFlow} />

      {isPdfDocument(detail) ? (
        <PdfPagePreview
          workspaceId={workspaceId}
          runId={runId}
          documentId={detail.document.documentId}
          pageNum={detail.chunk.pageNum ?? detail.chunk.pageRange[0] ?? null}
          positions={detail.chunk.positions}
        />
      ) : null}

      <section className="grid gap-3 md:grid-cols-2">
        <UsageBlock title="Retrieval Routes" values={detail.chunk.retrievalRoutes} icon={Search} />
        <UsageBlock title="Tasks" values={detail.chunk.taskIds} icon={GitBranch} />
        <UsageBlock title="Claims" values={detail.chunk.claimIds} icon={ShieldCheck} />
        <UsageBlock title="Citations" values={detail.chunk.citationKeys} icon={Link2} />
      </section>

      <section className="rounded-md border border-[var(--agentx-border)]">
        <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Usage</div>
        <div className="grid gap-2 p-3 text-xs text-[var(--agentx-ink-muted)] md:grid-cols-2">
          <div>Support: {detail.chunk.supportLabels.length ? detail.chunk.supportLabels.join(", ") : "-"}</div>
          <div>Score: {detail.chunk.finalScore !== null ? detail.chunk.finalScore.toFixed(3) : "-"}</div>
          <div>Selected for writer: {detail.chunk.selectedForWriter ? "yes" : "no"}</div>
          <div>Verified: {detail.chunk.verified ? "yes" : "no"}</div>
          {Object.keys(usage).length ? <div className="md:col-span-2">Usage metadata recorded</div> : null}
        </div>
      </section>

      <StructuredPayloadPanel payload={detail.structuredPayload} />

      <ChunkFocusGraphPanel graph={graphQuery.data} isLoading={graphQuery.isLoading} isError={graphQuery.isError} />

      <section className="rounded-md border border-[var(--agentx-border)]">
        <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Location</div>
        <div className="space-y-2 p-3 text-xs text-[var(--agentx-ink-muted)]">
          <div>Section: {detail.chunk.sectionPath.length ? detail.chunk.sectionPath.join(" / ") : detail.chunk.sectionTitle ?? "-"}</div>
          <div>Char range: {detail.chunk.charStart ?? "-"} - {detail.chunk.charEnd ?? "-"}</div>
          <div>Positions: {detail.chunk.positions.length ? `${detail.chunk.positions.length} recorded` : "not recorded"}</div>
          <div>Neighbors: prev {detail.neighbors.previousChunkId?.slice(0, 12) ?? "-"} · next {detail.neighbors.nextChunkId?.slice(0, 12) ?? "-"}</div>
        </div>
      </section>
    </div>
  );
}

function ChunkFlowPanel({ flow }: { flow: Record<string, unknown> }) {
  const sourceBlock = record(flow.source_block || flow.sourceBlock);
  const chunkNode = record(flow.chunk_node || flow.chunkNode);
  const writerUsage = record(flow.writer_usage || flow.writerUsage);
  const retrievalHits = arrayRecords(flow.retrieval_hits || flow.retrievalHits);
  const claimBindings = arrayRecords(flow.claim_bindings || flow.claimBindings);
  const citations = stringArrayFromUnknown(flow.citations);
  const blockTypes = stringArrayFromUnknown(sourceBlock.block_types || sourceBlock.blockTypes);
  const layoutTypes = stringArrayFromUnknown(sourceBlock.layout_types || sourceBlock.layoutTypes);
  const routes = stringArrayFromUnknown(writerUsage.retrieval_routes || writerUsage.retrievalRoutes);
  const taskIds = stringArrayFromUnknown(writerUsage.task_ids || writerUsage.taskIds);
  const hasFlow = Object.keys(flow).length > 0;
  return (
    <section className="rounded-md border border-[var(--agentx-border)]">
      <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Chunk Flow</div>
      {!hasFlow ? (
        <div className="p-3 text-sm text-[var(--agentx-ink-muted)]">Chunk flow metadata is not available for this chunk.</div>
      ) : (
        <div className="space-y-4 p-3">
          <div className="grid gap-2 md:grid-cols-4">
            <FlowNode
              title="Source Block"
              primary={blockTypes[0] || layoutTypes[0] || "text"}
              details={[
                sourceBlock.section_title ? `section: ${String(sourceBlock.section_title)}` : "",
                sourceBlock.page_num ? `page ${String(sourceBlock.page_num)}` : "",
                layoutTypes.length ? `layout: ${layoutTypes.slice(0, 3).join(", ")}` : "",
              ]}
            />
            <FlowNode
              title="Chunk"
              primary={`#${Number(chunkNode.chunk_index ?? chunkNode.chunkIndex ?? 0) + 1}`}
              details={[
                `${String(chunkNode.token_count ?? chunkNode.tokenCount ?? 0)} tokens`,
                chunkNode.parent_chunk_id || chunkNode.parentChunkId ? "has parent" : "",
                stringArrayFromUnknown(chunkNode.child_chunk_ids || chunkNode.childChunkIds).length ? "has children" : "",
              ]}
            />
            <FlowNode
              title="Retrieval Hit"
              primary={`${retrievalHits.length} hit${retrievalHits.length === 1 ? "" : "s"}`}
              details={[
                routes.length ? routes.slice(0, 2).join(", ") : "no route",
                taskIds.length ? `tasks: ${taskIds.slice(0, 2).join(", ")}` : "",
                writerUsage.selected_for_writer || writerUsage.selectedForWriter ? "writer selected" : "",
              ]}
            />
            <FlowNode
              title="Claim / Citation"
              primary={`${claimBindings.length} claims · ${citations.length} citations`}
              details={[
                claimBindings[0]?.support_label ? `support: ${String(claimBindings[0].support_label)}` : "",
                citations.length ? citations.slice(0, 3).join(", ") : "",
              ]}
            />
          </div>

          {retrievalHits.length ? (
            <div className="rounded-md border border-[var(--agentx-border)]">
              <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 text-xs font-semibold text-[var(--agentx-ink-muted)]">Retrieval Hits</div>
              <div className="divide-y divide-[var(--agentx-border)]">
                {retrievalHits.slice(0, 8).map((hit, index) => (
                  <div key={`${String(hit.score_id ?? hit.scoreId ?? "hit")}:${index}`} className="px-3 py-2 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[var(--agentx-ink-muted)]">{String(hit.task_id ?? hit.taskId ?? "task")}</span>
                      <span className="rounded bg-[var(--agentx-data-soft)] px-1.5 py-0.5 font-medium text-[var(--agentx-data)]">
                        rank {String(hit.final_rank ?? hit.finalRank ?? "-")}
                      </span>
                      <span className="text-[var(--agentx-ink-muted)]">score {formatScore(hit.final_score ?? hit.finalScore)}</span>
                      {hit.provider ? <span className="text-[var(--agentx-ink-muted)]">{String(hit.provider)}</span> : null}
                      {hit.selected_for_writer || hit.selectedForWriter ? <span className="font-medium text-[var(--agentx-accent)]">writer</span> : null}
                    </div>
                    {hit.query ? (
                      <div className="mt-1 line-clamp-2 text-[var(--agentx-ink-muted)]">query: {String(hit.query)}</div>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          <div className="grid gap-3 md:grid-cols-2">
            <FlowList
              title="Claim Bindings"
              empty="No claim binding recorded"
              rows={claimBindings.map((binding) => [
                String(binding.claim_id ?? binding.claimId ?? ""),
                String(binding.support_label ?? binding.supportLabel ?? ""),
                formatScore(binding.support_score ?? binding.supportScore),
              ])}
            />
            <FlowList
              title="Citations"
              empty="No citation mapped to this chunk"
              rows={citations.map((citation) => [citation])}
            />
          </div>
        </div>
      )}
    </section>
  );
}

function FlowNode({
  title,
  primary,
  details,
}: {
  title: string;
  primary: string;
  details: string[];
}) {
  return (
    <div className="min-h-[112px] rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3 shadow-[var(--agentx-shadow-tight)]">
      <div className="text-[11px] font-semibold uppercase text-[var(--agentx-ink-muted)]">{title}</div>
      <div className="mt-2 break-words text-sm font-semibold text-[var(--agentx-ink)]">{primary}</div>
      <div className="mt-2 space-y-1 text-xs text-[var(--agentx-ink-muted)]">
        {details.filter(Boolean).slice(0, 3).map((detail, index) => (
          <div key={`${title}:${detail}:${index}`} className="break-words">{detail}</div>
        ))}
      </div>
    </div>
  );
}

function FlowList({
  title,
  empty,
  rows,
}: {
  title: string;
  empty: string;
  rows: string[][];
}) {
  return (
    <div className="rounded-md border border-[var(--agentx-border)]">
      <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-3 py-2 text-xs font-semibold text-[var(--agentx-ink-muted)]">{title}</div>
      {rows.length ? (
        <div className="divide-y divide-[var(--agentx-border)]">
          {rows.slice(0, 8).map((row, index) => (
            <div key={`${title}:${row.join(":")}:${index}`} className="flex flex-wrap gap-2 px-3 py-2 text-xs text-[var(--agentx-ink-muted)]">
              {row.filter(Boolean).map((cell, cellIndex) => (
                <span key={`${cell}:${cellIndex}`} className={cellIndex === 0 ? "font-mono" : ""}>{cell}</span>
              ))}
            </div>
          ))}
        </div>
      ) : (
        <div className="px-3 py-2 text-xs text-[var(--agentx-ink-muted)]">{empty}</div>
      )}
    </div>
  );
}

function HighlightedChunkText({ text, terms }: { text: string; terms: string[] }) {
  const activeTerms = terms
    .map((term) => term.trim())
    .filter((term) => term.length >= 4)
    .slice(0, 12);
  if (!activeTerms.length || !text) return <>{text}</>;
  const pattern = new RegExp(`(${activeTerms.map(escapeRegExp).join("|")})`, "ig");
  const parts = text.split(pattern);
  return (
    <>
      {parts.map((part, index) => {
        const matched = activeTerms.some((term) => part.toLowerCase() === term.toLowerCase());
        return matched ? (
          <mark key={`${part}:${index}`} className="rounded bg-[var(--agentx-warning-soft)] px-0.5 text-[var(--agentx-warning)]">{part}</mark>
        ) : (
          <Fragment key={`${part}:${index}`}>{part}</Fragment>
        );
      })}
    </>
  );
}

function ChunkFocusGraphPanel({
  graph,
  isLoading,
  isError,
}: {
  graph: unknown;
  isLoading: boolean;
  isError: boolean;
}) {
  const data = record(graph);
  const edges = arrayRecords(data.edges);
  const relationCounts = record(data.relation_counts || data.relationCounts);
  return (
    <section className="rounded-md border border-[var(--agentx-border)]">
      <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Focused Graph</div>
      {isLoading ? <div className="p-3 text-sm text-[var(--agentx-ink-muted)]">Loading focused graph...</div> : null}
      {isError ? <div className="p-3 text-sm text-[var(--agentx-danger)]">Focused graph unavailable.</div> : null}
      {!isLoading && !isError ? (
        <div className="space-y-3 p-3">
          <div className="flex flex-wrap gap-2 text-xs text-[var(--agentx-ink-muted)]">
            <span className="agentx-chip px-2 py-1">{String(data.node_count ?? data.nodeCount ?? 0)} nodes</span>
            <span className="agentx-chip px-2 py-1">{String(data.edge_count ?? data.edgeCount ?? edges.length)} edges</span>
            {Object.entries(relationCounts).map(([key, value]) => (
              <span key={key} className="agentx-chip px-2 py-1">{key}: {String(value)}</span>
            ))}
          </div>
          {edges.length === 0 ? (
            <div className="text-sm text-[var(--agentx-ink-muted)]">No focused graph edges recorded for this chunk.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="agentx-table min-w-[560px] text-left text-xs">
                <thead>
                  <tr><th className="py-2 pr-3">Relation</th><th className="py-2 pr-3">From</th><th className="py-2 pr-3">To</th></tr>
                </thead>
                <tbody>
                  {edges.map((edge, index) => (
                    <tr key={String(edge.edge_id ?? `${edge.relation}:${index}`)}>
                      <td className="py-2 pr-3 font-medium text-[var(--agentx-ink)]">{String(edge.relation ?? "")}</td>
                      <td className="py-2 pr-3 font-mono text-[var(--agentx-ink-muted)]">{String(edge.from_type ?? "")}:{String(edge.from_id ?? "")}</td>
                      <td className="py-2 pr-3 font-mono text-[var(--agentx-ink-muted)]">{String(edge.to_type ?? "")}:{String(edge.to_id ?? "")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : null}
    </section>
  );
}

function StructuredPayloadPanel({ payload }: { payload: Record<string, unknown> }) {
  const table = record(payload.table);
  const visual = record(payload.visual);
  const equation = record(payload.equation);
  const code = record(payload.code);
  const hasStructured = Object.keys(table).length || Object.keys(visual).length || Object.keys(equation).length || Object.keys(code).length;
  if (!hasStructured) {
    return (
      <section className="rounded-md border border-dashed border-[var(--agentx-border-strong)] p-3 text-sm text-[var(--agentx-ink-muted)]">
        No structured table, visual, equation, or code payload recorded for this chunk.
      </section>
    );
  }
  return (
    <section className="rounded-md border border-[var(--agentx-border)]">
      <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">Structured Payload</div>
      <div className="space-y-3 p-3">
        {Object.keys(table).length ? <PayloadBlock title="Table Payload" payload={table} /> : null}
        {Object.keys(visual).length ? <PayloadBlock title="Visual Payload" payload={visual} /> : null}
        {Object.keys(equation).length ? <PayloadBlock title="Equation Payload" payload={equation} /> : null}
        {Object.keys(code).length ? <PayloadBlock title="Code Payload" payload={code} /> : null}
      </div>
    </section>
  );
}

function PayloadBlock({ title, payload }: { title: string; payload: Record<string, unknown> }) {
  const markdown = String(payload.markdown ?? payload.text ?? payload.description ?? "");
  return (
    <div className="rounded-md border border-[var(--agentx-border)]">
      <div className="border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2 text-xs font-semibold text-[var(--agentx-ink-muted)]">{title}</div>
      {markdown ? <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words p-3 text-xs text-[var(--agentx-ink)]">{markdown}</pre> : null}
      <details className="border-t border-[var(--agentx-border)]">
        <summary className="cursor-pointer px-3 py-2 text-xs text-[var(--agentx-ink-muted)]">Raw payload</summary>
        <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words p-3 text-xs text-[var(--agentx-ink-muted)]">{JSON.stringify(payload, null, 2)}</pre>
      </details>
    </div>
  );
}

function UsageBlock({
  title,
  values,
  icon: Icon,
}: {
  title: string;
  values: string[];
  icon: typeof Search;
}) {
  return (
    <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] p-3">
      <div className="flex items-center gap-2 text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">
        <Icon className="h-3.5 w-3.5" />
        {title}
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {values.length ? values.map((value, index) => (
          <span key={`${title}:${value}:${index}`} className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5 font-mono text-xs text-[var(--agentx-ink-muted)]">{value}</span>
        )) : <span className="text-xs text-[var(--agentx-ink-faint)]">none</span>}
      </div>
    </div>
  );
}

function RunChunkMetric({
  label,
  value,
  icon: Icon,
}: {
  label: string;
  value: unknown;
  icon: typeof FileText;
}) {
  return (
    <div className="rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-3">
      <div className="flex items-center gap-2 text-xs font-medium uppercase text-[var(--agentx-ink-muted)]">
        <Icon className="h-3.5 w-3.5" />
        {label}
      </div>
      <div className="mt-1 text-lg font-semibold text-[var(--agentx-ink)]">{String(value ?? 0)}</div>
    </div>
  );
}

function FilterSelect({
  label,
  value,
  values,
  onChange,
}: {
  label: string;
  value: FilterValue;
  values: string[];
  onChange: (value: FilterValue) => void;
}) {
  return (
    <label className="agentx-field-label">
      {label}
      <select
        className="ml-2 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] px-2 py-1 text-xs text-[var(--agentx-ink)]"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="all">all</option>
        {values.map((item) => (
          <option key={`${label}:${item}`} value={item}>{item}</option>
        ))}
      </select>
    </label>
  );
}

function chunkKindLabel(chunk: ChunkListItem) {
  if (chunk.hasTable) return "table";
  if (chunk.hasVisual) return "visual";
  if (chunk.hasEquation) return "equation";
  if (chunk.hasCode) return "code";
  return chunk.blockTypes[0] ?? chunk.layoutTypes[0] ?? "text";
}

function isPdfDocument(detail: ChunkDetailView): boolean {
  const contentType = detail.document.contentType?.toLowerCase() ?? "";
  const fileKind = detail.document.fileKind?.toLowerCase() ?? "";
  const sourceUrl = detail.document.sourceUrl?.toLowerCase() ?? "";
  return contentType.includes("pdf") || fileKind === "pdf" || sourceUrl.endsWith(".pdf");
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function arrayRecords(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object" && !Array.isArray(item))
    : [];
}

function stringArrayFromUnknown(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value.map((item) => String(item ?? "")).filter(Boolean);
  }
  if (typeof value === "string" && value.trim()) return [value.trim()];
  return [];
}

function formatScore(value: unknown): string {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "-";
  return numeric.toFixed(3);
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
