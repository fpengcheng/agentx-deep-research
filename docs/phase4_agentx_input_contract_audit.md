# Phase 4 AgentX Input Contract Audit (Final)

Date: 2026-06-25

## 1. Core CoverageItem Schema (Final Extended)

| Field | Type | Default | Phase 4 Added | Notes |
|-------|------|---------|--------------|-------|
| coverage_id | str | required | No | Mapped from product item_key (COV_###) |
| semantic_key | str\|None | None | **Yes** | Product item_key preserved for Phase 5 mapping |
| title | str\|None | None | **Yes** | |
| description | str | required | No | |
| category | str | required | No | |
| priority | CoveragePriority | MEDIUM | No | HIGH/MEDIUM/LOW |
| control_priority | str\|None | None | **Yes** | Product priority: required/high/medium/optional |
| is_required | bool | False | **Yes** | True when control_priority="required" |
| rationale | str\|None | None | **Yes** | |
| expected_evidence_type | str | required | No | Determined by category mapping |
| required_source_families | list[str] | [] | No | |
| acceptance_criteria | list[str] | [] | **Yes** | |
| minimum_evidence_count | int\|None | None | **Yes** | |
| assigned_task_ids | list[str] | [] | No | |
| evidence_ids | list[str] | [] | No | |
| dependencies | list[str] | [] | **Yes** | Converted from semantic keys to COV IDs |
| related_key_question_keys | list[str] | [] | **Yes** | |
| expected_output | str\|None | None | **Yes** | |
| display_order | int\|None | None | **Yes** | Determines COV_### ordering |
| status | CoverageStatus | PENDING | No | |
| gap_reason | str\|None | None | No | |
| report_section | str\|None | None | No | |

**Pydantic config: No `extra="forbid"`** — safe for backward compatibility.

## 2. ID Mapping (Product → Core)

Deterministic generation: sort by display_order, then item_key.
- `item_key` → `semantic_key`
- First item → `COV_001`, second → `COV_002`, etc.

Coverage ID map stored in `coverage_plan_override.coverage_id_map`:
```json
{"technical_routes": "COV_001", "commercialization_timeline": "COV_002"}
```

## 3. Priority Mapping

```
required → HIGH (is_required=True, control_priority="required")
high     → HIGH (is_required=False, control_priority="high")
medium   → MEDIUM
optional → LOW
```

Phase 5 distinguishes required vs high via `control_priority` and `is_required` fields.

## 4. Evidence Type Mapping (Deterministic)

Single source of truth: `CATEGORY_TO_EVIDENCE_TYPE` dict in `agentx_coverage_adapter.py`.

```
background  → factual_summary
method      → methodology
comparison  → comparative_evidence
performance → quantitative_evidence
cost        → quantitative_evidence
risk        → risk_evidence
regulation  → official_policy
market      → market_evidence
timeline    → temporal_evidence
limitation  → limitation_evidence
future      → forecast_evidence
custom      → general_evidence
```

## 5. Dependency Mapping

Product dependencies use semantic `item_key`. Adapter converts to COV IDs:
```
dependencies=["technical_routes"] → dependencies=["COV_001"]
```
Missing dependencies rejected by CoverageValidator before Adapter runs.

## 6. Phase 5 Loading Rules

```text
1. Load ResearchInputSnapshot by snapshot_id
2. Read research_brief_override as AgentX research_brief
3. Read coverage_plan_override as AgentX coverage_plan
4. Use coverage_id_map for reverse lookups
5. Use control_priority/is_required for strict coverage enforcement
6. Verify checksum before execution
7. Do NOT access product-layer Plan/Coverage/Settings directly
```

## 7. Compatibility Verification

Tests: `tests/core/test_phase4_coverage_compatibility.py` (42 tests + 7 adapter tests)
- Core 回归: 156 passed, 2 xfailed (pre-existing EvidenceStore API change)
