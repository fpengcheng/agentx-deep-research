export type SourceItem = {
  workspaceSourceId: string;
  sourceAssetId: string | null;
  displayName: string;
  sourceType: string;
  status: string;
  ingestionStatus: string | null;
  chunkCount: number;
  lastIngestionJobId: string | null;
  createdAt: string | null;
  updatedAt: string | null;
  isDeleted: boolean;
  metadata: Record<string, unknown>;
};

export type IngestionEventItem = {
  eventId: string;
  jobId: string;
  eventType: string;
  createdAt: string | null;
  status: string;
  severity: "info" | "warning" | "error";
  message: string | null;
  stage: string | null;
  payload: Record<string, unknown>;
};

export type IngestionJobItem = {
  jobId: string;
  workspaceSourceId: string | null;
  status: string;
  currentStage: string | null;
  progressCurrent: number;
  progressTotal: number;
  createdAt: string | null;
  startedAt: string | null;
  completedAt: string | null;
  errorCode: string | null;
  errorMessage: string | null;
  latestEvent: IngestionEventItem | null;
};

export type SourceLibraryTotals = {
  totalSources: number;
  readySources: number;
  failedSources: number;
  ingestingSources: number;
  pendingSources: number;
  runningJobs: number;
  totalChunks: number;
  healthStatus: string;
};

export type SourceLibraryView = {
  workspaceId: string;
  sources: SourceItem[];
  activeJobs: IngestionJobItem[];
  recentEvents: IngestionEventItem[];
  totals: SourceLibraryTotals;
};

export type ChunkPreviewItem = {
  chunkId: string;
  textPreview: string;
  tokenCount: number;
  pageNumber: number | null;
  sectionTitle: string | null;
  metadata: Record<string, unknown>;
};

export type EvidencePreviewItem = {
  chunkId: string;
  documentId: string;
  sourceTitle: string | null;
  sourceFamily: string | null;
  citationSafe: boolean;
  textPreview: string;
  tokenCount: number;
  pageNumber: number | null;
  sectionTitle: string | null;
  metadata: Record<string, unknown>;
};

export type ChunkDocumentView = {
  documentId: string;
  title: string | null;
  sourceType: string | null;
  fileKind: string | null;
  contentType: string | null;
  sourceFamily: string | null;
  sourceUrl: string | null;
  chunkCount: number;
  citationSafe: boolean;
  metadata: Record<string, unknown>;
};

export type ChunkQualitySummary = {
  totalChunks: number;
  totalTokens: number;
  avgTokens: number;
  maxTokens: number;
  emptyOrNearEmptyChunks: number;
  oversizedChunks: number;
  chunksWithoutSection: number;
  chunksWithoutPosition: number;
  tableChunks: number;
  visualChunks: number;
  equationChunks: number;
  duplicateChunkHashes: number;
  qualityFlagCounts: Record<string, number>;
};

export type ChunkListItem = {
  chunkId: string;
  documentId: string;
  chunkIndex: number;
  textPreview: string;
  tokenCount: number;
  charStart: number | null;
  charEnd: number | null;
  pageNum: number | null;
  pageRange: number[];
  sectionTitle: string | null;
  sectionPath: string[];
  blockTypes: string[];
  layoutTypes: string[];
  hasTable: boolean;
  hasVisual: boolean;
  hasEquation: boolean;
  hasCode: boolean;
  qualityFlags: string[];
  positions: Array<Array<number>>;
  retrievalRoutes: string[];
  taskIds: string[];
  claimIds: string[];
  citationKeys: string[];
  supportLabels: string[];
  finalScore: number | null;
  selectedForWriter: boolean;
  verified: boolean;
  metadata: Record<string, unknown>;
};

export type ChunkNeighbors = {
  previousChunkId: string | null;
  nextChunkId: string | null;
  parentChunkId: string | null;
  childChunkIds: string[];
};

export type ChunkDetailView = {
  workspaceId: string;
  workspaceSourceId: string | null;
  chunk: ChunkListItem;
  document: ChunkDocumentView;
  text: string;
  markdown: string | null;
  structuredPayload: Record<string, unknown>;
  neighbors: ChunkNeighbors;
  metadata: Record<string, unknown>;
};

export type SourceChunkListView = {
  workspaceId: string;
  workspaceSourceId: string;
  document: ChunkDocumentView;
  chunks: ChunkListItem[];
  summary: ChunkQualitySummary;
};

export type RunChunkListView = {
  workspaceId: string;
  runId: string;
  attemptId: string | null;
  evidenceStorePath: string | null;
  chunks: ChunkListItem[];
  summary: ChunkQualitySummary;
  documentCount: number;
  pagination?: {
    limit: number;
    offset: number;
    total: number;
    hasMore: boolean;
  } | null;
};

export type SourceHistoricalRunItem = {
  researchRunId: string;
  runSourceId: string | null;
  relationship: "promoted" | "reused" | "promoted_and_reused";
  promotionStatus: string | null;
  promotionMode: string | null;
  sourceOrigin: string | null;
  sourceFamily: string | null;
  citationCount: number;
  evidenceCount: number;
  verified: boolean;
  trustScore: number | null;
  taskIds: string[];
  coverageIds: string[];
  createdAt: string | null;
  updatedAt: string | null;
  metadata: Record<string, unknown>;
};

export type SourceLifecycleSummary = {
  canonicalUrl: string | null;
  promotionCount: number;
  historicalRunCount: number;
  reusedRunCount: number;
  verifiedPromotionCount: number;
  totalCitationCount: number;
  totalEvidenceCount: number;
  trustScore: number | null;
  firstPromotedAt: string | null;
  lastPromotedAt: string | null;
  lastUsedAt: string | null;
  promotionModes: string[];
  sourceFamilies: string[];
  urlDedupeKeys: string[];
};

export type SourceDetailView = {
  source: SourceItem | null;
  ingestionJobs: IngestionJobItem[];
  ingestionEvents: IngestionEventItem[];
  chunkPreview: ChunkPreviewItem[];
  evidencePreview: EvidencePreviewItem[];
  lifecycleSummary: SourceLifecycleSummary;
  historicalRuns: SourceHistoricalRunItem[];
};

export type RetrievalTestInput = {
  query: string;
  workspace_source_ids?: string[];
  profile?: string;
  top_k?: number;
  rerank?: boolean;
};

export type RetrievalResultItem = {
  chunkId: string;
  documentId: string;
  workspaceSourceId: string;
  sourceTitle: string;
  sourceType: string;
  text: string;
  finalScore: number;
  retrievalChannels: string[];
  citationSafe: boolean;
  sectionTitle: string | null;
};

export type RetrievalTraceView = {
  selectedCount: number;
  fusionCandidates: number;
  latencyMs: number;
  warnings: string[];
};

export type RetrievalTestView = {
  query: string;
  resolvedQuery: string;
  profile: string;
  results: RetrievalResultItem[];
  trace: RetrievalTraceView;
};

export type AddUrlSourceInput = {
  url: string;
  title?: string;
};

export type AddTextSourceInput = {
  title: string;
  text: string;
};

export type UploadPdfSourceInput = {
  file: File;
  title?: string;
};

export type UploadFileSourceInput = {
  file: File;
  title?: string;
};
