# Phase 6 Report Follow-Up Contract

**Date**: 2026-06-26
**Status**: Final / Frozen
**Global Evidence Ref Schema**: 1.0
**Ref Format**: `evref://{research_run_id}/{attempt_id}/{evidence_id}`

---

## 1. Overview

Report follow-up allows users to ask clarifying or drill-down questions about a specific report version, with retrieval scoped to the exact evidence set used to generate that report. The conversation is linked to a `report_followup_context` that defines the retrieval scope.

---

## 2. Follow-Up Context Creation

### 2.1 API

```
POST /api/report-versions/{report_version_id}/follow-up-conversations
{
    "conversation_id": "conv-abc",
    "allow_workspace_latest": true,
    "allow_external_search": false
}
```

### 2.2 Service: `FollowupContextService`

```python
class FollowupContextService:
    def create(self, request: FollowupContextRequest) -> FollowupContext:
        # 1. Validate report_version_id exists and is completed
        report_version = report_version_repo.get(request.report_version_id)
        assert report_version.status == "completed"

        # 2. Load source runs from report_version_sources
        sources = rv_source_repo.list_by_report_version(report_version_id)

        # 3. Build GlobalEvidenceRef list for all evidence in all source runs
        evidence_refs = []
        for source in sources:
            run_evidence = evidence_store.get_all(source.research_run_id)
            for ev in run_evidence:
                evidence_refs.append(
                    GlobalEvidenceRef(
                        research_run_id=source.research_run_id,
                        attempt_id=source.attempt_id,
                        evidence_id=ev.evidence_id,
                    )
                )

        # 4. Compute scope_checksum
        scope_checksum = compute_scope_checksum(sources)

        # 5. Create followup_context
        context = FollowupContext(
            followup_context_id=generate_id(),
            workspace_id=workspace_id,
            conversation_id=request.conversation_id,
            report_version_id=report_version_id,
            scope_checksum=scope_checksum,
            allow_workspace_latest=request.allow_workspace_latest,
            allow_external_search=request.allow_external_search,
            status="active",
        )
        return followup_context_repo.create(context)
```

---

## 3. Run-Scoped Retrieval

### 3.1 `RunScopedRetrievalAdapter`

The adapter restricts retrieval to the exact evidence set of the source runs:

```python
class RunScopedRetrievalAdapter:
    def __init__(self, evidence_refs: list[GlobalEvidenceRef],
                 allow_workspace_latest: bool,
                 allow_external_search: bool):
        self.evidence_refs = evidence_refs
        self.allow_workspace_latest = allow_workspace_latest
        self.allow_external_search = allow_external_search

    async def retrieve(self, query: str, **kwargs) -> list[dict]:
        results = []

        # 1. Search within scoped evidence
        for ref in self.evidence_refs:
            evidence = evidence_store.get_by_ref(ref)
            results.append(evidence_to_result(evidence))

        # 2. Optionally include latest workspace docs
        if self.allow_workspace_latest:
            workspace_results = workspace_retrieval.search(query)
            results.extend(workspace_results)

        # 3. Optionally include external search
        if self.allow_external_search:
            external_results = external_search.search(query)
            results.extend(external_results)

        return results
```

---

## 4. GlobalEvidenceRef

### 4.1 Model

```python
class GlobalEvidenceRef(BaseModel):
    research_run_id: str
    attempt_id: str
    evidence_id: str
```

### 4.2 Serialization Format

```
evref://{research_run_id}/{attempt_id}/{evidence_id}
```

Example: `evref://run-123/att-456/ev-789`

### 4.3 Properties

- **Universally unique**: No two evidence items across all runs share the same ref
- **Self-describing**: The ref alone identifies the run, attempt, and evidence item
- **Cross-run**: Can reference evidence from multiple runs in the same context
- **Deterministic**: Same input produces same ref format

---

## 5. QAService Reuse

The follow-up conversation reuses the existing QAService from Phase 3 with the following adaptations:

| Phase 3 QA | Phase 6 Follow-Up |
|------------|-------------------|
| Uses workspace-wide retrieval | Uses run-scoped retrieval via `RunScopedRetrievalAdapter` |
| Sources from workspace documents | Sources from specific run evidence (via `GlobalEvidenceRef`) |
| QA session is standalone | Follow-up context is linked to a `report_version_id` |
| Evidence freshness: latest | Evidence freshness: frozen at run completion |

### Integration Point

```
POST /api/qa/questions (existing)
  │  conversation_id = followup_context.conversation_id
  ▼
QAService.answer()
  ├── Check if conversation has FollowupContext
  ├── If yes → use RunScopedRetrievalAdapter
  ├── If no → use default workspace retrieval
  └── Return answer with evidence refs
```

---

## 6. Scope Checksum

### 6.1 Algorithm

```
scope_checksum = SHA256(
    sorted([f"{s.research_run_id}:{s.attempt_id}" for s in sources]) +
    f":allow_latest={allow_workspace_latest}" +
    f":allow_external={allow_external_search}"
)
```

### 6.2 Purpose

- Enables detection of scope changes between follow-up conversations
- Prevents stale follow-up contexts from silently diverging

---

## 7. Contract Invariants

1. `report_followup_contexts.conversation_id` is UNIQUE — one follow-up per conversation
2. Follow-up context can only be created for a `completed` report version
3. `scope_checksum` is computed deterministically from source runs + flags
4. `GlobalEvidenceRef` format: `evref://{research_run_id}/{attempt_id}/{evidence_id}`
5. Run-scoped retrieval does NOT access evidence from unrelated runs
6. `allow_workspace_latest=True` adds latest workspace documents on top of run-scoped evidence
7. `allow_external_search=True` enables web search in addition to run-scoped evidence
8. QAService integration is transparent — existing QA API works for follow-up conversations

---

## 8. Verification

| Test | File | Description |
|------|------|-------------|
| `test_creation` | `tests/app/test_global_evidence_ref.py` | GlobalEvidenceRef creation |
| `test_serialization_evref_format` | `tests/app/test_global_evidence_ref.py` | evref:// serialization format |
| `test_parsing_from_dict` | `tests/app/test_global_evidence_ref.py` | Dict parsing |
| `test_equality` | `tests/app/test_global_evidence_ref.py` | Equality comparison |
| `test_followup_context_endpoints` | `tests/app/test_phase6_api.py` | Follow-up API endpoints |
