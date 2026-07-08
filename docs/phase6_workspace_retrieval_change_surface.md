# Phase 6.10 Workspace Retrieval Change Surface

Date: 2026-06-26

## Minimum Change Surface

### MUST MODIFY

#### 1. `snapshot_execution_adapter.py:88-96` — Wire retrieval gateway

Current:
```python
engine = AgentXResearchEngine(
    state=state, config=config, task_runner=self._make_task_runner(config),
    precomputed_coverage_plan=precomputed_coverage_plan,
    retrieval_gateway=None,  # ← BREAK
)
```

Must change to:
```python
gateway = SnapshotHybridRetrievalGateway(
    workspace_id=execution_input.workspace_id,
    evidence_store=EvidenceStore(workspace_evidence_db_path),
    frozen_document_ids=execution_input.frozen_document_ids,
    allow_external_search=execution_input.allow_external_search,
)
engine = AgentXResearchEngine(..., retrieval_gateway=gateway, ...)
```

**Dependencies:**
- `retrieval_gateway.py:31` SnapshotHybridRetrievalGateway (exists)
- `evidence_store.py:23` EvidenceStore (exists)
- Must resolve workspace evidence.db path from workspace_root

#### 2. `deep_researcher.py:1050-1098` — Add retrieval_gateway branch

Current:
```python
async def _run_single_retrieval(task, query, configurable, config, store, ...):
    if configurable.enable_retrieval_broker:
        broker = RetrievalBroker(...)   # always web
        retrieval = await broker.retrieve(...)
    else:
        router = ProviderRouter(...)    # also web
        retrieval = await router.retrieve(...)
```

Must add BEFORE the broker/ProviderRouter block:
```python
async def _run_single_retrieval(task, query, configurable, config, store, ...):
    # NEW: check for workspace-grounded retrieval gateway
    engine = getattr(state, "_engine", None)  # or pass via configurable
    if engine is not None and engine.retrieval_gateway is not None:
        results = await engine.retrieval_gateway.retrieve(
            run_id=..., attempt_id=..., task_id=task.task_id,
            query=query,
            coverage_ids=list(task.coverage_ids),
            preferred_source_families=list(task.preferred_source_families),
            allowed_document_ids=engine.retrieval_gateway.frozen_document_ids,
            allow_external_search=engine.retrieval_gateway.allow_external_search,
        )
        # Convert results to RetrievalResult format
        retrieval = _adapt_gateway_results_to_retrieval_result(results, task)
        return (retrieval, None, {})
    # existing web path continues below...
```

**Dependencies:** Need a way to pass the engine (or at least `retrieval_gateway`) context into `_run_single_retrieval`. Options:
1. Pass through `configurable` (add field to Configuration)
2. Pass through state dict
3. Pass as additional function parameter

#### 3. Configuration or state passing — Bridge engine to deep_researcher

`_run_single_retrieval` is a standalone async function (not a method on the engine). It has no access to `self.retrieval_gateway`. Must create a channel.

**Options ranked by invasiveness:**
- **A (minimal):** `snapshot_execution_adapter.py` injects `retrieval_gateway` config key into config dict, `_run_single_retrieval` reads from config
- **B (medium):** Pass retrieval_gateway through the task_runner closure in `snapshot_execution_adapter.py`
- **C (larger):** Add parameter to `_run_single_retrieval` signature — affects all callers

### MAY MODIFY

| File | Trigger | Reason |
|------|---------|--------|
| `retrieval/broker.py:58` | If adding SourceFamily.WORKSPACE enum value | To make workspace retrieval a first-class source family |
| `retrieval/schemas.py:12` | If adding SourceFamily.WORKSPACE | Enum extension |
| `retrieval_gateway.py:31-125` | If SnapshotHybridRetrievalGateway needs FTS5 enhancement | Current implementation exists but is untested in production |
| `engine/research_engine.py` | Only if making retrieval_gateway a first-class engine API | Currently it's just a stored attribute |

### MUST NOT MODIFY

| Module | File | Reason |
|--------|------|--------|
| Phase 3 QA | `qa/` | Separate code path, no dependency |
| Phase 4 Snapshot | `research_control/` | Snapshot contract is correct |
| Report / Follow-up / Verifier | `report_review/` | No dependency on retrieval path |
| DAG Planner / Executor | `dag/` | Does not touch retrieval |
| Coverage / Gap Repair | `coverage/`, `gap_repair/` | Post-retrieval processing |
| Frontend | N/A | N/A |

## Task Runner Context Problem

### Current architecture limitation

```
AgentXResearchEngine.run()
  → _execute_dag()
    → AsyncDAGExecutor(task_runner=self.task_runner)
      → task_runner(task)   # closure created in deep_researcher.py
        → _run_dag_research_task(task, parent_outputs, config)
          → _run_single_retrieval(task, query, configurable, config, store)
            → RetrievalBroker(configurable, config)
```

The `task_runner` closure is created in `deep_researcher.py:run_dag_research_supervisor()` (line 1665) or in `snapshot_execution_adapter.py:_make_task_runner()` (line 36-50 area).

**FACT:** `_run_single_retrieval()` at `deep_researcher.py:1050` does NOT receive the engine. It only gets `configurable` (Configuration) and `config` (RunnableConfig). `config` is a dict that can carry arbitrary key-value pairs.

**RECOMMENDED CHANNEL:** Inject `retrieval_gateway` into `config["configurable"]` dict before engine.run(). Then `_run_single_retrieval` reads it from config. This requires 0 signature changes.

```python
# In snapshot_execution_adapter.py, before engine.run():
config_dict = dict(config["configurable"])
config_dict["retrieval_gateway"] = gateway
config_dict["frozen_document_ids"] = execution_input.frozen_document_ids
config_dict["allow_external_search"] = execution_input.allow_external_search
engine.config = {"configurable": config_dict}
```

```python
# In deep_researcher.py:_run_single_retrieval():
gateway = config.get("configurable", {}).get("retrieval_gateway")
if gateway is not None:
    # Use workspace retrieval
    ...
```

**This is the minimum viable channel.** 0 function signature changes, 0 new parameters.

## Impact on Existing Callers

| Caller | Impact | Mitigation |
|--------|--------|-----------|
| `deep_researcher.py:1665` (Production graph) | None — passes no gateway, existing web path unchanged | Default behavior preserved |
| `snapshot_execution_adapter.py:88` (Workspace) | Now passes real gateway | Workspace retrieval active |
| All tests | None — tests don't pass gateway | Mock/spy behavior unchanged |

## Evidence Write Impact

When workspace-grounded retrieval replaces web retrieval, the evidence metadata must be enriched:
- `metadata["workspace_source_id"]` = frozen source's workspace_source_id
- `metadata["document_id"]` = frozen source's document_id
- `metadata["source_family"]` = "local"
- `metadata["origin"]` = "workspace"

Current `add_evidence()` accepts `metadata: dict[str, Any] | None`. This is already flexible enough.
