import type {
  ChunkDetailView,
  ChunkDocumentView,
  ChunkListItem,
  ChunkPreviewItem,
  ChunkQualitySummary,
  EvidencePreviewItem,
  IngestionEventItem,
  IngestionJobItem,
  RetrievalResultItem,
  RetrievalTestView,
  RetrievalTraceView,
  RunChunkListView,
  SourceDetailView,
  SourceChunkListView,
  SourceHistoricalRunItem,
  SourceItem,
  SourceLibraryTotals,
  SourceLibraryView,
  SourceLifecycleSummary,
} from "./types";

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object" && !Array.isArray(item))
    : [];
}

function text(value: unknown, fallback = ""): string {
  return value === null || value === undefined ? fallback : String(value);
}

function nullableText(value: unknown): string | null {
  return value === null || value === undefined || value === "" ? null : String(value);
}

function numberValue(value: unknown): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

function nullableNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function booleanValue(value: unknown): boolean {
  return Boolean(value);
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => String(item)) : [];
}

function numberList(value: unknown): number[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => Number(item))
    .filter((item) => Number.isFinite(item));
}

function numberMatrix(value: unknown): Array<Array<number>> {
  if (!Array.isArray(value)) return [];
  return value
    .filter((item): item is unknown[] => Array.isArray(item))
    .map(numberList)
    .filter((item) => item.length > 0);
}

function numberRecord(value: unknown): Record<string, number> {
  const data = record(value);
  return Object.fromEntries(
    Object.entries(data)
      .map(([key, item]) => [key, numberValue(item)] as const)
      .filter(([, item]) => Number.isFinite(item)),
  );
}

function eventSeverity(value: unknown): "info" | "warning" | "error" {
  return value === "warning" || value === "error" ? value : "info";
}

function normalizeSourceType(data: Record<string, unknown>): string {
  const metadata = record(data.metadata);
  const locator = record(data.source_locator || data.sourceLocator || metadata.source_locator || metadata.sourceLocator);
  const rawType = text(data.source_type || data.sourceType, "text").toLowerCase();
  const candidates = [
    data.file_kind,
    data.fileKind,
    data.file_type,
    data.fileType,
    locator.file_kind,
    locator.fileKind,
    data.content_type,
    data.contentType,
    data.mime_type,
    data.mimeType,
    locator.content_type,
    locator.contentType,
    data.original_filename,
    data.originalFilename,
    data.filename,
    data.file_name,
    data.fileName,
    locator.upload_filename,
    locator.uploadFilename,
    data.display_name,
    data.displayName,
    data.title,
  ]
    .map((item) => text(item).toLowerCase())
    .filter(Boolean);

  const combined = candidates.join(" ");
  const hasToken = (token: string) => candidates.includes(token);
  if (rawType === "url") return "url";
  if (rawType === "pdf" || hasToken("pdf") || combined.includes(".pdf") || combined.includes("application/pdf")) return "pdf";
  if (hasToken("docx") || combined.includes(".docx") || combined.includes("wordprocessingml")) return "docx";
  if (hasToken("xlsx") || combined.includes(".xlsx") || combined.includes("spreadsheet") || combined.includes("excel")) return "xlsx";
  if (hasToken("csv") || combined.includes(".csv") || combined.includes("text/csv")) return "csv";
  if (hasToken("html") || hasToken("htm") || combined.includes(".html") || combined.includes(".htm") || combined.includes("text/html")) return "html";
  if (hasToken("md") || hasToken("markdown") || combined.includes(".md") || combined.includes("markdown")) return "markdown";
  return rawType || "text";
}

export function mapSourceItem(raw: unknown): SourceItem {
  const data = record(raw);
  return {
    workspaceSourceId: text(data.workspace_source_id || data.workspaceSourceId),
    sourceAssetId: nullableText(data.source_asset_id || data.sourceAssetId),
    displayName: text(data.display_name || data.displayName),
    sourceType: normalizeSourceType(data),
    status: text(data.status, "pending"),
    ingestionStatus: nullableText(data.ingestion_status || data.ingestionStatus),
    chunkCount: numberValue(data.chunk_count ?? data.chunkCount),
    lastIngestionJobId: nullableText(data.last_ingestion_job_id || data.lastIngestionJobId),
    createdAt: nullableText(data.created_at || data.createdAt),
    updatedAt: nullableText(data.updated_at || data.updatedAt),
    isDeleted: booleanValue(data.is_deleted ?? data.isDeleted),
    metadata: record(data.metadata),
  };
}

export function mapIngestionEvent(raw: unknown): IngestionEventItem {
  const data = record(raw);
  return {
    eventId: text(data.event_id || data.eventId),
    jobId: text(data.job_id || data.jobId),
    eventType: text(data.event_type || data.eventType, "event"),
    createdAt: nullableText(data.created_at || data.createdAt),
    status: text(data.status, "running"),
    severity: eventSeverity(data.severity),
    message: nullableText(data.message),
    stage: nullableText(data.stage),
    payload: record(data.payload),
  };
}

export function mapIngestionJob(raw: unknown): IngestionJobItem {
  const data = record(raw);
  const latestEvent = data.latest_event || data.latestEvent;
  return {
    jobId: text(data.job_id || data.ingestion_job_id || data.jobId),
    workspaceSourceId: nullableText(data.workspace_source_id || data.workspaceSourceId),
    status: text(data.status, "pending"),
    currentStage: nullableText(data.current_stage || data.currentStage),
    progressCurrent: numberValue(data.progress_current ?? data.progressCurrent),
    progressTotal: numberValue(data.progress_total ?? data.progressTotal),
    createdAt: nullableText(data.created_at || data.createdAt),
    startedAt: nullableText(data.started_at || data.startedAt),
    completedAt: nullableText(data.completed_at || data.completedAt),
    errorCode: nullableText(data.error_code || data.errorCode),
    errorMessage: nullableText(data.error_message || data.errorMessage),
    latestEvent: latestEvent ? mapIngestionEvent(latestEvent) : null,
  };
}

export function mapSourceTotals(raw: unknown): SourceLibraryTotals {
  const data = record(raw);
  return {
    totalSources: numberValue(data.total_sources ?? data.totalSources),
    readySources: numberValue(data.ready_sources ?? data.readySources),
    failedSources: numberValue(data.failed_sources ?? data.failedSources),
    ingestingSources: numberValue(data.ingesting_sources ?? data.ingestingSources),
    pendingSources: numberValue(data.pending_sources ?? data.pendingSources),
    runningJobs: numberValue(data.running_jobs ?? data.runningJobs),
    totalChunks: numberValue(data.total_chunks ?? data.totalChunks),
    healthStatus: text(data.health_status || data.healthStatus, "empty"),
  };
}

export function mapSourceLibrary(raw: unknown): SourceLibraryView {
  const data = record(raw);
  const sources = records(data.sources).map(mapSourceItem);
  const activeJobs = records(data.active_jobs || data.activeJobs).map(mapIngestionJob);
  const explicitTotals = data.totals ?? data.summary;
  const totals = mapSourceTotals(explicitTotals);
  const derivedTotalSources = sources.length;
  const derivedReadySources = sources.filter((source) => source.status === "ready" || source.ingestionStatus === "ready").length;
  const derivedFailedSources = sources.filter((source) => source.status === "failed" || source.ingestionStatus === "failed").length;
  const derivedIngestingSources = sources.filter((source) => ["pending", "running", "ingesting", "processing"].includes(source.status)).length;
  const derivedTotalChunks = sources.reduce((sum, source) => sum + source.chunkCount, 0);
  const derivedRunningJobs = activeJobs.filter((job) => ["pending", "running", "processing"].includes(job.status)).length;
  return {
    workspaceId: text(data.workspace_id || data.workspaceId),
    sources,
    activeJobs,
    recentEvents: records(data.recent_events || data.recentEvents).map(mapIngestionEvent),
    totals: {
      ...totals,
      totalSources: totals.totalSources || derivedTotalSources,
      readySources: totals.readySources || derivedReadySources,
      failedSources: totals.failedSources || derivedFailedSources,
      ingestingSources: totals.ingestingSources || derivedIngestingSources,
      runningJobs: totals.runningJobs || derivedRunningJobs,
      totalChunks: totals.totalChunks || derivedTotalChunks,
      healthStatus: totals.healthStatus !== "empty"
        ? totals.healthStatus
        : derivedFailedSources > 0
          ? "attention_needed"
          : derivedReadySources > 0
            ? "healthy"
            : derivedRunningJobs > 0 || derivedIngestingSources > 0
              ? "ingesting"
              : "empty",
    },
  };
}

export function mapChunkPreview(raw: unknown): ChunkPreviewItem {
  const data = record(raw);
  return {
    chunkId: text(data.chunk_id || data.chunkId),
    textPreview: text(data.text_preview || data.textPreview),
    tokenCount: numberValue(data.token_count ?? data.tokenCount),
    pageNumber: data.page_number === null || data.page_number === undefined
      ? null
      : numberValue(data.page_number),
    sectionTitle: nullableText(data.section_title || data.sectionTitle),
    metadata: record(data.metadata),
  };
}

export function mapEvidencePreview(raw: unknown): EvidencePreviewItem {
  const data = record(raw);
  return {
    chunkId: text(data.chunk_id || data.chunkId),
    documentId: text(data.document_id || data.documentId),
    sourceTitle: nullableText(data.source_title || data.sourceTitle),
    sourceFamily: nullableText(data.source_family || data.sourceFamily),
    citationSafe: booleanValue(data.citation_safe ?? data.citationSafe),
    textPreview: text(data.text_preview || data.textPreview),
    tokenCount: numberValue(data.token_count ?? data.tokenCount),
    pageNumber: data.page_number === null || data.page_number === undefined
      ? null
      : numberValue(data.page_number),
    sectionTitle: nullableText(data.section_title || data.sectionTitle),
    metadata: record(data.metadata),
  };
}

export function mapChunkDocument(raw: unknown): ChunkDocumentView {
  const data = record(raw);
  return {
    documentId: text(data.document_id || data.documentId),
    title: nullableText(data.title),
    sourceType: nullableText(data.source_type || data.sourceType),
    fileKind: nullableText(data.file_kind || data.fileKind),
    contentType: nullableText(data.content_type || data.contentType),
    sourceFamily: nullableText(data.source_family || data.sourceFamily),
    sourceUrl: nullableText(data.source_url || data.sourceUrl),
    chunkCount: numberValue(data.chunk_count ?? data.chunkCount),
    citationSafe: booleanValue(data.citation_safe ?? data.citationSafe),
    metadata: record(data.metadata),
  };
}

export function mapChunkQualitySummary(raw: unknown): ChunkQualitySummary {
  const data = record(raw);
  return {
    totalChunks: numberValue(data.total_chunks ?? data.totalChunks),
    totalTokens: numberValue(data.total_tokens ?? data.totalTokens),
    avgTokens: numberValue(data.avg_tokens ?? data.avgTokens),
    maxTokens: numberValue(data.max_tokens ?? data.maxTokens),
    emptyOrNearEmptyChunks: numberValue(data.empty_or_near_empty_chunks ?? data.emptyOrNearEmptyChunks),
    oversizedChunks: numberValue(data.oversized_chunks ?? data.oversizedChunks),
    chunksWithoutSection: numberValue(data.chunks_without_section ?? data.chunksWithoutSection),
    chunksWithoutPosition: numberValue(data.chunks_without_position ?? data.chunksWithoutPosition),
    tableChunks: numberValue(data.table_chunks ?? data.tableChunks),
    visualChunks: numberValue(data.visual_chunks ?? data.visualChunks),
    equationChunks: numberValue(data.equation_chunks ?? data.equationChunks),
    duplicateChunkHashes: numberValue(data.duplicate_chunk_hashes ?? data.duplicateChunkHashes),
    qualityFlagCounts: numberRecord(data.quality_flag_counts || data.qualityFlagCounts),
  };
}

export function mapChunkListItem(raw: unknown): ChunkListItem {
  const data = record(raw);
  return {
    chunkId: text(data.chunk_id || data.chunkId),
    documentId: text(data.document_id || data.documentId),
    chunkIndex: numberValue(data.chunk_index ?? data.chunkIndex),
    textPreview: text(data.text_preview || data.textPreview),
    tokenCount: numberValue(data.token_count ?? data.tokenCount),
    charStart: nullableNumber(data.char_start ?? data.charStart),
    charEnd: nullableNumber(data.char_end ?? data.charEnd),
    pageNum: nullableNumber(data.page_num ?? data.pageNum),
    pageRange: numberList(data.page_range || data.pageRange),
    sectionTitle: nullableText(data.section_title || data.sectionTitle),
    sectionPath: stringList(data.section_path || data.sectionPath),
    blockTypes: stringList(data.block_types || data.blockTypes),
    layoutTypes: stringList(data.layout_types || data.layoutTypes),
    hasTable: booleanValue(data.has_table ?? data.hasTable),
    hasVisual: booleanValue(data.has_visual ?? data.hasVisual),
    hasEquation: booleanValue(data.has_equation ?? data.hasEquation),
    hasCode: booleanValue(data.has_code ?? data.hasCode),
    qualityFlags: stringList(data.quality_flags || data.qualityFlags),
    positions: numberMatrix(data.positions),
    retrievalRoutes: stringList(data.retrieval_routes || data.retrievalRoutes),
    taskIds: stringList(data.task_ids || data.taskIds),
    claimIds: stringList(data.claim_ids || data.claimIds),
    citationKeys: stringList(data.citation_keys || data.citationKeys),
    supportLabels: stringList(data.support_labels || data.supportLabels),
    finalScore: nullableNumber(data.final_score ?? data.finalScore),
    selectedForWriter: booleanValue(data.selected_for_writer ?? data.selectedForWriter),
    verified: booleanValue(data.verified),
    metadata: record(data.metadata),
  };
}

export function mapSourceChunks(raw: unknown): SourceChunkListView {
  const data = record(raw);
  return {
    workspaceId: text(data.workspace_id || data.workspaceId),
    workspaceSourceId: text(data.workspace_source_id || data.workspaceSourceId),
    document: mapChunkDocument(data.document),
    chunks: records(data.chunks).map(mapChunkListItem),
    summary: mapChunkQualitySummary(data.summary),
  };
}

export function mapRunChunks(raw: unknown): RunChunkListView {
  const data = record(raw);
  const pagination = record(data.pagination);
  return {
    workspaceId: text(data.workspace_id || data.workspaceId),
    runId: text(data.run_id || data.runId),
    attemptId: nullableText(data.attempt_id || data.attemptId),
    evidenceStorePath: nullableText(data.evidence_store_path || data.evidenceStorePath),
    chunks: records(data.chunks).map(mapChunkListItem),
    summary: mapChunkQualitySummary(data.summary),
    documentCount: numberValue(data.document_count ?? data.documentCount),
    pagination: Object.keys(pagination).length ? {
      limit: numberValue(pagination.limit),
      offset: numberValue(pagination.offset),
      total: numberValue(pagination.total),
      hasMore: booleanValue(pagination.has_more ?? pagination.hasMore),
    } : null,
  };
}

export function mapChunkDetail(raw: unknown): ChunkDetailView {
  const data = record(raw);
  const neighbors = record(data.neighbors);
  return {
    workspaceId: text(data.workspace_id || data.workspaceId),
    workspaceSourceId: nullableText(data.workspace_source_id || data.workspaceSourceId),
    chunk: mapChunkListItem(data.chunk),
    document: mapChunkDocument(data.document),
    text: text(data.text),
    markdown: nullableText(data.markdown),
    structuredPayload: record(data.structured_payload || data.structuredPayload),
    neighbors: {
      previousChunkId: nullableText(neighbors.previous_chunk_id || neighbors.previousChunkId),
      nextChunkId: nullableText(neighbors.next_chunk_id || neighbors.nextChunkId),
      parentChunkId: nullableText(neighbors.parent_chunk_id || neighbors.parentChunkId),
      childChunkIds: stringList(neighbors.child_chunk_ids || neighbors.childChunkIds),
    },
    metadata: record(data.metadata),
  };
}

export function mapSourceHistoricalRun(raw: unknown): SourceHistoricalRunItem {
  const data = record(raw);
  const relationship = text(data.relationship, "reused");
  return {
    researchRunId: text(data.research_run_id || data.researchRunId),
    runSourceId: nullableText(data.run_source_id || data.runSourceId),
    relationship: relationship === "promoted" || relationship === "promoted_and_reused"
      ? relationship
      : "reused",
    promotionStatus: nullableText(data.promotion_status || data.promotionStatus),
    promotionMode: nullableText(data.promotion_mode || data.promotionMode),
    sourceOrigin: nullableText(data.source_origin || data.sourceOrigin),
    sourceFamily: nullableText(data.source_family || data.sourceFamily),
    citationCount: numberValue(data.citation_count ?? data.citationCount),
    evidenceCount: numberValue(data.evidence_count ?? data.evidenceCount),
    verified: booleanValue(data.verified),
    trustScore: nullableNumber(data.trust_score ?? data.trustScore),
    taskIds: stringList(data.task_ids || data.taskIds),
    coverageIds: stringList(data.coverage_ids || data.coverageIds),
    createdAt: nullableText(data.created_at || data.createdAt),
    updatedAt: nullableText(data.updated_at || data.updatedAt),
    metadata: record(data.metadata),
  };
}

export function mapSourceLifecycleSummary(raw: unknown): SourceLifecycleSummary {
  const data = record(raw);
  return {
    canonicalUrl: nullableText(data.canonical_url || data.canonicalUrl),
    promotionCount: numberValue(data.promotion_count ?? data.promotionCount),
    historicalRunCount: numberValue(data.historical_run_count ?? data.historicalRunCount),
    reusedRunCount: numberValue(data.reused_run_count ?? data.reusedRunCount),
    verifiedPromotionCount: numberValue(data.verified_promotion_count ?? data.verifiedPromotionCount),
    totalCitationCount: numberValue(data.total_citation_count ?? data.totalCitationCount),
    totalEvidenceCount: numberValue(data.total_evidence_count ?? data.totalEvidenceCount),
    trustScore: nullableNumber(data.trust_score ?? data.trustScore),
    firstPromotedAt: nullableText(data.first_promoted_at || data.firstPromotedAt),
    lastPromotedAt: nullableText(data.last_promoted_at || data.lastPromotedAt),
    lastUsedAt: nullableText(data.last_used_at || data.lastUsedAt),
    promotionModes: stringList(data.promotion_modes || data.promotionModes),
    sourceFamilies: stringList(data.source_families || data.sourceFamilies),
    urlDedupeKeys: stringList(data.url_dedupe_keys || data.urlDedupeKeys),
  };
}

export function mapSourceDetail(raw: unknown): SourceDetailView {
  const data = record(raw);
  const source = data.source ? mapSourceItem(data.source) : null;
  return {
    source,
    ingestionJobs: records(data.ingestion_jobs || data.ingestionJobs).map(mapIngestionJob),
    ingestionEvents: records(data.ingestion_events || data.ingestionEvents).map(mapIngestionEvent),
    chunkPreview: records(data.chunk_preview || data.chunkPreview).map(mapChunkPreview),
    evidencePreview: records(data.evidence_preview || data.evidencePreview).map(mapEvidencePreview),
    lifecycleSummary: mapSourceLifecycleSummary(data.lifecycle_summary || data.lifecycleSummary),
    historicalRuns: records(data.historical_runs || data.historicalRuns).map(mapSourceHistoricalRun),
  };
}

export function mapRetrievalTrace(raw: unknown): RetrievalTraceView {
  const data = record(raw);
  return {
    selectedCount: numberValue(data.selected_count ?? data.selectedCount),
    fusionCandidates: numberValue(data.fusion_candidates ?? data.fusionCandidates),
    latencyMs: numberValue(data.latency_ms ?? data.latencyMs),
    warnings: stringList(data.warnings),
  };
}

export function mapRetrievalResult(raw: unknown): RetrievalResultItem {
  const data = record(raw);
  const score = record(data.score);
  return {
    chunkId: text(data.chunk_id || data.chunkId),
    documentId: text(data.document_id || data.documentId),
    workspaceSourceId: text(data.workspace_source_id || data.workspaceSourceId),
    sourceTitle: text(data.source_title || data.sourceTitle, "Source"),
    sourceType: text(data.source_type || data.sourceType),
    text: text(data.text),
    finalScore: numberValue(score.final),
    retrievalChannels: stringList(data.retrieval_channels || data.retrievalChannels),
    citationSafe: booleanValue(data.citation_safe ?? data.citationSafe),
    sectionTitle: nullableText(data.section_title || data.sectionTitle),
  };
}

export function mapRetrievalTest(raw: unknown): RetrievalTestView {
  const data = record(raw);
  return {
    query: text(data.query),
    resolvedQuery: text(data.resolved_query || data.resolvedQuery),
    profile: text(data.profile),
    results: records(data.results).map(mapRetrievalResult),
    trace: mapRetrievalTrace(data.trace),
  };
}
