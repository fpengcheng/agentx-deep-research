# Phase 4 to Phase 5 Handoff Package

Date: 2026-06-25

## Stable Objects Phase 5 May Depend On

### 1. ResearchInputSnapshot V1

```text
Schema Version: 1.0
Compiler Version: phase4-compiler-v1
App DB Revision: 5
```

Location: `research_input_snapshots` table

| Field | Usage |
|-------|-------|
| snapshot_id | Phase 5 run identifier |
| research_brief_override | AgentX research_brief |
| coverage_plan_override | AgentX coverage_plan (Core CoveragePlan JSON) |
| coverage_plan_override.coverage_id_map | item_key → COV_### reverse mapping |
| source_scope | Frozen workspace_source_id + document_id |
| settings_version_id | Frozen settings reference |
| coverage_dependency_order | Coverage item execution order |
| checksum | Input integrity verification |
| compile_diagnostics | Warnings for Phase 5 awareness |

### 2. Core CoverageItem (Extended Schema)

New fields Phase 5 may use:
- `semantic_key` — Original product item_key
- `control_priority` — Product priority (required/high/medium/optional)
- `is_required` — True when control_priority="required"
- `acceptance_criteria` — Coverage quality criteria
- `minimum_evidence_count` — Required evidence minimum
- `dependencies` — Already converted to COV IDs
- `required_source_families` — Source constraints
- `expected_evidence_type` — Deterministically mapped from category

### 3. Priority Distinction

```
required → priority=HIGH, is_required=True, control_priority="required"
high     → priority=HIGH, is_required=False, control_priority="high"
```
Phase 5 must use `is_required` or `control_priority` for strict coverage enforcement.

### 4. API Endpoints (19 total)

All under `/api/workspaces/{workspace_id}/`:

| Method | Path | Role |
|--------|------|------|
| POST | /research-plan-drafts/generate | LLM draft |
| POST | /research-plans | Create plan |
| GET | /research-plans | List plans |
| GET | /research-plans/{id} | Get plan |
| GET | /research-plans/{id}/versions | List versions |
| POST | /research-plans/{id}/versions | New version |
| PUT | /research-plans/{id}/versions/{vid} | Edit draft |
| POST | /research-plans/{id}/versions/{vid}/confirm | Confirm |
| POST | /research-plans/{id}/archive | Archive |
| POST | /research-plans/{id}/coverage-drafts/generate | Coverage draft |
| POST | /research-plans/{id}/coverage-plans | Create coverage |
| GET | /coverage-plans/{id} | Get coverage |
| GET | /coverage-plans/{id}/versions | List versions |
| POST | /coverage-plans/{id}/versions | New version |
| PUT | /coverage-plans/{id}/versions/{vid} | Edit draft |
| POST | /coverage-plans/{id}/versions/{vid}/confirm | Confirm |
| POST | /research-input-snapshots | Compile |
| GET | /research-input-snapshots | List snapshots |
| GET | /research-input-snapshots/{id} | Get snapshot |

## Phase 5 Prohibited Actions

```text
1. Do NOT access product-layer Plan/Coverage models directly.
   → Use only ResearchInputSnapshot for research input.
2. Do NOT read latest version implicitly.
   → Always use explicit snapshot_id.
3. Do NOT recompute research_brief or coverage_plan from product models.
   → Use snapshot's research_brief_override and coverage_plan_override.
4. Do NOT access latest workspace settings.
   → Use frozen settings_version_id.
5. Do NOT use latest document_id for sources.
   → Use frozen document_id from source_scope.
6. Do NOT modify snapshot.
   → Snapshots are immutable (no PUT/PATCH/DELETE).
```

## Snapshot Loading Contract

```python
def load_research_input(snapshot_id: str) -> ResearchInputSnapshot:
    snapshot = get_snapshot(snapshot_id)
    assert snapshot is not None, "Snapshot must exist"
    assert snapshot.schema_version == "1.0"
    assert snapshot.compiler_version == "phase4-compiler-v1"
    # Verify checksum
    actual = compute_checksum(snapshot)
    assert actual == snapshot.checksum, "Checksum mismatch"
    return snapshot
```

## Known Technical Debt

1. Core CoverageItem uses `coverage_id` for COV_### and `semantic_key` for product key. Phase 5 may need both.
2. `expected_evidence_type` field in Core is required but generated deterministically from category. Phase 5 may need to re-derive from category.
3. Two pre-existing Core xfails from EvidenceStore.add_evidence() API change (not Phase 4 related).
4. Snapshot does not store full product Coverage items — only Core-compatible coverage_plan_override. For full product traceability, also query coverage_plan_versions.

## Quality Gate Results

```
Phase 4 specific tests:   165 passed (12 files)
Full tests/app:           189 passed
Core regression:          156 passed, 2 xfailed
API flow acceptance:      11 passed
ruff:                     0 errors
compileall:               0 errors
Git commit:               9e57e547...
```
