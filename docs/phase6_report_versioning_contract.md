# Phase 6 Report Versioning Contract

**Date**: 2026-06-26
**Status**: Final / Frozen
**Report Version Schema**: 1.0
**Source Set Checksum Algorithm**: Deterministic hash of `{[run_id]: [artifact_checksum, ...]}`

---

## 1. Overview

Report versioning provides immutable, deterministically reproducible report snapshots across multiple research runs. Each version is keyed by a `source_set_checksum` — the same set of runs, attempts, and artifacts will always produce the same report version.

---

## 2. Source Set Checksum

### 2.1 Algorithm

```
source_set_checksum = SHA256(
    JSON.dumps({
        "root_run_id": root_run_id,
        "sources": [
            {
                "research_run_id": r.run_id,
                "attempt_id": r.attempt_id,
                "report_checksum": r.report_checksum,
                "artifact_checksums": r.artifact_checksums_sorted,
                "source_role": r.source_role,
            }
            for r in sorted(sources, key=lambda r: r.selection_order)
        ]
    })
)
```

### 2.2 Deterministic Properties

- Same `source_set_checksum` → same report version (idempotent)
- Different run selections → different checksum → new version
- Reordering sources → different checksum → new version (if selection_order differs)
- Dropping or adding a source → different checksum → new version

---

## 3. V1 Lazy Materialization

### 3.1 What V1 Contains

V1 is created immediately with NO evidence fetching:
- `source_set_checksum` computed from request
- `status = queued`
- `version_number = 1`
- `parent_report_version_id = None`
- All artifact references (`final_report_artifact_id`, etc.) remain null

### 3.2 When Materialization Happens

- V1 report content is generated lazily when `GET /report-versions/{id}/content` is first called
- OR when the report generation worker picks up the version
- Before materialization: `status = queued`
- During materialization: `status = generating`
- After materialization: `status = completed` with `report_checksum` and `final_report_artifact_id`

### 3.3 Rationale

V1 lazy materialization provides:
- Instant version creation (no waiting for evidence crawling)
- Deterministic version identity (source_set_checksum available immediately)
- Cost efficiency (only generate report content when actually requested)
- Idempotent version creation (same inputs → same version)

---

## 4. Multi-Run Evidence Composition (V2+)

### 4.1 Source Set Construction

For V2+, the source set includes:
1. The `root` run's report and artifacts
2. All child runs' reports and artifacts (from `research_run_relations` tree)
3. Each source has a `source_role`: `root`, `coverage_rerun`, or `task_rerun`

### 4.2 Evidence Aggregation

```
composite_evidence = aggregate_evidence(
    root_run_evidence,
    *[child_run_evidence for child in children],
    merge_strategy="latest_per_coverage_id"  # child evidence overrides parent for same coverage
)
```

### 4.3 Citation Unification

```
composite_citation_map = unify_citations(
    *[run.citation_map for run in all_runs],
    strategy="deduplicate_by_url"
)
```

---

## 5. Version Lifecycle

```
POST /research-runs/{root_run_id}/report-versions
  │  {result_set_run_ids: ["r1", "r2", ...]}
  ▼
ReportVersionService.create_version()
  ├── Build source set from provided run IDs
  ├── Compute source_set_checksum
  ├── Check for existing version with same checksum → return existing (idempotent)
  ├── Determine version_number (latest + 1)
  ├── Create report_versions row
  ├── Create report_version_sources rows (one per run)
  └── Return ReportVersionResponse
  │
  ▼
[Optional: Worker picks up for generation]
  ├── GET items from all source runs' evidence stores
  ├── Aggregate into composite coverage
  ├── Build cross-run evidence index
  ├── Generate composite report via LLM
  ├── Compute report_checksum
  └── Update status → completed
```

---

## 6. Contract Invariants

1. `(root_run_id, version_number)` UNIQUE — no duplicate version numbers per tree
2. `(root_run_id, source_set_checksum)` UNIQUE — same source set produces same version
3. `source_set_checksum` is deterministic — computed before any evidence fetching
4. V1 uses lazy materialization — `status=queued` until first content request
5. V2+ uses multi-run evidence composition — aggregates parent + children
6. `report_version_sources` cascade-deletes with `report_versions` (FK ON DELETE CASCADE)
7. `report_version_artifacts` cascade-deletes with `report_versions` (FK ON DELETE CASCADE)
8. Each `report_version_source` has unique `(report_version_id, research_run_id)`

---

## 7. Verification

| Test | File | Description |
|------|------|-------------|
| `test_create_version` | `tests/app/test_report_version_repository.py` | Create report version |
| `test_list_by_root_run` | `tests/app/test_report_version_repository.py` | List versions per root run |
| `test_unique_version_number_per_root_run` | `tests/app/test_report_version_repository.py` | Version number uniqueness |
| `test_unique_source_set_checksum_per_root_run` | `tests/app/test_report_version_repository.py` | Source set checksum uniqueness |
| `test_version_source_management` | `tests/app/test_report_version_repository.py` | Version source CRUD + ordering |
| `test_get_latest` | `tests/app/test_report_version_repository.py` | Get latest version by root |
| `test_report_version_source_set_atomic_creation` | `tests/app/test_phase6_transactions.py` | Atomic version + source creation |
| `test_unique_constraints_report_versions` | `tests/app/test_phase6_migrations.py` | DB unique constraints |
| `test_unique_constraints_report_version_sources` | `tests/app/test_phase6_migrations.py` | DB source uniqueness |
| `test_cascade_delete_report_version_sources` | `tests/app/test_phase6_migrations.py` | Cascade delete sources |
| `test_report_versions_workspace_scoped_endpoint` | `tests/app/test_phase6_api.py` | API workspace scoping |
| `test_create_report_version_with_nonexistent_run` | `tests/app/test_phase6_api.py` | API error handling |
