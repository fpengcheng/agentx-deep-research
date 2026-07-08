# Phase 5 Snapshot → Engine Contract

**Date**: 2026-06-26
**Status**: Final / Frozen
**Schema Version**: 1.0
**Compiler Version**: phase4-compiler-v1
**Snapshot Table**: `research_input_snapshots` (revision 5)

This document is the final frozen contract between `ResearchInputSnapshot` (compiled by Phase 4) and `AgentXResearchEngine` (executed by Phase 5). Every field, mapping, and constraint specified below is implemented and tested.

---

## 1. research_brief Flow: Snapshot → Engine State

### Source

`ResearchInputSnapshot.research_brief_override: str` — compiled deterministically from `ResearchPlanVersion.content` by `ResearchInputCompiler.render_research_brief()` at `research_input_compiler.py:310`.

### Injection Point

Before LangGraph graph invocation, the execution adapter sets:

```python
state["research_brief"] = snapshot.research_brief_override
```

This is verified by `tests/core/test_snapshot_agentx_execution.py::test_research_brief_injected_into_state`.

### Engine Read

The engine reads `self.state.get("research_brief")` at two locations:
- `research_engine.py:281` — `_plan_coverage()` (if fallback LLM coverage needed)
- `research_engine.py:291` — `_plan_dag()`

In snapshot mode, `_plan_coverage()` is bypassed (see Section 2), but the brief is still passed to `_plan_dag()` for DAG task generation.

### Bypass Logic

When `snapshot_id` is present in state:
- `clarify_with_user` → SKIP
- `write_research_brief` → SKIP (use `snapshot.research_brief_override`)
- Verified by `tests/app/test_snapshot_execution_adapter.py::test_research_brief_from_snapshot`

---

## 2. coverage_plan Flow: Snapshot → Engine (precomputed_coverage_plan)

### Source

`ResearchInputSnapshot.coverage_plan_override: dict` — a `CoreCoveragePlan` model dump compiled by `AgentXCoverageAdapter.compile()` at `agentx_coverage_adapter.py:52`.

The dict contains:
```python
{
    "plan_id": str,               # coverage_version_id
    "research_brief": "",         # intentionally empty (brief flows separately)
    "planning_rationale": str,    # "Compiled from product Coverage Plan Version."
    "coverage_items": [
        {
            "coverage_id": "COV_001",
            "semantic_key": "product_item_key_1",
            "title": str,
            "description": str,
            "category": str,
            "priority": "high" | "medium" | "low",
            "control_priority": "required" | "high" | "medium" | "optional",
            "is_required": bool,
            "rationale": str,
            "expected_evidence_type": str,
            "required_source_families": [...],
            "acceptance_criteria": [...],
            "minimum_evidence_count": int,
            "dependencies": ["COV_002", ...],
            "related_key_question_keys": [...],
            "expected_output": str,
            "display_order": int
        },
        ...
    ],
    "coverage_id_map": {          # EXTRA field — NOT part of CoreCoveragePlan schema
        "product_item_key_1": "COV_001",
        "product_item_key_2": "COV_002",
        ...
    }
}
```

### Reconstruction at Injection Point

Before passing to the engine, the dict is reconstructed into a `CoveragePlan` Pydantic model:

```python
coverage_items = [CoreCoverageItem(**item) for item in snapshot.coverage_plan_override["coverage_items"]]
core_plan = CoveragePlan(
    plan_id=snapshot.coverage_plan_override["plan_id"],
    research_brief=snapshot.coverage_plan_override.get("research_brief", ""),
    planning_rationale=snapshot.coverage_plan_override["planning_rationale"],
    coverage_items=coverage_items,
)
```

The `coverage_id_map` is extracted separately for reverse lookups.

### Engine Constructor Parameter

```python
engine = AgentXResearchEngine(
    state=state,
    config=config,
    task_runner=_run_dag_research_task,
    coverage_planner=generate_coverage_plan,
    dag_planner=generate_dag_plan,
    precomputed_coverage_plan=core_plan,  # ← THIS
    retrieval_gateway=gateway,
    event_sink=event_sink,
    cancellation_token=cancel_token,
)
```

Defined at `research_engine.py:117`:
```python
precomputed_coverage_plan: CoveragePlan | None = None,
```

### Engine Bypass Logic

At `research_engine.py:269-275`, `_plan_coverage()` checks:

```python
async def _plan_coverage(self) -> CoveragePlan | None:
    if self.precomputed_coverage_plan is not None:
        validate_coverage_plan(self.precomputed_coverage_plan)
        write_coverage_plan(
            self.precomputed_coverage_plan,
            str(self.trace_dir / "coverage_plan.json")
        )
        return self.precomputed_coverage_plan
    # ... fallback to LLM planner
```

Verified by:
- `tests/core/test_precomputed_coverage_execution.py::test_precomputed_coverage_planner_not_called`
- `tests/core/test_precomputed_coverage_execution.py::test_precomputed_coverage_validated`
- `tests/app/test_snapshot_execution_adapter.py::test_coverage_planner_not_called_in_snapshot_mode`
- `tests/app/test_snapshot_execution_adapter.py::test_precomputed_coverage_passed_to_engine`

---

## 3. coverage_id_map Structure

### Definition

The `coverage_id_map` is a `dict[str, str]` embedded inside `coverage_plan_override` at `research_input_compiler.py:328`:

```python
coverage_plan_override["coverage_id_map"] = coverage_id_map
```

### Mapping Semantics

| Direction | Key | Value | Example |
|-----------|-----|-------|---------|
| Forward (product → engine) | `product item_key` | `COV_###` | `"reliability_overview" → "COV_003"` |
| Reverse (engine → product) | `COV_###` | `product item_key` | `"COV_003" → "reliability_overview"` |

### Generation

Generated by `AgentXCoverageAdapter.compile()` at `agentx_coverage_adapter.py:60-62`:

```python
for idx, item in enumerate(sorted(coverage_version.items, key=lambda i: i.display_order)):
    cov_id = _semantic_key_to_cov_id(item.item_key, idx)
    key_to_id[item.item_key] = cov_id
```

Where `_semantic_key_to_cov_id` at line 47-48:
```python
def _semantic_key_to_cov_id(semantic_key: str, index: int) -> str:
    return f"COV_{index + 1:03d}"
```

### Usage by Phase 5

The loader extracts the map from the snapshot at `snapshot_loader.py` and returns it alongside the `CoveragePlan`:
- For tracing: reverse-lookup `COV_###` → product item_key for human-readable diagnostics
- For conversation link: map coverage results back to product coverage items
- Verified by `tests/app/test_snapshot_loader.py::test_loads_coverage_id_map`

---

## 4. Strict Priority Map

### Product-to-Core Priority Mapping

Defined at `agentx_coverage_adapter.py:24-29`:

| Product Priority | Core Priority | `is_required` | Behavior |
|------------------|---------------|---------------|----------|
| `required` | `high` | `True` | Strict coverage enforcement. Unmet required items → `outcome=insufficient` |
| `high` | `high` | `False` | High-priority but not strict-gated |
| `medium` | `medium` | `False` | Normal coverage |
| `optional` | `low` | `False` | Best-effort coverage |

### is_required Flag

Set at `agentx_coverage_adapter.py:87`:
```python
is_required=(item.priority.value == "required"),
```

Phase 5 MUST use `is_required` (or equivalently `control_priority == "required"`) for strict coverage enforcement. The Core `priority` field alone is insufficient because both `required` and `high` map to `CoreCoveragePriority.HIGH`.

### Enforcement Contract

- `is_required=True` items MUST have `coverage_status` of `"covered"` after DAG execution
- If ANY `is_required=True` item has `coverage_status != "covered"`, the run outcome MUST be `insufficient`
- `control_priority` is the authoritative field for product-layer priority classification

---

## 5. Evidence Type Mapping

Defined at `agentx_coverage_adapter.py:31-43`:

| Product Category | `expected_evidence_type` |
|------------------|--------------------------|
| `background` | `factual_summary` |
| `method` | `methodology` |
| `comparison` | `comparative_evidence` |
| `performance` | `quantitative_evidence` |
| `cost` | `quantitative_evidence` |
| `risk` | `risk_evidence` |
| `regulation` | `official_policy` |
| `market` | `market_evidence` |
| `timeline` | `temporal_evidence` |
| `limitation` | `limitation_evidence` |
| `future` | `forecast_evidence` |
| `custom` | `general_evidence` |

### Contract

The mapping is **deterministic** — no LLM, no fallback. Every `CoverageItem` produced by `AgentXCoverageAdapter` carries its `expected_evidence_type` derived directly from `CATEGORY_TO_EVIDENCE_TYPE`.

If a category is not in the mapping, the fallback is `"general_evidence"` (line 72).

---

## 6. Dependency Mapping (semantic_key → COV_###)

### Source

Product `CoverageItem.dependencies` are `list[str]` of product `item_key` values (semantic keys).

### Translation

At `agentx_coverage_adapter.py:75-77`:

```python
translated_deps = [
    key_to_id.get(dep, dep) for dep in item.dependencies
]
```

- Dependencies are translated from product `item_key` → Core `COV_###` using the in-progress `key_to_id` map
- The map is built incrementally during compilation, so dependencies on earlier items resolve correctly
- If a dependency references an unknown key (cross-plan or stale reference), it passes through as-is with a diagnostic warning

### Core Representation

After translation, `CoreCoverageItem.dependencies` contains `list[str]` of `COV_###` IDs:

```python
core_item.dependencies = ["COV_001", "COV_007"]  # translated from product keys
```

### Phase 5 Usage

- DAG planner respects coverage dependency order when scheduling tasks
- Coverage checker uses dependencies to propagate unmet status
- Dependency order in `snapshot.coverage_dependency_order` provides the topological sequence

---

## 7. Frozen Source Scope Contract

### SourceScopeSnapshot

Defined at `research_control/domain/models.py:184-186`:

```python
class SourceScopeSnapshot(BaseModel):
    mode: Literal["all_ready", "explicit"]
    sources: list[SourceScopeItem]
```

### SourceScopeItem

Defined at `research_control/domain/models.py:177-181`:

```python
class SourceScopeItem(BaseModel):
    workspace_source_id: str
    document_id: str       # FROZEN document_id at compile time
    source_type: str
    source_title: str | None = None
```

### Contract Rules

1. **Frozen document_id**: Phase 5 MUST use `document_id` from `SourceScopeSnapshot`, NOT the latest document_id from workspace sources
2. **Source gating**: All retrieval during execution MUST be restricted to `document_id` values in `scope.sources`
3. **Mode handling**:
   - `all_ready`: include all workspace sources with `ingestion_status == "ready"`
   - `explicit`: include only the explicitly listed `sources`
4. **External search**: Controlled by `SourcePolicy.allow_external_search` (default `True`). When disabled, only workspace-scoped documents are retrieved
5. Verified by `tests/app/test_snapshot_loader.py::test_loads_frozen_sources` and `tests/app/test_snapshot_hybrid_retrieval.py`

---

## 8. Settings Version Loading Rules

### Frozen Settings Contract

- Phase 5 MUST load settings from `workspace_settings_versions` table using `snapshot.settings_version_id`
- Phase 5 MUST NOT read `latest` workspace settings — the snapshot freezes settings at compile time
- Settings MAY change after compilation but before execution; the snapped version always wins

### Mapping Rules

| Workspace Settings Field | AgentX Config Field | Type |
|--------------------------|---------------------|------|
| `research_defaults.research_profile` | `rag_profile` | str |
| `research_defaults.verifier_mode` | `red_blue_mode` | str |
| `qa_policy.retrieval_profile` | `retrieval_ranking_profile` | str |
| `qa_policy.rerank_enabled` | `enable_llm_reranker` | bool |
| `qa_policy.rerank_top_k` | `llm_reranker_top_n` | int |
| `ingestion_policy.embedding_profile` | `embedding_provider` | str |

### Override Order

1. Base: `RAG_PROFILE_OVERRIDES` expansion from `configuration.py:35`
2. Layer: Snapped workspace settings overlaid on profile defaults
3. Hard enforcement: DAG mode forced `True` and coverage planner forced `False` when snapshot mode is active
4. Verified by `tests/app/test_settings_config_builder.py::test_builder_forces_dag_mode` and `tests/app/test_settings_config_builder.py::test_builder_disables_coverage_planner`

### Contract Summary Table

| Setting Source | Priority | Example |
|---------------|----------|---------|
| AgentX profile defaults | Lowest | `rag_profile="dag_fulltext"` |
| Workspace snapped settings | Overlay | `verifier_mode="standard"` |
| Snapshot mode enforcement | Highest (overrides) | `enable_dag_research_planning=True` (forced) |

---

## 9. Contract Invariants

1. `snapshot.schema_version` MUST equal `"1.0"`
2. `snapshot.compiler_version` MUST equal `"phase4-compiler-v1"`
3. `snapshot.checksum` MUST match recomputed checksum before execution
4. `coverage_plan_override` MUST contain a `coverage_id_map` key
5. `coverage_plan_override["coverage_items"]` MUST be non-empty when `source_scope.mode == "explicit"`
6. `precomputed_coverage_plan` MUST be validated via `validate_coverage_plan()` before use
7. Settings loading MUST fail-fast if `settings_version_id` is invalid

### Violation Handling

| Invariant Violated | Behavior |
|-------------------|----------|
| Schema version mismatch | Reject attempt, event: `snapshot_validation_failed` |
| Compiler version mismatch | Warning diagnostic, proceed |
| Checksum mismatch | Reject attempt, event: `snapshot_validation_failed` |
| Empty coverage items | Reject attempt, event: `coverage_validation_failed` |
| Missing coverage_id_map | Warning diagnostic, proceed without reverse mapping |
| Invalid settings_version_id | Reject attempt, event: `settings_load_failed` |

Verified by:
- `tests/app/test_snapshot_loader.py::test_rejects_wrong_schema_version`
- `tests/app/test_snapshot_loader.py::test_rejects_checksum_mismatch`
- `tests/app/test_snapshot_loader.py::test_rejects_cross_workspace_snapshot`
- `tests/app/test_snapshot_loader.py::test_load_valid_snapshot`
