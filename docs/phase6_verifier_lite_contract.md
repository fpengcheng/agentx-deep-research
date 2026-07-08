# Phase 6 Verifier Lite Contract

**Date**: 2026-06-26
**Status**: Final / Frozen
**Verifier Lite Schema**: 1.0
**Source Contract Version**: 1.0

---

## 1. Overview

Verifier Lite is a lightweight, configurable report verification layer that runs after report generation. It supports three modes, is designed to be LLM-optional (mode 1 uses no LLM), and reuses existing audit data when available.

---

## 2. Three Modes

### Mode 1: `deterministic_lite` (No LLM)

Runs purely deterministic checks on the report structure and evidence grounding:

| Check | Description | Finding Type |
|-------|-------------|--------------|
| Coverage completeness | Every `is_required=True` item has `status=covered` | `weak_coverage` |
| Citation presence | Every claim section has at least one citation | `citation_missing` |
| Evidence grounding | Every citation maps to an existing evidence record | `unsupported_claim` |
| Source set consistency | All cited sources exist in report version's source set | `unsupported_claim` |
| Artifact integrity | All referenced artifacts exist and are readable | `missing_artifact` |

**No LLM calls** — runs instantly, always available.

### Mode 2: `standard` (With Existing Audit Adapter)

Reuses existing Red-Blue verification audits from Phase 5 runs:

```python
class ExistingAuditAdapter:
    def __init__(self, report_version_id: str):
        # Load all source runs for this report version
        sources = rv_source_repo.list_by_report_version(report_version_id)

    def get_existing_audits(self) -> list[AuditRecord]:
        audits = []
        for source in sources:
            run_audits = audit_repo.get_by_run(source.research_run_id)
            audits.extend(run_audits)
        return audits

    def validate_against_report(self, report_content: str) -> list[VerificationFinding]:
        # Cross-reference existing audit findings with new report
        for audit in self.get_existing_audits():
            yield from audit.to_verification_findings()
```

**LLM calls**: Only if existing audits are insufficient for claims that need fresh analysis.

### Mode 3: `iterative_retrieval` (Active Search)

Active search mode that performs iterative retrieval to verify claims:

```
For each claim in report:
    1. Extract claim text
    2. Search for supporting/contradicting evidence
    3. If ambiguous → refine search query → search again
    4. Score evidence against claim
    5. Generate finding with confidence
```

**LLM calls**: Yes — for claim extraction, search query refinement, and evidence scoring.

---

## 3. Finding Structure

```python
class VerificationFinding(BaseModel):
    finding_id: str
    verification_run_id: str
    finding_type: VerificationFindingType  # weak_coverage | unsupported_claim | citation_missing
    severity: FindingSeverity               # info | warning | error | critical
    subject_type: str                       # coverage | claim | citation | artifact
    subject_ref: str                        # Reference ID (coverage ID, claim ID, citation ID)
    message: str                            # Human-readable message
    confidence: float                       # 0.0 to 1.0
    coverage_ids_json: str                  # JSON array of related coverage IDs
    citation_refs_json: str                 # JSON array of related citation references
    evidence_refs_json: str                 # JSON array of GlobalEvidenceRef strings
    suggested_action_json: str | None       # JSON object with suggested remediation
    metadata_json: str | None               # Additional metadata
    created_at: str
```

### Finding Types

| Type | Severity | Description |
|------|----------|-------------|
| `weak_coverage` | `warning` | Coverage item has weak evidence |
| `missing_coverage` | `error` | Required coverage item has no evidence |
| `unsupported_claim` | `critical` | Claim lacks evidence grounding |
| `citation_missing` | `error` | Section has no citations |
| `citation_stale` | `warning` | Citation references outdated source |
| `conflicting_evidence` | `critical` | Evidence contradicts claim |
| `missing_artifact` | `error` | Referenced artifact not found |

### Severity Levels

| Severity | Meaning | Suggested Action |
|----------|---------|------------------|
| `info` | Informational | No action required |
| `warning` | Potential issue | Consider review |
| `error` | Definite issue | Fix before publishing |
| `critical` | Report-breaking | Must fix |

---

## 4. Suggested Actions

Each finding can carry a `suggested_action_json`:

```json
{
    "action": "rerun_coverage",
    "target_coverage_ids": ["COV_005"],
    "reason": "Coverage COV_005 has weak evidence (confidence 0.25)",
    "strategy": "coverage_rerun"
}
```

Or:

```json
{
    "action": "add_citation",
    "target_section": "Section 3.2",
    "reason": "Section 3.2 has no citations",
    "strategy": "manual_review"
}
```

---

## 5. Verification Run State Machine

```
queued → running → completed
      → canceled
                → failed
```

- `queued`: Created but not yet started
- `running`: Verification in progress
- `completed`: All checks finished, findings available
- `failed`: Verification failed (e.g., report not found, evidence store inaccessible)
- `canceled`: Manually canceled

---

## 6. Deterministic Checks (Mode 1 Detail)

### Check 1: Coverage Completeness

```
For each coverage item in report_version.coverage_composite:
    if item.is_required and item.status != "covered":
        finding = VerificationFinding(
            finding_type="weak_coverage" if item.status == "weak" else "missing_coverage",
            severity="warning" if item.status == "weak" else "error",
            subject_type="coverage",
            subject_ref=item.coverage_id,
            confidence=0.9,
        )
```

### Check 2: Citation Presence

```
For each section in report.sections:
    if section.claims and not section.citations:
        finding = VerificationFinding(
            finding_type="citation_missing",
            severity="error",
            subject_type="citation",
            subject_ref=section.section_id,
            confidence=1.0,
        )
```

### Check 3: Evidence Grounding

```
For each citation in report.citations:
    evidence = evidence_index.get(citation.evidence_ref)
    if evidence is None:
        finding = VerificationFinding(
            finding_type="unsupported_claim",
            severity="critical",
            subject_type="claim",
            subject_ref=citation.claim_id,
            confidence=1.0,
            evidence_refs_json=json.dumps([citation.evidence_ref]),
        )
```

---

## 7. Contract Invariants

1. `(report_version_id, verifier_mode, verifier_version, input_checksum)` UNIQUE
2. `verifier_version = "1.0"` for all Verifier Lite runs
3. `source_contract_version = "1.0"` for all Verifier Lite runs
4. `deterministic_lite` mode makes NO LLM calls — purely rule-based
5. `standard` mode reuses existing audits via `ExistingAuditAdapter`
6. `iterative_retrieval` mode is the only mode that performs active search
7. `verification_findings` cascade-delete with `verification_runs` (FK ON DELETE CASCADE)
8. Every finding has `confidence ≥ 0.0` and `confidence ≤ 1.0`
9. Suggested actions reference actionable strategies: `rerun_coverage`, `add_citation`, `manual_review`

---

## 8. Verification

| Test | File | Description |
|------|------|-------------|
| `test_verification_run_plus_findings_atomic` | `tests/app/test_phase6_transactions.py` | Atomic verification run + findings creation |
| `test_multiple_findings_per_verification_run` | `tests/app/test_phase6_transactions.py` | Multiple findings (weak_coverage, unsupported_claim, citation_missing) |
| `test_unique_constraints_verification_runs` | `tests/app/test_phase6_migrations.py` | Verification run uniqueness |
| `test_foreign_key_constraints_verification_findings` | `tests/app/test_phase6_migrations.py` | FK constraints on findings |
| `test_cascade_delete_verification_findings` | `tests/app/test_phase6_migrations.py` | Cascade delete from verification_runs |
| `test_verification_endpoints_return_404_for_bad_ids` | `tests/app/test_phase6_api.py` | API error handling |
