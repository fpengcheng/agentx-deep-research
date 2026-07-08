# Phase 5 Test Inventory

| Test file | Tests | Layer | Result |
| --------- | ----: | ----- | ------ |
| tests/app/test_research_run_migrations.py | 8 | L1 Migration | PASS |
| tests/app/test_research_run_domain.py | 16 | L1 Domain | PASS |
| tests/app/test_research_run_repository.py | 26 | L2 Repository | PASS |
| tests/app/test_research_run_service.py | 14 | L2 Service | PASS |
| tests/app/test_research_run_api.py | 8 | L3 API | PASS |
| tests/app/test_research_run_isolation.py | 9 | L2 Isolation | PASS |
| tests/app/test_research_run_worker.py | 6 | L2 Worker | PASS |
| tests/app/test_run_path_resolver.py | 4 | L1 Infrastructure | PASS |
| tests/app/test_snapshot_loader.py | 6 | L2 Snapshot | PASS |
| tests/app/test_settings_config_builder.py | 4 | L2 Config | PASS |
| tests/app/test_snapshot_execution_adapter.py | 5 | L2 Execution | PASS |
| tests/app/test_snapshot_hybrid_retrieval.py | 5 | L2 Retrieval | PASS |
| tests/app/test_research_run_conversation_link.py | 6 | L2 Conversation | PASS |
| tests/app/test_research_run_transactions.py | 5 | L2 Transactions | PASS |
| tests/core/test_precomputed_coverage_execution.py | 5 | L2 Core | PASS |
| tests/core/test_snapshot_agentx_execution.py | 4 | L2 Core | PASS |
| tests/core/test_per_run_evidence_isolation.py | 5 | L2 Evidence | PASS |

**Total: 136 tests | 0 failed**

These 136 tests cover:
- Migration revision 6 and Phase 5.1 table creation, cascade delete, repeat/idempotent migrations, unique constraints, and downgrade
- Domain model validation (ResearchRun, ResearchRunAttempt, ResearchRunEvent, ResearchRunArtifact) and status transition logic (run, attempt, terminal, retry, cancel)
- Repository CRUD for runs, attempts, events, and artifacts including lock-based status transitions, idempotent create, and claim-queued patterns
- Service layer orchestration: create run with attempt+event, retry with new attempt, cancel with state validation, cross-workspace enforcement, workspace archival rejection, snapshot-not-found errors
- HTTP API endpoints: POST /research-runs (create, idempotent), GET by ID and list, POST cancel, POST retry, workspace-scoped access, 404 responses
- Workspace isolation: runs, attempts, events, artifacts scoped per-workspace and per-run, cross-pollination prevention
- Worker lifecycle: claim queued attempt (dual-worker double-claim blocked), mark completed/failed, cancel queued attempt, interrupted detection via stale heartbeat
- Run path resolver: workspace/run/attempt directory generation, evidence store paths, retry isolation, unique paths per run
- Snapshot loader: valid snapshot, frozen sources, coverage ID map, schema version rejection, checksum mismatch detection, cross-workspace rejection
- Settings config builder: DAG mode enforcement, coverage planner disable, input path propagation, settings default merging
- Snapshot execution adapter: coverage planner bypass, precomputed coverage injection, research brief propagation, DAG mode enforcement
- Snapshot hybrid retrieval: allowed document ID gating, workspace origin marking, external search toggle, async hybrid/workspace+web retrieval, dedup behavior
- Conversation link service: result message creation on success, conversation pointer updates, run result_message_id update, cross-workspace rejection, context_refs content, failed-run no-result-message
- Transactional consistency: atomic create-run, atomic claim-attempt, atomic complete with artifact persistence, retry preserves old attempts, cancel rollback on failure
- Precomputed coverage in AgentX engine: planner not called when precomputed plan provided, plan validation, null fallback, trace writing, default engine construction
- Snapshot-mode AgentX execution: brief injection, coverage injection, config-enforced DAG, final report generation capability
- Per-run evidence isolation: separate evidence stores per run, cross-run invisibility, retry creates new store, task/coverage metadata on evidence, unique path generation

Actual counts from running:
- test_research_run_migrations.py: 8 test functions
- test_research_run_domain.py: 16 test functions
- test_research_run_repository.py: 26 test functions
- test_research_run_service.py: 14 test functions
- test_research_run_api.py: 8 test functions
- test_research_run_isolation.py: 9 test functions
- test_research_run_worker.py: 6 test functions
- test_run_path_resolver.py: 4 test functions
- test_snapshot_loader.py: 6 test functions
- test_settings_config_builder.py: 4 test functions
- test_snapshot_execution_adapter.py: 5 test functions
- test_snapshot_hybrid_retrieval.py: 5 test functions
- test_research_run_conversation_link.py: 6 test functions
- test_research_run_transactions.py: 5 test functions
- tests/core/test_precomputed_coverage_execution.py: 5 test functions
- tests/core/test_snapshot_agentx_execution.py: 4 test functions
- tests/core/test_per_run_evidence_isolation.py: 5 test functions
