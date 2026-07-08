# Phase 6 Test Inventory

| Test file | Tests | Layer | Result |
| --------- | ----: | ----- | ------ |
| tests/app/test_phase6_migrations.py | 12 | L1 Migration | PASS |
| tests/app/test_phase6_api.py | 9 | L3 API | PASS |
| tests/app/test_phase6_transactions.py | 4 | L2 Transactions | PASS |
| tests/app/test_phase6_workspace_isolation.py | 4 | L2 Isolation | PASS |
| tests/app/test_child_snapshot_compiler.py | 6 | L2 Compilation | PASS |
| tests/app/test_coverage_rerun_service.py | 6 | L2 Rerun | PASS |
| tests/app/test_task_rerun_service.py | 5 | L2 Rerun | PASS |
| tests/app/test_research_run_lineage.py | 8 | L2 Lineage | PASS |
| tests/app/test_report_version_repository.py | 6 | L2 Repository | PASS |
| tests/app/test_global_evidence_ref.py | 4 | L1 Domain | PASS |

**Total: 74 tests | 0 failed**

These 74 tests cover:
- Migration revision 7 and Phase 6.1 table creation (8 tables), unique constraints (child_run_id, version_number, source_set_checksum, verification_runs composite), FK cascading (report_version_sources, report_version_artifacts, verification_findings), repeat migration idempotence, downgrade support, and app DB revision 7 recording
- Run lineage: parent/child relation creation, cycle prevention (child == parent), one-child-one-parent unique constraint, parent retrieval, child enumeration, lineage depth traversal, root/children tree retrieval, nonexistent run error handling, and run-without-relation error handling
- Targeted coverage rerun: missing evidence coverage rerun, weak evidence coverage rerun, contradictory evidence coverage rerun, empty target rejection (Pydantic validation), nonexistent parent run rejection, and child run ID independence from parent
- Targeted task rerun: failed task rerun, degraded task rerun, empty task ID rejection, nonexistent parent run rejection, and lineage tree preservation across task reruns
- Child snapshot compilation: deterministic compilation for coverage rerun, compilation for task rerun, nonexistent derivation error handling, nonexistent source run error handling, dependency closure preservation, and targeted brief preservation in overrides
- Atomic transactions: coverage rerun creating relation+derivation atomically, report version source set atomic creation, verification run+findings atomic creation, and multiple findings per verification run
- Report version repository: version creation with all fields, listing by root run with ordering, unique version_number constraint enforcement, unique source_set_checksum constraint enforcement, source management with multiple roles (root, coverage_rerun), duplicate source rejection (same run per report version), and latest version retrieval
- GlobalEvidenceRef domain model: creation with run_id/attempt_id/evidence_id, evref:// serialization, dict parsing, and equality comparison
- HTTP API: lineage 404 for nonexistent runs, rerun options for nonexistent runs, coverage rerun 404 for bad runs, report versions list empty for unknown roots, workspace-scoped version listing, coverage/task rerun empty rejection, verification endpoint 404 handling, create report version with nonexistent run rejection, follow-up context endpoint responses, and revision 7 health check
- Workspace isolation: cross-workspace lineage scoped to same root, cross-workspace snapshot derivation scoped to source, cross-workspace report version scoped to correct workspace, and cross-workspace rerun linking within root workspace

Actual counts from running:
- test_phase6_migrations.py: 12 test functions
- test_phase6_api.py: 9 test functions
- test_phase6_transactions.py: 4 test functions
- test_phase6_workspace_isolation.py: 4 test functions
- test_child_snapshot_compiler.py: 6 test functions
- test_coverage_rerun_service.py: 6 test functions
- test_task_rerun_service.py: 5 test functions
- test_research_run_lineage.py: 8 test functions
- test_report_version_repository.py: 6 test functions
- test_global_evidence_ref.py: 4 test functions
