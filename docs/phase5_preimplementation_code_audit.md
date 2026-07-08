# Phase 5 Pre-Implementation Code Audit Report

**Date**: 2026-06-26
**Auditor**: Automated codebase analysis
**Scope**: All files under `src/open_deep_research/` and `src/open_deep_research_app/`
**Method**: Read-only search and static analysis — zero code modifications

---

## 1. Scope & Method

This audit examines the entire codebase to determine readiness for Phase 5 implementation: connecting AgentX (the LangGraph deep-research engine) to the Phase 4 Research Control plane (ResearchInputSnapshot, Workspace, Conversation, Settings).

### Code audited
- `src/open_deep_research/deep_researcher.py` (4018 lines) — LangGraph graph + final report
- `src/open_deep_research/engine/research_engine.py` (984 lines) — AgentXResearchEngine
- `src/open_deep_research/state.py` (171 lines) — AgentState, SupervisorState, ResearcherState
- `src/open_deep_research/configuration.py` (2488 lines) — ~200 config flags, profile expansion
- `src/open_deep_research/coverage/` — schemas, validator, planner, checker
- `src/open_deep_research/dag/` — task_schema, builder, async_executor, planner, result_aggregator
- `src/open_deep_research/evidence/evidence_store.py` (1400 lines) — SQLite evidence store
- `src/open_deep_research_app/research_control/` — snapshot domain, compiler, adapter, routes
- `src/open_deep_research_app/workspace/` — settings, conversation, evidence store factory
- `src/open_deep_research_app/qa/` — retrieval adapter
- `src/open_deep_research_app/db/migrations.py` (605 lines) — 5 migrations including revision 2 (workspace + settings) and revision 5 (snapshots)
- `tests/` — two xfail tests
- `langgraph.json`

### Not audited (Phase 5 impact negligible)
- `src/legacy/` — preserved legacy implementations
- `docs/` — architecture notes
- `scripts/` — evaluation scripts
- `configs/` — source policy YAML presets

---

## 2. Current Architecture Summary

### 2.1 LangGraph Graph (the "AgentX" runtime)

The graph is compiled at `deep_researcher.py:4008` as `deep_researcher`:

```
START → clarify_with_user → write_research_brief → research_supervisor → final_report_generation → END
```

**clarify_with_user** (`deep_researcher.py:1675`): Optionally asks the user clarifying questions. If `allow_clarification=False`, skips directly to `write_research_brief`.

**write_research_brief** (call chain via `ResearchQuestion` model, `state.py:43`): Produces `state.research_brief: str | None`. This is the **sole research input** to the downstream system today.

**research_supervisor**: This is a compiled subgraph (`supervisor_subgraph`, `deep_researcher.py:1997`) containing two nodes: `supervisor` (LLM-based dispatch) and `supervisor_tools` (tool execution). The critical branch point is at `deep_researcher.py:1871`:

```python
if configurable.enable_dag_research_planning:
    dag_result = await run_dag_research_supervisor(state, config)
    if dag_result is not None:
        return Command(goto=END, update=dag_result)
```

When DAG is disabled, the supervisor routes to `researcher`/`researcher_tools` for baseline loop.

**final_report_generation** (`deep_researcher.py:3327`): Reads `state.get("notes", [])` at line 3341. If DAG was used, notes contain `[DAG_AGGREGATED_CONTEXT_BEGIN]` marker. Produces `state.final_report`.

### 2.2 AgentXResearchEngine (DAG path)

Instantiated at `deep_researcher.py:1665` inside `run_dag_research_supervisor()`:

```python
engine = AgentXResearchEngine(
    state=state,
    config=config,
    task_runner=_run_dag_research_task,
    coverage_planner=generate_coverage_plan,
    dag_planner=generate_dag_plan,
)
```

**run() method** (`engine/research_engine.py:130`):
1. `_plan_coverage()` (line 260): Calls LLM-based coverage planner, reads `self.state.get("research_brief")` at line 265
2. `_plan_dag()` (line 273): Calls LLM-based DAG planner, reads `self.state.get("research_brief")` at line 275, calls `attach_coverage_to_dag_plan()` at line 282
3. `_execute_dag()` (line 286): Creates DAGBuilder + AsyncDAGExecutor, runs tasks
4. Dynamic repair (optional, lines 139-158)
5. `_build_coverage_controlled_artifacts()` (line 313): Evidence pack, coverage trace, synthesis, writer inputs
6. Fallback tasks (optional, lines 166-186)
7. `_build_dag_context_note()` (line 188)
8. `_build_result()` (line 911): Returns dict with 30+ fields

The engine's constructor at `engine/research_engine.py:109` receives:
- `state: SupervisorState` — the LangGraph state dict
- `config: RunnableConfig` — LangGraph config with `configurable` dict
- `task_runner: ResearchTaskRunner` — the DAG task execution function
- `coverage_planner` / `dag_planner` — LLM-based callables

### 2.3 Phase 4 Research Control Plane (FastAPI app)

FastAPI app at `src/open_deep_research_app/main.py:67`. Five migration revisions (revision 1-5):

| Revision | Tables |
|----------|--------|
| 1 | `app_metadata` |
| 2 | `workspaces`, `workspace_settings_versions` |
| 3 | `source_assets`, `workspace_sources`, `ingestion_jobs`, `ingestion_events`, `conversations`, `messages`, `conversation_attachments` |
| 4 | `qa_runs`, `message_citations` |
| 5 | `research_plans`, `research_plan_versions`, `coverage_plans`, `coverage_plan_versions`, `coverage_items`, `research_input_snapshots` |

**Key observation**: There is NO `research_runs` table. Phase 5 must create one.

### 2.4 What does NOT exist today

1. **No ResearchRun entity, table, or model.** No way to record that a run happened.
2. **No snapshot-to-AgentX injection.** `ResearchInputSnapshot` is compiled by the FastAPI app but never fed into AgentX.
3. **No workspace isolation in AgentX.** AgentX uses a single global `evidence_store_path` (`data/evidence/evidence.db`) and `dag_trace_dir` (`data/traces`).
4. **No back-link from run to conversation.** Conversation has `run_id` and `report_id` columns (nullable), but no code populates them.
5. **No settings-to-AgentX config mapping.** Workspace settings live in `workspace_settings_versions` but nothing translates them into AgentX `Configuration` fields.

---

## 3. Key Interfaces (what Phase 5 must touch)

### 3.1 Input interface: How AgentX receives its mission

Today AgentX reads exactly one input:
- `state.get("research_brief")` — read at `engine/research_engine.py:265` and `engine/research_engine.py:275`

Phase 4 already produces a richer input:
- `ResearchInputSnapshot.research_brief_override` (compiled from `ResearchPlanVersion.content`)
- `ResearchInputSnapshot.coverage_plan_override` (Core CoveragePlan, compiled by adapter)
- `ResearchInputSnapshot.source_scope` (frozen workspace source scope)
- `ResearchInputSnapshot.coverage_dependency_order`
- `ResearchInputSnapshot.settings_version_id` (refers to workspace settings)

**Phase 5 must inject these into the `state` dict before AgentX runs.**

### 3.2 Output interface: What AgentX produces

`_build_result()` at `engine/research_engine.py:911` returns a dict with these fields consumed downstream:

| Field | Consumer | Location |
|-------|----------|----------|
| `notes` | `final_report_generation` | `deep_researcher.py:3341` |
| `dag_plan` | `final_report_generation` | `deep_researcher.py:3382` |
| `dag_task_outputs` | Assertion check | `deep_researcher.py:3383` |
| `dag_execution_summary` | Assertion check | `deep_researcher.py:3384` |
| `dag_final_context` | Assertion check | `deep_researcher.py:3385` |
| `coverage_plan` | Trace/export | `deep_researcher.py:3363` |
| `coverage_trace` | Trace/export | `deep_researcher.py:3363` |
| `coverage_evidence_pack` | Trace/export | `deep_researcher.py:3364` |
| `evidence_rows` | RAG metrics | `deep_researcher.py:3779` |
| `final_report` | User-facing output | `deep_researcher.py:3844` |

**Phase 5 must capture these outputs and persist them as a ResearchRun record.**

### 3.3 EvidenceStore interface

`EvidenceStore` is instantiated from a path at `evidence/evidence_store.py:23`. The `add_evidence` signature is at line 1118:

```python
def add_evidence(
    self, *,
    task_id: str, query: str, source_url: str, title: str,
    chunk_text: str, summary: str,
    search_provider: str,       # <-- CURRENT (was search_provider_chain)
    retrieval_status: str,
    evidence_quality: str, evidence_quality_reason: str | None,
    is_external_source: bool,
    selected_stage: str = "raw",
    selected_for_writer: bool = False,
    relevance_score: float | None = None,
    mmr_score: float | None = None,
    embedding_path: str | None,
    score: float,
    metadata: dict[str, Any] | None = None,
) -> int:
```

**The old `search_provider_chain` parameter was removed.** The current parameter is `search_provider: str` (line 1127). This is the root cause of the two xfail tests (see Section 14).

The workspace app already wraps this via `WorkspaceEvidenceStoreFactory` (`workspace/infrastructure/evidence_store_factory.py:26`), which creates per-workspace evidence stores at `workspace_id`-scoped paths. The factory's `open()` method at line 43 simply constructs `EvidenceStore(str(path))`.

### 3.4 Configuration interface

AgentX `Configuration` (`configuration.py`) has ~200 fields. Key ones for Phase 5:

| Field | Default | Usage |
|-------|---------|-------|
| `evidence_store_path` | `data/evidence/evidence.db` | Where evidence is persisted |
| `dag_trace_dir` | `data/traces` | Where DAG traces are written |
| `rag_profile` | None | Profile expansion (baseline/dag_snippet/dag_fulltext/...) |
| `enable_dag_research_planning` | False | Toggles DAG vs baseline path |
| `enable_coverage_planner` | False | Whether to generate coverage plan |
| `save_results` | False | Whether to save report artifacts |

Phase 4 workspace settings (`workspace/domain/settings.py`) have these analogous fields:
- `WorkspaceResearchDefaults.research_profile` → maps to `rag_profile`
- `WorkspaceResearchDefaults.verifier_mode` → maps to `red_blue_mode`
- `WorkspaceQaPolicy.retrieval_profile` → maps to AgentX retrieval settings
- No 1:1 mapping for chunking/ingestion — settings are source-level

---

## 4. Snapshot → AgentX Call Chain (exact file:line references)

This section maps the complete call chain from Phase 4's compiled snapshot through to AgentX report generation, identifying every injection point.

### 4.1 Phase 4: Compile the snapshot

```
API: POST /api/research-plans/{plan_id}/versions/{version_id}/compile
  → routes.py (ResearchInputCompiler.compile)
    → research_input_compiler.py:165 compile()
      → research_input_compiler.py:310 render_research_brief(plan)
      → research_input_compiler.py:312 self._adapter.compile(coverage)
        → agentx_coverage_adapter.py:52 compile() — produces CoreCoveragePlan + coverage_id_map
      → research_input_compiler.py:326 coverage_plan_override = core_plan.model_dump(mode="json")
      → research_input_compiler.py:328 coverage_plan_override["coverage_id_map"] = coverage_id_map
      → research_input_compiler.py:361 ResearchInputSnapshot(...) — deterministic, no LLM
      → research_input_compiler.py:382 snapshot_repo.create(snapshot)
```

At this point, `snapshot` contains:
- `snapshot.research_brief_override: str` — the rendered research brief
- `snapshot.coverage_plan_override: dict` — the CoreCoveragePlan dict with `coverage_id_map`
- `snapshot.source_scope: SourceScopeSnapshot` — frozen workspace source scope
- `snapshot.settings_version_id: str` — reference to workspace settings
- `snapshot.coverage_dependency_order: list[str]`

### 4.2 Phase 5 (to be built): Inject snapshot into AgentX

The injection must happen before AgentX reads `state["research_brief"]`. There are two viable injection points:

**Injection Point A: Before LangGraph graph invocation**
- The caller (FastAPI endpoint / CLI) builds the `AgentState` dict and passes it to `deep_researcher.invoke(state, config)`
- Set `state["research_brief"]` = `snapshot.research_brief_override`
- Set `state["coverage_plan"]` = `snapshot.coverage_plan_override`
- Set `state["snapshot_id"]` = `snapshot.snapshot_id`

**Injection Point B: In a new graph node inserted before `clarify_with_user`**
- Add node `load_snapshot_input` that reads state, loads snapshot from DB, hydrates state
- Change `START → load_snapshot_input → clarify_with_user`

**Injection Point C (Cowboy approach): Modify `AgentXResearchEngine.__init__`**
- Pass snapshot data to engine constructor, override state fields before `run()`

**Recommendation**: Injection Point A is the cleanest. The FastAPI endpoint that triggers the run loads the snapshot, builds the state dict, sets `research_brief` and `coverage_plan`, and invokes the graph.

### 4.3 AgentX reads the injected data

1. `clarify_with_user` (`deep_researcher.py:1675`): Can be skipped when snapshot mode is active (research brief is already validated).

2. `write_research_brief` (LLM-based): **MUST be skipped in snapshot mode** — the brief is already compiled from the Research Plan version.

3. `research_supervisor` → `supervisor_tools` (`deep_researcher.py:1871`):
   - If DAG enabled: calls `run_dag_research_supervisor()` at line 1872
   - `run_dag_research_supervisor()` creates `AgentXResearchEngine` at line 1665
   - Engine reads `self.state.get("research_brief")` at lines 265/275

4. Inside `AgentXResearchEngine.run()`:
   - `_plan_coverage()` at line 260: **MUST be replaced** — use `snapshot.coverage_plan_override` if present
   - `_plan_dag()` at line 273: Still LLM-based, but coverage input comes from injected plan
   - `_execute_dag()` at line 286: Runs as normal, but source scope is constrained by snapshot

5. `final_report_generation` at line 3327: Runs as normal, reads `state.get("notes")`.

### 4.4 Coverage adapter mapping (already built in Phase 4)

`AgentXCoverageAdapter.compile()` at `agentx_coverage_adapter.py:52`:
- Maps `CoveragePriority.required/high/medium/optional` → `CoreCoveragePriority.high/high/medium/low` (line 24-28)
- Maps `CoverageCategory` → `expected_evidence_type` (line 31-44)
  - e.g., `background` → `factual_summary`, `performance` → `quantitative_evidence`
- Assigns `coverage_id` as `COV_{index+1:03d}` (line 47-48), stores mapping in `coverage_id_map`
- The `coverage_id_map` (product_key → COV_###) is embedded in `coverage_plan_override` at line 328 of the compiler

---

## 5. Node Decision Table (Snapshot Mode)

When Phase 5 runs with a pre-compiled snapshot, several LangGraph nodes should be adapted or skipped:

| Node | File:Line | Normal Behavior | Snapshot Mode Behavior | Action |
|------|-----------|-----------------|------------------------|--------|
| `clarify_with_user` | `deep_researcher.py:1675` | LLM asks clarifying questions | Skip entirely (brief already validated) | Add early return: `if state.get("snapshot_id") → goto write_research_brief` |
| `write_research_brief` | LLM node | Generates research_brief from messages | Skip entirely (brief from snapshot) | Add `write_research_brief_from_snapshot` that sets `research_brief = snapshot.research_brief_override` |
| `research_supervisor` | `deep_researcher.py:4009` | Dispatches researcher or DAG | DAG path with injected coverage | Modify entry: if snapshot, skip supervisor LLM dispatch, directly enter DAG |
| `supervisor` (subgraph) | `deep_researcher.py:1990` | LLM dispatches tasks | Skip when DAG+snapshot | Already handled by `enable_dag_research_planning` branch at line 1871 |
| `supervisor_tools` (subgraph) | `deep_researcher.py:1854` | Executes tool calls | DAG path already exits early | No change needed |
| `final_report_generation` | `deep_researcher.py:3327` | Generates final report | Runs normally | No change needed (reads same state fields) |
| `_plan_coverage` (in engine) | `research_engine.py:260` | LLM generates coverage plan | **Inject from snapshot** | If `state.get("coverage_plan")` is already set and valid, skip LLM call |
| `_plan_dag` (in engine) | `research_engine.py:273` | LLM generates DAG plan | Runs with injected coverage | No change needed (reads coverage_plan from state) |

### Decision matrix summary

```
snapshot_mode = state.get("snapshot_id") is not None

if snapshot_mode:
    clarify_with_user     → SKIP (go to write_research_brief)
    write_research_brief  → INJECT (no LLM, use snapshot.research_brief_override)
    research_supervisor   → ADAPT (skip LLM supervisor, directly enter DAG engine)
    _plan_coverage        → SKIP LLM (use snapshot.coverage_plan_override)
    _plan_dag             → RUN (with injected coverage)
    _execute_dag          → RUN (constrain sources from snapshot.source_scope)
    final_report_generation → RUN (unchanged)
```

---

## 6. AgentX State Fields Table

Complete inventory of `AgentState` (`state.py:65`) and `SupervisorState` (`state.py:117`):

### AgentState fields (state.py:65-115)

| # | Field | Type | Set By | Read By |
|---|-------|------|--------|---------|
| 1 | `messages` | MessagesState (inherited) | CLI/API caller | clarify, brief, final |
| 2 | `supervisor_messages` | `list[MessageLikeRepresentation]` | supervisor, supervisor_tools | supervisor |
| 3 | `research_brief` | `str \| None` | write_research_brief, or **Phase 5 injection** | engine._plan_coverage, engine._plan_dag |
| 4 | `raw_notes` | `list[str]` | researcher, DAG tasks | aggregation |
| 5 | `notes` | `list[str]` | result aggregation, _build_result | final_report_generation (line 3341) |
| 6 | `dag_enabled` | `bool \| None` | _build_result | final_report (line 3381) |
| 7 | `dag_plan` | `dict \| None` | _build_result | final_report (line 3382) |
| 8 | `dag_task_outputs` | `dict \| None` | _build_result | final_report (line 3383) |
| 9 | `dag_execution_summary` | `dict \| None` | _build_result | final_report (line 3384) |
| 10 | `dag_final_context` | `str \| None` | _build_result | final_report (line 3385) |
| 11 | `coverage_plan` | `dict \| None` | _build_result, or **Phase 5 injection** | final_report, DAG planner |
| 12 | `coverage_trace` | `dict \| None` | _build_result | final_report |
| 13 | `gap_repair_summary` | `dict \| None` | _build_result | trace |
| 14 | `synthesis_trace` | `dict \| None` | _build_result | final_report |
| 15 | `synthesis_findings` | `list[dict] \| None` | _build_result | final_report |
| 16 | `final_report_coverage_map` | `dict \| None` | _build_result | final_report |
| 17 | `coverage_evidence_pack` | `list[dict] \| None` | _build_result | final_report |
| 18 | `writer_trace` | `dict \| None` | _build_result | final_report |
| 19 | `provider_health_trace` | `list[dict] \| None` | _build_result | trace |
| 20 | `provider_error_trace` | `list[dict] \| None` | _build_result | trace |
| 21 | `fallback_trace` | `list[dict] \| None` | _build_result | trace |
| 22 | `budget_trace` | `dict \| None` | _build_result | trace |
| 23 | `evidence_canonicalization_trace` | `list[dict] \| None` | _build_result | trace |
| 24 | `contradiction_memory_trace` | `list[dict] \| None` | _build_result | trace |
| 25 | `run_manifest` | `dict \| None` | _build_result | trace |
| 26 | `retrieval_trace` | `list[dict] \| None` | _build_result | trace |
| 27 | `compression_trace` | `list[dict] \| None` | _build_result | trace |
| 28 | `evidence_summary` | `dict \| None` | _build_result | trace |
| 29 | `dynamic_dag_trace` | `dict \| None` | _build_result | trace |
| 30 | `dynamic_events` | `list[dict] \| None` | _build_result | trace |
| 31 | `dag_revision_history` | `list[dict] \| None` | _build_result | trace |
| 32 | `dynamic_task_plan` | `dict \| None` | _build_result | trace |
| 33 | `evidence_gap_notes` | `list[dict] \| None` | _build_result | trace |
| 34 | `insight_plan` | `dict \| None` | _build_result | trace |
| 35 | `insight_cards` | `list[dict] \| None` | _build_result | trace |
| 36 | `insight_card_check_trace` | `dict \| None` | _build_result | trace |
| 37 | `writer_argument_input` | `dict \| None` | _build_result | trace |
| 38 | `race_insight_preflight` | `dict \| None` | (unused? no writer found) | - |
| 39 | `writer_revision_trace` | `dict \| None` | (unused? no writer found) | - |
| 40 | `final_report_input_notes` | `list[str] \| None` | set by final_report (line 3357) | trace |
| 41 | `final_report_input_findings` | `str \| None` | set by final_report | trace |
| 42 | `final_report_used_dag_context` | `bool \| None` | set by final_report (line 3349) | trace |
| 43 | `final_report_input_source` | `str \| None` | set by final_report (line 3351-3355) | trace |
| 44 | `red_blue_audit` | `dict \| None` | verifier | final_report |
| 45 | `red_blue_audit_path` | `str \| None` | verifier | trace |
| 46 | `red_blue_before_report_path` | `str \| None` | verifier | trace |
| 47 | `red_blue_after_report_path` | `str \| None` | verifier | trace |
| 48 | `red_blue_artifact_dir` | `str \| None` | verifier | trace |
| 49 | `final_report` | `str` | final_report_generation (line 3844) | caller, save_results |

### Phase 5 additions needed

New fields to add to `AgentState` for snapshot-aware execution:

| Field | Type | Purpose |
|-------|------|---------|
| `snapshot_id` | `str \| None` | Reference to the ResearchInputSnapshot driving this run |
| `workspace_id` | `str \| None` | Workspace context for evidence store isolation |
| `run_id` | `str \| None` | Persistent run identifier (set before execution) |

---

## 7. Coverage → DAG → Evidence → Report Data Flow

Detailed trace of how data flows through the system when DAG is enabled:

### Stage 1: Coverage Planning

```
Input: state["research_brief"] (str)
  → coverage_planner (LLM-based, coverage/coverage_planner.py:80)
  → CoveragePlan (coverage/schemas.py:57)
    ├── plan_id: unique identifier
    ├── research_brief: the input brief
    ├── planning_rationale: LLM reasoning
    └── coverage_items: list[CoverageItem]
        ├── coverage_id: "COV_001", "COV_002", ...
        ├── semantic_key: product-level item key
        ├── description: what this covers
        ├── category: methodology, risk, comparison, etc.
        ├── priority: high/medium/low
        ├── expected_evidence_type: factual_summary, quantitative_evidence, etc.
        ├── required_source_families: ["scholar", "regulatory", ...]
        ├── acceptance_criteria: ["Must cite peer-reviewed sources", ...]
        └── dependencies: upstream coverage item IDs
```

**Snapshot mode**: CoveragePlan is pre-compiled by `AgentXCoverageAdapter` at `agentx_coverage_adapter.py:52`, stored in `snapshot.coverage_plan_override`, and injected into state as `state["coverage_plan"]`.

### Stage 2: DAG Planning

```
Input: state["research_brief"] + CoveragePlan
  → dag_planner (LLM-based, dag/planner.py)
  → attach_coverage_to_dag_plan() (coverage/coverage_validator.py:32)
    - Ensures every task has coverage_ids assigned
    - Propagates required_source_families from coverage to task.preferred_source_families
    - Ensures high-priority coverage items have at least one task
  → DAGPlan (dag/task_schema.py:76)
    ├── plan_id
    ├── tasks: list[DAGTaskPlan]
    │   ├── task_id: "T1", "T2", ...
    │   ├── task_type: research/analysis/synthesis/gap_repair
    │   ├── query: search query
    │   ├── dependencies: upstream task IDs
    │   ├── coverage_ids: ["COV_001", ...]
    │   └── preferred_source_families: derived from coverage
    └── fallback_tasks: optional backup tasks
```

### Stage 3: DAG Execution

```
Input: DAGPlan + CoveragePlan
  → DAGBuilder (dag/dag_builder.py) → builds runtime ResearchTask objects
  → AsyncDAGExecutor (dag/async_executor.py)
    - Runs tasks respecting dependency order
    - Each task: search → retrieve → compress → add_evidence
    - Retry/degrade on failure
  → executed_tasks: list[TaskOutput]
    ├── task_id
    ├── summary: compressed research findings
    ├── key_findings: bullet points with evidence IDs
    ├── evidence_ids: list of EvidenceStore IDs
    ├── coverage_ids: inherited from task plan
    └── metadata: retrieval trace, compression trace, latency, etc.
```

### Stage 4: Evidence Persistence

```
Each DAG task → EvidenceStore.add_evidence() (evidence/evidence_store.py:1118)
  ├── task_id: "T1"
  ├── query: search query
  ├── source_url, title, chunk_text, summary
  ├── search_provider: e.g., "tavily"
  ├── evidence_quality: "high"/"medium"/"low"
  ├── metadata: {"coverage_ids": ["COV_001"], "source_family": "scholar", ...}
  └── Returns: evidence_id (int)
```

Evidence stored in SQLite `evidence` table with columns matching the parameters above.

### Stage 5: Result Aggregation

```
Input: executed_tasks
  → aggregate_dag_results() (dag/result_aggregator.py)
  → aggregated_results dict:
    ├── notes: list of raw research notes per task
    ├── raw_notes: same
    ├── final_context: synthesized DAG context string
    ├── task_outputs: dict of {task_id: TaskOutput}
    ├── execution_summary: {total_tasks, completed, failed, ...}
    ├── evidence_rows: list of evidence dicts from DB
    ├── retrieval_trace, compression_trace, etc.
```

### Stage 6: Coverage-Controlled Artifacts

```
Input: CoveragePlan + aggregated_results
  → _build_coverage_controlled_artifacts() (research_engine.py:313)
  → coverage_evidence_pack: per-coverage-item evidence bundles
  → coverage_trace: post-execution coverage status (covered/weak/missing)
  → synthesis_findings: coverage-level synthesis
  → writer_argument_input: coverage-aware writer context
```

### Stage 7: Final Report

```
Input: state["notes"] (= dag_final_context with [DAG_AGGREGATED_CONTEXT_BEGIN] marker)
  + state["synthesis_findings"]
  + state["coverage_evidence_pack"]
  → final_report_generation() (deep_researcher.py:3327)
  → LLM writer with token budget, retry logic, claim-bound writing
  → Red-Blue verification (optional)
  → state["final_report"]: the rendered report string
```

### Phase 5 impact on data flow

The data flow is unchanged for Stages 2-7. The only changes are in Stage 1 (coverage comes from snapshot instead of LLM) and the injection of source scope constraints into DAG execution. The write path through EvidenceStore and the read path through final_report_generation remain identical.

---

## 8. EvidenceStore Audit

### 8.1 Tables (evidence/evidence_store.py:98-230)

| Table | Key Columns | Purpose |
|-------|-------------|---------|
| `evidence` | id, task_id, query, source_url, title, chunk_text, summary, search_provider, retrieval_status, evidence_quality, is_external_source, selected_for_writer, relevance_score, mmr_score, embedding_path, score, created_at, metadata (JSON) | Primary evidence records |
| `retrieval_runs` | id, task_id, query, provider, retrieval_status, fallback_used, source_count | Retrieval execution traces |
| `compression_runs` | id, task_id, query, raw_tokens, compressed_tokens, compression_ratio, raw_chunks, selected_chunks, strategy | Compression statistics |
| `documents` | document_id, canonical_url, title, domain, source_family, publisher, citation_safe, credibility_score, metadata_json | Document metadata |
| `evidence_chunks` | chunk_id, document_id, text, section_title, page_num, token_count, chunk_hash, metadata_json | Individual text chunks |
| `chunk_embeddings` | chunk_id, embedding_provider, embedding_model, embedding_dimension, vector_json | Vector embeddings |
| `retrieval_events` | event_id, source_family_requested, source_family_allowed, metadata_json | Source constraint audit log |
| `chunk_scores` | chunk_id, score_type (bm25/dense/mmr/final), score_value | Retrieval ranking scores |
| `claims` | claim_id, text, claim_type, verification_status | Extracted claims (verifier) |
| `claim_support` | claim_id, evidence_id, support_level | Claim-evidence bindings |

### 8.2 add_evidence signature (current, verified)

`evidence/evidence_store.py:1118-1139`:

```python
def add_evidence(
    self, *,
    task_id: str,
    query: str,
    source_url: str,
    title: str,
    chunk_text: str,
    summary: str,
    search_provider: str,           # <-- CURRENT parameter name
    retrieval_status: str,
    evidence_quality: str,
    evidence_quality_reason: str | None,
    is_external_source: bool,
    selected_stage: str = "raw",
    selected_for_writer: bool = False,
    relevance_score: float | None = None,
    mmr_score: float | None = None,
    embedding_path: str | None,
    score: float,
    metadata: dict[str, Any] | None = None,
) -> int:
```

**Critical**: The old parameter `search_provider_chain: list[str]` was replaced with `search_provider: str`. This is the confirmed cause of both xfail tests:
- `tests/test_coverage_evidence_pack.py:127` — passes `search_provider_chain=["tavily"]`
- `tests/test_red_blue_coverage_audit.py:134` — passes `search_provider_chain=["local_mock"]`

These tests will be fixed by changing `search_provider_chain=...` to `search_provider=...` (and extracting the first element for list-to-scalar conversion).

### 8.3 Workspace isolation

Per-workspace evidence stores exist via `WorkspaceEvidenceStoreFactory` (`workspace/infrastructure/evidence_store_factory.py:26`).

The factory's `open()` at line 43 returns `EvidenceStore(str(path))` where path is resolved from `WorkspacePathResolver.workspace_evidence_store_key(workspace_id)`.

**Key observation**: The path is derived from workspace_id, but there is no `workspace_id` column in AgentX's evidence table. When multiple workspaces share an evidence store (if misconfigured), there is no way to query evidence by workspace. Phase 5 must ensure each run uses the correct per-workspace evidence path.

### 8.4 Evidence metadata structure

The `metadata` JSON column in the `evidence` table stores:
- `coverage_ids: list[str]` — e.g., `["COV_001", "COV_003"]`
- `source_family: str` — e.g., `"scholar"`
- `citation_safe: bool`
- `support_status: str` — e.g., `"supported"`
- `supported_claims: list[str]`
- `chunk_id: str`
- `workspace_source_id: str` — set by `WorkspaceRetrievalAdapter`
- `parent_chunk_id: str`

This metadata is the bridge between evidence rows and coverage items.

---

## 9. Workspace Frozen Source Scope

### 9.1 Source scope in the snapshot

`SourceScopeSnapshot` (`research_control/domain/models.py:184-186`):
```python
class SourceScopeSnapshot(BaseModel):
    mode: Literal["all_ready", "explicit"]
    sources: list[SourceScopeItem]
```

`SourceScopeItem` (`research_control/domain/models.py:177-181`):
```python
class SourceScopeItem(BaseModel):
    workspace_source_id: str
    document_id: str
    source_type: str
    source_title: str | None = None
```

### 9.2 How source scope is used in QA (existing pattern)

`WorkspaceRetrievalAdapter.retrieve()` (`qa/infrastructure/workspace_retrieval_adapter.py:60`):
1. At line 75-93: Builds `active_sources` dict from workspace sources with `business_status == "active"` and `ingestion_status == "ready"`
2. Converts source_scope workspace_source_ids to `scoped_document_ids`
3. At lines 136-165: Filters retrieval results to only include documents in `scoped_document_ids` and `active_document_ids`
4. Enforces `citation_safe` checks

### 9.3 How source scope must flow into AgentX

In Phase 5, the snapshot's `source_scope` must constrain DAG task retrieval. The path is:

```
snapshot.source_scope
  → state["source_scope"]  (new state field)
    → AgentXResearchEngine reads state["source_scope"]
      → passes to retrieval broker / task runner as source constraint
        → each DAG task's search/retrieval is restricted to workspace_source_ids in the scope
```

The retrieval broker already supports source family constraints via `preferred_source_families` and `required_source_families` on DAGTaskPlan (line 70-73). The workspace source scope adds a **document-level** constraint on top of source-family preferences.

### 9.4 Workspace source ingestion status

Not all workspace sources may be ready when the run starts. The snapshot captures the scope at compile time. Phase 5 must handle:
- **Optimistic**: Run even if some sources are still ingesting (use what's available)
- **Strict**: Fail the run if any scoped source is not `ready`
- **Default**: Recommend optimistic with a warning

---

## 10. Conversation Back-Link Capacity

### 10.1 Existing schema

`conversations` table (`migrations.py:185-199`):
```sql
CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    conversation_type TEXT NOT NULL,        -- workspace_qa, research_preparation, report_followup, coverage_followup
    title TEXT NOT NULL,
    run_id TEXT NULL,                       -- <-- ALREADY EXISTS, currently NULL
    report_id TEXT NULL,                    -- <-- ALREADY EXISTS, currently NULL
    parent_conversation_id TEXT NULL,
    forked_from_message_id TEXT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id)
)
```

### 10.2 Current state

`ConversationService.create_conversation()` (`conversation_service.py:66`) always creates conversations with `run_id=None` and `report_id=None` (lines 89-90). No code path currently populates these fields.

### 10.3 Phase 5 back-link design

When a research run completes, Phase 5 must:

1. **Before run**: Create or identify a `RESEARCH_PREPARATION` conversation (if not already created during plan/coverage workflow)
2. **During run creation**: Insert a `ResearchRun` record with `conversation_id`
3. **After run**: Update the conversation's `run_id` and `report_id`:
   ```python
   conversation_repo.update_fields(conversation_id, {
       "run_id": run_id,
       "report_id": report_id,
   })
   ```

The `ConversationType` enum (`workspace/domain/enums.py:15`) already includes `RESEARCH_PREPARATION` — intended for this purpose. `REPORT_FOLLOWUP` and `COVERAGE_FOLLOWUP` are available for post-run Q&A conversations.

### 10.4 Conversation → Run → Report chain

```
Conversation (conversation_type="research_preparation")
  ├── Message: USER: "I need a report on..."
  ├── Message: ASSISTANT: "Let me plan this research..."
  └── run_id → ResearchRun
       ├── snapshot_id → ResearchInputSnapshot
       ├── report_id → final_report (string + file)
       ├── evidence_store_path
       └── ... (run metadata)
```

The `qa_runs` table (revision 4, `migrations.py:263`) already links `conversation_id → user_message_id → assistant_message_id`. This is the QA path, not the research run path, but the pattern shows how run data bridges conversations and results.

---

## 11. Settings Loading

### 11.1 Workspace settings schema

`workspace_settings_versions` table (`migrations.py:67-81`) stores:
- `general_json` → `WorkspaceGeneralSettings` (default_language)
- `ingestion_policy_json` → `WorkspaceIngestionPolicy` (parser, chunker, embedding profiles)
- `qa_policy_json` → `WorkspaceQaPolicy` (mode, model, retrieval settings)
- `retrieval_policy_json` → `WorkspaceRetrievalPolicy` (top_k, rerank)
- `research_defaults_json` → `WorkspaceResearchDefaults` (research_profile, verifier_mode)
- `model_profile_id` → nullable reference
- `storage_policy_json` → `WorkspaceStoragePolicy`

### 11.2 Mapping workspace settings → AgentX Configuration

| Workspace Settings Field | AgentX Config Field | Mapping |
|--------------------------|---------------------|---------|
| `research_defaults.research_profile` | `rag_profile` | String: `"dag_fulltext_claim_bound"` → `rag_profile="dag_fulltext_claim_bound"` |
| `research_defaults.verifier_mode` | `red_blue_mode` | String: `"lite"/"standard"` |
| `qa_policy.retrieval_profile` | `retrieval_ranking_profile` | String: `"hybrid_rrf"` → config |
| `qa_policy.rerank_enabled` | `enable_llm_reranker` | Bool |
| `qa_policy.rerank_top_k` | `llm_reranker_top_n` | Int |
| `ingestion_policy.parser_profile` | Not mapped | Ingestion settings are per-source, not per-run |
| `ingestion_policy.chunker_profile` | Not mapped | Same |
| `ingestion_policy.embedding_profile` | `embedding_provider` | Profile name → provider |
| `general.default_language` | Not directly mapped | Writer language can be derived |

### 11.3 Settings loading flow

Phase 5 must:

1. Load snapshot to get `settings_version_id`
2. Query `workspace_settings_versions` by `settings_version_id`
3. Parse the JSON columns into `WorkspaceSettingsPayload` (already built in `workspace/domain/settings.py:53`)
4. Apply `RAG_PROFILE_OVERRIDES` expansion (as `Configuration` already does at `configuration.py:35`)
5. Overlay snapped settings on top of profile defaults
6. Build the `AgentX Configuration` object

The snapshot captures which settings version was active at compile time. Settings may change after compilation but before execution. Phase 5 should honor the snapped settings (not live settings) to maintain deterministic traceability.

---

## 12. Data Persistence Boundary

### 12.1 What AgentX persists today

| Artifact | Storage | Path | Controlled By |
|----------|---------|------|---------------|
| Evidence rows | SQLite `evidence.db` | `evidence_store_path` | AgentX |
| DAG plans | JSON file | `dag_trace_dir/plan.json` | AgentX |
| Coverage plan | JSON file | `dag_trace_dir/coverage_plan.json` | AgentX |
| Execution traces | JSON files | `dag_trace_dir/` | AgentX |
| Writer traces | JSON file | `dag_trace_dir/writer_trace.json` | AgentX |
| Run manifest | JSON file | `dag_trace_dir/run_manifest.json` | AgentX |
| RAG metrics | JSON file | `dag_trace_dir/rag_metrics.json` | AgentX |
| Final report | JSON + Markdown | `data/reports/` | AgentX (if `save_results=True`) |

### 12.2 What the FastAPI app persists today

| Artifact | Storage | Path |
|----------|---------|------|
| Workspaces | SQLite `app.db` | App DB |
| Settings versions | SQLite `app.db` | App DB |
| Conversations + Messages | SQLite `app.db` | App DB |
| Research Plans + Versions | SQLite `app.db` | App DB |
| Coverage Plans + Items | SQLite `app.db` | App DB |
| Input Snapshots | SQLite `app.db` | App DB |
| QA Runs | SQLite `app.db` | App DB |
| Workspace evidence | SQLite (per workspace) | `workspace_root/evidence/evidence.db` |

### 12.3 The gap: ResearchRun

**There is no `research_runs` table.** Phase 5 must create it (revision 6). The minimum schema:

```sql
CREATE TABLE research_runs (
    run_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    conversation_id TEXT,
    snapshot_id TEXT NOT NULL,
    status TEXT NOT NULL,           -- pending, running, completed, failed
    research_profile TEXT NOT NULL,
    evidence_store_path TEXT NOT NULL,
    trace_dir TEXT NOT NULL,
    final_report TEXT,              -- full report text
    report_format TEXT,             -- markdown, etc.
    error_code TEXT,
    error_message TEXT,
    metrics_json TEXT,              -- token usage, latency, etc.
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    FOREIGN KEY (workspace_id) REFERENCES workspaces(workspace_id),
    FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id),
    FOREIGN KEY (snapshot_id) REFERENCES research_input_snapshots(snapshot_id)
);
```

### 12.4 Two separate persistence layers

```
FastAPI App DB (app.db)
  ├── workspaces
  ├── workspace_settings_versions
  ├── conversations
  ├── messages
  ├── research_plans / versions
  ├── coverage_plans / versions / items
  ├── research_input_snapshots
  ├── [research_runs]  ← Phase 5 addition
  └── qa_runs

AgentX Evidence DB (per workspace)
  ├── evidence
  ├── retrieval_runs
  ├── compression_runs
  ├── documents
  ├── evidence_chunks
  ├── chunk_embeddings
  └── ... (scoring, claims)

AgentX Trace Dir (per run)
  ├── plan.json
  ├── coverage_plan.json
  ├── coverage_trace.json
  ├── coverage_evidence_pack.json
  ├── writer_trace.json
  ├── run_manifest.json
  ├── rag_metrics.json
  └── red_blue_audit/
```

**Phase 5 must coordinate these three storage domains** through a single `run_id`.

---

## 13. Minimum Phase 5 MVP

### 13.1 What MUST be built (blocking)

1. **`research_runs` table** — Revision 6 migration
2. **ResearchRun domain model** — Pydantic model in `research_control/domain/models.py`
3. **ResearchRunRepository** — CRUD operations in `research_control/infrastructure/repositories.py`
4. **Snapshot injection into AgentX state** — Before graph invocation, load snapshot, set `state["research_brief"]`, `state["coverage_plan"]`, and `state["snapshot_id"]`
5. **write_research_brief bypass** — In `deep_researcher.py`, if `snapshot_id` present, skip LLM-based brief generation
6. **_plan_coverage bypass** — In `engine/research_engine.py:260`, if `state["coverage_plan"]` is already set and valid, return it instead of calling LLM
7. **Source scope propagation** — Thread `snapshot.source_scope` into DAG task execution as document-level filter
8. **Settings → AgentX Config mapping** — Load snapped workspace settings, apply overrides, build Configuration
9. **Run orchestration endpoint** — New FastAPI endpoint: `POST /api/workspaces/{wid}/runs` that compiles snapshot, builds state, invokes AgentX, persists run
10. **Conversation back-link** — Update `conversations.run_id` and `conversations.report_id` after run completes
11. **Fix 2 xfail tests** — Change `search_provider_chain=...` to `search_provider=...`

### 13.2 What SHOULD be built (important)

12. **Ingestion status check** — Before run, verify all scoped sources have `ingestion_status == "ready"`
13. **Run status transitions** — `pending → running → completed/failed` with timestamps
14. **Error handling** — Catch AgentX exceptions, capture in ResearchRun.error_code/error_message
15. **Token/latency metrics** — Extract from AgentX traces and store in `metrics_json`

### 13.3 What COULD be deferred (nice-to-have)

16. **Dry-run / validation mode** — Run coverage check without full DAG execution
17. **Run cancellation** — Graceful abort of long-running DAG execution
18. **Run comparison** — Diff two runs of the same snapshot with different settings
19. **Streaming report delivery** — Push report progress to conversation messages
20. **Post-run coverage followup** — Create `COVERAGE_FOLLOWUP` conversation for uncovered items

### 13.4 Implementation order recommendation

```
Phase 5a (Database + Domain):
  1. research_runs migration (revision 6)
  2. ResearchRun model + repository
  3. Fix 2 xfail tests

Phase 5b (Injection + Bypass):
  4. Snapshot → AgentX state injection
  5. write_research_brief bypass
  6. _plan_coverage bypass
  7. Settings → AgentX config builder

Phase 5c (Execution + Persistence):
  8. Source scope propagation
  9. Run orchestration endpoint
  10. Conversation back-link update
  11. End-to-end test
```

---

## 14. Must-Modify File List

Files that Phase 5 MUST touch (new or modified):

### New files

| File | Purpose |
|------|---------|
| `src/open_deep_research_app/db/migrations.py` | Add revision 6 for `research_runs` table |
| `src/open_deep_research_app/research_control/domain/models.py` | Add `ResearchRun` pydantic model |
| `src/open_deep_research_app/research_control/infrastructure/repositories.py` | Add `ResearchRunRepository` |
| `src/open_deep_research_app/research_control/application/run_service.py` | (new) Orchestrator: load snapshot, build state, invoke AgentX, persist |
| `src/open_deep_research_app/research_control/api/routes.py` | Add run endpoints |

### Modified files (core engine)

| File | Line(s) | Change |
|------|---------|--------|
| `src/open_deep_research/deep_researcher.py` | 1675-1693 | `clarify_with_user`: skip if `snapshot_id` in state |
| `src/open_deep_research/deep_researcher.py` | (write_research_brief node) | Add `write_research_brief_from_snapshot` or guard at entry |
| `src/open_deep_research/deep_researcher.py` | 1871-1874 | `supervisor_tools`: if snapshot mode, inject state before engine creation |
| `src/open_deep_research/engine/research_engine.py` | 109-128 | Constructor: accept optional pre-built coverage plan |
| `src/open_deep_research/engine/research_engine.py` | 260-271 | `_plan_coverage`: bypass LLM if coverage_plan already in state |
| `src/open_deep_research/engine/research_engine.py` | 911-984 | `_build_result`: add `snapshot_id` to result dict |
| `src/open_deep_research/state.py` | 65-115 | `AgentState`: add `snapshot_id`, `workspace_id`, `run_id` fields |

### Modified files (app layer)

| File | Line(s) | Change |
|------|---------|--------|
| `src/open_deep_research_app/workspace/application/conversation_service.py` | 66-96 | Update `run_id` and `report_id` after run completion (new method) |
| `src/open_deep_research_app/research_control/api/schemas.py` | - | Add `CreateRunRequest`, `RunResponse` schemas |

### Modified files (tests to fix)

| File | Line(s) | Change |
|------|---------|--------|
| `tests/test_coverage_evidence_pack.py` | 127-158 | Change `search_provider_chain=...` to `search_provider=...` |
| `tests/test_red_blue_coverage_audit.py` | 134-158 | Change `search_provider_chain=...` to `search_provider=...` |

### Files to inspect (no changes needed, but verify assumptions)

| File | Reason |
|------|--------|
| `src/open_deep_research/dag/async_executor.py` | Confirm it passes source constraints through to tasks |
| `src/open_deep_research/retrieval/chunk_retriever.py` | Confirm it can accept document_id filtering |
| `src/open_deep_research_app/qa/infrastructure/workspace_retrieval_adapter.py` | Reference implementation of source-scoped retrieval |
| `src/open_deep_research_app/workspace/infrastructure/evidence_store_factory.py` | Confirm per-workspace evidence path resolution |
| `src/open_deep_research_app/workspace/infrastructure/path_resolver.py` | Understand workspace path hierarchy |

---

## 15. Open Questions

These questions must be answered before Phase 5 implementation begins:

### Q1: Should the snapshot's coverage plan entirely replace LLM coverage planning, or should it be a "seed" that the LLM can extend?

**Current code**: `_plan_coverage()` at `research_engine.py:260` is an LLM-based generator. If coverage is injected from snapshot, should the engine:
- **(A) Strict**: Use only the injected coverage items, never call LLM
- **(B) Augment**: Use injected coverage as a base, let LLM add missing items
- **(C) Merge**: Use injected coverage but allow DAG planner to add coverage for fallback tasks

**Recommendation**: Start with **(A) Strict** for MVP. Augment in Phase 5+.

### Q2: How should source scope interact with external search?

The snapshot's `source_scope` captures workspace-local sources. But DAG tasks may benefit from external search (Tavily, scholarly, etc.). Should:
- **(A) Isolated**: Only search within workspace sources — no external search
- **(B) Augmented**: Search both workspace sources and external, but flag external sources differently
- **(C) Hybrid**: Prefer workspace sources, fall back to external if insufficient coverage

The `SourcePolicy` model (`research_control/domain/models.py:53`) already has `allow_external_search: bool = True`.

### Q3: Should the run be synchronous or asynchronous?

AgentX is async (`engine.run()` is `async def`). The FastAPI endpoint could:
- **(A) Synchronous**: Block until AgentX completes (user waits)
- **(B) Async with polling**: Return `run_id` immediately, user polls for status
- **(C) Async with webhook**: Return `run_id`, notify when done

**Recommendation**: **(A)** for MVP (simplest), **(B)** for production.

### Q4: What happens to baseline (non-DAG) runs in snapshot mode?

When `enable_dag_research_planning=False` and a snapshot is present:
- The supervisor dispatches to `researcher`/`researcher_tools` subgraph
- The snapshot's coverage plan would need to be converted to supervisor tool calls
- Or: force DAG path when snapshot is present

**Recommendation**: Force DAG path for snapshot mode. Baseline path makes no sense with pre-compiled coverage.

### Q5: Evidence store path isolation — database file or directory?

Current path resolution at `evidence_store_factory.py:84` returns a single `.db` file path. For multi-run isolation within the same workspace:
- **(A) Shared**: All runs in a workspace share `evidence.db` (rows are scoped by `task_id`)
- **(B) Per-run**: Each run gets its own evidence DB file (e.g., `evidence_{run_id}.db`)

Evidence rows are already scoped by `task_id`, and tasks are unique per run. So **(A) Shared** is safe for deduplication and cross-run retrieval. But **(B) Per-run** ensures complete isolation and easier cleanup.

**Recommendation**: **(A) Shared** for MVP (simpler). Evidence is scoped by task_id already.

### Q6: Should canceling a DAG run rollback evidence?

If a user aborts mid-run, some evidence rows may already be written. Should Phase 5:
- **(A) Leave**: Keep partial evidence (useful for debugging)
- **(B) Rollback**: Delete all evidence rows for that run's task_ids
- **(C) Mark**: Set a `run_id` column on evidence, mark rows as `run_status="cancelled"`

**Recommendation**: **(A) Leave** for MVP. Add `run_id` to evidence table in Phase 5+.

### Q7: How to handle conversation → report back-link when `save_results=False`?

When `save_results=False`, AgentX skips saving the report to disk. But the conversation still needs a `report_id` reference. Should:
- **(A) Always save**: Force `save_results=True` for snapshot-mode runs
- **(B) Inline text**: Store the report text directly in `research_runs.final_report` column
- **(C) Separate path**: Always write the report to a workspace-scoped path regardless of `save_results`

**Recommendation**: **(B) Inline text** — store in DB column. The report is text, not binary.

---

## 16. Final Judgment

### Verdict: **READY_WITH_BLOCKERS**

The codebase is architecturally ready for Phase 5 implementation. The Phase 4 Research Control plane has all the pieces needed (ResearchInputSnapshot, CoveragePlan adapter, Conversation, Settings). The AgentX engine has clean injection points at `state["research_brief"]` and `state["coverage_plan"]`. The data flow from coverage through DAG to evidence to report is well-understood and well-isolated.

### Blockers (must resolve before starting)

1. **No `research_runs` table** — Must be designed and migrated (Section 12.3)
2. **Two xfail tests** — Must be fixed before CI passes (Section 14)
3. **Open Question Q4** — Baseline path behavior with snapshot must be decided (force DAG? convert to tool calls?)

### Non-blockers (can resolve during implementation)

4. **Open Questions Q1-Q3, Q5-Q7** — Design decisions that affect implementation details but not architecture
5. **Settings → AgentX mapping** — Straightforward field translation, no architectural obstacles
6. **Source scope propagation** — Pattern already exists in `WorkspaceRetrievalAdapter`, just needs threading into DAG execution

### Risk assessment

| Risk | Severity | Mitigation |
|------|----------|------------|
| Coverage plan format mismatch between adapter output and engine expectation | Medium | Adapter produces `CoreCoveragePlan` which is the engine's native format — tested in Phase 4 |
| Null `research_brief` in snapshot | Low | Compiler enforces plan with at least `research_question` and `objective` — always non-empty |
| Workspace settings version deleted between compile and run | Medium | Cache settings in snapshot's `settings_version_id` and fail if not found (already handled by compiler at `research_input_compiler.py:228-235`) |
| Evidence DB contention between concurrent runs | Low | SQLite with WAL handles concurrent reads; single writer per workspace is acceptable for MVP |
| DAG executor timeout during long research | Low | Already configurable via `dag_global_timeout`; run status can reflect timeout as "failed" |

### Estimated effort

- Phase 5a (DB + Domain): 1-2 days
- Phase 5b (Injection + Bypass): 2-3 days
- Phase 5c (Execution + Persistence + Test): 2-3 days
- **Total**: 5-8 engineering days

---

*End of audit report.*
