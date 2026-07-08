# Phase 6 Closure Test Plan

**Date**: 2026-06-26
**Target**: Full Phase 6 closure verification
**Mode**: Automated + Manual Smoke

---

## 1. Test Scope

### 1.1 Phase 6 Specific Tests (10 files, 74 tests)

| # | Test File | Tests | Area |
|---|-----------|------:|------|
| 1 | `tests/app/test_phase6_migrations.py` | 12 | Revision 7 migration: create 8 tables, unique constraints, FK, cascade, idempotent, downgrade |
| 2 | `tests/app/test_phase6_api.py` | 9 | HTTP API: lineage, rerun options, coverage/task reruns, report versions, verifications, follow-up |
| 3 | `tests/app/test_phase6_transactions.py` | 4 | Atomic transactions: relation+derivation, version+source, verification+findings, multiple findings |
| 4 | `tests/app/test_phase6_workspace_isolation.py` | 4 | Cross-workspace: lineage, derivation, report version, rerun linking |
| 5 | `tests/app/test_child_snapshot_compiler.py` | 6 | Child snapshot compilation: coverage, task, errors, deps, brief |
| 6 | `tests/app/test_coverage_rerun_service.py` | 6 | Coverage rerun: missing, weak, contradicted, empty reject, nonexistent, independence |
| 7 | `tests/app/test_task_rerun_service.py` | 5 | Task rerun: failed, degraded, empty reject, nonexistent, tree preservation |
| 8 | `tests/app/test_research_run_lineage.py` | 8 | Lineage: create, cycle prevent, single parent, parent get, depth, root/children, nonexistent, no relation |
| 9 | `tests/app/test_report_version_repository.py` | 6 | Report versions: create, list, uniqueness (version_number, source_set_checksum), sources, latest |
| 10 | `tests/app/test_global_evidence_ref.py` | 4 | GlobalEvidenceRef: creation, evref:// format, dict parsing, equality |

### 1.2 Full Regression

| Suite | Tests | Scope |
|-------|------:|-------|
| `tests/app/` (all phases) | Part of 377 | All app-layer tests (Phase 2-6) |
| `tests/core/` (regression) | 184 | All core engine tests |

### 1.3 Smoke Tests

| # | Test | Description |
|---|------|-------------|
| S1 | API flow verification | Plan → Coverage → Snapshot → Run → Rerun → Child Run → Report Version |
| S2 | Verifier Lite flow | Report Version → Verification Run → Findings |

---

## 2. Quality Gates

### Gate 1: Phase 6 Tests

```bash
uv run pytest tests/app/test_phase6_migrations.py \
  tests/app/test_phase6_api.py \
  tests/app/test_phase6_transactions.py \
  tests/app/test_phase6_workspace_isolation.py \
  tests/app/test_child_snapshot_compiler.py \
  tests/app/test_coverage_rerun_service.py \
  tests/app/test_task_rerun_service.py \
  tests/app/test_research_run_lineage.py \
  tests/app/test_report_version_repository.py \
  tests/app/test_global_evidence_ref.py \
  -v
```

**Pass criteria**: 74 passed, 0 failed, 0 errors

### Gate 2: Full Test Suite

```bash
uv run pytest -v
```

**Pass criteria**: 377 passed, 0 failed, 0 errors

### Gate 3: Core Regression

```bash
uv run pytest tests/core/ -v
```

**Pass criteria**: 184 passed, 0 xfailed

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
python -c "
from open_deep_research_app.db.migrations import run_migrations
run_migrations()
from open_deep_research_app.db.app_db import get_connection
conn = get_connection()
row = conn.execute('SELECT value FROM app_metadata WHERE key = ?', ('schema_version',)).fetchone()
print(f'schema_version: {row[\"value\"]}')
for table in [
    'research_run_relations', 'research_snapshot_derivations',
    'report_versions', 'report_version_sources', 'report_version_artifacts',
    'report_followup_contexts', 'verification_runs', 'verification_findings'
]:
    conn.execute(f'SELECT 1 FROM {table} LIMIT 0')
    print(f'  Table {table}: OK')
conn.close()
"
```

**Pass criteria**: schema_version = "7", all 8 tables accessible

### Gate 7: API Schema Health

```bash
python -c "
from open_deep_research_app.main import app
routes = [(list(r.methods)[0] if hasattr(r, 'methods') and r.methods else '?', r.path) for r in app.routes if hasattr(r, 'methods')]
# Count progression + review endpoints
prog = [(m, p) for (m, p) in routes if any(kw in p for kw in ['rerun', 'lineage', 'report-version', 'follow-up', 'verification', 'coverage-rerun', 'task-rerun', 'report-', 'verif']))]
review = [(m, p) for (m, p) in routes if 'report-' in p or 'verif' in p]
print(f'Phase 6 endpoints: {len(prog)}')
"
```

**Pass criteria**: 22+ Phase 6 endpoints registered

---

## 3. Smoke Test Plan (Manual)

### S1: API Flow Verification

**Prerequisites**: Clean app database, test workspace with completed research run

**Steps**:

1. Create test workspace and complete a research run (Phases 4-5)
2. GET `/api/research-runs/{run_id}/rerun-options` → verify available strategies returned
3. POST `/api/research-runs/{run_id}/coverage-reruns` with target coverage IDs → verify `201 Created`, `child_run_id` returned
4. GET `/api/research-runs/{child_run_id}/lineage` → verify `root_run_id` equals parent, `parent_run_id` equals parent
5. GET `/api/research-runs/{child_run_id}` → verify `status = queued`
6. POST `/api/research-runs/{root_run_id}/report-versions` with `[parent_run_id, child_run_id]` → verify `201 Created`
7. GET `/api/report-versions/{report_version_id}` → verify `version_number = 1`, `source_set_checksum` non-null
8. POST `/api/report-versions/{report_version_id}/verifications` with `verifier_mode = deterministic_lite` → verify `201 Created`
9. GET `/api/verifications/{verification_run_id}/findings` → verify findings list returned

**Pass criteria**: All 9 steps pass

### S2: Verifier Lite Flow

**Prerequisites**: Completed report version

**Steps**:

1. Create verification run with `deterministic_lite` mode
2. Verify status transitions to `completed`
3. Verify findings returned with correct `finding_type`, `severity`, `confidence`
4. Verify `suggested_action_json` present on findings requiring action

**Pass criteria**: All verification modes produce valid findings

---

## 4. Run Commands Summary

```bash
# Full closure verification
uv run pytest tests/app/test_phase6_*.py tests/app/test_child_snapshot_*.py \
  tests/app/test_coverage_rerun_*.py tests/app/test_task_rerun_*.py \
  tests/app/test_research_run_lineage.py tests/app/test_report_version_*.py \
  tests/app/test_global_evidence_ref.py -v --tb=short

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
| Phase 6 tests | 74 passed |
| Full tests/app + core | 377 passed |
| Core regression | 184 passed, 0 xfailed |
| Ruff | 0 errors |
| Compileall | Passed |
| Migration (revision 7) | schema_version = "7" |
| API routes | 22+ endpoints registered |
| Smoke test S1 | 9 assertions passed |
| Smoke test S2 | Verification modes produce valid findings |
