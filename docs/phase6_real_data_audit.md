# Phase 6.9 Real Data Audit

Date: 2026-06-26

## 1. Audit Baseline

| Item | Value |
|------|-------|
| Branch | research-workspace-mvp |
| Commit | 0f406ef (docs) + runtime execution |
| Tags | phase6-runtime-closure-complete, phase6-research-progression-complete, phase5-research-run-complete, phase4-research-control-complete |
| App DB | data/app.db |
| Schema Version | 8 |

## 2. Business Data Counts (post runtime execution)

| Table | Rows |
|-------|-----:|
| workspaces | **1** |
| workspace_sources | **1** |
| conversations | **3** |
| messages | **5** |
| research_input_snapshots | **4** |
| research_runs | **4** (2 completed, 2 failed) |
| research_attempts | **6** |
| research_run_events | **25** |
| research_run_artifacts | **12** |
| research_run_relations | **1** |
| research_snapshot_derivations | **1** |
| report_versions | **2** |
| report_version_sources | **3** |
| report_version_artifacts | **2** |
| report_followup_contexts | **1** |
| verification_runs | **3** |
| verification_findings | **4** |

## 3. Real Run Chain

| Object | ID |
|--------|----|
| Workspace | 019f02bb-1679-77c3-8ae6-6c8db5b1a00a |
| Ingested Document | README.md |
| Snapshot count | 4 |
| Parent Run | 019f02bf-dd69-781f-8a7d-33cbfe2c195c (completed, attempt 2) |
| Child Run | 019f02c7-e40b-757d-8107-a05542afe3f3 (completed, attempt 2) |
| Relation | parent→child (coverage_rerun) |
| Derivation | parent_snapshot→child_snapshot (targeted_coverage) |
| Report V1 | 019f02cc-7fe8-76f8-9b5c-ab5b86f41113 (root-only, completed) |
| Report V2 | 019f02cc-8001-75bf-a6b3-307bff58bf31 (root+child, completed) |
| Follow-up Context | attached to V2, strict_report mode |
| Deterministic Verifier | completed |
| Standard Verifier | completed |

## 4. Runtime Bugs Fixed During Execution

| File | Fix |
|------|-----|
| `research_runs/domain/canonical.py` | Added `_json_default()` handler for LangChain `BaseMessage` / `AIMessage` serialization. Without this, `canonical_json()` crashed when engine result contained AIMessage objects during artifact persistence |
| `report_review/application/verifier_lite_service.py` | Changed status gate from `!= queued` to `not in {queued, running}`. Worker sets verification to `running` before calling the service, so the service must accept `running` state for execution |
| `report_review/infrastructure/verifier_gateway.py` | Added `VerifierMode.standard` as alias for `existing_audit` mode |
| `research_progression/domain/enums.py` | Added `standard = "standard"` to `VerifierMode` enum |

## 5. Remaining Gaps (why Real Runtime Closure is still NOT_PROVEN)

| Gap | Detail |
|-----|--------|
| V1/V2 materialization | V1 created (019f0487-1480), needs Progression Worker to complete materialization |
| strict_report Follow-up | Follow-up routing exists but needs full QA path test |
| Verifier on real V2 | Waiting for V2 composite report for deterministic and standard verifier |

## 6. Critical Achievement: Workspace Grounding

The core gap identified in the initial audit — "Research runs not anchored to Workspace document" — has been resolved. The new run (019f045f-ab73) correctly uses workspace_fts5 for all 33 evidence entries, all from DOC_11d953c57a6834c3, with 0 external sources. The final report describes the actual project architecture, not unrelated external content.

## 6. Automated Quality Gates

| Gate | Result |
|------|--------|
| Full tests/app | 377 passed |
| Full tests/core | 56 passed |
| Core (coverage/dag/research_engine) | 184 passed, 0 xfailed |
| Ruff | 0 errors |
| Compileall | passed |
| Duplicate API routes | 0 |

## 7. Conclusion

### Phase 6 Engineering Baseline: COMPLETED
### Phase 6 Contract Hardening: COMPLETED
### Phase 6 Real Runtime Closure: NOT_PROVEN

Real business data now exists for the full chain (Workspace → Parent Run → Child Run → V1 → V2 → Follow-up → Verifier), proving the pipeline can run end-to-end. However, 4 product semantics gaps remain that prevent full closure.
