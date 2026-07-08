# Phase 6 API Reference

**Date**: 2026-06-26
**Total Endpoints**: 22+ (15 research_progression + 17 report_review)
**Content-Type**: `application/json`

---

## Research Progression Endpoints (15)

### 1. `GET /api/research-runs/{run_id}/lineage` — Get Lineage

**Status Code**: `200 OK`

Returns the parent/child lineage tree for a research run.

#### Response (`LineageResponse`)

```json
{
    "run_id": "run-abc",
    "root_run_id": "run-root",
    "parent_run_id": "run-parent",
    "child_run_ids": ["run-child-1", "run-child-2"],
    "relation_type": "coverage_rerun",
    "depth": 1
}
```

#### Error Codes

| Status | Condition |
|--------|-----------|
| `404` | Run not found or has no lineage |

---

### 2. `GET /api/research-runs/{run_id}/rerun-options` — Get Rerun Options

**Status Code**: `200 OK`

Returns available rerun strategies for a completed run.

#### Response (`RerunOptionsResponse`)

```json
{
    "run_id": "run-abc",
    "run_status": "completed",
    "available_strategies": [
        {
            "type": "coverage_rerun",
            "eligible_coverage_ids": ["COV_001", "COV_003"],
            "reason": "Weak or missing coverage",
            "coverage_status_summary": {"covered": 5, "weak": 2, "missing": 1}
        },
        {
            "type": "task_rerun",
            "eligible_task_ids": ["task-failed-1"],
            "reason": "Failed tasks",
            "task_status_summary": {"completed": 8, "failed": 1, "degraded": 0}
        }
    ]
}
```

#### Error Codes

| Status | Condition |
|--------|-----------|
| `404` | Run not found |
| `409` | Run not in completed state |

---

### 3. `POST /api/research-runs/{run_id}/coverage-reruns` — Create Coverage Rerun

**Status Code**: `201 Created`

Creates a child run targeting specific coverage areas.

#### Request Body (`CoverageRerunRequest`)

```json
{
    "target_coverage_ids": ["COV_001", "COV_003"],
    "reason": "Weak evidence coverage"
}
```

#### Response (`CoverageRerunResponse`)

```json
{
    "child_run_id": "run-child-xyz",
    "child_snapshot_id": "snap-child-xyz",
    "derivation_id": "deriv-xyz",
    "target_coverage_ids": ["COV_001", "COV_003"],
    "included_coverage_ids": ["COV_001", "COV_002", "COV_003"],
    "dependency_closure": ["COV_002"]
}
```

#### Error Codes

| Status | Condition |
|--------|-----------|
| `404` | Run not found |
| `409` | Run not completed |
| `422` | `target_coverage_ids` is empty |

---

### 4. `POST /api/research-runs/{run_id}/task-reruns` — Create Task Rerun

**Status Code**: `201 Created`

#### Request Body (`TaskRerunRequest`)

```json
{
    "source_task_ids": ["task-failed-1", "task-degraded-2"],
    "reason": "Failed tasks need retry"
}
```

#### Response (`ChildRunResponse`)

```json
{
    "child_run_id": "run-child-abc",
    "child_snapshot_id": "snap-child-abc",
    "derivation_id": "deriv-abc",
    "source_task_ids": ["task-failed-1", "task-degraded-2"]
}
```

#### Error Codes

| Status | Condition |
|--------|-----------|
| `404` | Run not found |
| `409` | Run not completed |
| `422` | `source_task_ids` is empty |

---

### 5. `GET /api/research-runs/{root_run_id}/report-versions` — List Report Versions

**Status Code**: `200 OK`

#### Response (`ReportVersionListResponse`)

```json
{
    "root_run_id": "run-root",
    "versions": [
        {
            "report_version_id": "rv-1",
            "version_number": 1,
            "status": "completed",
            "source_set_checksum": "abc123",
            "created_at": "2026-06-26T00:00:00",
            "completed_at": "2026-06-26T00:05:00"
        }
    ]
}
```

---

### 6. `POST /api/research-runs/{root_run_id}/report-versions` — Create Report Version

**Status Code**: `201 Created`

#### Request Body (`ReportVersionRequest`)

```json
{
    "result_set_run_ids": ["run-1", "run-child-1", "run-child-2"]
}
```

#### Response (`ReportVersionResponse`)

```json
{
    "report_version_id": "rv-2",
    "root_run_id": "run-root",
    "version_number": 2,
    "status": "queued",
    "source_set_checksum": "def456",
    "parent_report_version_id": "rv-1",
    "sources": [
        {"research_run_id": "run-1", "source_role": "root", "selection_order": 0},
        {"research_run_id": "run-child-1", "source_role": "coverage_rerun", "selection_order": 1}
    ],
    "created_at": "2026-06-26T01:00:00"
}
```

#### Error Codes

| Status | Condition |
|--------|-----------|
| `404` | Root run not found |
| `422` | `result_set_run_ids` is empty |
| `409` | Same source_set_checksum already exists (idempotent — returns existing) |

---

### 7. `GET /api/report-versions/{report_version_id}` — Get Report Version

**Status Code**: `200 OK`

#### Response (`ReportVersionResponse`)

Same schema as creation response with all fields populated.

#### Error Codes

| Status | Condition |
|--------|-----------|
| `404` | Report version not found |

---

### 8. `GET /api/report-versions/{report_version_id}/coverage` — Get Coverage Composite

**Status Code**: `200 OK`

#### Response (`CoverageCompositeResponse`)

```json
{
    "report_version_id": "rv-1",
    "coverage_items": [
        {
            "coverage_id": "COV_001",
            "title": "Impact Assessment",
            "status": "covered",
            "evidence_count": 5,
            "source_runs": ["run-1"]
        }
    ],
    "summary": {"covered": 5, "weak": 0, "missing": 0, "total": 5}
}
```

---

### 9. `GET /api/report-versions/{report_version_id}/evidence` — Get Evidence Composite

**Status Code**: `200 OK`

#### Response (`EvidenceCompositeResponse`)

```json
{
    "report_version_id": "rv-1",
    "total_evidence_count": 42,
    "evidence_by_run": {
        "run-1": 30,
        "run-child-1": 12
    },
    "evidence_refs": [
        "evref://run-1/att-1/ev-001",
        "evref://run-1/att-1/ev-002"
    ]
}
```

---

### 10. `GET /api/report-versions/{report_version_id}/content` — Get Report Content

**Status Code**: `200 OK`

#### Response (`ReportContentResponse`)

```json
{
    "report_version_id": "rv-1",
    "content_text": "# Research Report\n\n## Introduction\n...",
    "report_checksum": "sha256-abc",
    "generated_at": "2026-06-26T00:05:00"
}
```

#### Error Codes

| Status | Condition |
|--------|-----------|
| `404` | Report version not found |
| `202` | Report generation in progress (status=generating) |
| `409` | Report generation failed (status=failed) |

---

### 11. `POST /api/report-versions/{report_version_id}/follow-up-conversations` — Create Follow-Up

**Status Code**: `201 Created`

#### Request Body (`FollowupContextRequest`)

```json
{
    "conversation_id": "conv-abc",
    "allow_workspace_latest": true,
    "allow_external_search": false
}
```

#### Response (`FollowupContextResponse`)

```json
{
    "followup_context_id": "fuc-xyz",
    "conversation_id": "conv-abc",
    "report_version_id": "rv-1",
    "scope_checksum": "scope-abc",
    "allow_workspace_latest": true,
    "allow_external_search": false,
    "status": "active",
    "created_at": "2026-06-26T01:00:00"
}
```

#### Error Codes

| Status | Condition |
|--------|-----------|
| `404` | Report version not found |
| `409` | Report version not completed |
| `409` | Follow-up already exists for this conversation |

---

### 12. `POST /api/report-versions/{report_version_id}/verifications` — Create Verification

**Status Code**: `201 Created`

#### Request Body (`VerificationRequest`)

```json
{
    "verifier_mode": "deterministic_lite"
}
```

#### Response (`VerificationRunResponse`)

```json
{
    "verification_run_id": "vr-xyz",
    "report_version_id": "rv-1",
    "status": "queued",
    "verifier_mode": "deterministic_lite",
    "verifier_version": "1.0",
    "source_contract_version": "1.0",
    "input_checksum": "ic-abc",
    "created_at": "2026-06-26T01:00:00"
}
```

#### Error Codes

| Status | Condition |
|--------|-----------|
| `404` | Report version not found |
| `422` | Invalid verifier_mode |

---

### 13. `GET /api/report-versions/{report_version_id}/verifications` — List Verifications

**Status Code**: `200 OK`

Returns list of all verification runs for a report version.

---

### 14. `GET /api/verifications/{verification_run_id}` — Get Verification Run

**Status Code**: `200 OK`

#### Response (`VerificationRunResponse`)

Same as creation response with `status`, `summary_json`, `started_at`, `completed_at` populated.

---

### 15. `GET /api/verifications/{verification_run_id}/findings` — Get Verification Findings

**Status Code**: `200 OK`

#### Response (`FindingsListResponse`)

```json
{
    "verification_run_id": "vr-xyz",
    "findings": [
        {
            "finding_id": "f-1",
            "finding_type": "weak_coverage",
            "severity": "warning",
            "subject_type": "coverage",
            "subject_ref": "COV_005",
            "message": "Coverage COV_005 has weak evidence (confidence 0.25)",
            "confidence": 0.25,
            "coverage_ids": ["COV_005"],
            "citation_refs": [],
            "evidence_refs": ["evref://run-1/att-1/ev-042"],
            "suggested_action": {
                "action": "rerun_coverage",
                "target_coverage_ids": ["COV_005"]
            },
            "created_at": "2026-06-26T01:05:00"
        }
    ],
    "summary": {
        "total": 1,
        "by_severity": {"warning": 1},
        "by_type": {"weak_coverage": 1}
    }
}
```

---

## Report Review Endpoints (17)

### Workspace-Scoped Endpoints

| # | Method | Path | Description |
|---|--------|------|-------------|
| 1 | `GET` | `/api/workspaces/{ws}/report-versions` | List all report versions in workspace |
| 2 | `GET` | `/api/workspaces/{ws}/report-versions/{rvid}` | Get report version (workspace-scoped) |
| 3 | `GET` | `/api/workspaces/{ws}/report-versions/{rvid}/coverage` | Coverage composite |
| 4 | `GET` | `/api/workspaces/{ws}/report-versions/{rvid}/evidence` | Evidence composite |
| 5 | `GET` | `/api/workspaces/{ws}/report-versions/{rvid}/content` | Report content |
| 6 | `POST` | `/api/workspaces/{ws}/report-versions/{rvid}/follow-up-conversations` | Create follow-up |
| 7 | `POST` | `/api/workspaces/{ws}/report-versions/{rvid}/verifications` | Create verification |
| 8 | `GET` | `/api/workspaces/{ws}/report-versions/{rvid}/verifications` | List verifications |
| 9 | `GET` | `/api/workspaces/{ws}/verifications/{vrid}` | Get verification run |
| 10 | `GET` | `/api/workspaces/{ws}/verifications/{vrid}/findings` | Get verification findings |

### Global Endpoints (No Workspace Prefix)

| # | Method | Path | Description |
|---|--------|------|-------------|
| 11 | `GET` | `/api/report-versions/{rvid}` | Get report version |
| 12 | `GET` | `/api/report-versions/{rvid}/coverage` | Coverage composite |
| 13 | `GET` | `/api/report-versions/{rvid}/evidence` | Evidence composite |
| 14 | `GET` | `/api/report-versions/{rvid}/content` | Report content |
| 15 | `POST` | `/api/report-versions/{rvid}/follow-up-conversations` | Create follow-up |
| 16 | `GET` | `/api/verifications/{vrid}` | Get verification run |
| 17 | `GET` | `/api/verifications/{vrid}/findings` | Get verification findings |

---

## Common Error Response Format

```json
{
    "detail": "Human-readable error message"
}
```

### Common Status Codes

| Status | Meaning |
|--------|---------|
| `400` | Bad request (validation error) |
| `404` | Resource not found or cross-workspace access |
| `409` | Conflict (invalid state transition, duplicate) |
| `422` | Request validation failed (Pydantic) |

---

## Workspace Access Control

Workspace-scoped endpoints call `WorkspaceAccessGuard.require_mutable_workspace(workspace_id)`:
- Nonexistent workspaces → `404`
- Archived workspaces → `403`

Global endpoints (no `/workspaces/{ws_id}/` prefix) use report_version_id to resolve workspace and enforce access.
