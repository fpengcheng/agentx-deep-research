"""Typed workspace settings schemas."""

from typing import Literal

from pydantic import BaseModel, Field


class WorkspaceGeneralSettings(BaseModel):
    default_language: str = Field(default="zh-CN")


class WorkspaceIngestionPolicy(BaseModel):
    parser_profile: str = Field(default="default")
    chunker_profile: str = Field(default="default")
    embedding_profile: str = Field(default="default")
    deduplicate_by_hash: bool = Field(default=True)
    enable_vlm_media_enhancement: bool = Field(default=False)
    vlm_provider: str = Field(default="qwen3vl_flash")
    vlm_model: str = Field(default="qwen3-vl-flash")
    vlm_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    vlm_api_key_env: str = Field(default="DASHSCOPE_API_KEY")
    vlm_timeout_seconds: int = Field(default=60, ge=1)
    vlm_temperature: float = Field(default=0.1, ge=0.0)
    vlm_max_tokens: int = Field(default=1024, ge=1)
    vlm_max_media_per_document: int = Field(default=20, ge=1)


class WorkspaceQaPolicy(BaseModel):
    mode: str = Field(default="evidence_preferred")
    model: str = Field(default="deepseek:deepseek-v4-flash")
    temperature: float = Field(default=0.0)
    max_answer_tokens: int = Field(default=2000, ge=1)
    timeout_seconds: int = Field(default=120, ge=1)
    history_max_messages: int = Field(default=10, ge=1)
    history_token_budget: int = Field(default=3000, ge=1)
    retrieval_profile: str = Field(default="hybrid_rrf")
    bm25_top_k: int = Field(default=40, ge=1)
    dense_top_k: int = Field(default=40, ge=1)
    fusion_top_k: int = Field(default=30, ge=1)
    rerank_enabled: bool = Field(default=False)
    rerank_top_k: int = Field(default=12, ge=1)
    evidence_max_chunks: int = Field(default=8, ge=1)
    evidence_token_budget: int = Field(default=8000, ge=1)
    max_chunks_per_source: int = Field(default=4, ge=1)
    max_chunks_per_document: int = Field(default=4, ge=1)
    citation_repair_retries: int = Field(default=1, ge=0)
    allow_general_knowledge: bool = Field(default=False)


class WorkspaceRetrievalPolicy(BaseModel):
    top_k: int = Field(default=8, ge=1, le=100)
    rerank_enabled: bool = Field(default=True)


class WorkspaceModelRoute(BaseModel):
    mode: Literal["inherit", "explicit", "disabled"] = Field(default="inherit")
    model: str | None = Field(default=None)
    max_tokens: int | None = Field(default=None, ge=1)
    temperature: float | None = Field(default=None, ge=0.0)
    timeout_seconds: int | None = Field(default=None, ge=1)


class WorkspaceModelMatrix(BaseModel):
    base_model: str = Field(default="deepseek:deepseek-v4-flash")
    route_overrides: dict[str, WorkspaceModelRoute] = Field(default_factory=dict)


class WorkspaceResearchDefaults(BaseModel):
    depth: Literal[
        "deep",
        "verified_lite",
        "verified_standard",
        "verified_full",
    ] = Field(default="deep")
    review_mode: Literal["guided", "auto"] = Field(default="guided")
    source_scope: Literal[
        "workspace_only",
        "workspace_web",
        "web_for_gaps",
    ] = Field(default="web_for_gaps")
    source_policy_name: Literal[
        "auto",
        "academic",
        "official",
        "web_research",
        "code",
    ] = Field(default="auto")
    model_matrix: WorkspaceModelMatrix = Field(default_factory=WorkspaceModelMatrix)

    # Legacy read-only inputs. New run config builders translate these to
    # canonical AgentX fields and must not emit them as runnable config.
    research_profile: str | None = Field(default=None)
    verifier_mode: str | None = Field(default=None)


class WorkspaceStoragePolicy(BaseModel):
    retain_deleted_source_evidence: bool = Field(default=True)


class WorkspaceSettingsPayload(BaseModel):
    general: WorkspaceGeneralSettings = Field(
        default_factory=WorkspaceGeneralSettings
    )
    ingestion_policy: WorkspaceIngestionPolicy = Field(
        default_factory=WorkspaceIngestionPolicy
    )
    qa_policy: WorkspaceQaPolicy = Field(default_factory=WorkspaceQaPolicy)
    retrieval_policy: WorkspaceRetrievalPolicy = Field(
        default_factory=WorkspaceRetrievalPolicy
    )
    research_defaults: WorkspaceResearchDefaults = Field(
        default_factory=WorkspaceResearchDefaults
    )
    storage_policy: WorkspaceStoragePolicy = Field(
        default_factory=WorkspaceStoragePolicy
    )


class EffectiveWorkspaceConfig(WorkspaceSettingsPayload):
    """Final typed settings after system defaults and explicit overrides merge."""
