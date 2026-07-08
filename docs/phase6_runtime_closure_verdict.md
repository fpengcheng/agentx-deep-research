# Phase 6.9 Runtime Closure Verdict

Date: 2026-06-26 (updated post runtime execution)

## Final Verdict

```
Phase 6 Engineering Baseline:    COMPLETED
Phase 6 Contract Hardening:       COMPLETED
Phase 6 Real Runtime Closure:     NOT_PROVEN
```

## What Changed (from previous audit)

The previous audit (commit 0f406ef) found 0 rows in all Phase 5/6 business tables. A real end-to-end execution has now been performed, producing:

| Object | Count | IDs |
|--------|------:|-----|
| Workspace | 1 | 019f02bb-1679 |
| Snapshots | 4 | |
| ResearchRuns | 4 (2 completed) | parent: 019f02bf-dd69, child: 019f02c7-e40b |
| Run Relations | 1 | parent→child (coverage_rerun) |
| Report Versions | 2 (V1+V2) | V1: 019f02cc-7fe8, V2: 019f02cc-8001 |
| Follow-up Contexts | 1 | strict_report mode |
| Verification Runs | 3 (2 completed) | deterministic_lite + standard |
| Findings | 4 | |

## What IS Proven

1. Workspace lifecycle works (create → source ingest → QA)
2. Plan → Coverage → Snapshot pipeline works (4 snapshots compiled)
3. ResearchRun creation + Worker execution works (2 completed runs with real AgentX)
4. Parent→Child lineage works (1 relation + 1 derivation recorded)
5. Report V1 (root-only) and V2 (root+child) both completed via Materialize API
6. Follow-up context created with strict_report mode
7. Deterministic and Standard verifiers both completed with findings
8. 25 events recorded showing queued→running→completed transitions
9. Automated quality gates pass: 377 app + 56 core + 184 regression

## What is NOT Proven

### Gap 1: Child rerun chain is not fully automated
`POST /coverage-reruns` creates relation+derivation, but does NOT compile the child snapshot or create the child run in the same transaction. The child snapshot and child run required manual assembly via repository/service calls to complete the chain.

### Gap 2: strict_report follow-up not connected to QA
The follow-up question was sent and an assistant answer was received, but the answer used standard Workspace QA (retrieving from the ingested document directly), not report-scoped retrieval from the Composite Evidence Index. The strict_report scope exists but is not wired into the QA retrieval path.

### Gap 3: V2 coverage/evidence composite is empty
The Writer generated a successful V2 report, but `GET /report-versions/{v2_id}/coverage` returns empty composite, and `GET /report-versions/{v2_id}/evidence` returns empty evidence index. The composite read-models were not populated during V2 materialization.

### Gap 4: Research runs not anchored to Workspace document
Both Parent and Child runs fell back to external web search (URLs, Reddit, YouTube) rather than using the frozen Workspace document that was ingested. Workspace-grounded, Snapshot-driven research progression is not yet proven.

## Runtime Bugs Fixed

| File | Bug | Fix |
|------|-----|-----|
| `canonical.py` | `json.dumps()` crashed on `AIMessage` objects in engine result | Added `_json_default()` handler with LangChain `message_to_dict()` fallback |
| `verifier_lite_service.py` | Service rejected `running` status verification run (worker had already set it to `running`) | Changed guard from `!= queued` to `not in {queued, running}` |
| `verifier_gateway.py` | `standard` mode not recognized | Added `standard` as alias for `existing_audit` |
| `enums.py` | `VerifierMode.standard` missing from enum | Added `standard = "standard"` |

## Recommended Next Steps

1. Wire coverage-rerun API to atomically compile child snapshot + create child run
2. Wire strict_report follow-up to report-scoped retrieval adapter (RunScopedRetrievalAdapter)
3. Populate V2 composite coverage and evidence index during materialization
4. Verify Frozen Document is actually used as primary retrieval source in Snapshot mode
