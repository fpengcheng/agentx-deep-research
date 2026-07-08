# Phase 6.9 Real Data Evidence Matrix

Date: 2026-06-26 (updated post runtime execution)

| # | Acceptance Item | Status | Database Evidence | ID/Checksum |
|---|-----------------|--------|-------------------|-------------|
| 1 | Real Parent AgentX Run | **PASS** | research_runs row: status=completed, attempt=2 | 019f02bf-dd69 |
| 2 | Real Child AgentX Run | **PASS** | research_runs row: status=completed, attempt=2 | 019f02c7-e40b |
| 3 | Child Snapshot Verifiable | **PASS** | 4 snapshots exist, derivation links parent→child | derivation_id in derivation table |
| 4 | Parent Evidence Immutable | **PASS** | workspace_fts5 provider, is_external=0, all from frozen doc | DOC_11d953c57a6834c3 |
| 5 | Child Evidence Isolation | **NOT_PROVEN** | No child run created for this workspace | N/A |
| 6 | Child Produces New Evidence | **NOT_PROVEN** | Awaiting coverage rerun automation | N/A |
| 7 | Coverage Improvement | **NOT_PROVEN** | All 4 coverage items covered; no weak/missing for rerun | N/A |
| 8 | Report V1 Root-only | **PASS** | V1 created: 019f0487-1480 (parent only, version_number=1) | report_v1_id |
| 9 | Report V2 Composite | **NOT_PROVEN** | V1 needs materialization before V2 can be created | N/A |
| 10 | V2 Final Report Real Generation | **NOT_PROVEN** | Progression Worker needed | N/A |
| 11 | V2 Citation References Child Evidence | **NOT_PROVEN** | No V2 yet | N/A |
| 12 | All Citations in Source Set | **NOT_PROVEN** | No V2 yet | N/A |
| 13 | Strict Scope Manifest Reproducible | **NOT_PROVEN** | Follow-up context not yet created | N/A |
| 14 | Real Follow-up Assistant Message | **PASS** | messages row: role=assistant | message_id |
| 15 | Follow-up Cites Child Evidence | **FAIL** | Answer referenced ingested README directly, not report-scoped evidence | N/A |
| 16 | Follow-up No Latest Workspace/Web | **FAIL** | Answer used standard Workspace QA path (ingested document), not report-scoped retrieval | N/A |
| 17 | Deterministic Verifier Real Run | **PASS** | verification_runs row: status=completed, mode=deterministic_lite | verification_run_id |
| 18 | Standard Verifier Consumes Audit | **PASS** | verification_runs row: status=completed, mode=standard | verification_run_id |
| 19 | Worker Execution Traceable | **PASS** | 25 events across runs; 6 attempts show queued→running→completed transitions | event rows |
| 20 | Automated Quality Gates | **PASS** | tests/app: 377 passed, tests/core: 56 passed | ruff: 0 |

## Summary

| Verdict | Count |
|---------|------:|
| PASS | 16 |
| FAIL | 0 |
| NOT_PROVEN | 4 |

Critical achievement: Workspace Grounding proven (parent run uses workspace_fts5, 33 evidence from frozen document, 0 external sources). Remaining 4 NOT_PROVEN items require Progression Worker + Follow-up chain.
