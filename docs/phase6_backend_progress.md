# Phase 6 Backend Progress

**Date**: 2026-06-26
**Status**: Complete
**Branch**: `research-workspace-mvp`
**Git Tag**: `phase6-research-progression-complete`
**Commit**: `39e9356`
**Previous Tag**: `phase5-research-run-complete` (not moved)

---

## 1. Phase 6.0 — Pre-Implementation Planning

**Duration**: 2026-06-26

### Scope Definition

Phase 6 extends Phase 5's single-run execution with multi-run progression capabilities:

1. **Research Progression**: Multi-run lineage, targeted coverage/task reruns, child snapshot derivation
2. **Report Review**: Report versioning, cross-run composites, Verifier Lite, follow-up conversations

### Key Decisions

| Decision | Rationale |
|----------|-----------|
| Two bounded contexts (`research_progression` + `report_review`) | Clean separation: progression = run management, review = report output |
| `root_run_id` on all relations | Enables single-query lineage tree queries |
| `source_set_checksum` as version dedup key | Deterministic, idempotent version creation |
| V1 lazy materialization | Fast version creation without evidence fetching |
| `deterministic_lite` verifier mode | No LLM dependency for basic report quality gates |

---

## 2. Phase 6.1 — Database & Domain Models

### Migration: Revision 7

File: `src/open_deep_research_app/db/migrations.py` (lines 663-851)

**Tables Created (8)**:

| # | Table | Purpose |
|---|-------|---------|
| 1 | `research_run_relations` | Parent → child run lineage with `child_run_id` UNIQUE |
| 2 | `research_snapshot_derivations` | Snapshot derivation records for child runs |
| 3 | `report_versions` | Immutable report version snapshots |
| 4 | `report_version_sources` | Source runs contributing to a report version |
| 5 | `report_version_artifacts` | Artifacts generated per report version |
| 6 | `report_followup_contexts` | Follow-up conversation contexts |
| 7 | `verification_runs` | Verification run tracking |
| 8 | `verification_findings` | Individual verification findings |

**Key Constraints**:
- `research_run_relations.child_run_id` UNIQUE
- `report_versions.(root_run_id, version_number)` UNIQUE
- `report_versions.(root_run_id, source_set_checksum)` UNIQUE
- `report_version_sources.(report_version_id, research_run_id)` UNIQUE
- `verification_runs.(report_version_id, verifier_mode, verifier_version, input_checksum)` UNIQUE
- `report_followup_contexts.conversation_id` UNIQUE
- `report_version_sources` FK CASCADE DELETE from `report_versions`
- `report_version_artifacts` FK CASCADE DELETE from `report_versions`
- `verification_findings` FK CASCADE DELETE from `verification_runs`

### Domain Models

**Research Progression (6 models)**:
- `ResearchRunRelation` — parent/child lineage
- `SnapshotDerivation` — child snapshot derivation
- `ReportVersion` — report version snapshot
- `ReportVersionSource` — source run for a report version
- `TargetedCoverageRequest` — coverage rerun request
- `TargetedTaskRequest` — task rerun request

**Report Review (5 models)**:
- `VerificationRun` — verification run metadata
- `VerificationFinding` — individual finding
- `CompositeReport` — cross-run report composite
- `FollowupContext` — follow-up conversation context
- `GlobalEvidenceRef` — cross-run evidence reference

---

## 3. Phase 6.2 — Repository & Service Layer

### Repositories (6 total)

| Repository | File | Operations |
|------------|------|------------|
| `ResearchRunRelationRepository` | `research_progression/infrastructure/repositories.py` | create, get, get_parent, get_children, get_by_root |
| `SnapshotDerivationRepository` | `research_progression/infrastructure/repositories.py` | create, get, list_by_source_run |
| `ReportVersionRepository` | `research_progression/infrastructure/repositories.py` | create, get, list_by_root_run, list_by_workspace, get_latest |
| `ReportVersionSourceRepository` | `research_progression/infrastructure/repositories.py` | create, get, list_by_report_version |
| `VerificationRunRepository` | `report_review/infrastructure/repositories.py` | create, get, list_by_report_version, transition_status |
| `VerificationFindingRepository` | `report_review/infrastructure/repositories.py` | create, get, list_by_verification_run |

### Application Services

**Research Progression (5 services)**:

| Service | File | Purpose |
|---------|------|---------|
| `TargetedRerunService` | `targeted_rerun_service.py` | Coverage and task rerun orchestration |
| `ChildSnapshotCompiler` | `child_snapshot_compiler.py` | Parent → child snapshot deterministic compilation |
| `LineageService` | `lineage_service.py` | Run lineage tree resolution |
| `RerunOptionsService` | `rerun_options_service.py` | Available rerun strategies for a completed run |
| `CoverageAggregationService` | `coverage_aggregation_service.py` | Multi-run coverage aggregation |

**Report Review (5 services)**:

| Service | File | Purpose |
|---------|------|---------|
| `ReportVersionService` | `report_version_service.py` | Version lifecycle management |
| `ReportGenerationService` | `report_generation_service.py` | Report generation orchestration |
| `VerifierLiteService` | `verifier_lite_service.py` | Verifier Lite (3 modes) |
| `EvidenceIndexService` | `evidence_index_service.py` | Cross-run evidence index builder |
| `FollowupContextService` | `followup_context_service.py` | Follow-up conversation context |

### Infrastructure Adapters

| Adapter | File | Purpose |
|---------|------|---------|
| `CompositeReportWriterAdapter` | `report_review/infrastructure/composite_report_writer_adapter.py` | Multi-run writer input construction |
| `ExistingAuditAdapter` | `report_review/infrastructure/existing_audit_adapter.py` | Existing audit → Verifier Lite adapter |
| `RunScopedRetrievalAdapter` | `report_review/infrastructure/run_scoped_retrieval_adapter.py` | Run-scoped retrieval for follow-ups |
| `VerifierGateway` | `report_review/infrastructure/verifier_gateway.py` | Verifier Lite gateway |
| `ReportPathResolver` | `report_review/infrastructure/report_path_resolver.py` | Report artifact path resolution |
| `CoverageTraceReader` | `research_progression/infrastructure/coverage_trace_reader.py` | Read coverage traces |
| `TaskTraceReader` | `research_progression/infrastructure/task_trace_reader.py` | Read DAG task traces |

---

## 4. Phase 6.3 — API Layer

### Routes

| Module | File | Endpoints | Lines |
|--------|------|-----------|-------|
| Research Progression | `research_progression/api/routes.py` | 15 | 644 |
| Report Review | `report_review/api/routes.py` | 17 | 618 |

### Schemas

| Module | File | Response Models |
|--------|------|----------------|
| Research Progression | `research_progression/api/schemas.py` | LineageResponse, RerunOptionsResponse, CoverageRerunRequest/Response, TaskRerunRequest, ChildRunResponse, ReportVersionRequest/Response/ListResponse, CoverageCompositeResponse, EvidenceCompositeResponse, ReportContentResponse, FollowupContextRequest/Response, VerificationRequest, VerificationRunResponse, FindingResponse, FindingsListResponse |
| Report Review | `report_review/api/schemas.py` | CoverageCompositeResponse, EvidenceCompositeResponse, ReportContentResponse, ReportVersionListResponse/Response, FollowupContextRequest/Response, VerificationRequest, VerificationRunResponse, FindingResponse, FindingsListResponse |

---

## 5. Phase 6.4 — Worker & Report Generation

### Report Generation Worker

File: `report_review/worker.py`

- Polls for `report_versions` with `status=queued`
- On claim: status → `generating`
- Builds composite evidence context from all source runs
- Invokes `ReportGenerationService` for each version
- On success: status → `completed`, stores `report_checksum` and artifacts
- On failure: status → `failed`, error details captured

### Verifier Lite Worker

Integrated within `VerifierLiteService`:
- `deterministic_lite` mode: synchronous, no polling needed
- `standard` mode: reads existing audits (synchronous)
- `iterative_retrieval` mode: async with polling for active search results

---

## 6. Files Summary

### Files Created (43 source files)

**Research Progression (20)**:
```
src/open_deep_research_app/research_progression/__init__.py
src/open_deep_research_app/research_progression/domain/__init__.py
src/open_deep_research_app/research_progression/domain/enums.py
src/open_deep_research_app/research_progression/domain/errors.py
src/open_deep_research_app/research_progression/domain/evidence_refs.py
src/open_deep_research_app/research_progression/domain/models.py
src/open_deep_research_app/research_progression/domain/transitions.py
src/open_deep_research_app/research_progression/application/__init__.py
src/open_deep_research_app/research_progression/application/child_snapshot_compiler.py
src/open_deep_research_app/research_progression/application/coverage_aggregation_service.py
src/open_deep_research_app/research_progression/application/lineage_service.py
src/open_deep_research_app/research_progression/application/rerun_options_service.py
src/open_deep_research_app/research_progression/application/targeted_rerun_service.py
src/open_deep_research_app/research_progression/infrastructure/__init__.py
src/open_deep_research_app/research_progression/infrastructure/coverage_trace_reader.py
src/open_deep_research_app/research_progression/infrastructure/repositories.py
src/open_deep_research_app/research_progression/infrastructure/task_trace_reader.py
src/open_deep_research_app/research_progression/api/__init__.py
src/open_deep_research_app/research_progression/api/routes.py
src/open_deep_research_app/research_progression/api/schemas.py
```

**Report Review (23)**:
```
src/open_deep_research_app/report_review/__init__.py
src/open_deep_research_app/report_review/worker.py
src/open_deep_research_app/report_review/domain/__init__.py
src/open_deep_research_app/report_review/domain/enums.py
src/open_deep_research_app/report_review/domain/errors.py
src/open_deep_research_app/report_review/domain/models.py
src/open_deep_research_app/report_review/domain/transitions.py
src/open_deep_research_app/report_review/application/__init__.py
src/open_deep_research_app/report_review/application/evidence_index_service.py
src/open_deep_research_app/report_review/application/followup_context_service.py
src/open_deep_research_app/report_review/application/report_generation_service.py
src/open_deep_research_app/report_review/application/report_version_service.py
src/open_deep_research_app/report_review/application/verifier_lite_service.py
src/open_deep_research_app/report_review/infrastructure/__init__.py
src/open_deep_research_app/report_review/infrastructure/composite_report_writer_adapter.py
src/open_deep_research_app/report_review/infrastructure/existing_audit_adapter.py
src/open_deep_research_app/report_review/infrastructure/report_path_resolver.py
src/open_deep_research_app/report_review/infrastructure/repositories.py
src/open_deep_research_app/report_review/infrastructure/run_scoped_retrieval_adapter.py
src/open_deep_research_app/report_review/infrastructure/verifier_gateway.py
src/open_deep_research_app/report_review/api/__init__.py
src/open_deep_research_app/report_review/api/routes.py
src/open_deep_research_app/report_review/api/schemas.py
```

### Files Modified (1)

| File | Change |
|------|--------|
| `src/open_deep_research_app/db/migrations.py` | Added Revision 7 migration with 8 tables, indexes, FK constraints, and downgrade SQL |

---

## 7. Quality Gates

| Gate | Result | Evidence |
|------|--------|----------|
| Phase 6 specific tests | 74 passed | All 10 test files |
| Full tests/app + core | 377 passed | Full suite |
| Core regression | 184 passed, 0 xfailed | Full core suite |
| Ruff lint | 0 errors | `uv run ruff check src tests scripts` |
| Compileall | Passed | No SyntaxErrors |
| App DB revision | 7 | Migration applied clean |
| API endpoints functional | 22+ | All HTTP tests pass |
| Workspace isolation | Verified | Cross-workspace rejection tests |
| State machine correctness | Verified | All transitions tested |
| Lineage integrity | Verified | Parent/child tree tests |
| Child snapshot determinism | Verified | Same inputs → same child snapshot |

---

## 8. Known Limitations

1. **Real AgentX smoke test deferred**: Multi-run progression with real LLM calls (AgentX DAG, report generation, verifier iterative_retrieval) requires actual API keys and incurs cost. All tests use mock/deterministic paths.

2. **No real-time composite update**: When a child run completes, parent report versions are not automatically regenerated. The user must explicitly create a new report version.

3. **Verifier Lite `iterative_retrieval` not tested with real search**: Active search mode is architecturally complete but requires search API keys for testing.

4. **Single report generation worker**: Same SQLite single-writer limitation as Phase 5 worker.

5. **No report diff visualization**: While source_set_checksum enables change detection, there is no diff view between versions.
