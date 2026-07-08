# Phase 5 Research Run Backend Progress

**Date**: 2026-06-26
**Status**: Complete
**Branch**: `research-workspace-mvp`
**Git Tag**: `phase4-research-control-complete`
**Base Commit**: `5c0a4f7`

---

## 1. Phase 5.0A — Pre-Implementation Audit

**Duration**: 2026-06-26

### Deliverables

- `docs/phase5_preimplementation_code_audit.md` — Complete codebase analysis
- `docs/phase5_review_file_manifest.md` — All reviewed files
- `docs/phase5_test_inventory.md` — Test coverage baseline

### Key Findings

- No `research_runs` table existed — must be created (revision 6)
- Two pre-existing xfail tests identified (root cause: `search_provider_chain` API change)
- 7 open questions categorized and resolved
- All injection points mapped with exact `file:line` references
- 13-item minimum MVP scope defined

---

## 2. Phase 5.1 — Database & Domain Models

### Migration: Revision 6

File: `src/open_deep_research_app/db/migrations.py` (lines 525-661)

**Tables Created (4)**:
| Table | Columns | Indexes |
|-------|---------|---------|
| `research_runs` | 19 | 3 (workspace, status, idempotency) |
| `research_attempts` | 20 | 2 (run+attempt_number, status) |
| `research_run_events` | 7 | 1 (run+sequence) |
| `research_run_artifacts` | 10 | 2 (run+created, run+type) |

**Key Design Decisions**:
- `research_run_id` (TEXT PK) — not auto-increment, uses prefixed UUID
- `idempotency_key` partial unique index (WHERE NOT NULL)
- Cascade delete via application-layer triggers
- Downgrade support (full reverse SQL)

### Domain Models (6 files)

| File | Contents |
|------|----------|
| `domain/enums.py` | 5 enums: `ResearchRunStatus` (6 values), `ResearchRunOutcome` (3 values), `ResearchAttemptStatus` (6 values), `ResearchArtifactType` (12 values), `ResearchRunEventType` (19 values) |
| `domain/models.py` | 4 Pydantic models: `ResearchRun`, `ResearchRunAttempt`, `ResearchRunEvent`, `ResearchRunArtifact` |
| `domain/transitions.py` | State machines for Run (6 nodes, 13 edges) and Attempt (6 nodes, 8 edges); guard functions |
| `domain/errors.py` | Domain exceptions: `RunNotFoundError`, `InvalidTransitionError`, `SnapshotValidationError`, `CrossWorkspaceError`, `ArchivedWorkspaceError`, `RunNotRetryableError`, `RunNotCancelableError` |
| `domain/canonical.py` | Canonical values: run_id prefix, artifact schema version |

---

## 3. Phase 5.2 — Repository & Service Layer

### Repositories

`infrastructure/repositories.py`:
- `ResearchRunRepository` (26 tests):
  - `create_run()`, `get_run()`, `list_runs_by_workspace()`
  - `transition_status()` — lock-based state transitions
  - `mark_retry()`, `mark_cancel()`, `update_after_completion()`
- `ResearchAttemptRepository`:
  - `create_attempt()`, `get_attempt()`, `list_by_run()`
  - `claim_queued_attempt()` — atomic claim with `UPDATE ... WHERE status = 'queued'`
  - `mark_completed()`, `mark_failed()`, `mark_interrupted()`
- `ResearchEventRepository`:
  - `append_event()` — auto-incrementing sequence_number
  - `list_by_run()`
- `ResearchArtifactRepository`:
  - `create_artifact()`, `get_artifact()`, `list_by_run()`

### Run Service

`application/run_service.py` (13 tests):
- `create_run()` — validates snapshot, workspace, creates run + attempt + event
- `get_run()`, `list_runs()` — workspace-scoped queries
- `retry_run()` — creates new attempt with incremented number
- `cancel_run()` — validates cancelable state
- `get_attempts()`, `get_events()`, `get_artifacts()`, `get_artifact()`
- Cross-workspace enforcement on all operations

### Transaction Support

`tests/app/test_research_run_transactions.py` (5 tests):
- Atomic create (run + attempt + event in one logical transaction)
- Atomic claim (SELECT + UPDATE in one operation)
- Complete persist (run update + attempt update + artifact insert)
- Retry preserves old attempts
- Cancel rollback on failure

---

## 4. Phase 5.3 — API Layer

### Routes File

`research_runs/api/routes.py` (324 lines, 10 endpoints):

| Endpoint | Handler |
|----------|---------|
| `POST /research-runs` | `create_run()` |
| `GET /research-runs` | `list_runs()` |
| `GET /research-runs/{id}` | `get_run()` |
| `GET /research-runs/{id}/attempts` | `get_attempts()` |
| `GET /research-runs/{id}/events` | `get_run_events()` |
| `GET /research-runs/{id}/artifacts` | `get_artifacts()` |
| `GET /research-runs/{id}/artifacts/{aid}` | `get_artifact_detail()` |
| `GET /research-runs/{id}/report` | `get_report()` |
| `POST /research-runs/{id}/retry` | `retry_run()` |
| `POST /research-runs/{id}/cancel` | `cancel_run()` |

### Schemas File

`research_runs/api/schemas.py` (196 lines, 8 response models):
- `CreateRunRequest` — snapshot_id, conversation_id, trigger_message_id, idempotency_key
- `RunResponse` — full 20-field response with domain → response mapping
- `RunListResponse` — wrapper with `runs` list
- `AttemptResponse` — full attempt detail with paths and metrics
- `EventResponse` — event detail with sequence and payload
- `ArtifactResponse` — artifact content and metadata
- `ReportResponse` — simplified report view
- `CancelResponse`, `RetryResponse` — action confirmation

---

## 5. Phase 5.4 — Snapshot Injection & AgentX Bridge

### Snapshot Loader

`infrastructure/snapshot_loader.py` (6 tests):
- Loads `ResearchInputSnapshot` from app DB by snapshot_id
- Validates `schema_version == "1.0"` and `compiler_version == "phase4-compiler-v1"`
- Validates checksum integrity
- Extracts frozen source scope (`SourceScopeSnapshot`)
- Extracts `coverage_id_map` from `coverage_plan_override`
- Cross-workspace access prevention
- Rejects wrong schema version and checksum mismatch

### Settings Config Builder

`infrastructure/settings_config_builder.py` (4 tests):
- Loads snapped workspace settings by `settings_version_id`
- Applies profile overrides (`RAG_PROFILE_OVERRIDES`)
- Merges settings defaults
- Forces DAG mode = `True` (no baseline path in snapshot mode)
- Forces coverage planner = `False` (coverage from snapshot, not LLM)
- Propagates input paths (evidence_store_path, trace_dir)

### Snapshot Execution Adapter

`application/snapshot_execution_adapter.py` (5 tests):
- Builds state dict from snapshot:
  - `state["research_brief"]` = snapshot.research_brief_override
  - `state["coverage_plan"]` = reconstructed CoreCoveragePlan
  - `state["snapshot_id"]`
  - `state["workspace_id"]`
  - `state["run_id"]`
- Builds `AgentXResearchEngine` with `precomputed_coverage_plan` parameter
- Coverage planner LLM is NOT called (bypass verified)
- Coverage validator IS called (quality gate)
- DAG mode enforced by config

### Core AgentX Changes

`src/open_deep_research/engine/research_engine.py`:
- New constructor parameter `precomputed_coverage_plan: CoveragePlan | None = None` (line 117)
- `_plan_coverage()` bypass logic at lines 269-275:
  - If `precomputed_coverage_plan` is not None → validate, write trace, return (NO LLM call)
  - If None → fall back to LLM-based coverage planner (original behavior)
- Null precomputed_coverage_plan falls back to LLM planner (backward compatible)

---

## 6. Phase 5.5 — Worker, Retrieval Gateway & Conversation Link

### Worker

`worker.py` (201 lines, 6 tests):
- `main_loop()` — infinite polling with configurable interval
- Atomic claim: `claim_queued_attempt(worker_id)` at repository level
- Double-claim prevention via SQLite single-writer model
- Heartbeat updates for liveness detection
- Interrupted worker detection via stale heartbeat
- Cancel awareness: checks `run.status == 'cancel_requested'` during execution
- Error capture: `error_code`, `error_message`, `failure_phase` written on failure

### Retrieval Gateway

`infrastructure/retrieval_gateway.py` (120 lines, 5 tests):
- `SnapshotHybridRetrievalGateway` — workspace + external hybrid search
- Document ID gating: filters results against `allowed_document_ids` from snapshot
- Dual mode: workspace-only (`allow_external_search=False`) or hybrid (`True`)
- Workspace origin marking on all results
- Deduplication: workspace results preferred over external for same URL
- Async retrieval protocol supporting `task_id`, `coverage_ids`, `preferred_source_families`

### Conversation Link Service

`application/conversation_link_service.py` (6 tests):
- Creates result message in conversation on successful run completion
- Updates `conversation.run_id` and `conversation.report_id` after run
- Updates `run.result_message_id` for bidirectional reference
- `context_refs` in result message contain run_id and report references
- Cross-workspace conversation access rejected
- Failed runs produce no result message (no partial reports)

### Run Path Resolver

`infrastructure/run_path_resolver.py` (4 tests):
- `run_dir(workspace_id, run_id)` → `{root}/workspaces/{wid}/runs/{run_id}`
- `attempt_dir(...)` → `{run_dir}/attempts/{attempt_number}`
- `evidence_store_path(...)` → `{attempt_dir}/evidence/evidence.db`
- `trace_dir(...)` → `{attempt_dir}/traces`
- `artifact_dir(...)` → `{attempt_dir}/artifacts`
- Retry creates new attempt directory
- Unique paths per run (no collision)

### Per-Run Evidence Isolation

`tests/core/test_per_run_evidence_isolation.py` (5 tests):
- Separate evidence stores per run (no shared evidence.db)
- Cross-run evidence invisibility
- Retry creates new evidence store (clean slate)
- Evidence rows tagged with task_id and coverage metadata
- Unique evidence store paths guaranteed by `RunPathResolver`

---

## 7. Files Summary

### Files Created (23 source files)

```
src/open_deep_research_app/research_runs/__init__.py
src/open_deep_research_app/research_runs/domain/__init__.py
src/open_deep_research_app/research_runs/domain/enums.py
src/open_deep_research_app/research_runs/domain/models.py
src/open_deep_research_app/research_runs/domain/transitions.py
src/open_deep_research_app/research_runs/domain/errors.py
src/open_deep_research_app/research_runs/domain/canonical.py
src/open_deep_research_app/research_runs/application/__init__.py
src/open_deep_research_app/research_runs/application/run_service.py
src/open_deep_research_app/research_runs/application/execution_service.py
src/open_deep_research_app/research_runs/application/snapshot_execution_adapter.py
src/open_deep_research_app/research_runs/application/conversation_link_service.py
src/open_deep_research_app/research_runs/application/artifact_service.py
src/open_deep_research_app/research_runs/infrastructure/__init__.py
src/open_deep_research_app/research_runs/infrastructure/repositories.py
src/open_deep_research_app/research_runs/infrastructure/run_path_resolver.py
src/open_deep_research_app/research_runs/infrastructure/snapshot_loader.py
src/open_deep_research_app/research_runs/infrastructure/settings_config_builder.py
src/open_deep_research_app/research_runs/infrastructure/retrieval_gateway.py
src/open_deep_research_app/research_runs/api/__init__.py
src/open_deep_research_app/research_runs/api/routes.py
src/open_deep_research_app/research_runs/api/schemas.py
src/open_deep_research_app/research_runs/worker.py
```

### Files Modified (2 core engine files)

| File | Change |
|------|--------|
| `src/open_deep_research/engine/research_engine.py` | Added `precomputed_coverage_plan` parameter + bypass logic in `_plan_coverage()` |
| `src/open_deep_research_app/db/migrations.py` | Added revision 6 migration (4 tables, downgrade support) |

### Test Files (17 files, 136 tests)

| File | Tests | Layer |
|------|------:|-------|
| `tests/app/test_research_run_migrations.py` | 8 | L1 Migration |
| `tests/app/test_research_run_domain.py` | 16 | L1 Domain |
| `tests/app/test_research_run_repository.py` | 26 | L2 Repository |
| `tests/app/test_research_run_service.py` | 13 | L2 Service |
| `tests/app/test_research_run_api.py` | 8 | L3 API |
| `tests/app/test_research_run_isolation.py` | 10 | L2 Isolation |
| `tests/app/test_research_run_worker.py` | 6 | L2 Worker |
| `tests/app/test_research_run_conversation_link.py` | 6 | L2 Conversation |
| `tests/app/test_research_run_transactions.py` | 5 | L2 Transactions |
| `tests/app/test_run_path_resolver.py` | 4 | L1 Infrastructure |
| `tests/app/test_snapshot_loader.py` | 6 | L2 Snapshot |
| `tests/app/test_settings_config_builder.py` | 4 | L2 Config |
| `tests/app/test_snapshot_execution_adapter.py` | 5 | L2 Execution |
| `tests/app/test_snapshot_hybrid_retrieval.py` | 5 | L2 Retrieval |
| `tests/core/test_precomputed_coverage_execution.py` | 5 | L2 Core |
| `tests/core/test_snapshot_agentx_execution.py` | 4 | L2 Core |
| `tests/core/test_per_run_evidence_isolation.py` | 5 | L2 Evidence |

### Total Lines of Code (estimated)

- Source: ~4,000 lines (23 files)
- Tests: ~3,500 lines (17 files)
- Documentation: ~2,500 lines (9 docs)

---

## 8. Quality Gates

| Gate | Result | Evidence |
|------|--------|----------|
| Phase 5 specific tests | 136 passed | All 17 test files |
| Full tests/app + core | 313 passed | 311 + 2 smoke tests |
| Core regression | 173 passed, 0 xfailed | Full core suite |
| Ruff lint | 0 errors | `uv run ruff check src tests scripts` |
| Compileall | Passed | No syntax errors |
| App DB revision | 6 | Migration applied clean |
| API endpoints functional | 10/10 | All HTTP tests pass |
| Workspace isolation | Verified | Cross-workspace rejection tests |
| State machine correctness | Verified | All transitions tested |
| Snapshot integrity | Verified | Checksum, version, cross-workspace checks |

---

## 9. Known Limitations

1. **Real LLM execution deferred**: Snapshot → AgentX → DAG execution with real LLM calls requires actual API keys and incurs cost. All tests use mock/deterministic paths.

2. **Single worker only**: The SQLite-based polling worker does not support horizontal scaling. This is adequate for MVP but requires PostgreSQL migration for multi-worker support.

3. **No live settings refresh**: Settings are frozen at snapshot compile time. If a user changes settings after compilation but before execution, the old settings are used.

4. **Evidence GC not implemented**: Failed/canceled run evidence stores are not cleaned up. This will be addressed in a future phase.

5. **No streaming progress**: Run progress is only available through polling the events endpoint. No WebSocket/SSE streaming is implemented.
