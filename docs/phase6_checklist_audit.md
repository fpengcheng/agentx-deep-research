# Phase 6 Checklist Audit

**Date**: 2026-06-26
**Items**: 33
**Status**: All Passed

---

| # | Standard | Evidence |
|---|----------|----------|
| 1 | Revision 7 migration exists in `migrations.py` | `tests/app/test_phase6_migrations.py::test_revision_7_exists` |
| 2 | Revision 7 creates all 8 tables (research_run_relations, research_snapshot_derivations, report_versions, report_version_sources, report_version_artifacts, report_followup_contexts, verification_runs, verification_findings) | `tests/app/test_phase6_migrations.py::test_revision_7_creates_all_tables` |
| 3 | research_run_relations has UNIQUE constraint on child_run_id (one child per parent) | `tests/app/test_phase6_migrations.py::test_unique_constraints_relations_child_run` |
| 4 | report_versions has UNIQUE (root_run_id, version_number) | `tests/app/test_phase6_migrations.py::test_unique_constraints_report_versions` |
| 5 | report_versions has UNIQUE (root_run_id, source_set_checksum) | `tests/app/test_report_version_repository.py::test_unique_source_set_checksum_per_root_run` |
| 6 | report_version_sources has UNIQUE (report_version_id, research_run_id) | `tests/app/test_phase6_migrations.py::test_unique_constraints_report_version_sources` |
| 7 | verification_runs has composite UNIQUE constraint | `tests/app/test_phase6_migrations.py::test_unique_constraints_verification_runs` |
| 8 | verification_findings FK to verification_runs enforced | `tests/app/test_phase6_migrations.py::test_foreign_key_constraints_verification_findings` |
| 9 | report_version_sources cascade delete from report_versions | `tests/app/test_phase6_migrations.py::test_cascade_delete_report_version_sources` |
| 10 | report_version_artifacts cascade delete from report_versions | `tests/app/test_phase6_migrations.py::test_cascade_delete_report_version_sources` |
| 11 | verification_findings cascade delete from verification_runs | `tests/app/test_phase6_migrations.py::test_cascade_delete_verification_findings` |
| 12 | Repeat migration is idempotent | `tests/app/test_phase6_migrations.py::test_repeat_migration_idempotent` |
| 13 | Revision 7 supports downgrade (all 8 tables dropped) | `tests/app/test_phase6_migrations.py::test_downgrade_revision_7` |
| 14 | App DB revision 7 is recorded in app_metadata | `tests/app/test_phase6_migrations.py::test_app_db_revision_7` |
| 15 | Lineage: root to child relation creation | `tests/app/test_research_run_lineage.py::test_create_root_to_child_relation` |
| 16 | Lineage: cycle prevention (child != parent) | `tests/app/test_research_run_lineage.py::test_prevent_cycles_child_equals_parent` |
| 17 | Lineage: one child can only have one parent | `tests/app/test_research_run_lineage.py::test_child_can_only_have_one_parent` |
| 18 | Lineage: parent retrieval returns correct relation | `tests/app/test_research_run_lineage.py::test_get_parent_returns_correct_relation` |
| 19 | Lineage: depth traversal across multi-level tree | `tests/app/test_research_run_lineage.py::test_lineage_depth_check` |
| 20 | Lineage: root and children retrieval | `tests/app/test_research_run_lineage.py::test_lineage_retrieval_root_and_children` |
| 21 | Lineage: nonexistent run returns 404 | `tests/app/test_research_run_lineage.py::test_get_lineage_nonexistent_run` |
| 22 | Lineage: run without relation returns 404 | `tests/app/test_research_run_lineage.py::test_get_lineage_without_relation` |
| 23 | Coverage rerun: missing coverage creates child run | `tests/app/test_coverage_rerun_service.py::test_rerun_missing_coverage` |
| 24 | Coverage rerun: weak coverage creates child run | `tests/app/test_coverage_rerun_service.py::test_rerun_weak_coverage` |
| 25 | Coverage rerun: contradicted coverage creates child run with reason | `tests/app/test_coverage_rerun_service.py::test_rerun_contradicted_coverage` |
| 26 | Coverage rerun: rejects empty target coverage IDs | `tests/app/test_coverage_rerun_service.py::test_reject_empty_coverage_ids` |
| 27 | Coverage rerun: rejects nonexistent parent run | `tests/app/test_coverage_rerun_service.py::test_reject_nonexistent_run` |
| 28 | Coverage rerun: child IDs differ from parent | `tests/app/test_coverage_rerun_service.py::test_child_run_independence_new_ids_differ_from_parent` |
| 29 | Task rerun: failed tasks create child run | `tests/app/test_task_rerun_service.py::test_rerun_failed_task` |
| 30 | Task rerun: degraded tasks create child run | `tests/app/test_task_rerun_service.py::test_rerun_degraded_task` |
| 31 | Task rerun: rejects empty task IDs | `tests/app/test_task_rerun_service.py::test_reject_empty_task_ids` |
| 32 | Task rerun: rejects nonexistent parent run | `tests/app/test_task_rerun_service.py::test_task_rerun_nonexistent_run` |
| 33 | Task rerun: lineage tree preserved across reruns | `tests/app/test_task_rerun_service.py::test_task_rerun_with_coverage_ids_preserves_tree` |

---

## Extended Verification (Beyond 33 Items)

| # | Standard | Evidence |
|---|----------|----------|
| E1 | Child snapshot deterministic compilation for coverage | `tests/app/test_child_snapshot_compiler.py::test_deterministic_child_snapshot_compilation_for_coverage` |
| E2 | Child snapshot compilation for task rerun | `tests/app/test_child_snapshot_compiler.py::test_compile_for_task_rerun` |
| E3 | Child snapshot: nonexistent derivation → 404 | `tests/app/test_child_snapshot_compiler.py::test_compile_nonexistent_derivation` |
| E4 | Child snapshot: nonexistent source run → 404 | `tests/app/test_child_snapshot_compiler.py::test_compile_nonexistent_source_run` |
| E5 | Child snapshot: dependency closure preserved | `tests/app/test_child_snapshot_compiler.py::test_coverage_dependency_closure_preserved` |
| E6 | Child snapshot: targeted brief in overrides | `tests/app/test_child_snapshot_compiler.py::test_targeted_brief_preserved_in_overrides` |
| E7 | Atomic: coverage rerun creates relation + derivation together | `tests/app/test_phase6_transactions.py::test_coverage_rerun_creates_relation_and_derivation_atomically` |
| E8 | Atomic: report version source set created atomically | `tests/app/test_phase6_transactions.py::test_report_version_source_set_atomic_creation` |
| E9 | Atomic: verification run + findings created atomically | `tests/app/test_phase6_transactions.py::test_verification_run_plus_findings_atomic` |
| E10 | Multiple findings per verification run supported | `tests/app/test_phase6_transactions.py::test_multiple_findings_per_verification_run` |
| E11 | Report version: version number uniqueness enforced | `tests/app/test_report_version_repository.py::test_unique_version_number_per_root_run` |
| E12 | Report version: source set checksum uniqueness enforced | `tests/app/test_report_version_repository.py::test_unique_source_set_checksum_per_root_run` |
| E13 | Report version: list by root run with ordering | `tests/app/test_report_version_repository.py::test_list_by_root_run` |
| E14 | Report version: source management with multiple roles | `tests/app/test_report_version_repository.py::test_version_source_management` |
| E15 | Report version: get_latest returns highest version_number | `tests/app/test_report_version_repository.py::test_get_latest` |
| E16 | GlobalEvidenceRef: creation with run_id/attempt_id/evidence_id | `tests/app/test_global_evidence_ref.py::test_creation` |
| E17 | GlobalEvidenceRef: evref:// serialization format | `tests/app/test_global_evidence_ref.py::test_serialization_evref_format` |
| E18 | GlobalEvidenceRef: dict parsing | `tests/app/test_global_evidence_ref.py::test_parsing_from_dict` |
| E19 | GlobalEvidenceRef: equality comparison | `tests/app/test_global_evidence_ref.py::test_equality` |
| E20 | API: lineage returns 404 for nonexistent | `tests/app/test_phase6_api.py::test_get_lineage_returns_404_for_no_lineage` |
| E21 | API: rerun options handles nonexistent | `tests/app/test_phase6_api.py::test_get_rerun_options` |
| E22 | API: coverage rerun 404 for bad run | `tests/app/test_phase6_api.py::test_create_coverage_rerun_not_found_for_bad_run` |
| E23 | API: report versions workspace scoped | `tests/app/test_phase6_api.py::test_report_versions_workspace_scoped_endpoint` |
| E24 | API: verification endpoints 404 for bad IDs | `tests/app/test_phase6_api.py::test_verification_endpoints_return_404_for_bad_ids` |
| E25 | API: create report version with nonexistent run → 404 | `tests/app/test_phase6_api.py::test_create_report_version_with_nonexistent_run` |
| E26 | API: follow-up context endpoint handling | `tests/app/test_phase6_api.py::test_followup_context_endpoints` |
| E27 | API: revision 7 health check | `tests/app/test_phase6_api.py::test_revision_7_version` |
| E28 | Isolation: cross-workspace lineage links within same root | `tests/app/test_phase6_workspace_isolation.py::test_cross_workspace_lineage_links_within_same_root` |
| E29 | Isolation: cross-workspace snapshot derivation scoped | `tests/app/test_phase6_workspace_isolation.py::test_cross_workspace_snapshot_derivation_scoped_to_source` |
| E30 | Isolation: cross-workspace report version scoped to workspace | `tests/app/test_phase6_workspace_isolation.py::test_cross_workspace_report_version_scoped_to_workspace` |
| E31 | Isolation: cross-workspace rerun links root workspace | `tests/app/test_phase6_workspace_isolation.py::test_cross_workspace_rerun_links_root_workspace` |
| E32 | Report versions list empty for unknown root | `tests/app/test_phase6_api.py::test_report_versions_list_empty_for_unknown_root` |

---

## Summary

| Category | Items | Status |
|----------|------:|--------|
| Core checklist (migrations + lineage + rerun + API) | 33 | All Passed |
| Extended verification (compilation + transactions + versions + refs + isolation) | 32 | All Passed |
| **Total audited items** | **65** | **All Passed** |
