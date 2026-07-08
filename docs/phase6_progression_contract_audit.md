# Phase 6 Progression Contract Audit

**Date**: 2026-06-26
**Status**: Final / Frozen

---

## 1. Reused Phase 5 Contracts

| Contract | Source | Reuse Status |
|----------|--------|--------------|
| `ResearchInputSnapshot` schema (v1.0) | Phase 4/5 | Unchanged — read as parent by `ChildSnapshotCompiler` |
| `ResearchRun` domain + state machine | Phase 5 | Extended with lineage queries (`research_run_relations`) |
| `ResearchAttempt` domain | Phase 5 | New attempts created for child runs; no schema change |
| Snapshot → Engine injection | Phase 5 `snapshot_execution_adapter.py` | Reused for child snapshot → AgentX injection |
| Source scope contract | Phase 5 `source_scope_resolver.py` | Child snapshots inherit parent scope |
| Settings freezing rules | Phase 5 `settings_config_builder.py` | Child runs use same frozen settings as parent |
| Per-run evidence isolation | Phase 5 `per_run_evidence_isolation` | New evidence stores for child runs |
| Conversation back-link | Phase 5 `conversation_link_service.py` | No new conversation link for child runs (optional) |

---

## 2. New Contracts Established in Phase 6

### 2.1 Run Lineage Contract (`research_run_relations`)

| Field | Type | Contract |
|-------|------|----------|
| `root_run_id` | TEXT | Root of the lineage tree; never changes |
| `parent_run_id` | TEXT | Direct parent; points to the run this rerun derives from |
| `child_run_id` | TEXT UNIQUE | Child run ID; one child can only have one parent |
| `relation_type` | TEXT | `coverage_rerun` or `task_rerun` |
| `target_coverage_ids_json` | TEXT | JSON array of targeted coverage IDs |
| `source_task_ids_json` | TEXT | JSON array of task IDs (for task reruns) |
| `rerun_reason` | TEXT NULL | Human-readable reason |

**Invariants**:
- `child_run_id` is UNIQUE → one child per parent
- `relation_type` ∈ {`coverage_rerun`, `task_rerun`}
- Parent and child must belong to the same workspace (enforced at application layer)
- `root_run_id` must be consistent across the entire tree

### 2.2 Snapshot Derivation Contract (`research_snapshot_derivations`)

| Field | Type | Contract |
|-------|------|----------|
| `derivation_id` | TEXT PK | Unique derivation identifier |
| `source_run_id` | TEXT | Run that triggered the derivation |
| `parent_snapshot_id` | TEXT | Original snapshot from parent run |
| `child_snapshot_id` | TEXT UNIQUE | New snapshot compiled for child |
| `derivation_type` | TEXT | `targeted_coverage` or `targeted_task` |
| `target_coverage_ids_json` | TEXT | Coverage IDs targeted for rerun |
| `included_coverage_ids_json` | TEXT | Coverage IDs included (target + dependency closure) |
| `dependency_closure_json` | TEXT | Dependency closure computed during compilation |
| `source_task_ids_json` | TEXT | Task IDs (for task reruns) |
| `parent_state_summary_json` | TEXT | Parent run completion summary |

**Invariants**:
- `child_snapshot_id` is UNIQUE
- `derivation_type` ∈ {`targeted_coverage`, `targeted_task`}
- `dependency_closure_json` MUST be a strict subset of `included_coverage_ids_json`
- Child snapshot MUST have its own unique `snapshot_id` (not same as parent)
- Child snapshot `compiler_version` = `"phase4-compiler-v1"` (matching parent)

### 2.3 Report Versioning Contract (`report_versions`)

| Field | Type | Contract |
|-------|------|----------|
| `report_version_id` | TEXT PK | Version identifier |
| `workspace_id` | TEXT | Scoped to workspace |
| `root_run_id` | TEXT | Root run of the research tree |
| `version_number` | INTEGER | Monotonic in `(root_run_id, version_number)` UNIQUE |
| `source_set_checksum` | TEXT | `(root_run_id, source_set_checksum)` UNIQUE; deduplicates same input |
| `parent_report_version_id` | TEXT NULL | Links to previous version |
| `status` | TEXT | queued/generating/completed/failed |
| `report_checksum` | TEXT NULL | Checksum of generated report |
| `final_report_artifact_id` | TEXT NULL | Reference to `report_version_artifacts` |
| `composite_coverage_artifact_id` | TEXT NULL | Multi-run composite coverage |
| `evidence_index_artifact_id` | TEXT NULL | Cross-run evidence index |
| `citation_map_artifact_id` | TEXT NULL | Cross-run citation map |

**Invariants**:
- V1 (first version) uses lazy materialization — no evidence fetching
- Subsequent versions (V2+) use multi-run evidence composition
- Same `source_set_checksum` cannot have two versions (deterministic dedup)
- `status=completed` requires non-null `report_checksum` and `final_report_artifact_id`

### 2.4 Verifier Lite Contract (`verification_runs` + `verification_findings`)

| Field | Type | Contract |
|-------|------|----------|
| `verification_run_id` | TEXT PK | Unique verification run |
| `report_version_id` | TEXT FK | References `report_versions` |
| `verifier_mode` | TEXT | `deterministic_lite` / `standard` / `iterative_retrieval` |
| `verifier_version` | TEXT | Schema version `"1.0"` |
| `source_contract_version` | TEXT | Contract version `"1.0"` |
| `input_checksum` | TEXT | `(report_version_id, verifier_mode, verifier_version, input_checksum)` UNIQUE |

**Finding fields**: `finding_type` (weak_coverage/unsupported_claim/citation_missing), `severity` (info/warning/error/critical), `subject_type`, `subject_ref`, `message`, `confidence`, `coverage_ids_json`, `citation_refs_json`, `evidence_refs_json`, `suggested_action_json`.

### 2.5 Follow-up Context Contract (`report_followup_contexts`)

| Field | Type | Contract |
|-------|------|----------|
| `followup_context_id` | TEXT PK | Unique context |
| `conversation_id` | TEXT UNIQUE | One conversation per follow-up |
| `report_version_id` | TEXT | Report version being followed up |
| `scope_checksum` | TEXT | Deterministic scope checksum |
| `allow_workspace_latest` | INTEGER | Whether to include latest workspace docs |
| `allow_external_search` | INTEGER | Whether to allow external search |

---

## 3. Data Flow Parent → Child → Composite

```
Parent ResearchRun (completed)
  │
  ├── TargetedRerunService.create_coverage_rerun()
  │   ├── Creates research_run_relations row (parent → child)
  │   ├── Creates research_snapshot_derivations row
  │   └── Returns child_run_id + child_snapshot_id
  │
  ├── ChildSnapshotCompiler.compile_child_snapshot()
  │   ├── Reads parent snapshot + derivation record
  │   ├── Computes dependency closure
  │   └── Produces child ResearchInputSnapshot
  │
  ├── Child Run executes via same Phase 5 worker/pipeline
  │   ├── Inject child snapshot (no LLM coverage planner)
  │   ├── Execute AgentX DAG with targeted coverage
  │   └── Persist artifacts
  │
  └── ReportVersionService.create_version()
      ├── Builds source set from multiple runs (parent + children)
      ├── Computes source_set_checksum
      ├── Lazy materialization for V1
      └── Multi-run evidence composition for V2+
```

---

## 4. Contract Invariants

1. `research_run_relations.child_run_id` is UNIQUE (one parent per child)
2. `research_snapshot_derivations.child_snapshot_id` is UNIQUE
3. `report_versions.(root_run_id, version_number)` is UNIQUE
4. `report_versions.(root_run_id, source_set_checksum)` is UNIQUE
5. `verification_runs.(report_version_id, verifier_mode, verifier_version, input_checksum)` is UNIQUE
6. `report_followup_contexts.conversation_id` is UNIQUE
7. Child snapshot `compiler_version = "phase4-compiler-v1"` (unchanged from parent)
8. Child snapshot `schema_version = "1.0"` (unchanged from parent)
9. `GlobalEvidenceRef` format: `evref://{research_run_id}/{attempt_id}/{evidence_id}`

### Violation Handling

| Invariant Violated | Behavior |
|-------------------|----------|
| Duplicate child_run_id | SQLite IntegrityError → 409 Conflict |
| Duplicate version_number per root | SQLite IntegrityError → 409 Conflict |
| Duplicate source_set_checksum per root | SQLite IntegrityError → 409 Conflict (idempotent) |
| Empty target_coverage_ids | Pydantic ValidationError → 422 |
| Empty source_task_ids | Pydantic ValidationError → 422 |
| Non-existent source run | AppError(404) → 404 Not Found |
| Cross-workspace lineage | Application-layer rejection → 404 |

---

## 5. Verification

| Contract | Test File | Key Tests |
|----------|-----------|-----------|
| Run relations + unique constraints | `tests/app/test_phase6_migrations.py` | `test_revision_7_creates_all_tables`, `test_unique_constraints_relations_child_run` |
| Report versions + unique constraints | `tests/app/test_phase6_migrations.py` | `test_unique_constraints_report_versions` |
| Verification runs + unique constraints | `tests/app/test_phase6_migrations.py` | `test_unique_constraints_verification_runs` |
| FK constraints + cascade delete | `tests/app/test_phase6_migrations.py` | `test_foreign_key_constraints_verification_findings`, `test_cascade_delete_report_version_sources`, `test_cascade_delete_verification_findings` |
| Lineage parent/child | `tests/app/test_research_run_lineage.py` | `test_create_root_to_child_relation`, `test_prevent_cycles_child_equals_parent`, `test_child_can_only_have_one_parent`, `test_get_parent_returns_correct_relation` |
| Coverage rerun atomicity | `tests/app/test_phase6_transactions.py` | `test_coverage_rerun_creates_relation_and_derivation_atomically` |
| Child snapshot compilation | `tests/app/test_child_snapshot_compiler.py` | `test_deterministic_child_snapshot_compilation_for_coverage`, `test_compile_for_task_rerun` |
| GlobalEvidenceRef | `tests/app/test_global_evidence_ref.py` | `test_creation`, `test_serialization_evref_format` |
| Report version source set | `tests/app/test_phase6_transactions.py` | `test_report_version_source_set_atomic_creation` |
| Verification run + findings | `tests/app/test_phase6_transactions.py` | `test_verification_run_plus_findings_atomic` |
