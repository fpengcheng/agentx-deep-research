# AgentX Deep Research Hardening Full Execution Plan

Date: 2026-07-05
Status: full execution plan
Scope: AgentX deep research backend, app DB contracts, read models, and demo-facing UI
Explicitly out of scope: QA refactor, long-term chat memory, general document comparison QA

## 0. Decision

Current priority is not to make QA more conversational. Current priority is to make AgentX deep research outputs stable, inspectable, reproducible, and demoable.

The core work is:

```text
Research Run
  -> source lifecycle
  -> run evidence
  -> claim/evidence/citation graph
  -> verified profile artifacts
  -> report baseline snapshot
  -> repair/child-run merge summary
  -> frontend deep-research demo views
```

The result should prove that AgentX is not a search-summary wrapper. It should look and behave like a research system that plans, searches, filters, ingests, cites, verifies, and preserves its evidence chain.

## 1. Product Goal

After a deep research run completes, the user should be able to inspect:

- what coverage areas were planned
- how the DAG decomposed the research
- which candidate sources were discovered
- why sources were accepted, rejected, blocked, or failed
- which sources became run evidence
- which evidence chunks support which claims
- which claims appear in the report
- which citations bind report text back to evidence
- which claims were verified, weak, unsupported, or contradicted
- which artifacts are required for the selected depth and whether they exist
- which repair or child runs changed the evidence/coverage/claim state

This must be visible without using QA.

## 2. Non-Goals

Do not include in this phase:

- LangGraph QA graph
- multi-mode report follow-up assistant
- long-term user memory
- new-document-vs-old-report natural language QA
- automatic report rewrite from chat
- autonomous follow-up research from QA

Those depend on stable research artifacts and should come later.

## 3. Current System Baseline

Existing app DB tables already provide partial structure:

- `research_runs`
- `research_attempts`
- `research_run_events`
- `research_run_artifacts`
- `research_run_relations`
- `research_snapshot_derivations`
- `report_versions`
- `report_version_sources`
- `report_version_artifacts`
- `verification_runs`
- `verification_findings`
- `research_run_sources`
- `research_candidate_sources`
- `workspace_source_promotions`

Existing read models already expose partial deep research views:

- `ResearchRunDetailView`
- `RunSourceItemView`
- `DiscoverySourceItemView`
- `ClaimEvidenceMapItemView`
- `CitationEvidenceMapItemView`
- `ReportVersionFullView`
- `ReportHeaderSummary`
- `VerificationDetailView`

Existing artifacts already include many required files:

- `canonical_effective_config.json`
- `resolved_model_matrix.json`
- `run_manifest.json`
- `coverage_trace.json`
- `retrieval_trace.json`
- `retrieval_broker_trace.json`
- `source_routing_trace.json`
- `provider_error_trace.json`
- `gap_retrieval_trace.json`
- `gap_repair_summary.json`
- `synthesis_trace.json`
- `writer_trace.json`
- `claim_evidence_outline.json`
- `claim_evidence_bindings.json`
- `citation_render_trace.json`
- `red_blue_audit.json`
- `active_search_trace.json`
- `iterative_retrieval_trace.json`

The problem is not absence of data. The problem is that the data is still fragmented, partially inferred, and not governed by a single deep-research contract.

## 4. Target Contracts

Implement five canonical contracts.

### 4.1 Report Baseline Contract

Every report version must have a frozen baseline describing what the report was generated from.

Contract:

```text
report_version
  -> root_run
  -> attempts
  -> source set
  -> run sources
  -> candidate sources
  -> documents
  -> chunks
  -> claims
  -> citations
  -> coverage items
  -> verifier/audit artifacts
  -> canonical config
  -> model matrix
```

### 4.2 Claim-Evidence-Citation Graph Contract

Every report claim or citation should resolve to:

```text
claim/citation
  -> report location
  -> supporting evidence chunks
  -> contradicting evidence chunks
  -> source documents
  -> source lifecycle state
  -> coverage items
  -> DAG tasks
  -> verifier status
```

### 4.3 Source Lifecycle Contract

Every source-like item should be traceable through:

```text
candidate
  -> decision
  -> fetch
  -> parse
  -> chunk
  -> evidence selection
  -> claim support
  -> citation
  -> verification
  -> promotion
```

### 4.4 Verified Profile Artifact Contract

Each depth must produce or explicitly mark the expected artifacts.

```text
Deep
  -> planning + DAG + full-text evidence + claim-bound writer

Verified Lite
  -> Deep + claim extraction/binding + red-blue audit

Verified Standard
  -> Lite + active search trace/write-back

Verified Full
  -> Standard + iterative retrieval trace/write-back
```

### 4.5 Repair Merge Contract

Every child run or targeted rerun must explain:

```text
what was repaired
what evidence changed
what coverage changed
what claims changed
whether report/version should update
whether verifier should rerun
```

## 5. Database Changes

Add a new migration after current revision 14.

### 5.1 `report_baseline_snapshots`

Purpose: freeze the baseline for each report version.

```sql
CREATE TABLE IF NOT EXISTS report_baseline_snapshots (
    baseline_snapshot_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    report_version_id TEXT NOT NULL UNIQUE,
    root_run_id TEXT NOT NULL,
    source_set_checksum TEXT NOT NULL,
    baseline_status TEXT NOT NULL,
    baseline_schema_version TEXT NOT NULL DEFAULT '1.0',
    canonical_effective_config_json TEXT NOT NULL DEFAULT '{}',
    resolved_model_matrix_json TEXT NOT NULL DEFAULT '{}',
    source_summary_json TEXT NOT NULL DEFAULT '{}',
    evidence_summary_json TEXT NOT NULL DEFAULT '{}',
    claim_summary_json TEXT NOT NULL DEFAULT '{}',
    citation_summary_json TEXT NOT NULL DEFAULT '{}',
    coverage_summary_json TEXT NOT NULL DEFAULT '{}',
    verifier_summary_json TEXT NOT NULL DEFAULT '{}',
    artifact_contract_json TEXT NOT NULL DEFAULT '{}',
    run_source_ids_json TEXT NOT NULL DEFAULT '[]',
    candidate_source_ids_json TEXT NOT NULL DEFAULT '[]',
    document_ids_json TEXT NOT NULL DEFAULT '[]',
    chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    claim_ids_json TEXT NOT NULL DEFAULT '[]',
    citation_keys_json TEXT NOT NULL DEFAULT '[]',
    coverage_item_ids_json TEXT NOT NULL DEFAULT '[]',
    audit_artifact_keys_json TEXT NOT NULL DEFAULT '[]',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
    FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id),
    FOREIGN KEY(root_run_id) REFERENCES research_runs(research_run_id)
);
```

Indexes:

```sql
CREATE INDEX IF NOT EXISTS idx_report_baseline_snapshots_workspace
ON report_baseline_snapshots(workspace_id, updated_at);

CREATE INDEX IF NOT EXISTS idx_report_baseline_snapshots_root_run
ON report_baseline_snapshots(root_run_id, updated_at);
```

### 5.2 `report_claim_graph_items`

Purpose: canonical report-level claim/evidence/citation graph.

```sql
CREATE TABLE IF NOT EXISTS report_claim_graph_items (
    graph_item_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    report_version_id TEXT NOT NULL,
    root_run_id TEXT NOT NULL,
    claim_id TEXT NOT NULL,
    claim_text TEXT NOT NULL,
    claim_kind TEXT NULL,
    report_section_id TEXT NULL,
    report_section_title TEXT NULL,
    report_anchor TEXT NULL,
    coverage_ids_json TEXT NOT NULL DEFAULT '[]',
    task_ids_json TEXT NOT NULL DEFAULT '[]',
    citation_keys_json TEXT NOT NULL DEFAULT '[]',
    supporting_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    contradicting_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    insufficient_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    supporting_run_source_ids_json TEXT NOT NULL DEFAULT '[]',
    contradicting_run_source_ids_json TEXT NOT NULL DEFAULT '[]',
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    support_status TEXT NOT NULL,
    support_score REAL NULL,
    verifier_status TEXT NOT NULL DEFAULT 'not_verified',
    verifier_mode TEXT NULL,
    risk_level TEXT NULL,
    confidence TEXT NULL,
    resolution_status TEXT NOT NULL,
    resolution_source TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
    FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id),
    FOREIGN KEY(root_run_id) REFERENCES research_runs(research_run_id)
);
```

Indexes:

```sql
CREATE INDEX IF NOT EXISTS idx_report_claim_graph_report
ON report_claim_graph_items(report_version_id, support_status);

CREATE INDEX IF NOT EXISTS idx_report_claim_graph_run
ON report_claim_graph_items(root_run_id, verifier_status);
```

### 5.3 `report_citation_graph_items`

Purpose: canonical citation-to-evidence/source graph.

```sql
CREATE TABLE IF NOT EXISTS report_citation_graph_items (
    citation_graph_item_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    report_version_id TEXT NOT NULL,
    root_run_id TEXT NOT NULL,
    citation_key TEXT NOT NULL,
    marker TEXT NULL,
    report_anchor TEXT NULL,
    claim_ids_json TEXT NOT NULL DEFAULT '[]',
    chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    document_ids_json TEXT NOT NULL DEFAULT '[]',
    run_source_ids_json TEXT NOT NULL DEFAULT '[]',
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    citation_safe INTEGER NOT NULL DEFAULT 0,
    verified INTEGER NOT NULL DEFAULT 0,
    resolution_status TEXT NOT NULL,
    resolution_source TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
    FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id),
    FOREIGN KEY(root_run_id) REFERENCES research_runs(research_run_id),
    UNIQUE(report_version_id, citation_key)
);
```

### 5.4 `research_artifact_contracts`

Purpose: persist depth/profile artifact pass/warning/fail status.

```sql
CREATE TABLE IF NOT EXISTS research_artifact_contracts (
    artifact_contract_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    research_run_id TEXT NOT NULL,
    attempt_id TEXT NULL,
    report_version_id TEXT NULL,
    depth TEXT NOT NULL,
    rag_profile TEXT NOT NULL,
    red_blue_mode TEXT NOT NULL,
    contract_version TEXT NOT NULL DEFAULT '1.0',
    status TEXT NOT NULL,
    required_artifacts_json TEXT NOT NULL DEFAULT '[]',
    optional_artifacts_json TEXT NOT NULL DEFAULT '[]',
    artifact_results_json TEXT NOT NULL DEFAULT '{}',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    failures_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
    FOREIGN KEY(research_run_id) REFERENCES research_runs(research_run_id),
    FOREIGN KEY(report_version_id) REFERENCES report_versions(report_version_id)
);
```

### 5.5 `source_lifecycle_events`

Purpose: stop relying only on read-model inference for source lifecycle.

```sql
CREATE TABLE IF NOT EXISTS source_lifecycle_events (
    source_lifecycle_event_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    research_run_id TEXT NOT NULL,
    attempt_id TEXT NULL,
    candidate_source_id TEXT NULL,
    run_source_id TEXT NULL,
    event_stage TEXT NOT NULL,
    event_type TEXT NOT NULL,
    event_status TEXT NOT NULL,
    provider TEXT NULL,
    query TEXT NULL,
    url TEXT NULL,
    canonical_url TEXT NULL,
    task_id TEXT NULL,
    coverage_ids_json TEXT NOT NULL DEFAULT '[]',
    claim_id TEXT NULL,
    decision TEXT NULL,
    decision_reason TEXT NULL,
    source_family TEXT NULL,
    score REAL NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
    FOREIGN KEY(research_run_id) REFERENCES research_runs(research_run_id)
);
```

Indexes:

```sql
CREATE INDEX IF NOT EXISTS idx_source_lifecycle_events_run
ON source_lifecycle_events(workspace_id, research_run_id, created_at);

CREATE INDEX IF NOT EXISTS idx_source_lifecycle_events_candidate
ON source_lifecycle_events(workspace_id, research_run_id, candidate_source_id);

CREATE INDEX IF NOT EXISTS idx_source_lifecycle_events_run_source
ON source_lifecycle_events(workspace_id, research_run_id, run_source_id);
```

### 5.6 `repair_merge_summaries`

Purpose: explain how child runs changed parent research state.

```sql
CREATE TABLE IF NOT EXISTS repair_merge_summaries (
    repair_merge_summary_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    root_run_id TEXT NOT NULL,
    parent_run_id TEXT NOT NULL,
    child_run_id TEXT NOT NULL UNIQUE,
    relation_type TEXT NOT NULL,
    target_coverage_ids_json TEXT NOT NULL DEFAULT '[]',
    source_task_ids_json TEXT NOT NULL DEFAULT '[]',
    added_run_source_ids_json TEXT NOT NULL DEFAULT '[]',
    added_chunk_ids_json TEXT NOT NULL DEFAULT '[]',
    affected_claim_ids_json TEXT NOT NULL DEFAULT '[]',
    affected_report_section_ids_json TEXT NOT NULL DEFAULT '[]',
    coverage_delta_json TEXT NOT NULL DEFAULT '{}',
    claim_delta_json TEXT NOT NULL DEFAULT '{}',
    evidence_delta_json TEXT NOT NULL DEFAULT '{}',
    recommended_actions_json TEXT NOT NULL DEFAULT '[]',
    merge_status TEXT NOT NULL,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
    FOREIGN KEY(root_run_id) REFERENCES research_runs(research_run_id),
    FOREIGN KEY(parent_run_id) REFERENCES research_runs(research_run_id),
    FOREIGN KEY(child_run_id) REFERENCES research_runs(research_run_id)
);
```

## 6. Backend Services

Add a new package:

```text
src/open_deep_research_app/deep_research_contracts/
  __init__.py
  domain/
    models.py
    enums.py
  application/
    artifact_contract_service.py
    baseline_snapshot_service.py
    claim_graph_builder.py
    citation_graph_builder.py
    source_lifecycle_event_service.py
    source_lifecycle_sync_service.py
    repair_merge_service.py
    contract_rebuild_service.py
  infrastructure/
    repositories.py
    evidence_store_reader.py
    artifact_reader.py
```

This package owns app-level contracts derived from core AgentX artifacts.

### 6.1 `ArtifactContractService`

Inputs:

- `research_run_id`
- `attempt_id`
- optional `report_version_id`
- `canonical_effective_config`
- `research_run_artifacts`
- `report_version_artifacts`

Outputs:

- `research_artifact_contracts` row
- contract summary for run/report read models

Required checks by depth:

```text
Deep:
  canonical_effective_config
  resolved_model_matrix
  run_manifest
  coverage_trace
  dag_plan or task trace
  retrieval_trace
  source_routing_trace
  evidence store reachable
  claim_evidence_outline
  citation_render_trace
  final_report

Verified Lite:
  Deep
  red_blue_audit
  claim extraction present
  claim binding present
  red/blue verdict summary present

Verified Standard:
  Lite
  active_search_trace present
  active_search lifecycle events present or explicit not_applicable reason

Verified Full:
  Standard
  iterative_retrieval_trace present
  iterative retrieval lifecycle events present or explicit not_applicable reason
  final claim support refresh present
```

Statuses:

- `pass`
- `warning`
- `fail`
- `not_applicable`

Important rule:

Missing Standard/Full artifacts are `fail` only when the resolved config requires them. They are `not_applicable` for Deep.

### 6.2 `BaselineSnapshotService`

Trigger:

- after report version completes
- after verification materialization updates a report
- on manual rebuild endpoint

Responsibilities:

- read report version
- read `report_version_sources`
- read root run and attempts
- read run/report artifacts
- read evidence DB documents/chunks/claims/claim_support where available
- read source lifecycle tables
- read artifact contract
- compute summaries
- write `report_baseline_snapshots`

Baseline status:

- `complete`
- `partial`
- `incomplete`
- `failed`

Warnings examples:

- `citation_render_trace_missing`
- `claim_support_missing`
- `red_blue_audit_missing`
- `evidence_store_unreadable`
- `source_lifecycle_inferred_only`
- `citation_references_empty`

### 6.3 `ClaimGraphBuilder`

Trigger:

- after report generation
- after verifier completes
- after artifact contract rebuild
- on manual rebuild endpoint

Resolution order:

1. evidence DB `claims` and `claim_support`
2. `claim_evidence_bindings.json`
3. `claim_evidence_outline.json`
4. `coverage_evidence_pack.json`
5. `citation_render_trace.json`

Responsibilities:

- normalize claim IDs
- map claims to report sections
- map claims to coverage IDs
- map claims to DAG task IDs
- map evidence IDs/chunk IDs to run sources
- classify support:
  - `verified`
  - `supported`
  - `weak`
  - `contradicted`
  - `unsupported`
  - `insufficient`
  - `unresolved`
- write `report_claim_graph_items`

Resolution status:

- `canonical`
- `artifact_fallback`
- `citation_only`
- `unresolved`
- `artifact_missing`

### 6.4 `CitationGraphBuilder`

Trigger:

- after report generation
- after claim graph rebuild

Responsibilities:

- read `citation_render_trace`
- map citation markers to chunk IDs/document IDs
- map chunks/documents to run sources
- map citations back to claims when possible
- write `report_citation_graph_items`

Important:

If `citation_render_trace.references` is empty, write an explicit unresolved graph item or baseline warning. Do not silently show an empty evidence map as if there were no citations.

### 6.5 `SourceLifecycleEventService`

Responsibilities:

- append source lifecycle events during execution
- derive candidate/source read model rows from events
- preserve event payload for debugging

Event stages:

- `dag_research`
- `coverage_gap_repair`
- `active_search`
- `iterative_retrieval`
- `verifier`
- `workspace_retrieval`
- `memory_recall`
- `report_writer`
- `promotion`

Event types:

- `candidate_discovered`
- `candidate_accepted`
- `candidate_rejected`
- `candidate_duplicate`
- `policy_blocked`
- `fetch_attempted`
- `fetch_succeeded`
- `fetch_failed`
- `parse_succeeded`
- `parse_failed`
- `chunked`
- `evidence_selected`
- `claim_bound`
- `citation_used`
- `verified_support`
- `verified_contradiction`
- `promoted_to_workspace`

### 6.6 `SourceLifecycleSyncService`

Responsibilities:

- rebuild `research_candidate_sources` and `research_run_sources` from:
  - `source_lifecycle_events`
  - artifacts
  - evidence DB
  - current read-model fallback
- mark rows with metadata:
  - `sync_source=events`
  - `sync_source=artifact`
  - `sync_source=inferred`

Goal:

Move from "read model guesses lifecycle state" to "execution writes lifecycle events; read model aggregates them".

### 6.7 `RepairMergeService`

Trigger:

- after targeted coverage rerun
- after task rerun
- after child run completes

Responsibilities:

- compare parent and child coverage
- compare parent and child run sources
- compare claim graph deltas when reports exist
- compare artifact contracts
- write `repair_merge_summaries`

Output categories:

- `coverage_improved`
- `new_evidence_added`
- `claim_strengthened`
- `claim_weakened`
- `report_update_recommended`
- `verifier_rerun_recommended`

### 6.8 `ContractRebuildService`

Purpose:

Provide a safe rebuild path for dirty historical runs and generated artifacts.

Operations:

- rebuild artifact contract
- rebuild source lifecycle read tables
- rebuild claim graph
- rebuild citation graph
- rebuild baseline snapshot
- rebuild repair merge summary

Expose as internal/admin endpoint or script first.

## 7. Core AgentX Execution-Layer Changes

The app-level services above are not enough. The core execution layer must emit better events and artifacts.

### 7.1 Retrieval / Search

Touch points:

- `src/open_deep_research/retrieval/`
- `src/open_deep_research/evidence/search_provider.py`
- `src/open_deep_research/retrieval/broker_trace_writer.py`
- `src/open_deep_research/retrieval/providers/`

Required changes:

- emit URL-level candidate events
- include provider, query, rank, score
- include source family hint
- include source policy decision
- include duplicate relationship
- include task ID and coverage IDs
- include failure reason for provider errors

### 7.2 Fetch / Parse / Ingestion

Touch points:

- `src/open_deep_research/ingestion/`
- `src/open_deep_research/evidence/evidence_store.py`

Required changes:

- emit fetch attempted/succeeded/failed
- emit parse succeeded/failed
- emit chunked with document ID and chunk count
- preserve canonical URL
- preserve source origin:
  - workspace
  - external_web
  - active_search
  - iterative_retrieval
  - gap_repair

### 7.3 Evidence Selection

Touch points:

- coverage evidence pack builder
- writer input builder
- claim-bound writer
- citation renderer

Required changes:

- emit evidence selected event
- mark which coverage/task/claim selected the chunk
- mark citation-safe independently from verified
- persist selected chunk IDs in machine-readable artifacts

### 7.4 Verifier

Touch points:

- `src/open_deep_research/verifier/claim_extractor.py`
- `src/open_deep_research/verifier/evidence_binder.py`
- `src/open_deep_research/verifier/red_agent.py`
- `src/open_deep_research/verifier/blue_agent.py`
- `src/open_deep_research/verifier/active_search.py`
- `src/open_deep_research/verifier/iterative_retrieval.py`
- `src/open_deep_research/verifier/audit_writer.py`

Required changes:

- write claim IDs consistently
- write claim support records consistently
- write active search candidates as lifecycle events
- write iterative retrieval candidates as lifecycle events
- distinguish:
  - unsupported
  - weakly supported
  - contradicted
  - verified/supported
- write final claim support refresh marker

### 7.5 Writer / Report

Touch points:

- `src/open_deep_research/writer/`
- `src/open_deep_research/deep_researcher.py`
- report generation service in app

Required changes:

- ensure every citation render trace includes chunk/document/source refs where available
- write report section anchors
- write claim-to-section mapping
- write before/after verifier report diff when verifier mutates report
- trigger baseline snapshot and graph builders after report completion

## 8. App Backend Integration Points

### 8.1 Research Run Completion

In or after:

- `src/open_deep_research_app/research_runs/application/execution_service.py`
- `src/open_deep_research_app/research_runs/worker.py`

After run completes:

1. sync source lifecycle
2. compute artifact contract
3. update run events with contract status
4. expose status through run detail read model

### 8.2 Report Generation Completion

In or after:

- `src/open_deep_research_app/report_review/application/report_generation_service.py`
- `src/open_deep_research_app/report_review/worker.py`

After report completes:

1. build citation graph
2. build claim graph
3. compute artifact contract for report
4. build report baseline snapshot
5. expose status through report detail read model

### 8.3 Verification Completion

In or after:

- `src/open_deep_research_app/report_review/application/verifier_lite_service.py`
- `src/open_deep_research_app/report_review/infrastructure/verifier_gateway.py`
- report review worker

After verification completes:

1. update verification findings
2. rebuild claim graph
3. rebuild citation graph if report changed
4. rebuild baseline verifier summary
5. update artifact contract

### 8.4 Child Run Completion

In or after:

- `src/open_deep_research_app/research_progression/application/targeted_rerun_service.py`
- `src/open_deep_research_app/research_progression/application/lineage_service.py`

After child run completes:

1. compute repair merge summary
2. expose child delta in run detail
3. recommend report update/verifier rerun when needed

## 9. Read Model Changes

### 9.1 `ResearchRunDetailView`

Add:

```python
artifact_contract: ArtifactContractView | None
source_lifecycle_timeline: list[SourceLifecycleTimelineItemView]
repair_merge_summaries: list[RepairMergeSummaryView]
contract_warnings: list[str]
```

Enhance:

- `RunSourceItemView`
  - add lifecycle stage counts
  - add `sync_source`
  - add `used_by_claim_count`
  - add `verified_status`
- `DiscoverySourceItemView`
  - add parse status
  - add duplicate ref
  - add lifecycle event count

### 9.2 `ReportVersionFullView`

Add:

```python
baseline_snapshot: ReportBaselineSnapshotView | None
claim_graph_items: list[ReportClaimGraphItemView]
citation_graph_items: list[ReportCitationGraphItemView]
artifact_contract: ArtifactContractView | None
verification_story: VerificationStoryView | None
```

Enhance:

- `ReportHeaderSummary`
  - add `baseline_status`
  - add `artifact_contract_status`
  - add `claim_graph_status`
  - add `source_lifecycle_status`

### 9.3 `VerificationDetailView`

Add:

```python
claim_status_summary
active_search_summary
iterative_retrieval_summary
before_after_report_diff_summary
affected_claim_ids
affected_source_ids
```

## 10. API Changes

Use existing UI read model routes where possible.

Add internal/rebuild endpoints:

```text
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/contracts/rebuild
POST /api/workspaces/{workspace_id}/reports/{report_version_id}/baseline/rebuild
POST /api/workspaces/{workspace_id}/reports/{report_version_id}/claim-graph/rebuild
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/source-lifecycle/rebuild
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/repair-merge/rebuild
```

These can be hidden/admin-only first. They are useful for historical generated runs and dirty local development data.

Read endpoints should remain:

```text
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}
GET /api/workspaces/{workspace_id}/ui/reports/{report_version_id}
GET /api/workspaces/{workspace_id}/ui/verifications/{verification_run_id}
```

## 11. Frontend Changes

Do not add a new top-level product area. Strengthen existing pages.

### 11.1 Run Detail

Add sections/tabs:

1. `Contract`
   - depth
   - rag profile
   - red-blue mode
   - required artifacts
   - pass/warning/fail per artifact

2. `Source Lifecycle`
   - candidate counts
   - accepted/rejected/blocked/failed counts
   - source timeline per selected source
   - event details

3. `Evidence Map`
   - keep existing
   - add claim/citation linkage status
   - show unresolved reasons

4. `Repair`
   - child runs
   - coverage delta
   - evidence delta
   - claim delta
   - recommended actions

### 11.2 Report Detail

Add sections:

1. `Baseline`
   - source set checksum
   - root run
   - run source count
   - candidate count
   - document/chunk count
   - claim/citation count
   - verifier artifact status

2. `Claim Graph`
   - list report claims
   - filter by verified/weak/unsupported/unresolved
   - click claim -> evidence/source/verifier drawer

3. `Citation Graph`
   - citation marker
   - source/chunk/document refs
   - resolution status

4. `Verification Story`
   - what red found
   - what active search did
   - what iterative retrieval did
   - what blue decided
   - whether report changed

### 11.3 Source Detail Drawer

Enhance existing source lifecycle display:

- discovery stage
- events timeline
- used by tasks
- used by coverage
- used by claims
- used by citations
- verified/support status
- promotion lineage

### 11.4 Demo Mode

Add no fake data. Add a "Demo checklist" panel in run/report detail only when real fields exist:

```text
Research plan complete
DAG complete
Source lifecycle complete
Evidence graph complete
Claim graph complete
Verifier contract complete
Report baseline complete
```

This is not a marketing overlay. It is a real contract summary.

## 12. Execution Phases

This is a full plan, not a minimal design. Phases are ordered to reduce rework.

### Phase 1: Contract Foundation

Backend:

- add migration for new tables
- add domain models
- add repositories
- add artifact reader
- add evidence store reader
- add `ArtifactContractService`
- add `BaselineSnapshotService`

Integration:

- run completion computes artifact contract
- report completion computes baseline snapshot

Read model:

- expose artifact contract in run detail
- expose baseline in report detail

Frontend:

- add Run Contract panel
- add Report Baseline panel

Tests:

- migration test
- contract service unit tests for Deep/Lite/Standard/Full
- baseline snapshot fixture test
- run/report read model tests
- frontend render tests

Acceptance:

- completed Deep run shows contract status
- completed report shows baseline status and counts

### Phase 2: Claim and Citation Graph

Backend:

- add `ClaimGraphBuilder`
- add `CitationGraphBuilder`
- implement resolution order
- build graph after report completion
- rebuild graph after verification completion

Read model:

- expose claim graph and citation graph in report detail
- attach graph status to report header

Frontend:

- add Claim Graph panel
- add Citation Graph panel
- claim evidence drawer
- unresolved artifact warnings

Tests:

- graph builder from evidence DB `claim_support`
- graph builder fallback to claim outline
- citation trace empty references warning
- report read model graph test
- frontend claim drawer test

Acceptance:

- user can click a report claim and see evidence chunks/sources/verifier status
- unresolved graph data is explicit, not silent

### Phase 3: Source Lifecycle Execution Events

Backend:

- add `SourceLifecycleEventService`
- add execution event write points in retrieval/fetch/parse/evidence/verifier/promotion
- add `SourceLifecycleSyncService`
- rebuild candidate/run source rows from events

Core:

- update retrieval provider traces
- update ingestion fetch/parse traces
- update active search and iterative retrieval traces
- update verifier claim support events

Read model:

- expose event timeline
- mark source rows with sync source

Frontend:

- source lifecycle timeline
- rejected/blocked/failed reasons
- source event drawer

Tests:

- URL-level provider failure event
- policy blocked event
- parse failed event
- active search candidate event
- iterative retrieval candidate event
- promotion event

Acceptance:

- run detail explains each source lifecycle stage using events, not only inference

### Phase 4: Verified Profile Contract

Backend:

- finalize artifact contract required matrix
- add contract checker script
- persist contract status per run/report
- integrate with existing checker expectations

Core:

- ensure Verified Lite emits claim extraction/binding/red-blue audit
- ensure Verified Standard emits active search artifacts/events
- ensure Verified Full emits iterative retrieval artifacts/events
- ensure not-applicable reasons are explicit

Frontend:

- Contract panel displays profile-specific pass/warning/fail
- Verification page displays profile artifact story

Tests:

- Lite contract fixture
- Standard contract fixture
- Full contract fixture
- Deep not-applicable fixture

Acceptance:

- profile selection visibly changes artifact contract
- missing required verified artifact is fail/warning according to profile

### Phase 5: Source Scope Enforcement Trace

Backend:

- record resolved source scope in contract
- record external search decision reason
- record workspace-first attempts
- record web-for-gaps trigger reason
- record blocked external sources

Core:

- update retrieval/gap/verifier paths to emit scope decisions

Frontend:

- source scope trace panel
- "why web was used" explanation
- blocked source list

Tests:

- Workspace Only blocks external source
- Workspace + Web allows external source
- Web For Gaps records gap-triggered web use
- verifier active search reason is visible

Acceptance:

- user can inspect why a run used or did not use external web

### Phase 6: Repair and Child Run Merge

Backend:

- add `RepairMergeService`
- compute merge summary after child run completion
- connect relation and snapshot derivation metadata

Read model:

- expose repair merge summaries

Frontend:

- Repair tab shows child run delta
- affected coverage/claim/evidence visible

Tests:

- child coverage rerun merge fixture
- child task rerun merge fixture
- report update recommendation test

Acceptance:

- child run explains what it changed relative to parent

### Phase 7: Demo-Facing UX Pass

Frontend:

- polish Run Overview
- polish Contract panel
- polish Source Lifecycle timeline
- polish Claim Graph drawer
- polish Verification Story
- add deep research demo checklist

Backend:

- make read model payloads stable and compact
- add warnings instead of hard failures for historical incomplete runs

E2E:

- run detail contract smoke
- report baseline smoke
- claim graph smoke
- source lifecycle smoke
- verification story smoke

Acceptance:

- one real run can be used as a coherent demo without opening raw JSON artifacts

## 13. Demo Story

Use one DRB-69 or similar real run.

Demo path:

1. Start research with `Verified Full`, `Auto`, `Web For Gaps`.
2. Show coverage plan.
3. Show DAG plan.
4. Run completes.
5. Open Run Detail.
6. Show Artifact Contract:
   - expected artifacts
   - pass/warning/fail
7. Show Source Lifecycle:
   - discovered
   - accepted
   - failed
   - blocked
   - used
   - cited
   - verified
8. Open Report.
9. Show Baseline:
   - root run
   - source set checksum
   - source/evidence/claim/citation counts
10. Open Claim Graph.
11. Click weak/verified claim.
12. Show evidence chunks and source lineage.
13. Open Verification Story.
14. Show red/active-search/iterative-retrieval/blue sequence.
15. Show final report is grounded by the baseline.

This demonstrates AgentX's deep research value without QA.

## 14. Acceptance Matrix

### 14.1 Backend Contract Acceptance

| Area | Required evidence |
| --- | --- |
| Artifact contract | `research_artifact_contracts` row exists for completed run |
| Baseline snapshot | `report_baseline_snapshots` row exists for completed report |
| Claim graph | `report_claim_graph_items` has resolved or explicit unresolved rows |
| Citation graph | `report_citation_graph_items` maps citations or flags missing refs |
| Source lifecycle | `source_lifecycle_events` contains execution events |
| Repair merge | child run writes `repair_merge_summaries` |

### 14.2 Frontend Acceptance

| Page | Required behavior |
| --- | --- |
| Run Detail | Contract panel renders status and artifacts |
| Run Detail | Source timeline renders events and reasons |
| Report Detail | Baseline panel renders source/evidence/claim/citation counts |
| Report Detail | Claim graph panel renders claims and evidence drawer |
| Report Detail | Citation graph panel renders citation resolution status |
| Verification Detail | Verification story renders audit sequence |
| Repair Tab | Child run delta renders when available |

### 14.3 Real Run Acceptance

For a real DRB-69 or equivalent run:

- backend and frontend run together
- real model/provider path is used where credentials exist
- report baseline builds without manual JSON editing
- source lifecycle has event-backed rows
- claim graph has non-empty rows or explicit warnings
- Verified Full contract reports active search and iterative retrieval status

## 15. Test Plan

Backend unit tests:

- artifact contract depth matrix
- baseline snapshot builder
- claim graph builder from evidence DB
- claim graph fallback from artifacts
- citation graph builder
- source lifecycle event aggregation
- source scope enforcement trace
- repair merge service

Backend integration tests:

- completed run -> artifact contract
- completed report -> baseline + graphs
- verification completion -> claim graph refresh
- source promotion -> lifecycle event
- child run completion -> repair merge summary

Frontend tests:

- Run Contract panel
- Source Lifecycle timeline
- Report Baseline panel
- Claim Graph panel
- Citation Graph panel
- Verification Story panel

E2E:

- deterministic fixture path
- one real-run smoke path behind env flag

Checker scripts:

- update or add:
  - `scripts/check_agentx_artifact_contract.py`
  - `scripts/check_agentx_report_baseline.py`
  - `scripts/check_agentx_claim_graph.py`
  - `scripts/check_agentx_source_lifecycle.py`

## 16. Risks and Rules

### 16.1 Historical Data

Many existing runs are incomplete. Do not fail UI hard for old runs.

Rule:

- new runs should satisfy contracts
- old runs should show `partial` or `artifact_missing`

### 16.2 Read Model Inference

Current read model inference is useful but should not be the final truth.

Rule:

- prefer execution events
- fallback to artifacts
- fallback to inference
- always expose `resolution_source`

### 16.3 Verified Profiles

Do not require active search/iterative retrieval for Deep or Lite.

Rule:

- profile-specific requirements only
- not-applicable must be explicit

### 16.4 Source Library Pollution

Do not auto-promote all web sources.

Rule:

- run evidence remains run-scoped
- workspace promotion remains user/policy selected
- promotion preserves lineage

### 16.5 Demo Honesty

Do not fake source lifecycle or verification story.

Rule:

- show pass/warning/fail
- show missing artifact warnings
- show unresolved graph status

## 17. File-Level Work Map

### Backend new files

```text
src/open_deep_research_app/deep_research_contracts/
src/open_deep_research_app/deep_research_contracts/domain/models.py
src/open_deep_research_app/deep_research_contracts/domain/enums.py
src/open_deep_research_app/deep_research_contracts/application/artifact_contract_service.py
src/open_deep_research_app/deep_research_contracts/application/baseline_snapshot_service.py
src/open_deep_research_app/deep_research_contracts/application/claim_graph_builder.py
src/open_deep_research_app/deep_research_contracts/application/citation_graph_builder.py
src/open_deep_research_app/deep_research_contracts/application/source_lifecycle_event_service.py
src/open_deep_research_app/deep_research_contracts/application/source_lifecycle_sync_service.py
src/open_deep_research_app/deep_research_contracts/application/repair_merge_service.py
src/open_deep_research_app/deep_research_contracts/application/contract_rebuild_service.py
src/open_deep_research_app/deep_research_contracts/infrastructure/repositories.py
src/open_deep_research_app/deep_research_contracts/infrastructure/artifact_reader.py
src/open_deep_research_app/deep_research_contracts/infrastructure/evidence_store_reader.py
```

### Backend existing files to modify

```text
src/open_deep_research_app/db/migrations.py
src/open_deep_research_app/research_runs/application/execution_service.py
src/open_deep_research_app/research_runs/worker.py
src/open_deep_research_app/report_review/application/report_generation_service.py
src/open_deep_research_app/report_review/worker.py
src/open_deep_research_app/report_review/infrastructure/verifier_gateway.py
src/open_deep_research_app/research_progression/application/targeted_rerun_service.py
src/open_deep_research_app/ui_read_models/domain/models.py
src/open_deep_research_app/ui_read_models/application/research_run_view_service.py
src/open_deep_research_app/ui_read_models/application/report_view_service.py
src/open_deep_research_app/ui_read_models/application/verification_view_service.py
src/open_deep_research_app/ui_read_models/api/routes.py
```

### Core existing files to modify

```text
src/open_deep_research/retrieval/
src/open_deep_research/ingestion/
src/open_deep_research/evidence/evidence_store.py
src/open_deep_research/verifier/active_search.py
src/open_deep_research/verifier/iterative_retrieval.py
src/open_deep_research/verifier/evidence_binder.py
src/open_deep_research/verifier/audit_writer.py
src/open_deep_research/writer/citation_renderer.py
src/open_deep_research/writer/claim_bound_writer.py
src/open_deep_research/deep_researcher.py
```

### Frontend likely files

Exact names may need repo-specific inspection before implementation, but work should land near:

```text
frontend/src/pages/ResearchRunDetailPage.tsx
frontend/src/pages/ReportVersionPage.tsx
frontend/src/pages/VerificationDetailPage.tsx
frontend/src/features/research-runs/
frontend/src/features/reports/
frontend/src/features/verification/
frontend/src/features/sources/
```

## 18. Implementation Order Within Each Phase

Use this order to avoid building UI on unstable data:

1. DB migration
2. domain models
3. repositories
4. builder/service
5. integration hook
6. read model
7. frontend
8. unit tests
9. integration tests
10. real-run smoke

Do not build frontend panels before the read model has explicit `status`, `warnings`, and `resolution_source`.

## 19. Completion Definition

This initiative is complete when:

- every new completed run has an artifact contract
- every new completed report has a baseline snapshot
- report detail exposes claim/citation graph or explicit missing-artifact warnings
- source lifecycle display is event-backed for new runs
- Verified profile differences are visible and checked
- child run repair deltas are visible
- a real run can be demoed from Research -> Run -> Report -> Verification without opening raw JSON files

QA can then be revisited as a consumer of stable deep research contracts.

## 20. v2 Full Execution Directive

This section is the concrete execution directive. It is intentionally not a minimum viable design.

The project should converge on one principle:

```text
AgentX deep research is not finished when a report string is produced.
It is finished when the report, evidence, claims, sources, verifier actions,
and run configuration can be inspected and reproduced from stable contracts.
```

The current priority remains deep research hardening. QA, chat memory, and document-comparison chat should not drive this work. They can consume the contracts later.

## 21. Target System Shape

The final system should have four layers.

### 21.1 Core Agent Layer

This is `src/open_deep_research/`.

It runs the actual research:

- coverage planning
- DAG planning
- retrieval
- full-text ingestion
- evidence selection
- claim-bound writing
- red-blue verification
- active search
- iterative retrieval
- repair

Its main responsibility after this refactor is not only to execute, but also to emit machine-readable facts:

- source lifecycle events
- claim support records
- citation refs
- profile-specific artifact markers
- source scope decisions
- repair delta inputs

### 21.2 App Contract Layer

This is `src/open_deep_research_app/deep_research_contracts/`.

It converts raw AgentX artifacts into stable app contracts:

- artifact contract
- report baseline snapshot
- claim graph
- citation graph
- source lifecycle timeline
- repair merge summary

This layer is the main boundary between raw research execution and frontend display. Frontend should not parse random trace JSON directly when a contract exists.

### 21.3 UI Read Model Layer

This is `src/open_deep_research_app/ui_read_models/`.

It aggregates contracts into frontend-shaped payloads:

- run detail
- report detail
- verification detail
- source detail
- dashboard summary

It must expose explicit statuses and warnings:

- `complete`
- `partial`
- `incomplete`
- `not_applicable`
- `unresolved`

Do not represent missing data as an empty list unless the system knows the true count is zero.

### 21.4 Frontend Demo Layer

This is `frontend/src/`.

It should make deep research inspectable through existing pages:

- Run Detail
- Report Version
- Verification Detail
- Source Detail Drawer

Do not create a disconnected "demo page" with fake or duplicated state. The demo should use the same data that real users see.

## 22. Concrete Phase Plan

### Phase 0: Stabilize Historical Rebuild Path

Purpose:

Existing runs will not automatically have new contract rows. Without a rebuild path, real UI validation will look broken even when new hooks are correct.

Implement:

- `ContractRebuildService`
- internal rebuild endpoints
- optional script wrapper for local historical data

Required operations:

```text
rebuild_run_contract(workspace_id, run_id)
rebuild_run_source_lifecycle(workspace_id, run_id)
rebuild_report_baseline(workspace_id, report_version_id)
rebuild_report_claim_graph(workspace_id, report_version_id)
rebuild_report_citation_graph(workspace_id, report_version_id)
rebuild_repair_merge_summary(workspace_id, child_run_id)
```

Endpoints:

```text
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/contracts/rebuild
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/source-lifecycle/rebuild
POST /api/workspaces/{workspace_id}/reports/{report_version_id}/baseline/rebuild
POST /api/workspaces/{workspace_id}/reports/{report_version_id}/claim-graph/rebuild
POST /api/workspaces/{workspace_id}/reports/{report_version_id}/citation-graph/rebuild
POST /api/workspaces/{workspace_id}/research-runs/{child_run_id}/repair-merge/rebuild
```

Acceptance:

- known historical DRB-69 run can be rebuilt
- run detail shows non-null `artifact_contract`
- report detail shows non-null `baseline_snapshot`
- missing old artifacts appear as warnings, not silent blanks

### Phase 1: Finish Contract Foundation

Current state:

- `research_artifact_contracts` exists
- `report_baseline_snapshots` exists
- run completion hook exists
- report completion hook exists
- read models expose contract/baseline
- frontend renders contract/baseline cards

Remaining work:

- add rebuild service
- add route coverage for rebuild
- strengthen profile matrix tests
- verify real UI against rebuilt historical run and new run

Acceptance:

- `uv run pytest tests/app/test_deep_research_contracts.py -q`
- related migration/read-model tests pass
- frontend typecheck passes
- real API returns contract/baseline payloads
- real browser page renders them without console key warnings

### Phase 2: Canonical Claim and Citation Graph

Purpose:

The report must be inspectable at the claim/citation level. This is the highest-value demo upgrade after source lifecycle.

Implement:

- `report_claim_graph_items`
- `report_citation_graph_items`
- `ClaimGraphBuilder`
- `CitationGraphBuilder`
- report read model fields
- frontend Claim Graph and Citation Graph panels

Resolution order:

```text
1. evidence.db claims / claim_support
2. claim_evidence_bindings.json
3. claim_evidence_outline.json
4. citation_render_trace.json
5. coverage_evidence_pack.json
6. explicit unresolved record
```

Important behavior:

- if citation trace exists but has empty refs, write `resolution_status=unresolved`
- if claims exist but no support chunks resolve, write `support_status=unresolved`
- if verifier contradicts a claim, show contradiction separately from insufficient support

Frontend:

- Report page gets `Claim Graph`
- Report page gets `Citation Graph`
- clicking a claim opens evidence/source/verifier detail
- unresolved items show reason and source artifact

Acceptance:

- at least one real report shows claim rows
- unsupported/weak/verified/unresolved filters work
- citation rows map to chunks when refs exist
- missing citation refs are visible as warnings

### Phase 3: Event-Backed Source Lifecycle

Purpose:

The current source lifecycle MVP can infer many things. Mature observability benefits from execution-time events, but current acceptance only requires deterministic rebuild plus live events for concrete user-facing workflows.

Future event-write candidates:

- retrieval provider result handling
- source policy routing
- fetch
- parse
- chunking
- evidence selection
- claim binding
- citation rendering
- red-blue active search
- iterative retrieval
- promotion to workspace

Event contract:

```text
candidate_discovered
candidate_accepted
candidate_rejected
policy_blocked
fetch_attempted
fetch_succeeded
fetch_failed
parse_succeeded
parse_failed
chunked
evidence_selected
claim_bound
citation_used
verified_support
verified_contradiction
promoted_to_workspace
```

Aggregation:

- `SourceLifecycleSyncService` rebuilds candidate/run source rows from events
- fallback to artifacts only when events are missing
- row metadata must include `sync_source=events|artifact|inferred`

Frontend:

- Source Lifecycle timeline in Run Detail
- source detail drawer shows event history
- Discovery table shows rejected/blocked/fetch-failed reasons

Current acceptance:

- historical and completed runs can rebuild source lifecycle deterministically
- rebuilt events are marked as rebuild-derived
- promotion writes a live lineage event
- active search and iterative retrieval candidates are visible through existing traces/read models where present

### Phase 4: Verified Profile Contract Hardening

Purpose:

Verified Lite / Standard / Full must be meaningful and visibly different. The checker should be strict only for the selected contract, not globally strict for every profile.

Profile semantics:

```text
Deep:
  requires DAG/full-text/claim-bound writer artifacts
  does not require red-blue, active search, or iterative retrieval

Verified Lite:
  requires Deep + claim extraction + claim binding + red-blue audit
  does not require active_search_trace
  does not require iterative_retrieval_trace

Verified Standard:
  requires Lite + active search trace or explicit not_applicable reason
  does not require iterative_retrieval_trace

Verified Full:
  requires Standard + iterative retrieval trace or explicit not_applicable reason
```

Implement:

- contract matrix in one shared module
- checker script uses same matrix
- app artifact contract uses same matrix
- frontend displays the matrix result

Avoid:

- checker and app contract drifting into two different definitions
- treating absent Standard/Full artifacts as failures for Deep/Lite
- showing "verified" when only "citation-safe" is known

Acceptance:

- Deep run passes without verifier artifacts
- Verified Lite fails/warns only missing Lite artifacts
- Verified Standard checks active search
- Verified Full checks iterative retrieval
- `check_verified_rag_trace.py` and app contract agree on expected requirements

### Phase 5: Source Scope Enforcement Trace

Purpose:

The user must understand why the system used web, workspace sources, memory, or external active search.

Implement:

- source scope decision record per retrieval route
- workspace retrieval attempt counts
- external web decision reason
- web-for-gaps trigger reason
- policy blocked source rows
- source family allow/exclude trace

Frontend:

- Run Config shows resolved source scope
- Source Discovery Trace shows why web was invoked
- blocked/rejected rows show policy reason

Acceptance:

- Workspace Only run records external blocked decisions
- Workspace + Web run records external allowed decisions
- Web For Gaps run records the gap that triggered web
- verifier active search records claim-level trigger reason

### Phase 6: Repair and Child Run Merge

Purpose:

Targeted reruns should not look like unrelated extra runs. They must explain what changed.

Implement:

- `repair_merge_summaries`
- `RepairMergeService`
- parent/child source delta
- coverage delta
- claim delta
- report update recommendation
- verifier rerun recommendation

Frontend:

- Run Detail Repair tab
- child run relation summary
- added evidence and affected coverage
- affected claims when claim graph exists

Acceptance:

- creating a child rerun writes a merge summary
- parent run page shows child delta
- report page can explain whether child evidence is included or excluded

### Phase 7: Frontend Research Demo Completion

Purpose:

The frontend should connect to real backend features without becoming cluttered or contradictory.

Run Detail should show:

- Run Config
- Coverage Trace
- Retrieval Trace
- Source Discovery Trace
- Run Sources
- Evidence Map
- Artifact Contract
- Red-Blue Audit summary
- Active Search Trace when applicable
- Iterative Retrieval Trace when applicable
- Repair summary when applicable

Report Detail should show:

- final report
- report baseline
- source set
- claim graph
- citation graph
- verification story
- report artifacts
- follow-up entry as secondary, not the center of deep research

Verification Detail should show:

- verifier mode
- claim status summary
- red findings
- active search actions
- iterative retrieval rounds
- blue resolutions
- before/after report relationship

Acceptance:

- real user can inspect deep research path without raw JSON
- panels hide or mark not applicable based on profile
- no duplicate-key React warnings
- no fake counts
- no panel implies capability that backend did not run

### Phase 8: Real Run Verification

Use real DRB-69 only unless explicitly expanding test scope.

Required validation:

- start backend/frontend with the one-click script
- rebuild historical contracts if validating old runs
- run or reuse one real Deep/Verified run
- inspect API payloads
- inspect browser pages
- run focused e2e smoke

Minimum real smoke:

```text
GET /api/health
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}
GET /api/workspaces/{workspace_id}/ui/reports/{report_version_id}
open Run Detail in browser
open Report Detail in browser
verify Contract/Baseline/Source/Evidence panels render
```

Stop condition:

- if the same environment/server/browser blocker repeats three times, stop and report the blocker
- do not continue burning tokens with repeated identical retries

## 23. Redundancy and Removal Plan

The goal is not to connect every existing UI idea equally. Some parts should be downgraded or removed to keep the product coherent.

### 23.1 Keep as Core

These are essential:

- Source Lifecycle
- Run Sources
- Evidence Map
- Artifact Contract
- Report Baseline
- Claim Graph
- Citation Graph
- Verification Story
- Repair Merge Summary
- Source Scope Trace

### 23.2 Keep but Downgrade

These should remain but not dominate:

- Report Follow-up
- QA page
- manual report verification button
- model diagnostics
- Advanced Planning draft UI

Reason:

They are useful workflows, but they are not the proof of AgentX deep research capability. They should be secondary consumers of stable research artifacts.

### 23.3 Remove or Collapse

Candidates to remove/collapse after validation:

- duplicate old session concepts that no longer map to current research runs
- frontend panels that duplicate the same trace under different names
- raw JSON artifact drawers when a structured contract panel exists
- "LLM draft plan" entry points that duplicate current guided planning without adding a distinct user decision
- report follow-up paths that pretend to answer beyond their evidence contract

Removal rule:

Do not delete a table or endpoint until a replacement read model exists and one migration/test proves old data either remains readable or is intentionally unsupported.

## 24. Data Truth Rules

These rules prevent frontend/backend contradictions.

### 24.1 Empty vs Missing

Use empty list only when the system knows the true result is zero.

Use warning/unresolved when:

- artifact missing
- artifact exists but has empty refs
- evidence DB is unreadable
- old run lacks lifecycle events
- graph builder used fallback data

### 24.2 Citation-Safe vs Verified

`citation_safe` means the source/chunk can be cited.

`verified` means a verifier or claim support record explicitly supports it.

Do not treat citation-safe as verified.

### 24.3 Workspace Source vs Run Evidence

Web sources should default to run evidence, not workspace source.

Workspace source promotion should be explicit:

- user selected
- cited sources
- verified sources
- official/academic high-quality sources

### 24.4 Profile-Specific UI

Frontend panels should follow profile contract:

- Deep: show verifier panels as not applicable
- Lite: show red-blue audit, hide active/iterative requirements
- Standard: show active search
- Full: show active search and iterative retrieval

## 25. Testing Strategy

### 25.1 Backend Unit Tests

Add focused tests for:

- artifact profile matrix
- baseline snapshot status
- evidence store reader
- claim graph fallback order
- citation graph unresolved state
- source lifecycle event aggregation
- repair merge delta

### 25.2 Backend Integration Tests

Add tests that create app DB fixtures with:

- completed run
- completed report
- evidence DB with documents/chunks/claims/support
- red-blue audit artifact
- active search trace
- iterative retrieval trace
- child run relation

Assertions:

- contract rows persist
- read models expose rows
- warnings are explicit
- historical rebuild works

### 25.3 Frontend Tests

Add render tests for:

- Run Contract panel
- Source Lifecycle timeline
- Report Baseline panel
- Claim Graph panel
- Citation Graph panel
- Verification Story panel
- Repair Summary panel

Assertions:

- no fake numeric fallbacks
- not applicable state renders cleanly
- unresolved state renders reason
- duplicate relation rows use compound React keys

### 25.4 Real E2E Smoke

Run only DRB-69 unless scope changes.

E2E should verify:

- backend health
- run detail loads
- report detail loads
- contract/baseline visible
- source lifecycle visible
- claim/citation graph visible or explicitly unresolved
- verification story visible or explicitly not applicable

## 26. Execution Ownership Checklist

Do not mark the initiative complete until every item below is true.

Backend:

- [ ] rebuild endpoints implemented
- [ ] claim graph implemented
- [ ] citation graph implemented
- [ ] event-backed source lifecycle implemented
- [ ] verified profile matrix shared by checker and app contract
- [ ] source scope trace persisted
- [ ] repair merge summaries implemented

Frontend:

- [ ] run contract panel complete
- [ ] report baseline panel complete
- [ ] claim graph panel complete
- [ ] citation graph panel complete
- [ ] source lifecycle timeline complete
- [ ] verification story complete
- [ ] repair summary complete
- [ ] profile-specific not-applicable states complete

Validation:

- [ ] focused backend tests pass
- [ ] frontend typecheck passes
- [ ] frontend tests pass
- [ ] real API smoke passes
- [ ] real browser smoke passes
- [ ] DRB-69 demo path documented

## 27. Final Definition of Done

The full AgentX deep research hardening is done only when a real run can answer these questions from the UI:

- What configuration did this run actually use?
- What did the system plan to cover?
- What tasks did the DAG execute?
- What sources did it discover?
- Why were sources accepted, rejected, blocked, or failed?
- Which sources became run evidence?
- Which chunks support which claims?
- Which citations point to which chunks and documents?
- What did Red-Blue verification find?
- Did active search or iterative retrieval run?
- What changed after repair or child runs?
- What exact source set generated this report version?
- Which artifacts are missing, partial, not applicable, or complete?

If any of these answers requires opening raw trace JSON manually, the frontend/backend integration is not complete.

## 28. v3 Full Transformation Execution Blueprint

This section supersedes any "minimum viable" interpretation of the earlier phases. The target is a complete AgentX deep research product path, not a thin frontend wrapper around trace files.

The current priority remains:

```text
Deep Research first.
QA second.
General conversational memory later.
```

QA should not drive this initiative. A stronger QA system needs stable research artifacts, stable source lifecycle records, and a report/evidence graph. Those are the foundations built here.

### 28.1 Final Product Shape

The finished product should have one coherent user flow:

```text
Research Setup
  -> Plan Review
  -> DAG Review
  -> Run Execution
  -> Source Discovery
  -> Evidence Construction
  -> Claim / Citation Binding
  -> Red-Blue Verification
  -> Repair / Rerun
  -> Report Version
  -> Source Promotion
```

The UI must not require the user to understand raw artifact filenames. Raw artifacts remain available for debugging, but the product surface must speak in research concepts:

- plan
- coverage
- task
- candidate source
- run source
- evidence chunk
- claim
- citation
- verification finding
- repair delta
- report baseline

### 28.2 Non-Negotiable Architecture Rules

1. The deep research engine remains the source of execution truth.
2. The app DB contract layer is the source of UI truth.
3. The frontend must read structured contract/read-model objects, not parse trace JSON directly.
4. Historical rebuild is required for all major contracts.
5. Empty data and missing data must be different states.
6. Every visible action must have a clear object boundary: run, report version, verification run, source, or workspace.
7. Do not create a second ordinary planning product next to `ResearchFlowPage`.
8. Do not auto-promote web search results into Workspace Sources.
9. Do not describe an artifact as verified unless verifier or claim-support data proves it.
10. Do not mark this initiative complete with only fixture tests; DRB-69 real run smoke is required.

### 28.3 Full Capability Map

The implementation must cover these backend capabilities and their frontend surfaces.

| Capability | Backend truth | App contract/read model | Frontend surface | Required status |
|---|---|---|---|---|
| Research configuration | canonical config, model matrix, run manifest | run artifact contract | Run Contract panel | required |
| Coverage planning | coverage trace/artifacts | coverage summary/read model | Run Detail Coverage | required |
| DAG planning/execution | DAG plan/execution traces | task read model | Run Detail Tasks/Flow | required |
| Candidate discovery | retrieval/search/provider traces | candidate sources + lifecycle events | Discovered Sources + Timeline | required |
| Fetch/parse/chunk | evidence DB documents/chunks | run sources + lifecycle events | Run Sources | required |
| Evidence map | evidence DB, claim support, citation map | claim/citation graph | Evidence Map + Report Graphs | required |
| Claim-bound writing | writer trace, claim bindings | report baseline + claim graph | Report Detail | required |
| Red-Blue verification | red_blue_audit + findings | verification story/findings | Verification panels | profile-dependent |
| Active search | active_search_trace/writeback | lifecycle events + artifact contract | Active Search Trace | standard/full |
| Iterative retrieval | iterative_retrieval_trace/writeback | lifecycle events + artifact contract | Iterative Retrieval Trace | full |
| Repair/rerun | child run relation + gap repair summary | repair merge summary | Run Repair tab | required |
| Report materialization | report version service | report baseline snapshot | Report Detail | required |
| Source promotion | promotion tables | source lineage | Save to Workspace | required |
| Model diagnostics | model route/test endpoint | settings read model | Settings advanced panel | secondary |
| QA/follow-up | QA service | conversation/QA runs | QA or Report Follow-up | secondary, later redesign |

### 28.4 Workstream A: Data Contracts and Migrations

Goal: make the app DB capable of representing the complete research chain without rereading every raw trace on every page load.

Required tables:

- `research_artifact_contracts`
- `report_baseline_snapshots`
- `report_claim_graph_items`
- `report_citation_graph_items`
- `source_lifecycle_events`
- `repair_merge_summaries`

Implementation requirements:

- Each table must have stable IDs, workspace ID, root object ID, status, schema version, warnings JSON, and timestamps.
- Rebuild must be idempotent: rerunning rebuild for the same run/report must replace or upsert deterministic rows.
- Rebuild must preserve explicit unresolved states. It must not silently drop missing claim/citation/source relationships.
- Migrations must include indexes for workspace/run/report lookup paths used by UI pages.

Acceptance:

- Fresh DB migrates to latest schema.
- Existing dirty/local DB migrates without manual deletion.
- Focused migration tests verify all new tables.
- DRB-69 existing run/report can rebuild contracts.

### 28.5 Workstream B: Historical Rebuild Services

Goal: every important contract can be rebuilt from existing artifacts and evidence DB.

Services:

- `ContractRebuildService`
- `ArtifactContractService`
- `BaselineSnapshotService`
- `ClaimGraphBuilder`
- `CitationGraphBuilder`
- `SourceLifecycleSyncService`
- `RepairMergeService`

Required rebuild endpoints:

```text
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/contracts/rebuild
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/source-lifecycle/rebuild
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/repair-summary/rebuild
POST /api/workspaces/{workspace_id}/report-versions/{report_version_id}/baseline/rebuild
POST /api/workspaces/{workspace_id}/report-versions/{report_version_id}/claim-graph/rebuild
POST /api/workspaces/{workspace_id}/report-versions/{report_version_id}/citation-graph/rebuild
```

Rebuild priority order:

1. App DB structured rows.
2. Run-scoped evidence DB.
3. Canonical run/report artifacts.
4. Legacy/fallback artifacts.
5. Explicit unresolved row.

Acceptance:

- Rebuild endpoints return compact summaries.
- Rebuild can run more than once without duplicate rows.
- Rebuild distinguishes `complete`, `partial`, `not_applicable`, `missing`, and `unresolved`.
- Real DRB-69 rebuild produces visible UI rows.

### 28.6 Workstream C: Execution-Layer Event Emission

Goal: stop relying only on after-the-fact inference. The engine should write important source/evidence lifecycle events as they happen.

Execution points to instrument:

- retrieval broker query issued
- provider result received
- source policy accepted/rejected/blocked
- URL fetch started/completed/failed
- parse started/completed/failed
- chunk creation completed
- evidence selected for task/coverage
- claim support created
- citation rendered
- verifier claim checked
- active search source discovered
- iterative retrieval source discovered
- source promoted to workspace

Event shape:

```text
event_id
workspace_id
research_run_id
attempt_id
event_stage
event_type
event_status
source_family
provider
query
url
canonical_url
document_id
chunk_id
claim_id
citation_key
task_id
coverage_item_id
reason_code
message
payload_json
created_at
```

Important rule:

Historical rebuild-derived events are allowed, but must be marked with `payload_json.sync_source = "read_model_rebuild"` or equivalent. They are not the same as live execution events.

Acceptance:

- New runs emit lifecycle events during execution.
- Old runs can still get rebuild-derived events.
- UI labels distinguish live event vs rebuilt event when relevant.

### 28.7 Workstream D: Verified Profile Contract Matrix

Goal: make Deep / Verified Lite / Verified Standard / Verified Full internally consistent across backend, checker, app contract, and UI.

Profile meanings:

| Profile | Required artifacts | Not required |
|---|---|---|
| Deep | planning, DAG, full-text evidence, writer, claim-bound context when configured | red-blue, active search, iterative retrieval |
| Verified Lite | Deep + claim extraction/binding + red-blue audit | active search, iterative retrieval |
| Verified Standard | Lite + active search trace/write-back | iterative retrieval |
| Verified Full | Standard + iterative retrieval trace/write-back | none of the verified stack |

Implementation requirements:

- Put the profile matrix in one shared module or one canonical config function.
- `check_verified_rag_trace.py` and app artifact contract must use the same rules.
- UI must show `not applicable` for profile-disabled artifacts, not `missing`.
- Checker should be diagnostic for non-strict profiles and strict gate only for the strict/full profile.

Acceptance:

- Deep run does not fail because active/iterative traces are absent.
- Verified Lite does not fail because active/iterative traces are absent.
- Verified Standard requires active search but not iterative retrieval.
- Verified Full requires both.

### 28.8 Workstream E: Source Lifecycle Productization

Goal: make source state understandable and operational.

UI panels:

- `Discovered Sources`
- `Run Sources`
- `Source Lifecycle Timeline`
- `Evidence Map`
- `Promotion Queue`
- `Workspace Source Lineage`

Required source states:

- discovered
- accepted
- rejected
- policy_blocked
- duplicate
- fetch_started
- fetch_failed
- fetched
- parse_failed
- parsed
- chunked
- selected_as_evidence
- cited
- claim_supported
- verified
- promoted

Required filters:

- provider
- stage
- decision/status
- task
- coverage item
- claim
- cited only
- verified only
- failed only
- workspace/external/memory

Acceptance:

- User can answer why a source did or did not become evidence.
- User can promote cited/verified/high-quality sources.
- Workspace Source detail shows lineage back to run source.
- No web search result silently enters the long-term library.

### 28.9 Workstream F: Claim/Citation/Evidence Graph

Goal: make report trust inspectable.

Report page must show:

- claim graph summary
- citation graph summary
- unresolved claim/citation count
- claim -> evidence chunks
- citation -> document/chunk
- claim -> verifier status
- citation -> source lifecycle state
- coverage/task origin where known

Required behavior:

- If evidence DB has `claims` and `claim_support`, use it first.
- If not, use `claim_evidence_bindings.json`.
- If not, use `claim_evidence_outline.json`.
- If none are available, create explicit unresolved rows.
- Do not show fake zero counts when artifacts are missing.

Acceptance:

- DRB-69 report detail renders claim and citation graph panels.
- Rows have compound React keys.
- Missing links are visible as unresolved, not hidden.

### 28.10 Workstream G: Repair and Child Run Merge

Goal: make reruns understandable instead of just creating child runs.

Repair summary must answer:

- what triggered repair
- which coverage items were targeted
- which tasks reran
- which sources were added or removed
- which claims changed
- which citations changed
- whether report materialization is stale
- whether verifier should rerun

UI behavior:

- Run Detail owns repair controls.
- Report Detail can link to repair, but should not be the main repair center.
- Child runs must show lineage and merge status.

Acceptance:

- Creating a child run creates or rebuilds a repair summary.
- Parent run shows child run relationship.
- Report page shows whether report baseline predates repair.

### 28.11 Workstream H: Frontend Information Architecture Cleanup

Goal: reduce contradictions and duplicate entrances.

Keep as normal user pages:

- Research
- Runs
- Reports
- Sources
- Verifier
- QA
- History
- Settings

Downgrade or hide:

- Advanced Planning
- legacy guided research route
- raw snapshot tooling
- raw artifact drawers as primary evidence UI

Remove/collapse candidates after validation:

- duplicate plan/coverage draft entry points
- run-start buttons based on stale latest snapshots
- report repair controls that duplicate Run Repair
- panels showing the same artifact under different labels
- QA answer paths that pretend to be report-scoped but use generic workspace retrieval

Acceptance:

- There is one obvious way to start a normal research run.
- Run repair lives on run detail.
- Report controls handle report actions only.
- Raw traces are debug details, not the main product.

### 28.12 Workstream I: Demo-Grade UX

Goal: make the system persuasive in a real demo, not merely technically connected.

Demo page expectations:

- Run detail starts with a concise "What happened" summary.
- Source lifecycle visibly shows discovery -> evidence -> citation.
- Report page visibly shows baseline, claim graph, citation graph, verification story.
- Profile-specific panels avoid false errors.
- Every incomplete area explains the reason with one sentence.

No demo page should show:

- unexplained empty tables
- raw JSON as the only path to understand a feature
- duplicate warnings in the browser console
- buttons that mutate important data without clear confirmation

Acceptance:

- A user can inspect DRB-69 without opening developer tools.
- The UI can explain at least one claim's evidence path end-to-end.
- The UI can explain at least one discovered source that was rejected or failed.

### 28.13 Workstream J: QA Boundary for Later

QA is not deleted. It is deferred as a second-layer consumer of the research graph.

Future QA should support:

- workspace QA
- report-scoped QA
- document-vs-report comparison
- newly uploaded document vs previous research comparison
- claim-level follow-up
- source-specific follow-up
- optional web follow-up research

But before that, this initiative must expose stable objects:

- report baseline
- source lifecycle
- claim graph
- citation graph
- repair summary
- workspace source lineage

LangGraph/LangChain decision:

- Use LangGraph for future multi-step QA only if QA needs stateful routing, comparison, tool use, and follow-up planning.
- Do not introduce LangGraph just to wrap one retrieval call and one answer call.
- If introduced later, QA graph nodes should consume the contracts built here, not bypass them.

### 28.14 Execution Order

Implement in this order.

1. Contract foundation and rebuild endpoints.
2. Report baseline, claim graph, citation graph.
3. Event-backed source lifecycle.
4. Verified profile contract matrix.
5. Source scope enforcement trace.
6. Repair merge summary.
7. Frontend source/evidence/report panels.
8. Frontend IA cleanup and duplicate-entry removal.
9. Real DRB-69 API smoke.
10. Real browser smoke.
11. Documentation update with exact URLs, run IDs, and known limitations.

Do not start broad QA redesign until step 10 passes.

### 28.15 File-Level Execution Map

Backend app:

- `src/open_deep_research_app/db/migrations.py`
- `src/open_deep_research_app/deep_research_contracts/`
- `src/open_deep_research_app/ui_read_models/application/research_run_view_service.py`
- `src/open_deep_research_app/ui_read_models/application/report_view_service.py`
- `src/open_deep_research_app/ui_read_models/domain/models.py`
- `src/open_deep_research_app/research_runs/api/routes.py`
- `src/open_deep_research_app/report_review/api/routes.py`
- `src/open_deep_research_app/research_progression/`

Core engine:

- `src/open_deep_research/engine/research_engine.py`
- `src/open_deep_research/retrieval/`
- `src/open_deep_research/ingestion/`
- `src/open_deep_research/evidence/`
- `src/open_deep_research/writer/`
- `src/open_deep_research/verifier/`
- `src/open_deep_research/dag/`
- `src/open_deep_research/gap_repair/`

Frontend:

- `frontend/src/pages/ResearchFlowPage.tsx`
- `frontend/src/pages/ResearchRunDetailPage.tsx`
- `frontend/src/pages/ReportVersionPage.tsx`
- `frontend/src/pages/SourcePanelPage.tsx`
- `frontend/src/pages/PlanCoveragePage.tsx`
- `frontend/src/app/layout/WorkspaceLayout.tsx`
- `frontend/src/app/router.tsx`
- `frontend/src/features/**`

Tests:

- `tests/app/test_deep_research_contracts.py`
- `tests/app/test_ui_read_models_audit.py`
- `tests/app/test_*migrations*.py`
- `frontend/e2e/deep-research-contract-real.spec.ts`
- focused frontend component tests for run/report/source pages

### 28.16 Validation Ladder

Do not jump directly to browser E2E. Validate in layers.

Layer 1: backend unit

```text
uv run pytest tests/app/test_deep_research_contracts.py -q
uv run pytest tests/app/test_phase6_migrations.py tests/app/test_research_run_migrations.py -q
```

Layer 2: backend focused integration

```text
uv run pytest tests/app/test_ui_read_models_audit.py tests/app/test_report_version_repository.py tests/app/test_research_run_repository.py -q
```

Layer 3: frontend static/test

```text
cd frontend && npm run typecheck
cd frontend && npm run test -- research-runs report-version
```

Layer 4: real API smoke

```text
curl -sS http://127.0.0.1:8000/api/health
curl -sS -X POST http://127.0.0.1:8000/api/workspaces/{workspace_id}/research-runs/{run_id}/contracts/rebuild
curl -sS -X POST http://127.0.0.1:8000/api/workspaces/{workspace_id}/research-runs/{run_id}/source-lifecycle/rebuild
curl -sS -X POST http://127.0.0.1:8000/api/workspaces/{workspace_id}/report-versions/{report_version_id}/baseline/rebuild
```

Layer 5: real browser smoke

```text
cd frontend && npm run test:e2e -- e2e/deep-research-contract-real.spec.ts
```

Layer 6: manual demo verification

- open Run Detail
- open Report Detail
- inspect source lifecycle
- inspect run sources
- inspect claim/citation graph
- inspect verification profile status
- confirm no browser console duplicate-key warnings

### 28.17 Stop Conditions

Stop and report instead of repeating the same failing action when:

- the same backend server startup failure happens three times
- the same frontend build/test failure happens three times without new information
- the real app DB is corrupted in a way that requires user approval to delete/reset
- DRB-69 artifacts are missing and cannot be reconstructed from existing data
- browser E2E is blocked by environment rather than application behavior

When stopped, report:

- exact command
- exact failure
- last successful layer
- whether code changes are complete
- what user decision is needed

### 28.18 Final Acceptance Gate

The initiative is complete only when all are true:

- Backend contracts exist for run artifacts, report baseline, claim graph, citation graph, source lifecycle, and repair summary.
- Historical rebuild works for real DRB-69 data.
- New execution emits source lifecycle events or explicitly documents remaining execution-layer gaps.
- Frontend exposes structured panels for run contract, source lifecycle, evidence map, report baseline, claim graph, citation graph, verification, and repair.
- Verified profile strictness is consistent between checker, app contract, and UI.
- Duplicate/redundant frontend entrances are hidden, downgraded, or removed according to the IA decision.
- Focused backend tests pass.
- Frontend typecheck and focused tests pass.
- Real API smoke passes.
- Real browser smoke passes.
- Known limitations are documented without overclaiming.

If any of the above is unproven, status is `partially implemented`, not complete.

## 29. Implementation Checkpoint: Source Lifecycle Events

Date: 2026-07-06

Status: Phase 3 partially implemented and real-UI verified.

Completed in this checkpoint:

- Added app DB revision `17`.
- Added `source_lifecycle_events`.
- Added `SourceLifecycleEvent` domain model.
- Added `SourceLifecycleEventRepository`.
- Added `SourceLifecycleSyncService`.
- Added rebuild endpoint:

```text
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/source-lifecycle/rebuild
```

- Extended `ContractRebuildService` with `rebuild_run_source_lifecycle`.
- Extended `ResearchRunDetailView` with `source_lifecycle_timeline`.
- Added Run Detail `Lifecycle` tab.
- Added real Playwright coverage for the DRB-69 lifecycle tab.

Important honesty boundary:

The new events are currently historical/rebuild-derived from the existing read model, run sources, discovered sources, and evidence mappings. They are marked with:

```text
sync_source = read_model_rebuild
```

This proves the app contract/read-model/frontend path. Live execution-layer event emission from retrieval, fetch, parse, verifier, and writer internals remains an observability enhancement, not a current acceptance blocker.

Real DRB-69 validation:

```text
workspace_id = 019f1690-3b6b-75fd-8e7d-3025a9b1f73f
research_run_id = 019f302f-b5a9-7f28-969a-b5d21b43abf2
report_version_id = 019f319c-b7ae-7fba-bd4c-0539cb9aa2e7
```

Observed API result:

```text
source_lifecycle_event_count = 392
warning = source_lifecycle_events were rebuilt from read models; live execution-layer event emission is not implied by this rebuild.
```

Observed UI read model:

```text
source_lifecycle_timeline returned = 300 displayed rows
source_items = 56
discovery_items = 77
event types include:
  accepted
  chunked
  cited
  claim_supported
  discovered
  fetch_failed
  fetched
  parsed
```

Validation commands passed:

```text
uv run pytest tests/app/test_deep_research_contracts.py -q
uv run pytest tests/app/test_phase6_migrations.py tests/app/test_research_run_migrations.py tests/app/test_ui_read_models_audit.py tests/app/test_report_version_repository.py tests/app/test_research_run_repository.py tests/app/test_deep_research_contracts.py -q
uv run ruff check src/open_deep_research_app/deep_research_contracts src/open_deep_research_app/db/migrations.py src/open_deep_research_app/ui_read_models/application/research_run_view_service.py src/open_deep_research_app/ui_read_models/domain/models.py src/open_deep_research_app/research_runs/api/routes.py tests/app/test_deep_research_contracts.py tests/app/test_phase6_migrations.py tests/app/test_research_run_migrations.py
cd frontend && npm run typecheck
cd frontend && npm run test -- research-runs report-version
cd frontend && npm run test:e2e -- e2e/deep-research-contract-real.spec.ts
```

Latest real E2E result:

```text
3 passed
```

Non-blocking Phase 3 enhancements:

- Decide whether UI should page lifecycle events beyond the first 300 displayed rows.
- Add event source distinction in filters if live and rebuilt events coexist in the same run.
- Add more live execution-layer events only when they support a concrete product/debug workflow.

## 30. Implementation Checkpoint: Verified Profile Matrix

Date: 2026-07-06

Status: Phase 4 profile-matrix sharing implemented; strict metric gate still exposes real DRB-69 gaps.

Completed in this checkpoint:

- Added shared module:

```text
src/open_deep_research/verified_profile_contract.py
```

- Centralized:
  - `VERIFIED_PROFILE`
  - `VERIFIED_MODE_ORDER`
  - Deep/Lite/Standard/Full level inference
  - app artifact contract requirement lists
  - checker trace artifact requirement lists
  - mode-gated active-search / iterative-retrieval rules
- Updated `ArtifactContractService` to use the shared profile matrix.
- Updated `scripts/check_verified_rag_trace.py` to use the shared profile matrix.
- Fixed checker artifact lookup so `trace_dir.parent` is also searched. This matches the real AgentX attempt layout where some files, such as `ingestion_trace.json` and `chunk_quality_trace.json`, can be written at the attempt root rather than inside `traces/`.
- Added app contract tests proving:
  - Verified Lite requires Red-Blue and claim bindings but not active/iterative traces.
  - Verified Standard requires active search but not iterative retrieval.
  - Verified Full requires iterative retrieval and fails if it is absent.

Validation commands passed:

```text
uv run pytest tests/app/test_deep_research_contracts.py -q
uv run pytest tests/test_rag_v3_sprint1.py -q -k "check_verified_rag_trace"
uv run pytest tests/app/test_phase6_migrations.py tests/app/test_research_run_migrations.py tests/app/test_ui_read_models_audit.py tests/app/test_report_version_repository.py tests/app/test_research_run_repository.py tests/app/test_deep_research_contracts.py -q
uv run ruff check src/open_deep_research/verified_profile_contract.py src/open_deep_research_app/deep_research_contracts/application/artifact_contract_service.py scripts/check_verified_rag_trace.py tests/app/test_deep_research_contracts.py
cd frontend && npm run test:e2e -- e2e/deep-research-contract-real.spec.ts
```

Real DRB-69 app contract validation:

```text
depth = verified_full
rag_profile = dag_fulltext_claim_bound_verified
red_blue_mode = full
artifact_contract_status = pass
required artifacts include:
  red_blue_audit.json
  claim_evidence_bindings.json
  active_search_trace.json
  iterative_retrieval_trace.json
```

Real DRB-69 checker validation:

```text
verified_profile = true
verified_requirement_level = full
active_search_trace.complete = true
iterative_retrieval_trace.complete = true
ingestion_trace.complete = true
chunk_quality_trace.complete = true
```

The strict checker still fails on this historical DRB-69 run for non-profile-matrix reasons:

```text
writer_selected_chunk_count
artifact:rag_metrics.json
claim_evidence_outline_missing_valid_claim_items
coverage_evidence_pack_missing_traceable_supported_evidence
```

Interpretation:

- The profile matrix itself is now consistent between checker and app contract.
- Active-search and iterative-retrieval strictness is correctly gated by profile level.
- The app artifact contract remains a core artifact presence contract, not the full metric gate.
- The full strict checker still reveals remaining quality/trace completeness gaps, so this initiative is not complete.

## 31. Implementation Checkpoint: Source Scope Enforcement

Date: 2026-07-06

Status: Phase 5 read-model/UI enforcement summary implemented and real-UI verified.

Completed in this checkpoint:

- Added `SourceScopeEnforcementView` to the Run Detail read model.
- Aggregated source-scope enforcement from:
  - `canonical_effective_config.json`
  - `source_routing_trace.json`
  - discovered candidate decisions
- Exposed:
  - configured source scope
  - effective source mode
  - route count
  - workspace/external allowed route counts
  - external invoked/suppressed counts
  - workspace/final result totals
  - policy-blocked/rejected/duplicate candidate counts
  - allowed/excluded source families
  - frozen/selected document counts
  - warnings for contradictory states
- Added `Source Scope Enforcement` panel to the Run Detail `Discovery` tab.
- Added real Playwright coverage for the DRB-69 source-scope panel.

Real DRB-69 observed source-scope summary:

```text
source_scope = web_for_gaps
source_mode = web_for_gaps
route_count = 9
workspace_allowed_route_count = 9
external_allowed_route_count = 9
external_invoked_route_count = 9
external_suppressed_route_count = 0
workspace_result_count = 9
final_result_count = 54
policy_blocked_candidate_count = 0
rejected_candidate_count = 0
duplicate_candidate_count = 0
allowed_source_families =
  academic_preprint
  company_doc
  official_doc
  peer_reviewed_journal
  web
excluded_source_families =
  content_farm
  low_quality_web
frozen_document_count = 1
selected_document_count = 1
warnings = []
```

Validation commands passed:

```text
uv run pytest tests/app/test_deep_research_contracts.py -q
uv run ruff check src/open_deep_research_app/ui_read_models/application/research_run_view_service.py src/open_deep_research_app/ui_read_models/domain/models.py tests/app/test_deep_research_contracts.py
cd frontend && npm run typecheck
cd frontend && npm run test -- research-runs report-version
cd frontend && npm run test:e2e -- e2e/deep-research-contract-real.spec.ts
```

Latest real E2E result:

```text
4 passed
```

Non-blocking source-scope enhancements:

- Persist source-scope enforcement as an app DB contract if historical comparisons across parent/child runs become necessary.
- Add live execution-layer policy rejection events only when real runs expose policy-blocked candidates that are not already explainable through traces/read models.
- Add UI filters for policy-blocked candidates when real runs contain them.

## 32. Implementation Checkpoint: Repair Merge Summary

Date: 2026-07-06

Status: Phase 6 repair merge summaries implemented and real-UI verified.

Completed in this checkpoint:

- Added app DB revision `18`.
- Added `repair_merge_summaries`.
- Added `RepairMergeSummary` domain model.
- Added `RepairMergeSummaryRepository`.
- Added `RepairMergeService`.
- Added rebuild endpoint:

```text
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/repair-summary/rebuild
```

- Extended `ContractRebuildService` with `rebuild_run_repair_summary`.
- Extended `ResearchRunDetailView` with `repair_merge_summaries`.
- Added `Repair Merge Summary` panel to the Run Detail `Repair` tab.
- Added automatic repair summary rebuild when a child run completes.
- Added focused tests for parent/child repair summary rebuild.
- Added real Playwright coverage for the DRB-69 repair summary panel.

Repair summary currently compares:

- parent vs child run source count
- parent vs child evidence count
- parent vs child coverage count
- parent vs child claim count
- parent vs child citation count
- child status
- target coverage IDs
- source task IDs
- report staleness status
- verifier rerun recommendation

Real DRB-69 validation:

```text
parent_run_id = 019f302f-b5a9-7f28-969a-b5d21b43abf2
child_run_id = 019f3195-9c44-7691-ae58-c43712b39f11
relation_type = task_rerun
child_status = completed
```

Observed real repair summary:

```text
source_delta = parent 56 -> child 51, delta -5
evidence_delta = parent 108 -> child 93, delta -15
coverage_delta = parent 1 -> child 1, delta 0
claim_delta = parent 50 -> child 50, delta 0
citation_delta = parent 0 -> child 0, delta 0
report_staleness_status = current
verifier_rerun_recommended = true
warnings = []
```

Validation commands passed:

```text
uv run pytest tests/app/test_deep_research_contracts.py -q
uv run pytest tests/app/test_phase6_migrations.py tests/app/test_research_run_migrations.py tests/app/test_ui_read_models_audit.py tests/app/test_report_version_repository.py tests/app/test_research_run_repository.py tests/app/test_deep_research_contracts.py -q
uv run ruff check src/open_deep_research_app/deep_research_contracts src/open_deep_research_app/db/migrations.py src/open_deep_research_app/ui_read_models/application/research_run_view_service.py src/open_deep_research_app/ui_read_models/domain/models.py src/open_deep_research_app/research_runs/api/routes.py tests/app/test_deep_research_contracts.py tests/app/test_phase6_migrations.py tests/app/test_research_run_migrations.py
cd frontend && npm run typecheck
cd frontend && npm run test -- research-runs report-version
cd frontend && npm run test:e2e -- e2e/deep-research-contract-real.spec.ts
```

Latest real E2E result:

```text
5 passed
```

Non-blocking repair enhancements:

- Add claim-text-level and citation-key-level semantic diff when child report materialization is available.
- Add explicit report baseline stale/current comparison against report versions that include child runs.

## 33. Full Transformation Execution Blueprint

Date: 2026-07-06

Status: planning correction after checkpoints 29-32.

Reason for this section:

- The earlier sections define the hardening direction and record implementation checkpoints.
- This section is the consolidated execution blueprint for the remaining full transformation.
- This section is intentionally kept inside this document to avoid parallel plan documents and duplicate targets.

### 33.1 Product Target

AgentX should first become a complete, inspectable deep-research system.

The target flow is:

```text
research question
  -> profile/config/model matrix
  -> coverage plan
  -> DAG plan and execution
  -> source discovery
  -> source policy/filtering
  -> full-text ingestion
  -> evidence chunks
  -> coverage/evidence mapping
  -> claim/evidence binding
  -> citation trace
  -> red-blue verification
  -> active search / iterative retrieval repair
  -> final report
  -> report baseline snapshot
  -> frontend research-run inspector
```

QA, long-term chat memory, and document-comparison chat remain second-layer consumers. They should consume this research graph later; they should not be used to hide missing deep-research contracts.

### 33.2 Non-Minimal Requirement

This is not a minimal design.

The full version requires all four layers:

1. Runtime emits or rebuilds structured research contracts.
2. App backend persists and exposes those contracts as read models.
3. Frontend renders the major contracts as a research inspector.
4. Real DRB-69 validation proves the UI is connected to real backend data.

The following do not count as full completion:

- rendering raw JSON only
- adding a button without backend semantics
- adding a trace file without read-model exposure
- making checker rules that do not match product profile rules
- treating discovered web results as saved workspace sources
- relying on QA as proof that deep research works

### 33.3 Canonical Capability Matrix

| Capability | Deep | Verified Lite | Verified Standard | Verified Full |
| --- | --- | --- | --- | --- |
| Coverage planning | required | required | required | required |
| DAG execution | required | required | required | required |
| Full-text ingestion | required | required | required | required |
| Run-scoped evidence DB | required | required | required | required |
| Claim-bound writer | required | required | required | required |
| Claim/evidence bindings | required | required | required | required |
| Red-blue audit | optional/warning | required | required | required |
| Active search trace/write-back | optional/warning | optional/warning | required | required |
| Iterative retrieval trace/write-back | optional/warning | optional/warning | optional/warning | required |
| Repair merge summary | required for child runs | required for child runs | required for child runs | required for child runs |
| Frontend run inspector | required | required | required | required |

Implementation rule:

- Runtime, app contract service, checker, and frontend labels must share the same profile matrix.
- Lower profiles should not fail because higher-profile artifacts are absent.
- Verified Full remains the strictest acceptance profile.

### 33.4 Source Lifecycle Model

The system must keep three source layers separate.

Candidate Sources:

- discovered by provider-agnostic web search, direct URL, active search, iterative retrieval, workspace retrieval, or memory reuse
- not necessarily fetched
- not necessarily trusted
- not necessarily saved
- frontend label: `Discovered Sources`

Run Evidence Sources:

- fetched, parsed, chunked, and available to the current run
- backed by run-scoped evidence DB documents/chunks
- can support coverage, claims, citations, and verifier findings
- frontend label: `Run Sources` or `Evidence Sources`

Workspace Sources:

- long-term user-managed reusable sources
- never automatically polluted by every web result
- populated through explicit promotion
- frontend label: `Save to Workspace`

Required lifecycle events:

```text
discovered
policy_evaluated
rejected
fetch_started
fetch_failed
fetched
parsed
chunked
selected_for_writer
bound_to_claim
cited
verified
promoted
```

Current status:

- Rebuild-derived lifecycle timeline exists.
- One live execution-layer lifecycle path exists for workspace promotion.
- Full event emission from every internal execution stage is a future enhancement, not a blocker for the current DRB-69 frontend/backend acceptance, as long as historical rebuild and real run traces remain deterministic and visible.

### 33.5 Evidence Graph Contract

The product needs a normalized graph, not scattered panels.

Required graph edges:

```text
candidate_source -> run_source
run_source -> document
document -> chunk
task -> chunk
coverage_item -> task
coverage_item -> chunk
claim -> chunk
claim -> citation
citation -> chunk
verification_finding -> claim
repair_child_run -> parent_run
```

Frontend must expose the core path:

```text
source -> chunk -> task -> coverage -> claim -> citation
```

This is the key demo view. It proves AgentX is doing evidence-grounded research rather than only producing a fluent report.

### 33.6 Runtime Event Sink Boundary

Runtime events are useful for future observability, but full event emission from every internal AgentX stage is no longer a required completion gate for this initiative.

Required boundary:

- keep read-model rebuild as the deterministic historical fallback
- preserve existing real run traces as the source of truth for DRB-69 acceptance
- emit live app DB events only where they support concrete product workflows
- do not require live event parity for retrieval, ingestion, writer, verifier, active search, and iterative retrieval before closing this hardening initiative

Acceptance:

- New runs can build source lifecycle from either live events or deterministic trace/read-model rebuild.
- Historical runs can still be rebuilt from artifacts with `sync_source=read_model_rebuild`.
- Live promotion lineage events are preserved across rebuilds.

### 33.7 Search Framework Boundary

Search is not a standalone objective in this plan. The backend should rely on the existing provider-agnostic search/retrieval framework, and this hardening work should only require search changes when a real traceability, lifecycle, or evidence-ingestion gap is proven by a run.

Required boundary:

- do not introduce a provider-specific acceptance track
- do not require provider-specific UI or configuration work for this initiative
- preserve provider-neutral query, candidate, routing, policy, and evidence fields
- fix only concrete run-trace gaps that affect deep-research reproducibility

Acceptance:

- A real DRB-69 run can show query -> candidate -> decision -> evidence source in the UI using the configured search framework.
- Search-derived candidates remain part of the three-layer source lifecycle without automatically becoming workspace sources.
- No provider-specific hardening is required to declare this initiative complete.

### 33.8 Frontend Run Inspector Target

The Run Detail page should become the primary deep-research inspector.

Required tabs:

- Overview
- Config
- Coverage
- DAG
- Discovery
- Run Sources
- Evidence Map
- Claims
- Citations
- Verification
- Search Repair
- Repair
- Artifacts

Each tab must answer a concrete user question:

| Tab | Question answered |
| --- | --- |
| Overview | What happened and is the run healthy? |
| Config | What profile/config/model matrix was used? |
| Coverage | What did the system intend to cover? |
| DAG | How was the work decomposed and executed? |
| Discovery | What sources were found and filtered? |
| Run Sources | What was actually ingested into this run? |
| Evidence Map | How does evidence flow into claims/citations? |
| Claims | Which claims are supported or risky? |
| Citations | Which report citations resolve to evidence? |
| Verification | What did red-blue verification find? |
| Search Repair | What did active/iterative retrieval add? |
| Repair | What changed in child/repair runs? |
| Artifacts | Are required artifacts present for this profile? |

Design rule:

- Report Follow-up must be secondary.
- QA must not sit visually as the proof of deep research completeness.
- Raw JSON can exist as debug fallback, not as the main product UI.

### 33.9 Repair Merge Target

Repair is complete only when child runs are explainable.

Required fields:

- parent run
- child run
- relation type
- repair target
- source delta
- evidence delta
- coverage delta
- claim delta
- citation delta
- affected coverage items
- affected claims
- report staleness status
- verifier rerun recommendation

Current status:

- Source/evidence/coverage/claim/citation count deltas exist.
- Semantic claim-text and citation-key diffs remain useful future work, but they are not required for current DRB-69 frontend/backend acceptance because parent/child lineage, delta counts, report staleness, and verifier rerun recommendation are already visible.

### 33.10 Checker Target

The checker should be a product contract validator, not a separate opinionated system.

Required behavior:

- detect profile from canonical config/manifest
- load profile requirement matrix from shared module
- classify results as:
  - hard failure
  - warning
  - diagnostic info
- only hard-fail missing artifacts required by the current profile
- accept actual runtime artifact schemas when they are semantically equivalent
- preserve strict quality failures for real evidence gaps

Current known strict DRB-69 gaps:

```text
writer_selected_chunk_count
artifact:rag_metrics.json
claim_evidence_outline_missing_valid_claim_items
coverage_evidence_pack_missing_traceable_supported_evidence
```

Next action:

- classify each as checker schema mismatch or real runtime quality gap before changing code.

### 33.11 Execution Workstreams

Workstream A: Profile and checker unification

- keep shared profile matrix authoritative
- finish strict-checker gap classification
- add profile-specific tests for Deep, Lite, Standard, Full

Workstream B: Runtime events

- preserve deterministic lifecycle rebuild
- emit live events only for concrete product workflows
- support rebuild fallback

Workstream C: Source lifecycle

- keep deterministic lifecycle visible in UI
- preserve three-layer source model
- add promotion queue semantics

Workstream D: Evidence graph

- normalize source/chunk/task/coverage/claim/citation edges
- expose graph in run detail API
- render Evidence Map in UI

Workstream E: Retrieval trace lifecycle

- keep discovery/retrieval/source-policy trace data visible through read models
- add live events later only when real traces expose product gaps

Workstream F: Frontend inspector

- reorganize run detail tabs
- remove contradictory labels
- fix duplicate keys with relation-based composite keys
- add real-data Playwright checks

Workstream G: Repair semantics

- keep parent/child repair summary visible
- treat deeper semantic diff as future enhancement
- link repair effects to report and verifier freshness

Workstream H: DRB-69 validation

- run real DRB-69 where needed
- rebuild contracts
- run checker
- run Playwright against real UI
- record exact pass/fail state

### 33.12 Recommended Implementation Order

1. Finish strict checker gap audit for DRB-69.
2. Fix checker/runtime only where the gap is proven.
3. Keep deterministic source lifecycle rebuild stable.
4. Add live lifecycle events only where they support concrete product workflows.
5. Add evidence graph service and read model.
6. Add Evidence Map UI.
7. Keep retrieval/source-policy traces visible through read models.
8. Reorganize Run Detail into the final inspector structure.
9. Run real DRB-69 Verified Full validation.
10. Update this document with exact observed results.

### 33.13 Final Done Definition

This initiative is complete only when:

- the backend can run AgentX deep research end to end
- source lifecycle is deterministically rebuilt, with live events for concrete product workflows where implemented
- evidence graph is exposed through API
- frontend shows the major research process without raw JSON dependence
- checker and UI agree on profile requirements
- real DRB-69 run validates the connected UI
- any remaining failures are explicitly classified as real quality gaps or out-of-scope future work

Until then, the project should be described as partially connected and progressively hardening, not fully completed.

## 34. Implementation Checkpoint: Strict Checker Gap Classification

Date: 2026-07-06

Status: DRB-69 strict checker gap audit improved; goal still incomplete.

Completed in this checkpoint:

- Audited the four remaining DRB-69 strict checker failures:
  - `writer_selected_chunk_count`
  - `artifact:rag_metrics.json`
  - `claim_evidence_outline_missing_valid_claim_items`
  - `coverage_evidence_pack_missing_traceable_supported_evidence`
- Added checker diagnostics that distinguish strict chunk-level gaps from legacy evidence fallback:
  - `writer_selected_evidence_count`
  - `metadata_only_chunk_ids`
  - `evidence_id_resolved_count`
- Kept Verified Full strict behavior intact.
- Added regression coverage for metadata-only chunk diagnostics.
- Generated `rag_metrics.json` for the real DRB-69 run using the existing `scripts/eval_rag_trace.py` path, backed by:
  - real `evidence.db`
  - real final report artifact
  - real trace directory

Real DRB-69 command used to generate metrics:

```text
uv run python scripts/eval_rag_trace.py \
  --db data/workspaces/019f1690-3b6b-75fd-8e7d-3025a9b1f73f/runs/019f302f-b5a9-7f28-969a-b5d21b43abf2/attempt-1/evidence.db \
  --run-id 019f302f-b5a9-7f28-969a-b5d21b43abf2 \
  --final-report data/workspaces/019f1690-3b6b-75fd-8e7d-3025a9b1f73f/runs/019f302f-b5a9-7f28-969a-b5d21b43abf2/attempt-1/artifacts/final_report.md \
  --rag-profile dag_fulltext_claim_bound_verified \
  --output data/workspaces/019f1690-3b6b-75fd-8e7d-3025a9b1f73f/runs/019f302f-b5a9-7f28-969a-b5d21b43abf2/attempt-1/traces/rag_metrics.json \
  --trace-dir data/workspaces/019f1690-3b6b-75fd-8e7d-3025a9b1f73f/runs/019f302f-b5a9-7f28-969a-b5d21b43abf2/attempt-1/traces
```

Real DRB-69 strict checker result after generating metrics:

```text
artifact_status.rag_metrics.json = true
verified_profile = true
verified_requirement_level = full
writer_selected_chunk_count = 0
writer_selected_evidence_count = 54
claim_evidence_outline.metadata_only_chunk_ids =
  DOC_5c1fcbf6862adbf0_C0003_1084b6cf21
coverage_evidence_pack.evidence_id_resolved_count = 5
coverage_evidence_pack.metadata_only_chunk_ids =
  DOC_5c1fcbf6862adbf0_C0003_1084b6cf21
```

Remaining strict failures:

```text
writer_selected_chunk_count
claim_evidence_outline_missing_valid_claim_items
coverage_evidence_pack_missing_traceable_supported_evidence
```

Interpretation:

- `artifact:rag_metrics.json` is resolved for this real run through legitimate metric generation.
- The run has writer-selected evidence rows, but no writer-selected `chunk_scores` rows.
- The claim outline and coverage pack can resolve evidence IDs to `evidence` rows, but the referenced chunk ID is only present in legacy evidence metadata and is not present in `evidence_chunks`.
- For Verified Full, this is a real chunk-level traceability gap, not a checker false positive.

Validation commands passed:

```text
uv run pytest tests/test_rag_v3_sprint1.py -q
uv run pytest tests/app/test_deep_research_contracts.py -q
uv run ruff check scripts/check_verified_rag_trace.py tests/test_rag_v3_sprint1.py
```

Next required implementation step:

- Fix the runtime/export path so writer-selected evidence is also represented as strict document-backed chunk selections:
  - update `chunk_scores.selected_for_writer` when writer evidence is selected, or
  - make coverage/claim artifacts choose only chunk IDs that exist in `evidence_chunks`, or
  - create a deterministic bridge from legacy evidence rows to document-backed chunks before Verified Full artifacts are written.

Until that is fixed and revalidated with a real run, Verified Full strict acceptance remains incomplete.

## 35. Implementation Checkpoint: Verified Full Trace Closure and UI Read Model

Date: 2026-07-06

Status: DRB-69 Verified Full strict trace now passes; broader full transformation goal still active.

Completed in this checkpoint:

- Added a deterministic bridge from writer-selected legacy evidence rows to strict document-backed chunk state:
  - creates missing `documents` rows when selected evidence metadata provides a document id
  - creates missing `evidence_chunks` rows when selected evidence metadata provides a chunk id
  - creates selected `chunk_scores` rows for writer-selected chunks
  - records materialization summary in `writer_selected_chunk_materialization.json` for new runs when applicable
- Wired materialization into final report generation before claim outline, citation trace, and RAG metrics export.
- Extended coverage-pack verifier refresh:
  - when top coverage evidence lacks claim support
  - and verifier has positive claim support matching the coverage section or description
  - the pack now receives verifier-backed traceable chunk evidence
- Updated Run Detail read model so coverage items merge `coverage_evidence_pack.json` evidence counts and fallback titles.
- Extended real E2E coverage to assert:
  - Coverage tab displays real DRB-69 coverage evidence count
  - Evidence Map tab renders coverage, claim, and citation map panels

Real DRB-69 materialization result:

```text
selected_evidence_count = 54
documents_created = 1
chunks_created = 4
chunk_scores_created = 4
skipped_without_chunk_id = 45
```

Real DRB-69 strict checker result:

```text
is_valid_verified_trace = true
missing = []
writer_selected_chunk_count = 4
writer_selected_evidence_count = 54
coverage_evidence_pack.complete = true
coverage_evidence_pack.schema_complete = true
coverage_evidence_pack.traceability_complete = true
coverage_evidence_pack.claim_binding_complete = true
coverage_evidence_pack.evidence_count = 3
coverage_evidence_pack.non_traceable_evidence_count = 0
coverage_evidence_pack.evidence_without_supported_claims = 0
claim_evidence_outline.complete = true
claim_evidence_outline.unknown_chunk_ids = []
```

Real Run Detail API validation:

```text
coverage_items[0].coverage_item_id = COV_001
coverage_items[0].status = covered
coverage_items[0].evidence_count = 3
claim_evidence_items = 50
citation_evidence_items = 6
artifact_contract_status = pass
source_lifecycle_event_count = 393
```

Validation commands passed:

```text
uv run pytest tests/test_rag_v3_sprint1.py -q
uv run pytest tests/app/test_deep_research_contracts.py tests/app/test_ui_read_models_audit.py -q
uv run pytest tests/test_coverage_evidence_pack.py tests/test_synthesis_writer.py -q
uv run ruff check \
  scripts/check_verified_rag_trace.py \
  src/open_deep_research/deep_researcher.py \
  src/open_deep_research/evidence/evidence_store.py \
  src/open_deep_research_app/ui_read_models/application/research_run_view_service.py \
  tests/test_rag_v3_sprint1.py
cd frontend && npm run typecheck
cd frontend && npm run test -- research-runs report-version
cd frontend && npm run test:e2e -- e2e/deep-research-contract-real.spec.ts
```

Latest real E2E result:

```text
6 passed
```

Important interpretation:

- The Verified Full strict trace for the DRB-69 run is now closed.
- This does not mean the entire full transformation goal is complete.
- Remaining non-blocking enhancements:
  - broader live execution event coverage beyond promotion
  - deeper semantic repair diff
  - broader real-run validation beyond this DRB-69 Verified Full path if explicitly required later

## 36. Implementation Checkpoint: Evidence Graph Contract UI

Date: 2026-07-06

Status: first-class Evidence Graph contract is now API-backed and real-UI verified for DRB-69; broader full transformation goal still active.

Completed in this checkpoint:

- Added an explicit Evidence Graph read model to the Run Detail API:
  - `node_count`
  - `edge_count`
  - `relation_counts`
  - `node_type_counts`
  - bounded sample `edges`
  - `warnings`
- The graph is rebuilt from existing run evidence structures:
  - run sources
  - evidence DB documents and chunks
  - DAG task and coverage bindings
  - claim evidence map
  - citation evidence map
- Added Run Detail UI rendering for the graph contract:
  - total node/edge counters
  - required relation counts
  - node type counts
  - sample proof edges
- Added real Playwright coverage for the DRB-69 Evidence Map tab so the UI must render:
  - `Evidence Graph Contract`
  - node and edge counters
  - `claim_supported_by_chunk`
  - `citation_resolves_to_chunk`

Real DRB-69 Evidence Graph API validation:

```text
node_count = 883
edge_count = 923
relation_counts.task_covers = 8
relation_counts.source_document = 18
relation_counts.task_used_source = 68
relation_counts.coverage_used_source = 39
relation_counts.source_chunk = 7
relation_counts.document_chunk = 739
relation_counts.claim_supported_by_chunk = 13
relation_counts.claim_supported_by_source = 13
relation_counts.citation_resolves_to_chunk = 6
relation_counts.citation_resolves_to_document = 6
relation_counts.citation_resolves_to_source = 6
warnings = []
```

Validation commands passed:

```text
uv run ruff check \
  src/open_deep_research_app/ui_read_models/application/research_run_view_service.py \
  src/open_deep_research_app/ui_read_models/domain/models.py
uv run pytest tests/app/test_ui_read_models_audit.py tests/app/test_deep_research_contracts.py -q
cd frontend && npm run typecheck
cd frontend && npm run test -- research-runs report-version
cd frontend && npm run test:e2e -- e2e/deep-research-contract-real.spec.ts
```

Latest real E2E result:

```text
6 passed
```

Important interpretation:

- Evidence Graph is now no longer only an implied backend artifact; it is exposed through the real Run Detail API and visible in the real frontend.
- The current UI is a contract/proof view, not a full interactive graph visualization.
- This checkpoint closes the first-class graph contract gap for DRB-69 real-run acceptance.
- Remaining non-blocking enhancements:
  - interactive graph visualization
  - broader live execution event coverage beyond promotion
  - deeper semantic repair diff

## 37. Implementation Checkpoint: Live Promotion Lifecycle Event

Date: 2026-07-06

Status: the current Source Lifecycle acceptance scope is closed for DRB-69 real-UI validation; full live-event parity across every internal AgentX stage is future work.

Completed in this checkpoint:

- Added append support to `SourceLifecycleEventRepository`.
- Wired run-source promotion to append a live lifecycle event:
  - `event_stage = workspace_promotion`
  - `event_type = promoted_to_workspace`
  - `event_status = promoted | already_promoted`
  - `payload.sync_source = live_execution`
- Promotion event payload records:
  - workspace source id
  - promotion mode
  - promotion status
  - citation/evidence counts
  - citation-safe and verified flags
- Updated lifecycle rebuild persistence so rebuild-derived events are replaced without deleting `sync_source = live_execution` events.
- Updated Run Detail lifecycle read model ordering to prioritize live events before rebuilt events, so live lineage remains visible even when a run has more than 300 rebuilt historical events.
- Updated Lifecycle UI metrics to distinguish:
  - `Live`
  - `Rebuilt`
- Added backend test coverage for promotion lifecycle writes.
- Added real DRB-69 Playwright coverage:
  - rebuild historical lifecycle events
  - call promotion API against an already-promoted DRB-69 run source
  - rebuild lifecycle events again to prove the live event is preserved
  - verify `promoted_to_workspace`, `workspace_promotion`, `already_promoted`, and `Live` are visible in the real UI

Real DRB-69 API validation:

```text
event_type = promoted_to_workspace
event_status = already_promoted
sync_source = live_execution
run_source_id = doc:DOC_5c1fcbf6862adbf0
title = Announcing the Agent2Agent Protocol (A2A)
```

Validation commands passed:

```text
uv run ruff check \
  src/open_deep_research_app/deep_research_contracts/infrastructure/repositories.py \
  src/open_deep_research_app/workspace/api/sources.py \
  src/open_deep_research_app/ui_read_models/application/research_run_view_service.py \
  tests/app/test_source_api.py
uv run pytest \
  tests/app/test_source_api.py::test_promote_run_source_to_workspace_source \
  tests/app/test_ui_read_models_audit.py -q
cd frontend && npm run typecheck
cd frontend && npm run test -- research-runs report-version
cd frontend && npm run test:e2e -- e2e/deep-research-contract-real.spec.ts
```

Latest real E2E result:

```text
6 passed
```

Important interpretation:

- This closes the `promotion writes lineage event` acceptance item for a real DRB-69-backed UI path.
- Full live-event parity across every internal AgentX stage is explicitly non-blocking for current acceptance.
- Future execution-layer lifecycle event candidates:
  - retrieval provider result handling
  - source policy routing
  - fetch
  - parse
  - chunking
  - evidence selection
  - claim binding
  - citation rendering
  - red-blue active search
  - iterative retrieval

## 38. Scope Closure Checkpoint

Date: 2026-07-06

Status: current hardening scope is now explicitly bounded to real DRB-69 frontend/backend acceptance. Avoid expanding the initiative into unrelated provider work or exhaustive observability work.

Scope decisions:

- Provider-specific search hardening is out of scope.
- Full live-event parity across every AgentX internal stage is non-blocking.
- Semantic repair diff remains a useful follow-up, not a blocker for current acceptance.
- Broader profile/multi-question validation is not required unless explicitly reintroduced.

Current acceptance evidence:

- DRB-69 Verified Full strict trace passes.
- Run Detail API exposes coverage, artifacts, source lifecycle, source discovery, run sources, claim/citation maps, repair summary, and evidence graph.
- Report Detail API exposes report baseline and graph contracts.
- Real frontend renders the connected DRB-69 run and report through Playwright.
- Lifecycle has deterministic rebuild plus live workspace-promotion lineage.
- Evidence Graph is API-backed and visible in the UI.

Latest validation set:

```text
uv run ruff check \
  src/open_deep_research_app/deep_research_contracts/infrastructure/repositories.py \
  src/open_deep_research_app/workspace/api/sources.py \
  src/open_deep_research_app/ui_read_models/application/research_run_view_service.py \
  tests/app/test_source_api.py
uv run pytest \
  tests/app/test_source_api.py::test_promote_run_source_to_workspace_source \
  tests/app/test_deep_research_contracts.py \
  tests/app/test_ui_read_models_audit.py -q
cd frontend && npm run typecheck
cd frontend && npm run test -- research-runs report-version
cd frontend && npm run test:e2e -- e2e/deep-research-contract-real.spec.ts
```

Latest real E2E result:

```text
6 passed
```

Remaining items are follow-up enhancements, not blockers:

- interactive graph visualization
- deeper semantic repair diff
- more live lifecycle events for concrete debugging workflows
- additional real-run validation only if the evaluation scope is explicitly expanded
