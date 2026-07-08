# Open Deep Research / AgentX Repository Guide

## Project Identity

This repository is no longer just the minimal upstream `open_deep_research` example. The current mainline is an AgentX v2 branch built on top of the original LangGraph shell.

At a high level, the repository now contains:

- A LangGraph deep-research agent entrypoint in `src/open_deep_research/deep_researcher.py`
- An AgentX v2 research engine with coverage planning, DAG execution, evidence memory, synthesis, and writer controls
- A full-text RAG pipeline backed by SQLite instead of an external vector database
- A local DeepDoc-style document ingestion runtime vendored under `src/open_deep_research/vendor/deepdoc_runtime/`
- A post-generation Red-Blue verifier with active search and iterative retrieval modes
- A small FastAPI backend in `src/open_deep_research_app/`
- Legacy workflow and multi-agent implementations preserved under `src/legacy/`

## Main Entry Points

- `langgraph.json`
  - Graph entrypoint: `./src/open_deep_research/deep_researcher.py:deep_researcher`
  - Auth entrypoint: `./src/security/auth.py:auth`
- `src/open_deep_research/deep_researcher.py`
  - Outer LangGraph graph
  - Clarification -> research brief -> supervisor -> final report
- `src/open_deep_research/engine/research_engine.py`
  - AgentX v2 orchestration layer used when DAG research is enabled
- `src/open_deep_research_app/main.py`
  - FastAPI app factory for the lightweight workspace backend

## Runtime Architecture

The outer LangGraph workflow is intentionally small:

1. `clarify_with_user`
2. `write_research_brief`
3. `research_supervisor`
4. `final_report_generation`

When `enable_dag_research_planning` is enabled, the supervisor phase delegates to `AgentXResearchEngine`, which orchestrates:

1. Coverage planning
2. Static DAG planning
3. Async DAG execution
4. Optional dynamic DAG repair
5. Gap repair for high-priority coverage gaps
6. Retrieval and evidence trace generation
7. Coverage-level synthesis
8. Coverage-aware writer input construction
9. Optional Red-Blue verification after final report generation

## RAG Profiles

The main configuration axis is `rag_profile` in `src/open_deep_research/configuration.py`.

- `baseline`
  - Original flat supervisor/researcher path
  - No DAG planning
- `dag_snippet`
  - DAG planning enabled
  - Still snippet-oriented, without full-text ingestion
- `dag_fulltext`
  - Full-text ingestion, chunk-level evidence, SQLite FTS/BM25 retrieval with optional embedding/rerank paths, structured document parsing
- `dag_fulltext_claim_bound`
  - Adds claim-evidence outline generation and chunk-bound writer context
- `dag_fulltext_claim_bound_verified`
  - Adds Red-Blue verification, active search write-back, and verified RAG traces

## Repository Layout

### Root

- `README.md`
  - User-facing project documentation for the current AgentX branch
- `AGENTS.md`
  - This repository guide
- `pyproject.toml`
  - Package metadata, dependencies, Ruff configuration
- `langgraph.json`
  - LangGraph runtime configuration
- `configs/`
  - Source policy YAML and ingestion profile presets
- `docs/`
  - AgentX architecture notes, handoff docs, acceptance audits, and archived progress plans
- `scripts/`
  - Utility scripts for evaluation, RAG inspection, ablations, and acceptance checks
- `data/`
  - Generated traces, evidence stores, local evaluation outputs, and app database files
  - Runtime outputs are generated artifacts; only small fixtures and intentionally curated eval inputs should be tracked

### `src/open_deep_research/`

Core agent implementation. Important modules:

- `deep_researcher.py`
  - Main LangGraph graph and final report generation flow
- `configuration.py`
  - Central config model with ~200 flags and profile expansion
- `state.py`
  - LangGraph state plus structured output schemas
- `prompts.py`
  - Clarification, brief, planner, researcher, compression, and final writer prompts
- `utils.py`
  - Model construction, tool wiring, token-limit helpers, artifact saving
- `engine/`
  - `AgentXResearchEngine`
- `coverage/`
  - Coverage planner, checker, validator, evidence pack builder
- `dag/`
  - DAG planner, builder, async executor, aggregator, trace logging
- `dynamic_dag/`
  - Bounded dynamic repair loop and `T_GAP_*` revision planning
- `retrieval/`
  - Retrieval broker, source policy, retrieval context builder, hybrid chunk retriever
- `evidence/`
  - SQLite persistence, embeddings, compression, provider router, citation/source gating
- `ingestion/`
  - Fetching, parsing, cleaning, structured block extraction, chunking, and document ingestion
  - PDF ingestion uses the local vendored DeepDoc runtime when available, with fallbacks for local smoke paths
- `gap_repair/`
  - High-priority coverage repair tasks and trace writing
- `synthesis/`
  - Coverage-level synthesis and Insight layer helpers
- `writer/`
  - Coverage-aware writer inputs, claim-bound writer context, citation rendering
- `verifier/`
  - Claim extraction, evidence binding, Red agent, Blue agent, active search, iterative retrieval
- `reliability/`
  - Provider health/error/fallback traces
- `memory/`
  - Evidence canonicalization and contradiction memory traces
- `eval/`
  - RAG metrics and ablation helpers

### `src/open_deep_research_app/`

Small FastAPI backend for the AgentX Research Workspace:

- `main.py`
  - App factory and middleware
- `api/health.py`
  - Health endpoint
- `core/config.py`
  - App-level storage and CORS settings
- `db/`
  - SQLite app DB setup and migrations
- `storage/`
  - Data path helpers

### `src/open_deep_research/vendor/`

Vendored runtime components used by AgentX itself:

- `deepdoc_runtime/`
  - AgentX-adapted DeepDoc parser, vision code, and model assets.
  - This is a local runtime dependency, not an import from an external checkout.
  - Keep attribution and update policy aligned with `docs/agentx_deepdoc_vendor_policy.md`.

### `src/legacy/`

Preserved earlier implementations:

- `graph.py`
  - Workflow / plan-and-execute style implementation
- `multi_agent.py`
  - Older supervisor-researcher architecture
- `legacy.md`
  - Legacy implementation notes

### `tests/`

The test suite covers much more than the original upstream project. Main areas:

- DAG planning, execution, state propagation
- Retrieval broker and source constraints
- Evidence memory and compression
- Ingestion and parser quality
- Coverage, synthesis, and writer artifacts
- Red-Blue verifier paths
- RAG metrics, ablations, and acceptance tooling
- FastAPI app health/bootstrap tests
- `tests/drb_mini_eval/`
  - Controlled DRB mini-eval harness and metric-gate scripts

## Important Artifacts

The runtime writes many artifacts under `data/`. These are generated outputs, not source-of-truth project logic. The most important ones for debugging are:

- `data/traces/`
  - DAG plans, execution traces, writer traces, manifests, and coverage artifacts
- `data/evidence/*.db`
  - SQLite evidence databases
- `data/audits/red_blue/`
  - Red-Blue verifier outputs
- `data/drb69_test/`
  - Local acceptance and evaluation fixtures/artifacts

Current repository hygiene policy: avoid tracking full local workspaces, app databases, large run traces, or bulk eval outputs. Keep only small fixtures and intentionally curated benchmark inputs in Git.

## Development Commands

- Install dependencies:
  - `uv sync`
- Run LangGraph locally:
  - `uvx --refresh --from "langgraph-cli[inmem]" --with-editable . --python 3.11 langgraph dev --allow-blocking`
- Run the FastAPI backend:
  - `uv run uvicorn open_deep_research_app.main:app --reload`
- Run the workspace app stack for frontend verification:
  - `./scripts/dev_workspace_app.sh`
- One-shot local demo launcher:
  - `./scripts/start-all.sh`
- Run focused quality checks used by acceptance docs:
  - `./scripts/check_quality.sh`
- Run the full pytest suite manually:
  - `uv run pytest`
- Lint:
  - `uv run ruff check src tests scripts`
- Type checking:
  - `uv run mypy src`

## Current Project Status

The current branch status is documented in `docs/acceptance/README.md` and related acceptance records.

The most accurate high-level summary today is:

- Architecture and local runtime chain are implemented
- Acceptance artifacts and controlled evaluation tooling exist
- This branch has local completion and official scoring records
- The documented metric gate status is still `LOCAL-COMPLETE / OFFICIAL-SCORED / METRIC-GATE-FAILED`
- Document ingestion, source lifecycle, frontend workspace flows, and retrieval text handling have been expanded beyond the original upstream example; check the newer docs under `docs/` before trusting older phase notes

If README text and code disagree, trust the code and the newer AgentX docs in `docs/`.
