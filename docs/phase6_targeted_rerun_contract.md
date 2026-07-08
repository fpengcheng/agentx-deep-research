# Phase 6 Targeted Rerun Contract

**Date**: 2026-06-26
**Status**: Final / Frozen
**Schema Version**: 1.0
**Child Snapshot Compiler**: `child_snapshot_compiler.py`
**Derivation Type**: `targeted-v1`

---

## 1. Overview

Targeted rerun allows re-executing a subset of a completed research run — either specific coverage areas (coverage rerun) or specific DAG tasks (task rerun). The contract defines how a child `ResearchInputSnapshot` is deterministically derived from a parent snapshot and a `SnapshotDerivation` record.

---

## 2. Rerun Types

| Type | `relation_type` | `derivation_type` | Trigger |
|------|-----------------|-------------------|---------|
| Coverage Rerun | `coverage_rerun` | `targeted_coverage` | User selects coverage areas with weak/missing/contradicted evidence |
| Task Rerun | `task_rerun` | `targeted_task` | User selects DAG tasks that failed or produced degraded results |

---

## 3. Child Snapshot Derivation Rules

### 3.1 Input Sources

The `ChildSnapshotCompiler.compile_child_snapshot(derivation_id)` reads:

1. `SnapshotDerivation` record by `derivation_id`
2. Parent `ResearchInputSnapshot` by `parent_snapshot_id`
3. Parent `ResearchRun` by `source_run_id`

### 3.2 Derivation Steps

```python
def compile_child_snapshot(derivation_id: str) -> dict:
    derivation = derivation_repo.get(derivation_id)
    parent_snapshot = snapshot_repo.get(derivation.parent_snapshot_id)
    parent_run = run_repo.get(derivation.source_run_id)

    # 1. Start from parent snapshot as base
    child = parent_snapshot.model_copy(deep=True)

    # 2. Assign new IDs
    child.snapshot_id = derivation.child_snapshot_id
    child.checksum = compute_checksum(child)

    # 3. Override target coverage (coverage rerun)
    if derivation.derivation_type == "targeted_coverage":
        overrides["target_coverage_ids"] = derivation.target_coverage_ids
        overrides["included_coverage_ids"] = derivation.included_coverage_ids
        overrides["dependency_closure"] = derivation.dependency_closure

    # 4. Override tasks (task rerun)
    if derivation.derivation_type == "targeted_task":
        overrides["source_task_ids"] = derivation.source_task_ids

    # 5. Preserve parent metadata
    result["parent_snapshot_ref"] = {
        "parent_snapshot_id": parent_snapshot.snapshot_id,
        "source_run_id": parent_run.research_run_id,
        "workspace_id": parent_run.workspace_id,
    }

    return result
```

### 3.3 Dependency Closure (Coverage Rerun)

When targeting coverage IDs `[A, B]`:
- Computed dependency closure `= A ∪ B ∪ dependencies(A) ∪ dependencies(B)`
- The child run will include **target** + **dependencies** as required
- Non-dependency coverage items from parent are excluded
- The closure is stored in `incluced_coverage_ids_json` on the derivation record

### 3.4 Task Seed (Task Rerun)

When targeting tasks `[T1, T2]`:
- `task_seed_json` contains the parent task outputs/results as seed context
- Child DAG planner uses task seed to avoid re-generating what was already correct
- `source_task_ids_json` enumerates the exact tasks being re-executed

---

## 4. Targeted Brief Template

Each child run receives a targeted research brief derived from the parent:

```
Targeted Rerun Brief
====================
Parent Run: {parent_run_id}
Rerun Type: {coverage_rerun | task_rerun}
Target Coverage IDs: {coverage_ids}
Target Task IDs: {task_ids}
Reason: {rerun_reason}

Original Brief:
{parent_brief}
```

The targeted brief is stored in `parent_state_summary_json` on the derivation record.

---

## 5. Contract Invariants

1. `derivation.child_snapshot_id` MUST differ from `derivation.parent_snapshot_id`
2. `derivation.source_run_id` MUST reference a completed `research_runs` row
3. `derivation.parent_snapshot_id` MUST reference an existing `research_input_snapshots` row
4. `relation.child_run_id` MUST differ from `relation.parent_run_id` (no self-referencing)
5. `relation.root_run_id` MUST equal the root of the lineage tree
6. For coverage rerun: `target_coverage_ids_json` MUST be non-empty array (validated by Pydantic)
7. For task rerun: `source_task_ids_json` MUST be non-empty array (validated by Pydantic)
8. Dependency closure MUST be a strict superset of targets (includes dependencies)
9. Child run MUST use the same `workspace_id` as parent

---

## 6. Verification

| Test | File | Description |
|------|------|-------------|
| `test_deterministic_child_snapshot_compilation_for_coverage` | `tests/app/test_child_snapshot_compiler.py` | Full coverage rerun child snapshot compilation |
| `test_compile_for_task_rerun` | `tests/app/test_child_snapshot_compiler.py` | Task rerun child snapshot compilation |
| `test_compile_nonexistent_derivation` | `tests/app/test_child_snapshot_compiler.py` | Error on missing derivation |
| `test_compile_nonexistent_source_run` | `tests/app/test_child_snapshot_compiler.py` | Error on missing source run |
| `test_coverage_dependency_closure_preserved` | `tests/app/test_child_snapshot_compiler.py` | Dependency closure integrity |
| `test_targeted_brief_preserved_in_overrides` | `tests/app/test_child_snapshot_compiler.py` | Targeted brief in overrides |
| `test_rerun_missing_coverage` | `tests/app/test_coverage_rerun_service.py` | Coverage rerun for missing evidence |
| `test_rerun_weak_coverage` | `tests/app/test_coverage_rerun_service.py` | Coverage rerun for weak evidence |
| `test_rerun_contradicted_coverage` | `tests/app/test_coverage_rerun_service.py` | Coverage rerun for contradicted evidence |
| `test_reject_empty_coverage_ids` | `tests/app/test_coverage_rerun_service.py` | Reject empty target set |
| `test_reject_nonexistent_run` | `tests/app/test_coverage_rerun_service.py` | Reject nonexistent parent run |
| `test_child_run_independence_new_ids_differ_from_parent` | `tests/app/test_coverage_rerun_service.py` | Child IDs differ from parent |
| `test_rerun_failed_task` | `tests/app/test_task_rerun_service.py` | Task rerun for failed tasks |
| `test_rerun_degraded_task` | `tests/app/test_task_rerun_service.py` | Task rerun for degraded results |
| `test_reject_empty_task_ids` | `tests/app/test_task_rerun_service.py` | Reject empty task set |
| `test_task_rerun_nonexistent_run` | `tests/app/test_task_rerun_service.py` | Reject nonexistent parent |
| `test_task_rerun_with_coverage_ids_preserves_tree` | `tests/app/test_task_rerun_service.py` | Lineage tree preservation |
| `test_coverage_rerun_creates_relation_and_derivation_atomically` | `tests/app/test_phase6_transactions.py` | Atomic relation + derivation |
