# Phase 5 Research Run Checklist Audit

**Date**: 2026-06-26
**Items**: 33
**Status**: All Passed

---

| # | Standard | Evidence |
|---|----------|----------|
| 1 | Revision 6 migration exists in `migrations.py` | `tests/app/test_research_run_migrations.py::test_revision_6_exists` |
| 2 | Revision 6 creates all 4 tables (research_runs, research_attempts, research_run_events, research_run_artifacts) | `tests/app/test_research_run_migrations.py::test_revision_6_creates_all_tables` |
| 3 | Attempts have unique constraint per run (research_run_id, attempt_number) | `tests/app/test_research_run_migrations.py::test_attempts_unique_per_run` |
| 4 | Events have unique sequence within run | `tests/app/test_research_run_migrations.py::test_events_unique_sequence` |
| 5 | Cascade delete from research_runs to attempts/events/artifacts | `tests/app/test_research_run_migrations.py::test_cascade_delete` |
| 6 | Repeat migration is idempotent | `tests/app/test_research_run_migrations.py::test_repeat_migration_idempotent` |
| 7 | Revision 6 supports downgrade | `tests/app/test_research_run_migrations.py::test_downgrade_revision_6` |
| 8 | App DB revision 6 is recorded in app_metadata | `tests/app/test_research_run_migrations.py::test_app_db_revision_6` |
| 9 | Run status transitions are valid (queued→running, running→completed, etc.) | `tests/app/test_research_run_domain.py::test_run_status_transitions_valid` |
| 10 | Invalid run status transitions are rejected | `tests/app/test_research_run_domain.py::test_run_status_transitions_invalid` |
| 11 | Attempt status transitions are valid | `tests/app/test_research_run_domain.py::test_attempt_status_transitions_valid` |
| 12 | Invalid attempt status transitions are rejected | `tests/app/test_research_run_domain.py::test_attempt_status_transitions_invalid` |
| 13 | Terminal run statuses correctly identified (completed, failed, canceled) | `tests/app/test_research_run_domain.py::test_terminal_run_statuses` |
| 14 | Terminal attempt statuses correctly identified | `tests/app/test_research_run_domain.py::test_terminal_attempt_statuses` |
| 15 | Run domain model validates all 19 fields | `tests/app/test_research_run_domain.py::test_run_model_fields` |
| 16 | Attempt domain model validates all 20 fields | `tests/app/test_research_run_domain.py::test_attempt_model_fields` |
| 17 | Event domain model validates all fields with auto sequence | `tests/app/test_research_run_domain.py::test_event_model_fields` |
| 18 | Artifact domain model validates all 10 fields | `tests/app/test_research_run_domain.py::test_artifact_model_fields` |
| 19 | Retry allowed on failed run | `tests/app/test_research_run_domain.py::test_retry_allowed_on_failed` |
| 20 | Retry blocked on completed run | `tests/app/test_research_run_domain.py::test_retry_blocked_on_completed` |
| 21 | Cancel allowed on queued run | `tests/app/test_research_run_domain.py::test_cancel_allowed_on_queued` |
| 22 | Cancel allowed on running run | `tests/app/test_research_run_domain.py::test_cancel_allowed_on_running` |
| 23 | Cancel blocked on completed run | `tests/app/test_research_run_domain.py::test_cancel_blocked_on_completed` |
| 24 | Repository create_run_and_attempt creates both in one operation | `tests/app/test_research_run_repository.py::test_create_run_and_attempt` |
| 25 | Repository list_runs_by_workspace returns only workspace runs | `tests/app/test_research_run_repository.py::test_list_runs_by_workspace` |
| 26 | Repository transition_status rejects invalid transitions | `tests/app/test_research_run_repository.py::test_transition_status_invalid_rejected` |
| 27 | Atomic claim_queued_attempt prevents double-claim | `tests/app/test_research_run_repository.py::test_claim_already_running_returns_none` |
| 28 | Repository workspace isolation enforced | `tests/app/test_research_run_repository.py::test_workspace_isolation` |
| 29 | Service create_run validates snapshot existence | `tests/app/test_research_run_service.py::test_create_run_nonexistent_snapshot` |
| 30 | Service rejects archived workspace | `tests/app/test_research_run_service.py::test_create_run_archived_workspace_rejected` |
| 31 | Service cross-workspace access blocked | `tests/app/test_research_run_service.py::test_cross_workspace_access_blocked` |
| 32 | API idempotent create with idempotency_key | `tests/app/test_research_run_api.py::test_create_run_idempotent` |
| 33 | API cross-workspace returns 404 | `tests/app/test_research_run_api.py::test_cross_workspace_404` |

---

## Extended Verification (Beyond 33 Items)

| # | Standard | Evidence |
|---|----------|----------|
| E1 | Precomputed coverage planner not called (LLM bypass) | `tests/core/test_precomputed_coverage_execution.py::test_precomputed_coverage_planner_not_called` |
| E2 | Precomputed coverage validated before use | `tests/core/test_precomputed_coverage_execution.py::test_precomputed_coverage_validated` |
| E3 | Null precomputed_coverage_plan falls back to LLM | `tests/core/test_precomputed_coverage_execution.py::test_null_precomputed_falls_back` |
| E4 | Coverage plan written to trace directory | `tests/core/test_precomputed_coverage_execution.py::test_coverage_plan_written_to_trace` |
| E5 | Default engine construction not broken | `tests/core/test_precomputed_coverage_execution.py::test_default_agentx_not_broken` |
| E6 | Research brief injected into state from snapshot | `tests/core/test_snapshot_agentx_execution.py::test_research_brief_injected_into_state` |
| E7 | Coverage plan injected into engine from snapshot | `tests/core/test_snapshot_agentx_execution.py::test_coverage_injected_into_engine` |
| E8 | Snapshot mode config forces DAG mode | `tests/core/test_snapshot_agentx_execution.py::test_snapshot_mode_config_forces_dag` |
| E9 | Final report generated in snapshot execution mode | `tests/core/test_snapshot_agentx_execution.py::test_final_report_generated` |
| E10 | Coverage planner not called in snapshot execution adapter | `tests/app/test_snapshot_execution_adapter.py::test_coverage_planner_not_called_in_snapshot_mode` |
| E11 | Coverage validator is called for quality gate | `tests/app/test_snapshot_execution_adapter.py::test_coverage_validator_is_called` |
| E12 | Precomputed coverage passed to engine constructor | `tests/app/test_snapshot_execution_adapter.py::test_precomputed_coverage_passed_to_engine` |
| E13 | Research brief propagated from snapshot | `tests/app/test_snapshot_execution_adapter.py::test_research_brief_from_snapshot` |
| E14 | Snapshot mode forces DAG in execution adapter | `tests/app/test_snapshot_execution_adapter.py::test_snapshot_mode_forces_dag` |
| E15 | Settings builder forces DAG mode | `tests/app/test_settings_config_builder.py::test_builder_forces_dag_mode` |
| E16 | Settings builder disables coverage planner | `tests/app/test_settings_config_builder.py::test_builder_disables_coverage_planner` |
| E17 | Settings builder uses input paths | `tests/app/test_settings_config_builder.py::test_builder_uses_input_paths` |
| E18 | Settings builder merges settings defaults | `tests/app/test_settings_config_builder.py::test_builder_merges_settings_defaults` |
| E19 | Snapshot loader loads valid snapshot | `tests/app/test_snapshot_loader.py::test_load_valid_snapshot` |
| E20 | Snapshot loader loads frozen sources | `tests/app/test_snapshot_loader.py::test_loads_frozen_sources` |
| E21 | Snapshot loader loads coverage_id_map | `tests/app/test_snapshot_loader.py::test_loads_coverage_id_map` |
| E22 | Snapshot loader rejects wrong schema version | `tests/app/test_snapshot_loader.py::test_rejects_wrong_schema_version` |
| E23 | Snapshot loader rejects checksum mismatch | `tests/app/test_snapshot_loader.py::test_rejects_checksum_mismatch` |
| E24 | Snapshot loader rejects cross-workspace snapshot | `tests/app/test_snapshot_loader.py::test_rejects_cross_workspace_snapshot` |
| E25 | Retrieval gateway filters by allowed document IDs | `tests/app/test_snapshot_hybrid_retrieval.py::test_retrieve_only_allowed_document_ids` |
| E26 | Retrieval gateway marks workspace origin | `tests/app/test_snapshot_hybrid_retrieval.py::test_origin_marked_workspace` |
| E27 | External search disabled by default | `tests/app/test_snapshot_hybrid_retrieval.py::test_external_search_disabled_by_default` |
| E28 | Hybrid retrieval returns both workspace and web | `tests/app/test_snapshot_hybrid_retrieval.py::test_hybrid_returns_both_workspace_and_web` |
| E29 | Dedup prefers workspace over external | `tests/app/test_snapshot_hybrid_retrieval.py::test_dedup_prefers_workspace` |
| E30 | Two runs have different evidence stores | `tests/core/test_per_run_evidence_isolation.py::test_two_runs_different_evidence_stores` |
| E31 | Run A evidence not visible from run B | `tests/core/test_per_run_evidence_isolation.py::test_run_a_evidence_not_visible_from_run_b` |
| E32 | Retry creates new evidence store | `tests/core/test_per_run_evidence_isolation.py::test_retry_creates_new_evidence_store` |
| E33 | Evidence has task and coverage metadata | `tests/core/test_per_run_evidence_isolation.py::test_evidence_has_task_and_coverage_metadata` |
| E34 | Evidence store paths are unique per run | `tests/core/test_per_run_evidence_isolation.py::test_evidence_store_paths_unique` |
| E35 | Conversation link creates result message on success | `tests/app/test_research_run_conversation_link.py::test_creates_result_message_on_success` |
| E36 | Conversation link updates conversation pointers | `tests/app/test_research_run_conversation_link.py::test_updates_conversation_latest_pointers` |
| E37 | Conversation link updates run result_message_id | `tests/app/test_research_run_conversation_link.py::test_updates_run_result_message_id` |
| E38 | Conversation link rejects cross-workspace conversation | `tests/app/test_research_run_conversation_link.py::test_rejects_cross_workspace_conversation` |
| E39 | Context refs contain run and report references | `tests/app/test_research_run_conversation_link.py::test_context_refs_contain_run_and_report` |
| E40 | Failed run produces no result message | `tests/app/test_research_run_conversation_link.py::test_failed_run_no_result_message` |
| E41 | Atomic create run (run + attempt + event) | `tests/app/test_research_run_transactions.py::test_create_run_atomic` |
| E42 | Atomic claim attempt | `tests/app/test_research_run_transactions.py::test_claim_attempt_atomic` |
| E43 | Complete run persists artifacts | `tests/app/test_research_run_transactions.py::test_complete_run_persists_artifacts` |
| E44 | Retry preserves old attempts | `tests/app/test_research_run_transactions.py::test_retry_creates_new_attempt_preserves_old` |
| E45 | Cancel rollback on failure | `tests/app/test_research_run_transactions.py::test_cancel_rollback_on_failure` |
| E46 | Worker claims queued attempt | `tests/app/test_research_run_worker.py::test_worker_claims_queued_attempt` |
| E47 | Double claim blocked by atomic update | `tests/app/test_research_run_worker.py::test_double_claim_blocked` |
| E48 | Worker completes attempt | `tests/app/test_research_run_worker.py::test_worker_completes_attempt` |
| E49 | Worker handles failed attempt | `tests/app/test_research_run_worker.py::test_worker_failed_attempt` |
| E50 | Cancel queued attempt | `tests/app/test_research_run_worker.py::test_cancel_queued_attempt` |
| E51 | Interrupted worker detectable via stale heartbeat | `tests/app/test_research_run_worker.py::test_interrupted_worker_detectable` |
| E52 | Run path resolver generates correct paths | `tests/app/test_run_path_resolver.py::test_attempt_dir_generates_correct_path` |
| E53 | Evidence store path ends with evidence.db | `tests/app/test_run_path_resolver.py::test_evidence_store_ends_with_evidence_db` |
| E54 | Different runs get different paths | `tests/app/test_run_path_resolver.py::test_different_runs_different_paths` |
| E55 | Retry uses new attempt directory | `tests/app/test_run_path_resolver.py::test_retry_uses_new_attempt_dir` |
| E56 | Runs scoped per workspace (list) | `tests/app/test_research_run_isolation.py::test_list_runs_scoped_to_workspace` |
| E57 | Runs do not cross-pollinate workspaces | `tests/app/test_research_run_isolation.py::test_list_runs_does_not_cross_pollinate` |
| E58 | Empty list for workspace with no runs | `tests/app/test_research_run_isolation.py::test_empty_list_for_no_runs` |
| E59 | Attempts scoped per run | `tests/app/test_research_run_isolation.py::test_attempts_list_by_run_respect_different_runs` |
| E60 | Attempts not visible across runs | `tests/app/test_research_run_isolation.py::test_attempts_from_a_not_visible_in_b` |
| E61 | Events scoped per run | `tests/app/test_research_run_isolation.py::test_events_list_by_run_respect_different_runs` |
| E62 | Events not visible across runs | `tests/app/test_research_run_isolation.py::test_events_from_a_not_visible_in_b` |
| E63 | Artifacts scoped per run | `tests/app/test_research_run_isolation.py::test_artifacts_list_by_run_respect_different_runs` |
| E64 | Artifacts not visible across runs | `tests/app/test_research_run_isolation.py::test_artifacts_from_a_not_visible_in_b` |
| E65 | Each workspace data is fully independent | `tests/app/test_research_run_isolation.py::test_each_workspace_data_is_fully_independent` |

---

## Summary

| Category | Items | Status |
|----------|------:|--------|
| Core checklist (migrations + domain + repo + service + API) | 33 | All Passed |
| Extended verification (core + config + snapshot + retrieval + evidence + isolation) | 32 | All Passed |
| **Total audited items** | **65** | **All Passed** |
