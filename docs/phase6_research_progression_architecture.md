# Phase 6 Research Progression Architecture

**Date**: 2026-06-26
**Status**: Implemented
**Source Files**: 43 (research_progression: 20, report_review: 23)
**Test Files**: 10
**App DB Revision**: 7
**Git Tag**: `phase6-research-progression-complete`

---

## 1. Two Bounded Contexts

Phase 6 introduces two new bounded contexts that are deployed on top of Phase 5's research run subsystem:

### 1.1 `research_progression` (20 source files)

Purpose: Multi-run progression — lineage management, targeted reruns, child snapshot compilation, and report version lifecycle.

```
src/open_deep_research_app/research_progression/
├── __init__.py
├── domain/
│   ├── __init__.py
│   ├── enums.py                             # ResearchRunRelationType, SnapshotDerivationType, ReportVersionStatus, SourceRole
│   ├── errors.py                            # LineageError, RerunError, CompilationError
│   ├── evidence_refs.py                     # GlobalEvidenceRef model
│   ├── models.py                            # ResearchRunRelation, SnapshotDerivation, ReportVersion, ReportVersionSource, TargetedCoverageRequest, TargetedTaskRequest
│   └── transitions.py                       # ReportVersion state machine
├── application/
│   ├── __init__.py
│   ├── child_snapshot_compiler.py            # Parent → child snapshot compilation
│   ├── coverage_aggregation_service.py       # Multi-run coverage aggregation
│   ├── lineage_service.py                    # Parent/child tree resolution
│   ├── rerun_options_service.py              # Available rerun strategies
│   └── targeted_rerun_service.py             # Coverage/Task rerun orchestration
├── infrastructure/
│   ├── __init__.py
│   ├── coverage_trace_reader.py              # Read coverage traces from completed runs
│   ├── repositories.py                       # ResearchRunRelation, SnapshotDerivation, ReportVersion, ReportVersionSource repos
│   └── task_trace_reader.py                  # Read DAG task traces from completed runs
└── api/
    ├── __init__.py
    ├── routes.py                             # 15 endpoints
    └── schemas.py                            # Request/response Pydantic models
```

### 1.2 `report_review` (23 source files)

Purpose: Cross-run report synthesis, Verifier Lite, composites, follow-up conversations, and evidence indexing.

```
src/open_deep_research_app/report_review/
├── __init__.py
├── worker.py                                # Report generation worker
├── domain/
│   ├── __init__.py
│   ├── enums.py                             # VerificationRunStatus, VerifierMode, VerificationFindingType, FindingSeverity
│   ├── errors.py                            # VerificationError, CompositeError
│   ├── models.py                            # VerificationRun, VerificationFinding, CompositeReport, FollowupContext
│   └── transitions.py                       # VerificationRun state machine
├── application/
│   ├── __init__.py
│   ├── evidence_index_service.py             # Cross-run evidence index builder
│   ├── followup_context_service.py           # Follow-up conversation context
│   ├── report_generation_service.py          # Report generation orchestration
│   ├── report_version_service.py             # Version lifecycle management
│   └── verifier_lite_service.py              # Verifier Lite (3 modes)
├── infrastructure/
│   ├── __init__.py
│   ├── composite_report_writer_adapter.py    # Multi-run writer input construction
│   ├── existing_audit_adapter.py             # Existing audit → Verifier Lite adapter
│   ├── report_path_resolver.py               # Report artifact path resolution
│   ├── repositories.py                       # VerificationRun, VerificationFinding, FollowupContext repos
│   ├── run_scoped_retrieval_adapter.py        # Run-scoped retrieval for follow-ups
│   └── verifier_gateway.py                   # Verifier Lite gateway
└── api/
    ├── __init__.py
    ├── routes.py                             # 17 endpoints
    └── schemas.py                            # Request/response Pydantic models
```

---

## 2. Database Schema — Revision 7 (8 New Tables)

### 2.1 `research_run_relations`

```
root_run_id TEXT NOT NULL,
parent_run_id TEXT NOT NULL,
child_run_id TEXT NOT NULL UNIQUE,
relation_type TEXT NOT NULL,                -- coverage_rerun | task_rerun
target_coverage_ids_json TEXT NOT NULL DEFAULT '[]',
source_task_ids_json TEXT NOT NULL DEFAULT '[]',
rerun_reason TEXT,
created_at TEXT NOT NULL
```

### 2.2 `research_snapshot_derivations`

```
derivation_id TEXT PRIMARY KEY,
source_run_id TEXT NOT NULL,
parent_snapshot_id TEXT NOT NULL,
child_snapshot_id TEXT NOT NULL UNIQUE,
derivation_type TEXT NOT NULL,              -- targeted_coverage | targeted_task
target_coverage_ids_json TEXT NOT NULL DEFAULT '[]',
included_coverage_ids_json TEXT NOT NULL DEFAULT '[]',
dependency_closure_json TEXT NOT NULL DEFAULT '[]',
source_task_ids_json TEXT NOT NULL DEFAULT '[]',
task_seed_json TEXT NOT NULL DEFAULT '{}',
parent_state_summary_json TEXT NOT NULL DEFAULT '{}',
created_at TEXT NOT NULL
```

### 2.3 `report_versions`

```
report_version_id TEXT PRIMARY KEY,
workspace_id TEXT NOT NULL,
root_run_id TEXT NOT NULL,
version_number INTEGER NOT NULL,            -- UNIQUE(root_run_id, version_number)
parent_report_version_id TEXT,
status TEXT NOT NULL,                       -- queued|generating|completed|failed
source_set_checksum TEXT NOT NULL,          -- UNIQUE(root_run_id, source_set_checksum)
report_checksum TEXT,
final_report_artifact_id TEXT,
composite_coverage_artifact_id TEXT,
evidence_index_artifact_id TEXT,
citation_map_artifact_id TEXT,
created_at TEXT NOT NULL,
updated_at TEXT NOT NULL,
completed_at TEXT
```

### 2.4 `report_version_sources`

```
report_version_source_id TEXT PRIMARY KEY,
report_version_id TEXT NOT NULL,            -- FK → report_versions ON DELETE CASCADE
research_run_id TEXT NOT NULL,
attempt_id TEXT NOT NULL,
source_role TEXT NOT NULL,                  -- root|coverage_rerun|task_rerun
selection_order INTEGER NOT NULL DEFAULT 0,
include_evidence INTEGER NOT NULL DEFAULT 1,
include_trace INTEGER NOT NULL DEFAULT 0,
created_at TEXT NOT NULL,
UNIQUE(report_version_id, research_run_id)
```

### 2.5 `report_version_artifacts`

```
artifact_id TEXT PRIMARY KEY,
report_version_id TEXT NOT NULL,            -- FK → report_versions ON DELETE CASCADE
artifact_type TEXT NOT NULL,
schema_version TEXT NOT NULL DEFAULT '1.0',
content_json TEXT,
content_text TEXT,
file_path TEXT,
checksum TEXT,
metadata_json TEXT,
created_at TEXT NOT NULL
```

### 2.6 `report_followup_contexts`

```
followup_context_id TEXT PRIMARY KEY,
workspace_id TEXT NOT NULL,
conversation_id TEXT NOT NULL UNIQUE,
report_version_id TEXT NOT NULL,
scope_checksum TEXT NOT NULL,
allow_workspace_latest INTEGER NOT NULL DEFAULT 0,
allow_external_search INTEGER NOT NULL DEFAULT 0,
status TEXT NOT NULL,
created_at TEXT NOT NULL,
updated_at TEXT NOT NULL
```

### 2.7 `verification_runs`

```
verification_run_id TEXT PRIMARY KEY,
workspace_id TEXT NOT NULL,
report_version_id TEXT NOT NULL,
status TEXT NOT NULL,
verifier_mode TEXT NOT NULL,                -- deterministic_lite|standard|iterative_retrieval
verifier_version TEXT NOT NULL,             -- "1.0"
source_contract_version TEXT NOT NULL,      -- "1.0"
input_checksum TEXT NOT NULL,
summary_json TEXT,
created_at TEXT NOT NULL,
updated_at TEXT NOT NULL,
started_at TEXT,
completed_at TEXT,
UNIQUE(report_version_id, verifier_mode, verifier_version, input_checksum)
```

### 2.8 `verification_findings`

```
finding_id TEXT PRIMARY KEY,
verification_run_id TEXT NOT NULL,          -- FK → verification_runs ON DELETE CASCADE
finding_type TEXT NOT NULL,                 -- weak_coverage|unsupported_claim|citation_missing
severity TEXT NOT NULL,                     -- info|warning|error|critical
subject_type TEXT NOT NULL,
subject_ref TEXT NOT NULL,
message TEXT NOT NULL,
confidence REAL NOT NULL DEFAULT 0.0,
coverage_ids_json TEXT NOT NULL DEFAULT '[]',
citation_refs_json TEXT NOT NULL DEFAULT '[]',
evidence_refs_json TEXT NOT NULL DEFAULT '[]',
suggested_action_json TEXT,
metadata_json TEXT,
created_at TEXT NOT NULL
```

---

## 3. Data Flow: Parent → Child → Composite

```
                         ┌────────────────────────┐
                         │   Phase 4: Compile      │
                         │   ResearchInputSnapshot │
                         └───────────┬────────────┘
                                     │
                         ┌───────────▼────────────┐
                         │   Phase 5: ResearchRun  │
                         │   Execute AgentX DAG    │
                         └───────────┬────────────┘
                                     │
                    ┌────────────────┼────────────────┐
                    │                │                │
        ┌───────────▼──────┐ ┌──────▼───────┐ ┌─────▼──────────┐
        │ Coverage Rerun   │ │ Task Rerun   │ │ (other reruns) │
        │ (child run 1)    │ │ (child run 2)│ │                │
        └─────────┬────────┘ └──────┬───────┘ └─────┬──────────┘
                  │                 │                │
        ┌─────────▼─────────────────▼────────────────▼──────────┐
        │           Phase 6: ReportVersion (V1, V2, ...)        │
        │  Lazy materialization for V1 / Multi-run for V2+      │
        └────────────────────────┬──────────────────────────────┘
                                 │
                    ┌────────────┼────────────┐
                    │            │            │
        ┌───────────▼──────┐ ┌───▼────────┐ ┌─▼────────────────┐
        │ Composite Report │ │ Verifier   │ │ Follow-up Context│
        │ (multi-run)      │ │ Lite       │ │ (run-scoped)     │
        └──────────────────┘ └────────────┘ └──────────────────┘
```

### Step by Step

1. **User reviews completed run** → GET `/research-runs/{run_id}/rerun-options` shows available strategies
2. **User initiates coverage rerun** → POST `/research-runs/{run_id}/coverage-reruns`
3. **TargetedRerunService** creates `research_run_relations` row + `research_snapshot_derivations` row
4. **ChildSnapshotCompiler** compiles child snapshot from parent + derivation record
5. **Worker** picks up child run, injects child snapshot, executes AgentX DAG
6. **ReportVersionService** creates report version with source set from parent + children
7. **ReportGenerationService** generates composite report (lazy V1 or multi-run V2+)
8. **VerifierLiteService** runs deterministic checks on the report version

---

## 4. Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| `root_run_id` always equals first parent's ID | Enables single-query tree reconstruction without recursive CTEs |
| `child_run_id` UNIQUE constraint | Prevents diamond-shaped DAGs; each child has exactly one parent |
| `source_set_checksum` UNIQUE per root | Idempotent report versioning — same inputs produce same version |
| V1 lazy materialization | No evidence fetching for initial report view; fast first render |
| 3 Verifier Lite modes | `deterministic_lite` runs without LLM; `standard` uses existing audits; `iterative_retrieval` is active search mode |
| `existing_audit_adapter` | Reuses Phase 5 red-blue verification audits without re-running |
| `run_scoped_retrieval_adapter` | Follow-up questions search within the exact evidence set of the run |
| GlobalEvidenceRef (`evref://` scheme) | Universally unique evidence reference across all runs and attempts |
| `report_followup_contexts` 1:1 with conversations | Prevents multiple follow-up contexts per conversation |

---

## 5. State Machines

### 5.1 ReportVersion Status

```
queued → generating → completed
                   → failed
```

### 5.2 VerificationRun Status

```
queued → running → completed
                → failed
```

---

## 6. API Endpoints (22+ across both contexts)

### Research Progression (15 endpoints)

| # | Method | Path |
|---|--------|------|
| 1 | `GET` | `/api/research-runs/{run_id}/lineage` |
| 2 | `GET` | `/api/research-runs/{run_id}/rerun-options` |
| 3 | `POST` | `/api/research-runs/{run_id}/coverage-reruns` |
| 4 | `POST` | `/api/research-runs/{run_id}/task-reruns` |
| 5 | `GET` | `/api/research-runs/{root_run_id}/report-versions` |
| 6 | `POST` | `/api/research-runs/{root_run_id}/report-versions` |
| 7 | `GET` | `/api/report-versions/{report_version_id}` |
| 8 | `GET` | `/api/report-versions/{report_version_id}/coverage` |
| 9 | `GET` | `/api/report-versions/{report_version_id}/evidence` |
| 10 | `GET` | `/api/report-versions/{report_version_id}/content` |
| 11 | `POST` | `/api/report-versions/{report_version_id}/follow-up-conversations` |
| 12 | `POST` | `/api/report-versions/{report_version_id}/verifications` |
| 13 | `GET` | `/api/report-versions/{report_version_id}/verifications` |
| 14 | `GET` | `/api/verifications/{verification_run_id}` |
| 15 | `GET` | `/api/verifications/{verification_run_id}/findings` |

### Report Review (17 endpoints)

| # | Method | Path |
|---|--------|------|
| 1 | `GET` | `/api/workspaces/{workspace_id}/report-versions` |
| 2 | `GET` | `/api/workspaces/{workspace_id}/report-versions/{report_version_id}` |
| 3 | `GET` | `/api/workspaces/{workspace_id}/report-versions/{report_version_id}/coverage` |
| 4 | `GET` | `/api/workspaces/{workspace_id}/report-versions/{report_version_id}/evidence` |
| 5 | `GET` | `/api/workspaces/{workspace_id}/report-versions/{report_version_id}/content` |
| 6 | `POST` | `/api/workspaces/{workspace_id}/report-versions/{report_version_id}/follow-up-conversations` |
| 7 | `POST` | `/api/workspaces/{workspace_id}/report-versions/{report_version_id}/verifications` |
| 8 | `GET` | `/api/workspaces/{workspace_id}/report-versions/{report_version_id}/verifications` |
| 9 | `GET` | `/api/workspaces/{workspace_id}/verifications/{verification_run_id}` |
| 10 | `GET` | `/api/workspaces/{workspace_id}/verifications/{verification_run_id}/findings` |
| 11 | `GET` | `/api/report-versions/{report_version_id}` |
| 12 | `GET` | `/api/report-versions/{report_version_id}/coverage` |
| 13 | `GET` | `/api/report-versions/{report_version_id}/evidence` |
| 14 | `GET` | `/api/report-versions/{report_version_id}/content` |
| 15 | `POST` | `/api/report-versions/{report_version_id}/follow-up-conversations` |
| 16 | `GET` | `/api/verifications/{verification_run_id}` |
| 17 | `GET` | `/api/verifications/{verification_run_id}/findings` |
