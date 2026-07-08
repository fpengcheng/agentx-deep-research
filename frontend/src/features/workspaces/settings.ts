import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/shared/api/client";
import { raiseApiError } from "@/shared/api/errors";

export type ResearchDepth = "deep" | "verified_lite" | "verified_standard" | "verified_full";
export type ReviewMode = "guided" | "auto";
export type SourceScope = "workspace_only" | "workspace_web" | "web_for_gaps";
export type SourcePolicyName = "auto" | "academic" | "official" | "web_research" | "code";
export type ModelRouteMode = "inherit" | "explicit" | "disabled";

export type WorkspaceModelRoute = {
  mode: ModelRouteMode;
  model?: string | null;
  max_tokens?: number | null;
  temperature?: number | null;
  timeout_seconds?: number | null;
};

export type WorkspaceModelMatrix = {
  base_model: string;
  route_overrides: Record<string, WorkspaceModelRoute>;
};

export type WorkspaceSettingsPayload = {
  general: {
    default_language: string;
  };
  ingestion_policy: {
    parser_profile: string;
    chunker_profile: string;
    embedding_profile: string;
    deduplicate_by_hash: boolean;
  };
  qa_policy: {
    mode: string;
    model: string;
    temperature: number;
    max_answer_tokens: number;
    timeout_seconds: number;
    history_max_messages: number;
    history_token_budget: number;
    retrieval_profile: string;
    bm25_top_k: number;
    dense_top_k: number;
    fusion_top_k: number;
    rerank_enabled: boolean;
    rerank_top_k: number;
    evidence_max_chunks: number;
    evidence_token_budget: number;
    max_chunks_per_source: number;
    max_chunks_per_document: number;
    citation_repair_retries: number;
    allow_general_knowledge: boolean;
  };
  retrieval_policy: {
    top_k: number;
    rerank_enabled: boolean;
  };
  research_defaults: {
    depth: ResearchDepth;
    review_mode: ReviewMode;
    source_scope: SourceScope;
    source_policy_name: SourcePolicyName;
    model_matrix: WorkspaceModelMatrix;
    research_profile?: string | null;
    verifier_mode?: string | null;
  };
  storage_policy: {
    retain_deleted_source_evidence: boolean;
  };
};

export type WorkspaceSettingsView = {
  workspaceId: string;
  activeSettingsVersionId: string;
  activeVersion: number;
  settings: WorkspaceSettingsPayload;
};

export type WorkspaceSettingsVersionItem = {
  settingsVersionId: string;
  version: number;
  settings: WorkspaceSettingsPayload;
  createdAt: string | null;
  activatedAt: string | null;
};

const defaultSettings: WorkspaceSettingsPayload = {
  general: {
    default_language: "zh-CN",
  },
  ingestion_policy: {
    parser_profile: "default",
    chunker_profile: "default",
    embedding_profile: "default",
    deduplicate_by_hash: true,
  },
  qa_policy: {
    mode: "evidence_preferred",
    model: "deepseek:deepseek-v4-flash",
    temperature: 0,
    max_answer_tokens: 2000,
    timeout_seconds: 120,
    history_max_messages: 10,
    history_token_budget: 3000,
    retrieval_profile: "hybrid_rrf",
    bm25_top_k: 40,
    dense_top_k: 40,
    fusion_top_k: 30,
    rerank_enabled: false,
    rerank_top_k: 12,
    evidence_max_chunks: 8,
    evidence_token_budget: 8000,
    max_chunks_per_source: 4,
    max_chunks_per_document: 4,
    citation_repair_retries: 1,
    allow_general_knowledge: false,
  },
  retrieval_policy: {
    top_k: 8,
    rerank_enabled: true,
  },
  research_defaults: {
    depth: "deep",
    review_mode: "guided",
    source_scope: "web_for_gaps",
    source_policy_name: "auto",
    model_matrix: {
      base_model: "deepseek:deepseek-v4-flash",
      route_overrides: {},
    },
    research_profile: null,
    verifier_mode: null,
  },
  storage_policy: {
    retain_deleted_source_evidence: true,
  },
};

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function text(value: unknown, fallback: string): string {
  return value === null || value === undefined || value === "" ? fallback : String(value);
}

function numberValue(value: unknown, fallback: number): number {
  const parsed = Number(value ?? fallback);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function booleanValue(value: unknown, fallback: boolean): boolean {
  return value === null || value === undefined ? fallback : Boolean(value);
}

function optionValue<T extends string>(value: unknown, allowed: readonly T[], fallback: T): T {
  const normalized = text(value, fallback).trim().toLowerCase().replace(/[- ]/g, "_");
  return allowed.includes(normalized as T) ? normalized as T : fallback;
}

function legacyDepth(research: Record<string, unknown>): ResearchDepth | null {
  const verifier = text(research.verifier_mode || research.verifierMode, "").trim().toLowerCase();
  const profile = text(research.research_profile || research.researchProfile, "").trim().toLowerCase();
  if (verifier === "lite" || verifier === "standard" || verifier === "full") {
    return `verified_${verifier}` as ResearchDepth;
  }
  if (
    profile === "dag_fulltext_claim_bound_verified" ||
    verifier === "deterministic_lite" ||
    verifier === "red_blue_lite"
  ) {
    return "verified_lite";
  }
  if (profile === "dag_fulltext_claim_bound") return "deep";
  return null;
}

function normalizeModelRoute(raw: unknown): WorkspaceModelRoute {
  const data = record(raw);
  const maxTokens = data.max_tokens ?? data.maxTokens;
  const timeoutSeconds = data.timeout_seconds ?? data.timeoutSeconds;
  return {
    mode: optionValue(data.mode, ["inherit", "explicit", "disabled"] as const, "inherit"),
    model: data.model === null || data.model === undefined || data.model === "" ? null : String(data.model),
    max_tokens: maxTokens === null || maxTokens === undefined ? null : numberValue(maxTokens, 0),
    temperature: data.temperature === null || data.temperature === undefined ? null : numberValue(data.temperature, 0),
    timeout_seconds: timeoutSeconds === null || timeoutSeconds === undefined ? null : numberValue(timeoutSeconds, 0),
  };
}

function normalizeModelMatrix(raw: unknown): WorkspaceModelMatrix {
  const data = record(raw);
  const overridesRaw = record(data.route_overrides || data.routeOverrides);
  return {
    base_model: text(data.base_model || data.baseModel, defaultSettings.research_defaults.model_matrix.base_model),
    route_overrides: Object.fromEntries(
      Object.entries(overridesRaw).map(([route, value]) => [route, normalizeModelRoute(value)]),
    ),
  };
}

export function normalizeWorkspaceSettings(raw: unknown): WorkspaceSettingsPayload {
  const data = record(raw);
  const general = record(data.general);
  const ingestion = record(data.ingestion_policy || data.ingestionPolicy);
  const qa = record(data.qa_policy || data.qaPolicy);
  const retrieval = record(data.retrieval_policy || data.retrievalPolicy);
  const research = record(data.research_defaults || data.researchDefaults);
  const storage = record(data.storage_policy || data.storagePolicy);

  return {
    general: {
      default_language: text(general.default_language || general.defaultLanguage, defaultSettings.general.default_language),
    },
    ingestion_policy: {
      parser_profile: text(ingestion.parser_profile || ingestion.parserProfile, defaultSettings.ingestion_policy.parser_profile),
      chunker_profile: text(ingestion.chunker_profile || ingestion.chunkerProfile, defaultSettings.ingestion_policy.chunker_profile),
      embedding_profile: text(ingestion.embedding_profile || ingestion.embeddingProfile, defaultSettings.ingestion_policy.embedding_profile),
      deduplicate_by_hash: booleanValue(ingestion.deduplicate_by_hash ?? ingestion.deduplicateByHash, defaultSettings.ingestion_policy.deduplicate_by_hash),
    },
    qa_policy: {
      mode: text(qa.mode, defaultSettings.qa_policy.mode),
      model: text(qa.model, defaultSettings.qa_policy.model),
      temperature: numberValue(qa.temperature, defaultSettings.qa_policy.temperature),
      max_answer_tokens: numberValue(qa.max_answer_tokens ?? qa.maxAnswerTokens, defaultSettings.qa_policy.max_answer_tokens),
      timeout_seconds: numberValue(qa.timeout_seconds ?? qa.timeoutSeconds, defaultSettings.qa_policy.timeout_seconds),
      history_max_messages: numberValue(qa.history_max_messages ?? qa.historyMaxMessages, defaultSettings.qa_policy.history_max_messages),
      history_token_budget: numberValue(qa.history_token_budget ?? qa.historyTokenBudget, defaultSettings.qa_policy.history_token_budget),
      retrieval_profile: text(qa.retrieval_profile || qa.retrievalProfile, defaultSettings.qa_policy.retrieval_profile),
      bm25_top_k: numberValue(qa.bm25_top_k ?? qa.bm25TopK, defaultSettings.qa_policy.bm25_top_k),
      dense_top_k: numberValue(qa.dense_top_k ?? qa.denseTopK, defaultSettings.qa_policy.dense_top_k),
      fusion_top_k: numberValue(qa.fusion_top_k ?? qa.fusionTopK, defaultSettings.qa_policy.fusion_top_k),
      rerank_enabled: booleanValue(qa.rerank_enabled ?? qa.rerankEnabled, defaultSettings.qa_policy.rerank_enabled),
      rerank_top_k: numberValue(qa.rerank_top_k ?? qa.rerankTopK, defaultSettings.qa_policy.rerank_top_k),
      evidence_max_chunks: numberValue(qa.evidence_max_chunks ?? qa.evidenceMaxChunks, defaultSettings.qa_policy.evidence_max_chunks),
      evidence_token_budget: numberValue(qa.evidence_token_budget ?? qa.evidenceTokenBudget, defaultSettings.qa_policy.evidence_token_budget),
      max_chunks_per_source: numberValue(qa.max_chunks_per_source ?? qa.maxChunksPerSource, defaultSettings.qa_policy.max_chunks_per_source),
      max_chunks_per_document: numberValue(qa.max_chunks_per_document ?? qa.maxChunksPerDocument, defaultSettings.qa_policy.max_chunks_per_document),
      citation_repair_retries: numberValue(qa.citation_repair_retries ?? qa.citationRepairRetries, defaultSettings.qa_policy.citation_repair_retries),
      allow_general_knowledge: booleanValue(qa.allow_general_knowledge ?? qa.allowGeneralKnowledge, defaultSettings.qa_policy.allow_general_knowledge),
    },
    retrieval_policy: {
      top_k: numberValue(retrieval.top_k ?? retrieval.topK, defaultSettings.retrieval_policy.top_k),
      rerank_enabled: booleanValue(retrieval.rerank_enabled ?? retrieval.rerankEnabled, defaultSettings.retrieval_policy.rerank_enabled),
    },
    research_defaults: {
      depth: optionValue(
        research.depth ?? legacyDepth(research),
        ["deep", "verified_lite", "verified_standard", "verified_full"] as const,
        defaultSettings.research_defaults.depth,
      ),
      review_mode: optionValue(
        research.review_mode ?? research.reviewMode,
        ["guided", "auto"] as const,
        defaultSettings.research_defaults.review_mode,
      ),
      source_scope: optionValue(
        research.source_scope ?? research.sourceScope,
        ["workspace_only", "workspace_web", "web_for_gaps"] as const,
        defaultSettings.research_defaults.source_scope,
      ),
      source_policy_name: optionValue(
        research.source_policy_name ?? research.sourcePolicyName,
        ["auto", "academic", "official", "web_research", "code"] as const,
        defaultSettings.research_defaults.source_policy_name,
      ),
      model_matrix: normalizeModelMatrix(research.model_matrix || research.modelMatrix),
      research_profile: research.research_profile || research.researchProfile
        ? text(research.research_profile || research.researchProfile, "")
        : null,
      verifier_mode: research.verifier_mode || research.verifierMode
        ? text(research.verifier_mode || research.verifierMode, "")
        : null,
    },
    storage_policy: {
      retain_deleted_source_evidence: booleanValue(
        storage.retain_deleted_source_evidence ?? storage.retainDeletedSourceEvidence,
        defaultSettings.storage_policy.retain_deleted_source_evidence,
      ),
    },
  };
}

function mapSettingsView(raw: unknown): WorkspaceSettingsView {
  const data = record(raw);
  return {
    workspaceId: text(data.workspace_id || data.workspaceId, ""),
    activeSettingsVersionId: text(data.active_settings_version_id || data.activeSettingsVersionId, ""),
    activeVersion: numberValue(data.active_version ?? data.activeVersion, 0),
    settings: normalizeWorkspaceSettings(data.settings),
  };
}

function mapSettingsVersions(raw: unknown): WorkspaceSettingsVersionItem[] {
  return Array.isArray(record(raw).items)
    ? (record(raw).items as unknown[]).map((item) => {
        const data = record(item);
        return {
          settingsVersionId: text(data.settings_version_id || data.settingsVersionId, ""),
          version: numberValue(data.version, 0),
          settings: normalizeWorkspaceSettings(data.settings),
          createdAt: data.created_at || data.createdAt ? String(data.created_at || data.createdAt) : null,
          activatedAt: data.activated_at || data.activatedAt ? String(data.activated_at || data.activatedAt) : null,
        };
      })
    : [];
}

export function useWorkspaceSettings(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceId ? ["workspace", workspaceId, "settings"] : ["workspace", "missing", "settings"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/settings",
        { params: { path: { workspace_id: workspaceId! } } },
      );
      if (error) raiseApiError(error);
      return mapSettingsView(data);
    },
  });
}

export function useWorkspaceSettingsVersions(workspaceId: string | undefined) {
  return useQuery({
    queryKey: workspaceId ? ["workspace", workspaceId, "settings", "versions"] : ["workspace", "missing", "settings", "versions"],
    enabled: Boolean(workspaceId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/workspaces/{workspace_id}/settings/versions",
        { params: { path: { workspace_id: workspaceId! } } },
      );
      if (error) raiseApiError(error);
      return mapSettingsVersions(data);
    },
  });
}

export function useUpdateWorkspaceSettings(workspaceId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (settings: WorkspaceSettingsPayload) => {
      if (!workspaceId) throw new Error("Missing workspace");
      const { data, error } = await apiClient.PUT(
        "/api/workspaces/{workspace_id}/settings",
        ({
          params: { path: { workspace_id: workspaceId } },
          body: { settings },
        }) as never,
      );
      if (error) raiseApiError(error);
      return data;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "settings"] });
      qc.invalidateQueries({ queryKey: ["workspace", workspaceId, "settings", "versions"] });
      qc.invalidateQueries({ queryKey: ["research-flow", workspaceId] });
      qc.invalidateQueries({ queryKey: ["sources", workspaceId] });
    },
  });
}
