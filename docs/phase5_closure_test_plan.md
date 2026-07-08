# Phase 5 Closure Test Plan

**Date**: 2026-06-26
**Target**: Full Phase 5 closure verification
**Mode**: Automated + Manual Smoke

---

## 1. Test Scope

### 1.1 Phase 5 Specific Tests (17 files, 136 tests)

| # | Test File | Tests | Area |
|---|-----------|------:|------|
| 1 | `tests/app/test_research_run_migrations.py` | 8 | Revision 6 migration: create, idempotent, downgrade, cascade |
| 2 | `tests/app/test_research_run_domain.py` | 16 | Domain models + state machine transitions |
| 3 | `tests/app/test_research_run_repository.py` | 26 | Repository CRUD + lock-based transitions |
| 4 | `tests/app/test_research_run_service.py` | 13 | Service orchestration + error handling |
| 5 | `tests/app/test_research_run_api.py` | 8 | HTTP API: create, get, list, cancel, retry, 404 |
| 6 | `tests/app/test_research_run_isolation.py` | 10 | Workspace + run data isolation |
| 7 | `tests/app/test_research_run_worker.py` | 6 | Worker claim, execute, cancel, interrupt |
| 8 | `tests/app/test_research_run_conversation_link.py` | 6 | Conversation back-link on run completion |
| 9 | `tests/app/test_research_run_transactions.py` | 5 | Atomic operations |
| 10 | `tests/app/test_run_path_resolver.py` | 4 | Path generation for runs/attempts |
| 11 | `tests/app/test_snapshot_loader.py` | 6 | Snapshot load + validation |
| 12 | `tests/app/test_settings_config_builder.py` | 4 | Settings → AgentX config mapping |
| 13 | `tests/app/test_snapshot_execution_adapter.py` | 5 | Snapshot → AgentX injection |
| 14 | `tests/app/test_snapshot_hybrid_retrieval.py` | 5 | Retrieval gateway with document gating |
| 15 | `tests/core/test_precomputed_coverage_execution.py` | 5 | Engine precomputed_coverage_plan parameter |
| 16 | `tests/core/test_snapshot_agentx_execution.py` | 4 | End-to-end snapshot execution |
| 17 | `tests/core/test_per_run_evidence_isolation.py` | 5 | Per-run evidence store separation |

### 1.2 Full Regression (311 tests)

| Suite | Tests | Scope |
|-------|------:|-------|
| `tests/app/` | 189 | All app-layer tests (Phase 2-5) |
| `tests/core/` | 122 | All core engine tests |

### 1.3 Smoke Tests (2)

| # | Test | Description |
|---|------|-------------|
| S1 | `test_full_smoke_chain` | Plan → Coverage → Snapshot → Run → Execution → Artifacts → Conversation (full chain, 12 assertions) |
| S2 | `test_app_startup` | FastAPI app boots and serves health endpoint |

---

## 2. Quality Gates

### Gate 1: Phase 5 Tests

```bash
uv run pytest tests/app/test_research_run_*.py \
  tests/app/test_snapshot_*.py \
  tests/app/test_settings_config_*.py \
  tests/app/test_run_path_*.py \
  tests/core/test_precomputed_*.py \
  tests/core/test_snapshot_agentx*.py \
  tests/core/test_per_run_*.py \
  -v
```

**Pass criteria**: 136 passed, 0 failed, 0 errors

### Gate 2: Full Test Suite

```bash
uv run pytest -v
```

**Pass criteria**: 313 passed (311 + 2 smoke), 0 failed, 0 errors

### Gate 3: Core Regression

```bash
uv run pytest tests/core/ -v
```

**Pass criteria**: 173 passed, 0 xfailed

### Gate 4: Lint

```bash
uv run ruff check src tests scripts
```

**Pass criteria**: 0 errors

### Gate 5: Compile Check

```bash
python -m compileall src/
```

**Pass criteria**: No SyntaxErrors

### Gate 6: Migration Health

```bash
# Verify revision 6 exists in app_metadata
python -c "
from open_deep_research_app.db.migrations import run_migrations
run_migrations()
from open_deep_research_app.db.app_db import get_connection
conn = get_connection()
row = conn.execute('SELECT value FROM app_metadata WHERE key = ?', ('schema_version',)).fetchone()
print(f'schema_version: {row[\"value\"]}')
# Verify all 4 tables exist
for table in ['research_runs', 'research_attempts', 'research_run_events', 'research_run_artifacts']:
    conn.execute(f'SELECT 1 FROM {table} LIMIT 0')
    print(f'  Table {table}: OK')
conn.close()
"
```

**Pass criteria**: schema_version = "6", all 4 tables accessible

### Gate 7: API Schema Health

```bash
# Verify all 10 endpoints are registered
python -c "
from open_deep_research_app.main import app
routes = [(r.methods, r.path) for r in app.routes if hasattr(r, 'methods')]
research_routes = [(m, p) for (m, p) in routes if 'research-runs' in p]
print(f'Research run routes: {len(research_routes)}')
for methods, path in sorted(research_routes):
    print(f'  {methods} {path}')
"
```

**Pass criteria**: 10 routes, covering all CRUD + retry + cancel + report

---

## 3. Smoke Test Plan (Manual)

### S1: Full Chain Smoke Test

**Prerequisites**: Clean app database, test workspace with snapshot

**Steps**:

1. Create test workspace
2. Create research plan + confirm
3. Create coverage plan + confirm
4. Compile snapshot (POST /research-input-snapshots)
5. Create run (POST /research-runs) → verify `status: "queued"`, `attempt_number: 1`
6. Verify attempt created (GET /attempts) → verify `status: "queued"`
7. Verify event created (GET /events) → verify `event_type: "run_queued"`, `sequence_number: 0`
8. Start worker → claims attempt → status transitions to `running`
9. Verify execution events: snapshot_validated, coverage_validated, report_generated
10. Verify run completes → `status: "completed"`, `outcome` populated
11. Verify artifacts (GET /artifacts) → at least: final_report, coverage_evidence_pack, dag_execution_trace
12. Verify final report (GET /report) → contains content_text
13. Verify conversation link → result message created in conversation

**Pass criteria**: All 12 assertions pass

### S2: App Startup Health

```bash
# Start app, check health
uv run uvicorn open_deep_research_app.main:app --port 9999 &
sleep 2
curl -s http://localhost:9999/api/health | python -m json.tool
kill %1
```

**Pass criteria**: Returns `{"status": "ok"}` with valid JSON

---

## 4. Run Commands Summary

```bash
# Full closure verification
uv run pytest tests/app/test_research_run_*.py tests/app/test_snapshot_*.py tests/app/test_settings_config_*.py tests/app/test_run_path_*.py tests/core/test_precomputed_*.py tests/core/test_snapshot_agentx*.py tests/core/test_per_run_*.py -v --tb=short

# Full regression
uv run pytest -v --tb=short

# Core only
uv run pytest tests/core/ -v --tb=short

# Lint
uv run ruff check src tests scripts

# Compile
python -m compileall src/

# Full quality check
./scripts/check_quality.sh
```

---

## 5. Expected Results

| Gate | Expected |
|------|----------|
| Phase 5 tests | 136 passed |
| Full tests/app + core | 313 passed |
| Core regression | 173 passed, 0 xfailed |
| Ruff | 0 errors |
| Compileall | Passed |
| Migration (revision 6) | schema_version = "6" |
| API routes | 10 endpoints registered |
| Smoke test S1 | 12 assertions passed |
| Smoke test S2 | health endpoint OK |
