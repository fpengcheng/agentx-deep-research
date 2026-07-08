# Phase 5 Review File Manifest

All files in `/tmp/phase5_review_bundle/` with their purpose.

## Docs

| File | Purpose |
|------|---------|
| `docs/phase4_to_phase5_handoff.md` | Phase 4-to-Phase 5 handoff document: design scope, acceptance gates, and outstanding issues transferred to Phase 5. |
| `docs/phase4_agentx_input_contract_audit.md` | Audit of the AgentX input contract surfaced by Phase 4, covering coverage plan structure, evidence binding, and writer input expectations. |

## Core Agent (`src/open_deep_research/`)

| File | Purpose |
|------|---------|
| `src/open_deep_research/deep_researcher.py` | Main LangGraph graph entrypoint: clarification, research brief, supervisor, final report generation. |
| `src/open_deep_research/engine/research_engine.py` | AgentX v2 orchestration layer: coverage planning, DAG execution, evidence memory, synthesis, writer controls. |
| `src/open_deep_research/state.py` | LangGraph state definition and structured output schemas. |
| `src/open_deep_research/configuration.py` | Central configuration model (~200 flags), profile expansion, and RAG profile presets. |
| `src/open_deep_research/prompts.py` | LLM prompt templates for clarification, brief, planning, research, compression, and final writing. |

## Coverage (`src/open_deep_research/coverage/`)

| File | Purpose |
|------|---------|
| `src/open_deep_research/coverage/coverage_checker.py` | Coverage completeness checker: compares planned vs. achieved coverage post-DAG execution. |
| `src/open_deep_research/coverage/coverage_planner.py` | Generates a structured coverage plan from the research brief with dimensions and sub-questions. |
| `src/open_deep_research/coverage/coverage_validator.py` | Validates coverage plan structural integrity and alignment with brief/configuration. |
| `src/open_deep_research/coverage/coverage_evidence_pack_builder.py` | Builds evidence packs per coverage node from retrieval results and DAG outputs. |
| `src/open_deep_research/coverage/schemas.py` | Pydantic schemas for coverage plans, nodes, evidence packs, and audit records. |
| `src/open_deep_research/coverage/coverage_trace_writer.py` | Writes coverage planning and execution traces to disk for debugging/audit. |

## DAG (`src/open_deep_research/dag/`)

| File | Purpose |
|------|---------|
| `src/open_deep_research/dag/task_schema.py` | Pydantic models for DAG task definitions, dependencies, and resource constraints. |
| `src/open_deep_research/dag/planner.py` | Static DAG planner: converts coverage plan into a directed acyclic graph of research tasks. |
| `src/open_deep_research/dag/async_executor.py` | Asynchronous DAG executor: runs tasks respecting topological order and parallelism limits. |
| `src/open_deep_research/dag/dag_builder.py` | Builds the DAG structure from task schemas, resolving dependencies and merging parallel branches. |
| `src/open_deep_research/dag/result_aggregator.py` | Aggregates DAG task results into a unified research output with source tracing. |
| `src/open_deep_research/dag/trace_logger.py` | Logs DAG execution traces including task status, timing, and error states. |

## Evidence (`src/open_deep_research/evidence/`)

| File | Purpose |
|------|---------|
| `src/open_deep_research/evidence/evidence_store.py` | SQLite-backed evidence persistence: writes, queries, and manages evidence records. |
| `src/open_deep_research/evidence/schema.py` | Pydantic models for evidence records, chunk metadata, and retrieval results. |
| `src/open_deep_research/evidence/document_models.py` | Document-level models: metadata, sections, parsed document structure. |
| `src/open_deep_research/evidence/compressor.py` | Evidence compression for token-limited contexts, including chunk deduplication and prioritization. |
| `src/open_deep_research/evidence/quality.py` | Evidence quality assessment: relevance, freshness, authority scoring per evidence record. |
| `src/open_deep_research/evidence/sufficiency.py` | Evidence sufficiency checker: determines if collected evidence meets coverage thresholds. |
| `src/open_deep_research/evidence/source_gate.py` | Source gating logic: filters evidence records against configured source policies. |
| `src/open_deep_research/evidence/provider_router.py` | Search provider routing: selects and dispatches retrieval to configured providers. |

## Writer (`src/open_deep_research/writer/`)

| File | Purpose |
|------|---------|
| `src/open_deep_research/writer/coverage_aware_writer.py` | Coverage-aware report writer: generates sections aligned with coverage dimensions using evidence context. |
| `src/open_deep_research/writer/citation_renderer.py` | Citation rendering: formats inline citations and reference lists from evidence sources. |
| `src/open_deep_research/writer/writer_trace_writer.py` | Writes writer execution traces including context snapshots and prompt composition. |

## App - Research Control (`src/open_deep_research_app/research_control/`)

| File | Purpose |
|------|---------|
| `src/open_deep_research_app/research_control/domain/models.py` | Domain models: ResearchConfig, CoverageRequest, SourceScope, and related value objects. |
| `src/open_deep_research_app/research_control/application/research_input_compiler.py` | Compiles user-facing research inputs into AgentX-compatible coverage plans and DAG configurations. |
| `src/open_deep_research_app/research_control/infrastructure/agentx_coverage_adapter.py` | Adapter bridging app coverage models to the AgentX coverage engine input contract. |
| `src/open_deep_research_app/research_control/infrastructure/source_scope_resolver.py` | Resolves source scope constraints (domains, blacklists, policy files) into retrieval filters. |
| `src/open_deep_research_app/research_control/infrastructure/repositories.py` | Persistence layer for research configurations and coverage plans (SQLite-backed). |
| `src/open_deep_research_app/research_control/api/schemas.py` | FastAPI request/response schemas for the research control API endpoints. |

## App - Workspace (`src/open_deep_research_app/workspace/`)

| File | Purpose |
|------|---------|
| `src/open_deep_research_app/workspace/domain/enums.py` | Workspace domain enums: conversation states, message roles, artifact types. |
| `src/open_deep_research_app/workspace/domain/schemas.py` | Workspace Pydantic schemas: conversations, messages, artifacts, and serialization models. |
| `src/open_deep_research_app/workspace/domain/settings.py` | Workspace settings model: storage paths, limits, and feature flags. |
| `src/open_deep_research_app/workspace/application/conversation_service.py` | Conversation CRUD service: manages workspace conversations, messages, and artifact lifecycle. |
| `src/open_deep_research_app/workspace/domain/errors.py` | Workspace-specific domain errors and exception hierarchy. |

## App - QA (`src/open_deep_research_app/qa/`)

| File | Purpose |
|------|---------|
| `src/open_deep_research_app/qa/domain/enums.py` | QA domain enums: question types, answer statuses, evidence grades. |
| `src/open_deep_research_app/qa/domain/models.py` | QA domain models: questions, answers, evidence references, and QA sessions. |
| `src/open_deep_research_app/qa/infrastructure/workspace_retrieval_adapter.py` | Adapter for retrieving workspace artifacts and evidence for QA operations. |
| `src/open_deep_research_app/qa/application/qa_service.py` | QA service: orchestrates question answering against research outputs with evidence grounding. |

## App - DB (`src/open_deep_research_app/db/`)

| File | Purpose |
|------|---------|
| `src/open_deep_research_app/db/migrations.py` | SQLite schema migrations for the app database. |

## Tests

| File | Purpose |
|------|---------|
| `tests/app/test_research_input_compiler.py` | Unit tests for the research input compiler covering all input variants and edge cases. |
| `tests/app/test_research_control_api_flow.py` | Integration tests for the research control API flow end-to-end. |
| `tests/core/test_phase4_coverage_compatibility.py` | Compatibility tests validating Phase 4 coverage outputs against AgentX input contracts. |
| `tests/test_coverage_evidence_pack.py` | Tests for coverage evidence pack building from DAG and retrieval outputs. |
| `tests/test_red_blue_coverage_audit.py` | Tests for red-blue verification against coverage evidence packs. |

## Metadata

| File | Purpose |
|------|---------|
| `REPO_INFO.txt` | Repository state at bundle creation: branch, commit, tag, tool versions, date. |
