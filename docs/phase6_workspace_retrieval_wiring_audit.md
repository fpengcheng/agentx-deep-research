# Phase 6.10 Workspace Retrieval Wiring Audit

Date: 2026-06-26

## 1. Executive Summary

**FACT:** ResearchInputSnapshot correctly freezes workspace document IDs (`DOC_6b9eb1a74d1e14bb`). The `source_scope.sources` list is populated. The `SnapshotLoader` correctly extracts `frozen_document_ids` and passes them to `ResearchExecutionInput`.

**FACT:** The frozen document IDs are NEVER consumed by the AgentX retrieval path. Three confirmed breaks prevent the document from reaching the DAG task retrieval.

**FACT:** The Phase 5 `ResearchRetrievalGateway` protocol was defined but never wired. `SnapshotAgentXExecutionAdapter` passes `retrieval_gateway=None` to `AgentXResearchEngine`. The engine stores it at line 128 but never reads it.

**FACT:** The actual retrieval path is hardcoded through `RetrievalBroker` → `ProviderRouter` → Tavily/Serper. No branch exists for workspace retrieval.

**VERDICT:** This is a design gap, not a bug. The Phase 5 specification included `retrieval_gateway` as a parameter but the implementation was deferred.

## 2. Git Baseline

| Item | Value |
|------|-------|
| Branch | research-workspace-mvp |
| Commit | a2f4bf5a31b94aa32d34586e454b3d45638d4513 |
| Tags | phase6-real-runtime-validated, phase6-runtime-closure-complete, phase6-research-progression-complete, phase5-research-run-complete, phase4-research-control-complete |

### Failed Run Data

| Field | Value |
|-------|-------|
| workspace_id | 019f038f-2392-70d5-8955-364e108d6233 |
| snapshot_id | 019f03ab-52ca-718d-b9eb-53cf22cdd646 |
| run_id | 019f03ab-7d36-7742-bc38-9d848a25d93f |
| status | completed (but all tasks degraded) |
| source_mode | "hybrid" (default, workspace_only not enforced) |
| allow_external_search | true (default) |
| frozen_document_ids | ["DOC_6b9eb1a74d1e14bb"] |

## 3. Confirmed Runtime Chain

```
Research Worker (research_runs/worker.py)
  → ResearchExecutionService.execute_attempt()
    → SnapshotAgentXExecutionAdapter.execute()          [snapshot_execution_adapter.py:36]
      → AgentXResearchEngine(state, config, ...,
          retrieval_gateway=None)                        [snapshot_execution_adapter.py:88-96]
      → engine.run()                                     [snapshot_execution_adapter.py:99]
        → _plan_coverage()                               [research_engine.py:268]
        → _plan_dag()                                    [research_engine.py:281]
        → _execute_dag()                                 [research_engine.py:294]
          → task_runner(task)                            [calls _run_dag_research_task]
            → _run_single_retrieval()                    [deep_researcher.py:1050]
              → RetrievalBroker(configurable, config)    [deep_researcher.py:1073]
              → broker.retrieve(RetrievalRequest)        [deep_researcher.py:1074]
                → ProviderRouter(provider_chain=...)     [broker.py:101]
                → router.retrieve(task_id, query)        [broker.py:108]
                  → TavilySearchProvider / SerperSearchProvider
```

**FACT:** At no point does any code read `self.retrieval_gateway` from the engine. The retrieval path goes directly to web search providers.

## 4. Three Confirmed Breaks

### Break 1: Adapter passes None

```
snapshot_execution_adapter.py:93  retrieval_gateway=None,
```

**FACT:** The adapter constructs the engine without any retrieval gateway.

### Break 2: Engine stores but never calls

```
research_engine.py:118  retrieval_gateway: Any | None = None,
research_engine.py:128  self.retrieval_gateway = retrieval_gateway
```

**FACT:** `self.retrieval_gateway` is assigned at line 128 and NEVER referenced again in the entire engine (only match is the assignment line).

### Break 3: Retrieval is hardcoded to web

```
deep_researcher.py:1073  broker = RetrievalBroker(configurable=configurable, config=config)
deep_researcher.py:1074  broker_result = await broker.retrieve(RetrievalRequest(...))

broker.py:36             source_families = choose_source_families(task_type, preferred_source_families)
broker.py:58             for source_family in source_families:  # WEB, ACADEMIC, OFFICIAL_DOC, CODE, MCP, LOCAL, MEMORY
broker.py:101            router = ProviderRouter(provider_chain=configurable.search_provider_chain)
```

**FACT:** `SourceFamily` enum (`retrieval/schemas.py:12`) has 7 values: WEB, ACADEMIC, OFFICIAL_DOC, CODE, MCP, MEMORY, LOCAL. None represent Workspace-frozen-document retrieval.

## 5. retrieval_gateway All References (classified)

### Definition
```
retrieval_gateway.py:13        class ResearchRetrievalGateway(Protocol)  — DEFINING
retrieval_gateway.py:16        async def retrieve(...)                   — DEFINING
```

### Construction
```
retrieval_gateway.py:31        class SnapshotHybridRetrievalGateway     — IMPLEMENTATION
```

### Assignment (dead code — stored but never called)
```
engine/research_engine.py:118  retrieval_gateway: Any | None = None     — PARAMETER
engine/research_engine.py:128  self.retrieval_gateway = retrieval_gateway  — ASSIGNMENT (dead)
```

### Call (set to None)
```
snapshot_execution_adapter.py:93  retrieval_gateway=None               — PASSES None
```

### Import (not used in practice)
```
execution_service.py:49    from ..retrieval_gateway import             — IMPORT only
test_snapshot_hybrid_retrieval.py:10  from ..retrieval_gateway import  — TEST import
```

## 6. ResearchRetrievalGateway Protocol

```python
# retrieval_gateway.py:13-28
class ResearchRetrievalGateway(Protocol):
    async def retrieve(
        self,
        *,
        run_id: str,
        attempt_id: str,
        task_id: str,
        query: str,
        coverage_ids: list[str],
        preferred_source_families: list[str],
        allowed_document_ids: list[str],
        allow_external_search: bool,
    ) -> list[dict[str, Any]]:
        ...
```

## 7. SnapshotHybridRetrievalGateway Implementation

```
retrieval_gateway.py:31-125  — exists, with FTS5 search on EvidenceStore,
                                frozen_document_ids filter,
                                workspace_only mode support.
                                NEVER USED in production path.
```

## 8. WorkspaceRetrievalAdapter

```
qa/infrastructure/workspace_retrieval_adapter.py:26  class WorkspaceRetrievalAdapter
qa/infrastructure/workspace_retrieval_adapter.py:60  def retrieve(workspace_context, query, source_scope, settings)
qa/infrastructure/workspace_retrieval_adapter.py:90  scoped_document_ids = source_scope's document_ids
qa/infrastructure/workspace_retrieval_adapter.py:160 document.document_id not in scoped_document_ids → filtered out
```

**FACT:** The WorkspaceRetrievalAdapter already supports filtering by `document_ids`. It uses the workspace's `evidence.db` and filters by active + scoped document IDs. It does NOT support per-attempt run evidence stores (only workspace-level evidence.db).

## 9. Web Retrieval Contract

```
SourceFamily enum (retrieval/schemas.py:12):
  WEB, ACADEMIC, OFFICIAL_DOC, CODE, MCP, MEMORY, LOCAL

RetrievalBroker (broker.py:21):
  choose_source_families() → for each family → ProviderRouter → Tavily/Serper

ProviderRouter (provider_router.py:57):
  provider_chain → SearchProvider → external API call

Direct web provider paths in main chain:
  deep_researcher.py:1073 → RetrievalBroker → Tavily/Serper
  deep_researcher.py:1090 → ProviderRouter → Tavily/Serper
```

## 10. Evidence Persistence Chain

### Evidence Model (evidence schema)

```sql
evidence (
    id, task_id, query, source_url, title, chunk_text, summary,
    search_provider, retrieval_status, evidence_quality,
    evidence_quality_reason, is_external_source, selected_stage,
    selected_for_writer, relevance_score, mmr_score, embedding_path,
    score, used_count, created_at, metadata TEXT  -- JSON free-form
)
```

### Evidence Fields Inventory

| Field | Present | Notes |
|-------|---------|-------|
| task_id | YES | Column |
| coverage_ids | JSON | In `metadata` JSON field |
| workspace_id | NOT | Only via evidence.db path context |
| workspace_source_id | NOT | Not in schema |
| document_id | JSON | In `metadata` JSON field |
| chunk_id | NOT | Not in evidence table (exists in evidence_chunks table) |
| source_family | JSON | In `metadata` JSON field |
| content_hash | NOT | Not in evidence schema |
| citation_safe | JSON | In `metadata` JSON field |

**FACT:** Evidence metadata is stored as a free-form JSON TEXT column. Fields like `coverage_ids`, `document_id`, `source_family` exist only when the writing code explicitly includes them.

## 11. Engine All Construction Sites

| Location | Context | Retrieval Path |
|----------|---------|---------------|
| `deep_researcher.py:1665` | Production LangGraph DAG supervisor | RetrievalBroker → web |
| `snapshot_execution_adapter.py:88` | Phase 5 Workspace product chain | `retrieval_gateway=None` → RetrievalBroker → web |
| `tests/test_coverage_evidence_pack.py:105` | Test fixture | Mocked |
| `tests/test_coverage_evidence_pack.py:130` | Test fixture | Mocked |
| `tests/test_coverage_evidence_pack.py:154` | Test fixture | Mocked |
| `tests/test_coverage_evidence_pack.py:189` | Test fixture | Mocked |
| `tests/core/test_precomputed_coverage_execution.py:69` | Test | Spy/mock |
| `tests/core/test_precomputed_coverage_execution.py:83` | Test | Spy/mock |
| `tests/core/test_precomputed_coverage_execution.py:101` | Test | Spy/mock |
| `tests/core/test_precomputed_coverage_execution.py:128` | Test | Spy/mock |
| `tests/core/test_snapshot_agentx_execution.py:88` | Test | Spy/mock |

**FACT:** The only production entry for Workspace-based runs is `snapshot_execution_adapter.py:88`, which passes `retrieval_gateway=None`.

## 12. Existing Tests

| Area | Test Files | Count | Notes |
|------|-----------|------:|-------|
| Snapshot source policy | test_phase6_smoke_full_chain.py, test_phase6_final_validation.py | 2 | Tests structure, not retrieval content |
| ResearchRetrievalGateway | test_snapshot_hybrid_retrieval.py | 1 | Tests gateway in isolation |
| Workspace Retrieval | (qa tests indirectly) | — | Phase 3 workspace QA tests |
| deep_researcher retrieval | test_evidence_memory.py, test_evidence_task.py | 2+ | Tests web search paths |
| RetrievalBroker | test_retrieval_broker.py | 1 | Tests broker routing logic |
| Evidence provenance | test_per_run_evidence_isolation.py | 1 | Tests run isolation |

## 13. Missing Tests

The following tests do NOT exist and would be required to prove workspace-grounded retrieval:

1. `engine with retrieval_gateway routes to workspace NOT web` — no test
2. `workspace_only mode blocks ProviderRouter` — no test
3. `frozen_document_ids filter applies to FTS5 query` — no test
4. `empty workspace results → weak/missing coverage (not web fallback)` — no test
5. `evidence metadata includes workspace_source_id + document_id` — no test (only free-form JSON)

## 14. Must/May/Must-Not Change Files

### MUST modify (to wire workspace retrieval)

| File | Reason |
|------|--------|
| `snapshot_execution_adapter.py:88-96` | Construct engine with real retrieval_gateway, not None |
| `deep_researcher.py:1050-1098` | Add branch: if engine has retrieval_gateway, use it instead of RetrievalBroker |
| `engine/research_engine.py` | Pass retrieval_gateway through to task runner context (or store it somewhere deep_researcher can access) |

### MAY modify

| File | Trigger |
|------|---------|
| `retrieval/broker.py:58` | Only if adding SourceFamily.WORKSPACE value |
| `retrieval/schemas.py:12` | Only if adding SourceFamily enum value |
| `retrieval_gateway.py:31` | If SnapshotHybridRetrievalGateway needs workspace-aware evidence.db path resolution |
| `workspace_retrieval_adapter.py:60` | If adapting to per-attempt evidence.db (not workspace-level evidence.db) |

### MUST NOT modify

| Module | Reason |
|--------|--------|
| Report/Follow-up/Verifier | No dependency on retrieval path |
| Plan/Coverage/Snapshot compiler | Works correctly |
| Phase 3 QA | Separate code path |
| Frontend | N/A |
| Database schema | No migration needed |

## 15. Unknowns Requiring Decision

1. **UNKNOWN:** Should the retrieval gateway use the per-attempt evidence.db (where the run writes web search results) or the workspace-level evidence.db (where ingested documents exist)?
   - **FACT:** Workspace documents are in `data/workspaces/{ws_id}/evidence.db` (Phase 2 ingestion)
   - **FACT:** Run web search results go to `data/workspaces/{ws_id}/runs/{run_id}/attempt-{n}/evidence.db` (Phase 5)
   - **NEED DECISION:** Does workspace-grounded retrieval read from BOTH or ONLY the workspace evidence.db?

2. **UNKNOWN:** Should we add SourceFamily.WORKSPACE to the broker, or bypass the broker entirely for workspace retrieval?
   - **FACT:** RetrievalBroker iterates source_families and routes to ProviderRouter per family
   - **OPTION A:** Add WORKSPACE source family → broker routes to workspace retrieval adapter
   - **OPTION B:** Bypass broker entirely → deep_researcher checks for retrieval_gateway before broker
   - **IMPACT:** Option A is more invasive (changes broker + source policy + schemas). Option B is more targeted.

3. **UNKNOWN:** What is the evidence merge behavior when workspace docs AND web search are both enabled?
   - **FACT:** `workspace_only` prohibits web entirely. `hybrid` allows both.
   - **NEED DECISION:** For hybrid mode, what is the dedup priority between workspace chunks and web search results?
