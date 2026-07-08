# Phase 5 Research Run Architecture

**Date**: 2026-06-26
**Status**: Implemented
**Source Files**: 23 (16 non-`__init__`, 7 `__init__`)
**Test Files**: 17

---

## 1. Module Structure (4 Layers, 23 Source Files)

```
src/open_deep_research_app/research_runs/
├── __init__.py
├── worker.py                                          # L4: Worker
├── domain/                                            # L1: Domain Layer
│   ├── __init__.py
│   ├── enums.py                                       # Status, event, artifact enums
│   ├── models.py                                      # ResearchRun, Attempt, Event, Artifact
│   ├── transitions.py                                 # State machine guards
│   ├── errors.py                                      # Domain exceptions
│   └── canonical.py                                   # Canonical value objects
├── application/                                       # L2: Service Layer
│   ├── __init__.py
│   ├── run_service.py                                 # Orchestration: CRUD + state transitions
│   ├── execution_service.py                           # DAG execution orchestration
│   ├── snapshot_execution_adapter.py                  # Snapshot → AgentX injection
│   ├── conversation_link_service.py                   # Run ↔ Conversation back-link
│   └── artifact_service.py                            # Artifact persistence
├── infrastructure/                                    # L3: Infrastructure Layer
│   ├── __init__.py
│   ├── repositories.py                                # Run/Attempt/Event/Artifact repos
│   ├── run_path_resolver.py                           # Workspace/run/attempt directory paths
│   ├── snapshot_loader.py                             # Load + validate snapshots
│   ├── settings_config_builder.py                     # Workspace settings → AgentX config
│   └── retrieval_gateway.py                           # Snapshot-scoped hybrid retrieval
└── api/                                               # L3: API Layer
    ├── __init__.py
    ├── routes.py                                      # 10 REST endpoints
    └── schemas.py                                     # Request/response Pydantic models
```

### Layer Dependency

```
api/routes.py → application/run_service.py → infrastructure/repositories.py → app.db
                                          → infrastructure/snapshot_loader.py
                                          → infrastructure/settings_config_builder.py
                                          → infrastructure/run_path_resolver.py

application/execution_service.py → application/snapshot_execution_adapter.py
                                 → infrastructure/retrieval_gateway.py
                                 → infrastructure/repositories.py

worker.py → application/execution_service.py
         → infrastructure/repositories.py
```

---

## 2. Database Schema (4 Tables, Revision 6)

Migration: `src/open_deep_research_app/db/migrations.py` lines 525-661, revision `"6"`.

### Table: `research_runs`

```sql
research_run_id TEXT PRIMARY KEY,
workspace_id TEXT NOT NULL,
snapshot_id TEXT NOT NULL,              -- FK → research_input_snapshots
conversation_id TEXT,                   -- FK → conversations
trigger_message_id TEXT,                -- FK → messages
result_message_id TEXT,                 -- FK → messages
status TEXT NOT NULL,                   -- queued/running/cancel_requested/completed/failed/canceled
outcome TEXT,                           -- complete/partial/insufficient
current_attempt_id TEXT,
current_attempt_number INTEGER NOT NULL DEFAULT 0,
idempotency_key TEXT,                   -- UNIQUE index where NOT NULL
final_report_artifact_id TEXT,
latest_error_code TEXT,
latest_error_message TEXT,
created_at TEXT NOT NULL,
updated_at TEXT NOT NULL,
started_at TEXT,
completed_at TEXT,
canceled_at TEXT
```

Indexes: `idx_research_runs_workspace`, `idx_research_runs_status`, `uq_research_runs_idempotency` (partial unique).

### Table: `research_attempts`

```sql
attempt_id TEXT PRIMARY KEY,
research_run_id TEXT NOT NULL,          -- FK → research_runs, UNIQUE(research_run_id, attempt_number)
attempt_number INTEGER NOT NULL,
status TEXT NOT NULL,                   -- queued/running/completed/failed/canceled/interrupted
worker_id TEXT,
heartbeat_at TEXT,
snapshot_checksum TEXT,
snapshot_schema_version TEXT,
compiler_version TEXT,
engine_version TEXT,
evidence_store_path TEXT,
trace_dir TEXT,
artifact_dir TEXT,
error_code TEXT,
error_message TEXT,
failure_phase TEXT,
metrics_json TEXT,
created_at TEXT NOT NULL,
started_at TEXT,
finished_at TEXT
```

Indexes: `idx_research_attempts_run`, `idx_research_attempts_status`.

### Table: `research_run_events`

```sql
event_id TEXT PRIMARY KEY,
research_run_id TEXT NOT NULL,          -- FK → research_runs
attempt_id TEXT NOT NULL,               -- FK → research_attempts
sequence_number INTEGER NOT NULL DEFAULT 0,
event_type TEXT NOT NULL,               -- See ResearchRunEventType enum
phase TEXT,
payload_json TEXT,
created_at TEXT NOT NULL
```

Index: `idx_run_events_run_seq`.

### Table: `research_run_artifacts`

```sql
artifact_id TEXT PRIMARY KEY,
research_run_id TEXT NOT NULL,          -- FK → research_runs
attempt_id TEXT NOT NULL,               -- FK → research_attempts
artifact_type TEXT NOT NULL,            -- See ResearchArtifactType enum
schema_version TEXT NOT NULL DEFAULT '1.0',
content_json TEXT,
content_text TEXT,
file_path TEXT,
checksum TEXT,
metadata_json TEXT,
created_at TEXT NOT NULL
```

Indexes: `idx_run_artifacts_run`, `idx_run_artifacts_type`.

---

## 3. State Machines

### Run State Machine

```
                    ┌──────────┐
                    │  queued  │
                    └────┬─────┘
                         │
              ┌──────────┼──────────┐
              ▼          ▼          ▼
        ┌─────────┐ ┌─────────┐ ┌─────────┐
        │ running │ │ canceled│ │  failed  │
        └────┬────┘ └─────────┘ └─────────┘
             │
      ┌──────┼──────┐
      ▼      ▼      ▼
┌───────────┐ ┌─────────┐ ┌──────────────────┐
│ completed │ │  failed  │ │ cancel_requested │
└───────────┘ └─────────┘ └────────┬─────────┘
                                   │
                              ┌────┴────┐
                              ▼         ▼
                        ┌─────────┐ ┌─────────┐
                        │ canceled│ │  failed  │
                        └─────────┘ └─────────┘
```

**Terminal Statuses**: `completed`, `failed`, `canceled`
**Retryable**: `failed`, `canceled`
**Cancelable**: `queued`, `running`

### Attempt State Machine

```
         ┌──────────┐
         │  queued  │
         └────┬─────┘
              │
         ┌────┴────┐
         ▼         ▼
   ┌─────────┐ ┌─────────┐
   │ running │ │ canceled│
   └────┬────┘ └─────────┘
        │
   ┌────┼──────┐
   ▼    ▼      ▼
┌───────────┐ ┌─────────┐ ┌──────────────┐
│ completed │ │  failed  │ │ interrupted  │
└───────────┘ └─────────┘ └──────────────┘
```

**Terminal Statuses**: `completed`, `failed`, `canceled`, `interrupted`

### Transition Guards

Defined at `domain/transitions.py`. All transitions are enforced at the repository layer via `WHERE status = ?` clauses in UPDATE statements (lock-based optimistic concurrency). Invalid transitions return `None` instead of mutating state.

---

## 4. API Endpoints (10 Total)

All under `/api/workspaces/{workspace_id}/`:

| # | Method | Path | Description |
|---|--------|------|-------------|
| 1 | `POST` | `/research-runs` | Create a new research run |
| 2 | `GET` | `/research-runs` | List runs in workspace |
| 3 | `GET` | `/research-runs/{run_id}` | Get run detail |
| 4 | `GET` | `/research-runs/{run_id}/attempts` | List run attempts |
| 5 | `GET` | `/research-runs/{run_id}/events` | List run events |
| 6 | `GET` | `/research-runs/{run_id}/artifacts` | List run artifacts |
| 7 | `GET` | `/research-runs/{run_id}/artifacts/{artifact_id}` | Get artifact detail |
| 8 | `GET` | `/research-runs/{run_id}/report` | Get final report |
| 9 | `POST` | `/research-runs/{run_id}/retry` | Retry a failed/canceled run |
| 10 | `POST` | `/research-runs/{run_id}/cancel` | Cancel a queued/running run |

All endpoints enforce workspace access control via `WorkspaceAccessGuard`. Cross-workspace requests return `404`.

---

## 5. Worker Design

### Architecture

Single-process SQLite polling worker at `worker.py:49` (`main_loop`):

```
while True:
    claim queued attempt (atomic SELECT + UPDATE with lock)
    if claimed:
        spawn execution
        update attempt status (completed / failed)
    else:
        sleep(polling_interval)  # default 2s, configurable via AGENTX_WORKER_POLL_INTERVAL
```

### Claiming

`ResearchAttemptRepository.claim_queued_attempt(worker_id)`:
```sql
UPDATE research_attempts
SET status = 'running', worker_id = ?, started_at = ?
WHERE status = 'queued'
  AND attempt_id = (
    SELECT attempt_id FROM research_attempts
    WHERE status = 'queued'
    ORDER BY created_at ASC LIMIT 1
  )
```
Returns the claimed attempt or `None` if no queued attempt exists.

### Double-Claim Prevention

The atomic `UPDATE ... WHERE status = 'queued'` combined with SQLite's single-writer model ensures only one worker claims any given attempt. Verified by `tests/app/test_research_run_worker.py::test_double_claim_blocked`.

### Execution Flow

1. `worker` claims attempt (queued → running)
2. `ResearchExecutionService.execute_run()` is invoked:
   a. Load snapshot via `SnapshotLoader`
   b. Build AgentX config via `SettingsConfigBuilder`
   c. Build retrieval gateway via `SnapshotHybridRetrievalGateway`
   d. Inject state and invoke `deep_researcher` graph
   e. Capture results and persist as `research_run_artifacts`
   f. Update run status and create result message via `ConversationLinkService`
3. On success: attempt → completed, run → completed
4. On failure: attempt → failed, run → failed, error_code/error_message captured

### Heartbeat & Interruption Detection

Workers update `heartbeat_at` periodically. Stale heartbeats (configurable threshold) are detected as interrupted by the repository layer. Verified by `tests/app/test_research_run_worker.py::test_interrupted_worker_detectable`.

### Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `AGENTX_WORKER_ID` | `worker-{pid}` | Unique worker identifier |
| `AGENTX_WORKER_POLL_INTERVAL` | `2` | Seconds between polls |

---

## 6. Execution Flow Diagram

```
User/API
  │
  ▼
POST /research-runs (snapshot_id, conversation_id, ...)
  │
  ▼
ResearchRunService.create_run()
  ├── Load & validate snapshot (SnapshotLoader)
  ├── Create research_runs row (status=queued)
  ├── Create research_attempts row (attempt_number=1, status=queued)
  ├── Create research_run_events row (event_type=run_queued, sequence=0)
  └── Return run_id
       │
       ▼
  Worker polls, claims attempt (queued → running)
       │
       ▼
  ResearchExecutionService.execute_run()
       │
       ├── [Event] snapshot_validation_started
       ├── Load snapshot → validate schema_version, compiler_version, checksum
       ├── [Event] snapshot_validated
       │
       ├── [Event] source_scope_validation_started
       ├── Build RetrievalGateway (SnapshotHybridRetrievalGateway)
       ├── [Event] source_scope_validated
       │
       ├── [Event] settings_loaded
       ├── Load settings → SettingsConfigBuilder → AgentX Configuration
       │
       ├── Build state dict:
       │   state["research_brief"] = snapshot.research_brief_override
       │   state["coverage_plan"] = snapshot.coverage_plan_override (reconstructed)
       │   state["snapshot_id"] = snapshot.snapshot_id
       │   state["workspace_id"] = workspace_id
       │   state["run_id"] = run_id
       │
       ├── [Event] coverage_validated
       ├── Build AgentXResearchEngine with precomputed_coverage_plan
       ├── Invoke deep_researcher graph
       │   ├── clarify_with_user → SKIP (snapshot mode)
       │   ├── write_research_brief → SKIP (use snapshot brief)
       │   ├── research_supervisor → DAG execution
       │   │   └── AgentXResearchEngine.run()
       │   │       ├── _plan_coverage() → uses precomputed_coverage_plan (no LLM)
       │   │       ├── _plan_dag() → LLM (with injected coverage)
       │   │       ├── _execute_dag() → async DAG tasks
       │   │       ├── _build_coverage_controlled_artifacts()
       │   │       └── _build_result() → 30+ result fields
       │   └── final_report_generation → LLM writing
       │
       ├── [Event] report_generated
       ├── Persist artifacts:
       │   ├── compiled_input (snapshot metadata)
       │   ├── dag_plan
       │   ├── dag_execution_trace
       │   ├── coverage_evidence_pack
       │   ├── coverage_trace
       │   ├── synthesis_findings
       │   ├── final_report
       │   ├── run_manifest
       │   └── engine_result (full result dict)
       │
       ├── [Event] run_completed
       ├── Update run: status=completed, outcome=complete|partial|insufficient
       ├── Update attempt: status=completed, metrics_json populated
       │
       └── ConversationLinkService:
           ├── Create result message in conversation
           ├── Update conversation.run_id, conversation.report_id
           └── Update run.result_message_id
```

---

## 7. Retrieval Gateway Design

### SnapshotHybridRetrievalGateway

Located at `infrastructure/retrieval_gateway.py:31`.

**Constructor**:
```python
SnapshotHybridRetrievalGateway(
    workspace_id: str,
    evidence_store: EvidenceStore,
    allowed_document_ids: list[str],     # from snapshot.source_scope
    allow_external_search: bool,          # from source policy
)
```

**Retrieve Method Signature**:
```python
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
) -> list[dict[str, Any]]
```

### Retrieval Modes

| Mode | `allow_external_search` | Behavior |
|------|------------------------|----------|
| Workspace-only | `False` | Only documents in `allowed_document_ids` + workspace evidence store |
| Hybrid | `True` | Workspace documents + external web search (Tavily/scholar) |

### Deduplication

When hybrid mode is active, workspace results take priority over external results when the same canonical URL appears in both sources. Verified by `tests/app/test_snapshot_hybrid_retrieval.py::test_dedup_prefers_workspace`.

### Document ID Gating

Every retrieval result is filtered against `allowed_document_ids`. Results not matching any allowed ID are discarded with a trace log entry. Verified by `tests/app/test_snapshot_hybrid_retrieval.py::test_retrieve_only_allowed_document_ids`.

### Workspace Origin Marking

All retrieval results carry `origin: "workspace"` or `origin: "external"` in metadata for traceability. Verified by `tests/app/test_snapshot_hybrid_retrieval.py::test_origin_marked_workspace`.

---

## 8. Evidence Store Isolation

### Per-Run Evidence Paths

Each run attempt gets a dedicated evidence store path resolved by `RunPathResolver`:

```
{workspace_root}/workspaces/{workspace_id}/runs/{run_id}/attempts/{attempt_id}/evidence/evidence.db
```

### Retry Isolation

Retry attempts create new evidence stores in new attempt directories:
```
{workspace_root}/workspaces/{workspace_id}/runs/{run_id}/attempts/{attempt_id_2}/evidence/evidence.db
```

Verified by:
- `tests/core/test_per_run_evidence_isolation.py::test_two_runs_different_evidence_stores`
- `tests/core/test_per_run_evidence_isolation.py::test_retry_creates_new_evidence_store`
- `tests/core/test_per_run_evidence_isolation.py::test_run_a_evidence_not_visible_from_run_b`

### Path Resolution

`RunPathResolver` at `infrastructure/run_path_resolver.py`:
```python
run_dir(workspace_id, run_id) → "{root}/workspaces/{wid}/runs/{run_id}"
attempt_dir(workspace_id, run_id, attempt_number) → "{run_dir}/attempts/{attempt_number}"
evidence_store_path(...) → "{attempt_dir}/evidence/evidence.db"
trace_dir(...) → "{attempt_dir}/traces"
artifact_dir(...) → "{attempt_dir}/artifacts"
```
