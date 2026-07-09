import { useEffect, useMemo, useRef } from "react";
import { Link } from "react-router-dom";
import { useEvidenceDrawer } from "./EvidenceDrawerContext";
import { useResolveEvidence } from "@/features/evidence/api";
import { MarkdownContent } from "@/shared/markdown/MarkdownContent";
import { NormalizationMetadataPanel } from "@/shared/ui/NormalizationMetadataPanel";

export function EvidenceDrawer() {
  const { target, workspaceId, closeEvidence } = useEvidenceDrawer();
  const resolve = useResolveEvidence(workspaceId ?? "");
  const lastTargetKey = useRef<string | null>(null);

  const resolveTarget = useMemo(() => {
    if (!target) return null;
    const t: Record<string, unknown> = {};
    if (target.kind === "message_citation" && "citationId" in target) {
      t.kind = "message_citation";
      t.id = (target as { citationId: string }).citationId;
    } else if (target.kind === "global_evidence_ref" && "ref" in target) {
      t.kind = "global_evidence_ref";
      t.ref = (target as { ref: string }).ref;
    } else if (target.kind === "report_citation" && "citationKey" in target) {
      t.kind = "report_citation";
      t.citation_key = (target as { citationKey: string }).citationKey;
      t.report_version_id = (target as { reportVersionId: string }).reportVersionId;
    } else if (target.kind === "verification_finding" && "findingId" in target) {
      t.kind = "verification_finding";
      t.id = (target as { findingId: string }).findingId;
    }
    return Object.keys(t).length > 1 ? (t as { kind: string; [key: string]: unknown }) : null;
  }, [target]);

  useEffect(() => {
    if (!resolveTarget) {
      lastTargetKey.current = null;
      return;
    }
    const targetKey = JSON.stringify(resolveTarget);
    if (lastTargetKey.current === targetKey) return;
    lastTargetKey.current = targetKey;
    resolve.reset();
    resolve.mutate(resolveTarget);
  }, [resolve, resolveTarget]);

  if (!target) return null;

  const result = resolve.data as Record<string, unknown> | undefined;
  const results = (result?.results ?? []) as Record<string, unknown>[];
  const evidence = results[0] as Record<string, unknown> | undefined;
  const evidenceMetadata = evidence?.metadata && typeof evidence.metadata === "object" && !Array.isArray(evidence.metadata)
    ? evidence.metadata as Record<string, unknown>
    : {};
  const citationTrace = record(evidenceMetadata.citation_trace);
  const chunkIds = stringArray(evidence?.chunk_ids);
  const documentIds = stringArray(evidence?.document_ids);
  const claimIds = stringArray(evidence?.claim_ids);
  const sourceRefs = objectArray(evidence?.source_refs);
  const traceStatus = stringValue(evidence?.trace_status ?? citationTrace.trace_status);
  const evidenceRunId = stringValue(citationTrace.root_run_id)
    || stringValue(citationTrace.research_run_id)
    || stringValue(evidenceMetadata.root_run_id)
    || stringValue(evidenceMetadata.research_run_id)
    || runIdFromEvref(stringValue(evidence?.global_evidence_ref));
  const workspaceSourceId = stringValue(evidence?.workspace_source_id)
    || sourceRefs.map((sourceRef) => stringValue(sourceRef.workspace_source_id)).find(Boolean)
    || "";
  const primaryChunkId = chunkIds[0] || "";
  const evidenceTargetPath = workspaceSourceId && workspaceId
    ? `/workspaces/${workspaceId}/sources?source=${encodeURIComponent(workspaceSourceId)}${primaryChunkId ? `&chunk=${encodeURIComponent(primaryChunkId)}` : ""}`
    : evidenceRunId && workspaceId
      ? `/workspaces/${workspaceId}/runs/${evidenceRunId}${primaryChunkId ? `?tab=evidence&chunk=${encodeURIComponent(primaryChunkId)}` : ""}`
      : "";

  return (
    <div className="fixed inset-0 z-50 bg-black/20" onClick={closeEvidence}>
      <aside
        className="absolute right-0 top-0 flex h-full w-[480px] flex-col bg-white shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b px-6 py-4">
          <h2 className="text-lg font-semibold">Evidence</h2>
          <button className="rounded border px-2 py-1 text-sm" onClick={closeEvidence}>Close</button>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-4">
          {resolve.isPending && <p className="text-sm text-gray-500">Resolving evidence...</p>}
          {resolve.isError && (
            <div className="rounded border border-red-200 bg-red-50 p-4 text-sm text-red-800">
              <div className="font-medium">Citation could not be resolved</div>
              <div className="mt-1 text-xs">{(resolve.error as Error)?.message ?? ""}</div>
            </div>
          )}

          {evidence && evidence.resolved === false && (
            <div className="rounded border border-red-200 bg-red-50 p-4 text-sm text-red-800">
              <div className="font-medium">Citation could not be resolved</div>
              <div className="mt-1 text-xs">Code: {String(evidence.error_code ?? "")}</div>
            </div>
          )}

          {evidence && evidence.resolved === true && (
            <div className="space-y-3">
              {(evidence.citation_key || evidence.citation_marker || traceStatus) && (
                <div className="rounded border border-blue-100 bg-blue-50 p-3 text-sm">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-xs font-medium uppercase tracking-wide text-blue-700">Citation Trace</div>
                      <div className="mt-1 font-medium text-blue-950">
                        {stringValue(evidence.citation_marker) || stringValue(evidence.citation_key) || "Citation"}
                      </div>
                    </div>
                    {traceStatus && (
                      <span className="rounded bg-white px-2 py-1 text-xs text-blue-800">
                        {formatTraceStatus(traceStatus)}
                      </span>
                    )}
                  </div>
                  {traceStatus && traceStatus !== "chunk_bound" && (
                    <div className="mt-2 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
                      {traceStatus === "source_level_only"
                        ? "This citation is bound to a source/search-result record. The source is traceable, but no parsed document chunk was recorded for this evidence row."
                        : "This citation has no recorded chunk or source binding."}
                    </div>
                  )}
                  <div className="mt-3 grid grid-cols-2 gap-2 text-xs text-blue-950">
                    {Boolean(evidence.citation_key) && <div><span className="text-blue-700">Key: </span>{String(evidence.citation_key)}</div>}
                    {Boolean(evidence.report_anchor) && <div><span className="text-blue-700">Section: </span>{String(evidence.report_anchor)}</div>}
                    {Boolean(evidence.resolution_status) && <div><span className="text-blue-700">Status: </span>{String(evidence.resolution_status)}</div>}
                    {Boolean(evidence.resolution_source) && <div><span className="text-blue-700">Source: </span>{String(evidence.resolution_source)}</div>}
                    {typeof evidence.verified === "boolean" && <div><span className="text-blue-700">Verified: </span>{evidence.verified ? "Yes" : "No"}</div>}
                    {typeof evidence.citation_safe === "boolean" && <div><span className="text-blue-700">Citation safe: </span>{evidence.citation_safe ? "Yes" : "No"}</div>}
                  </div>
                  {evidenceTargetPath && (
                    <Link
                      className="mt-3 inline-flex rounded border border-blue-200 bg-white px-2 py-1 text-xs font-medium text-blue-800 hover:bg-blue-100"
                      to={evidenceTargetPath}
                      onClick={closeEvidence}
                    >
                      {workspaceSourceId
                        ? "Open parsed source chunk"
                        : chunkIds.length > 0 ? "Open run evidence chunks" : "Open research run"}
                    </Link>
                  )}
                </div>
              )}

              {Boolean(evidence.source_title) && (
                <div><span className="text-xs text-gray-500">Source</span><div className="text-sm font-medium">{String(evidence.source_title)}</div></div>
              )}
              <div className="grid grid-cols-2 gap-2 text-xs">
                {Boolean(evidence.source_type) && <div><span className="text-gray-500">Type: </span>{String(evidence.source_type)}</div>}
                {Boolean(evidence.provider) && <div><span className="text-gray-500">Provider: </span>{String(evidence.provider)}</div>}
                {evidence.is_external_source !== undefined && <div><span className="text-gray-500">External: </span>{evidence.is_external_source ? "Yes" : "No"}</div>}
                {evidence.score !== undefined && evidence.score !== null && <div><span className="text-gray-500">Score: </span>{String(evidence.score)}</div>}
              </div>
              {Boolean(evidence.text) && (
                <div>
                  <div className="text-xs text-gray-500">Content</div>
                  <div className="mt-1 rounded bg-gray-50 p-3 text-xs leading-relaxed">
                    <MarkdownContent>{String(evidence.text)}</MarkdownContent>
                  </div>
                </div>
              )}
              {(claimIds.length > 0 || chunkIds.length > 0 || documentIds.length > 0 || sourceRefs.length > 0) && (
                <div className="space-y-2 rounded border border-gray-200 p-3 text-xs">
                  <div className="font-medium text-gray-900">Trace Links</div>
                  {claimIds.length > 0 && (
                    <TraceList label="Claims" values={claimIds} />
                  )}
                  {chunkIds.length > 0 && (
                    <TraceList label="Chunks" values={chunkIds} mono />
                  )}
                  {documentIds.length > 0 && (
                    <TraceList label="Documents" values={documentIds} mono />
                  )}
                  {sourceRefs.length > 0 && (
                    <div>
                      <div className="mb-1 text-gray-500">Sources</div>
                      <div className="space-y-1">
                        {sourceRefs.map((sourceRef, index) => (
                          <div
                            key={`${stringValue(sourceRef.title) || stringValue(sourceRef.url) || "source"}:${index}`}
                            className="rounded bg-gray-50 p-2"
                          >
                            <div className="font-medium text-gray-800">
                              {stringValue(sourceRef.title) || stringValue(sourceRef.source_title) || "Untitled source"}
                            </div>
                            {Boolean(sourceRef.url) && (
                              <a
                                className="break-all font-mono text-[11px] text-blue-700 hover:underline"
                                href={String(sourceRef.url)}
                                target="_blank"
                                rel="noreferrer"
                              >
                                {String(sourceRef.url)}
                              </a>
                            )}
                            {Boolean(sourceRef.source_family || sourceRef.source_type) && (
                              <div className="mt-1 text-[11px] text-gray-500">
                                {String(sourceRef.source_family || sourceRef.source_type)}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
              <NormalizationMetadataPanel metadata={evidenceMetadata} />
              <div className="space-y-1 text-[11px] font-mono text-gray-400">
                {Boolean(evidence.workspace_source_id) && <div>Source: {String(evidence.workspace_source_id).slice(0, 30)}...</div>}
                {Boolean(evidence.chunk_id) && <div>Chunk: {String(evidence.chunk_id)}</div>}
                {Boolean(evidence.document_id) && <div>Document: {String(evidence.document_id)}</div>}
                {Boolean(evidence.evidence_id) && <div>Evidence: {String(evidence.evidence_id)}</div>}
                {Boolean(evidence.global_evidence_ref) && <div>Ref: {String(evidence.global_evidence_ref)}</div>}
              </div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}

function TraceList({ label, values, mono = false }: { label: string; values: string[]; mono?: boolean }) {
  return (
    <div>
      <div className="mb-1 text-gray-500">{label}</div>
      <div className="flex flex-wrap gap-1">
        {values.map((value, index) => (
          <span
            key={`${label}:${value}:${index}`}
            className={`rounded bg-gray-100 px-2 py-1 ${mono ? "font-mono text-[11px]" : ""}`}
          >
            {value}
          </span>
        ))}
      </div>
    </div>
  );
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function objectArray(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object" && !Array.isArray(item))
    : [];
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item) => item !== null && item !== undefined && String(item)).map(String)
    : [];
}

function stringValue(value: unknown): string {
  return value === null || value === undefined ? "" : String(value);
}

function runIdFromEvref(ref: string): string {
  const prefix = "evref://";
  const value = ref.trim();
  if (!value.startsWith(prefix)) return "";
  return value.slice(prefix.length).split("/").filter(Boolean)[0] ?? "";
}

function formatTraceStatus(status: string): string {
  if (status === "chunk_bound") return "Chunk bound";
  if (status === "source_level_only") return "Source level";
  if (status === "citation_only") return "Citation only";
  return status;
}
