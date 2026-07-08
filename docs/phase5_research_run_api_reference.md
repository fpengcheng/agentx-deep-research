# Phase 5 Research Run API Reference

**Date**: 2026-06-26
**Total Endpoints**: 10
**Base Path**: `/api/workspaces/{workspace_id}`
**Content-Type**: `application/json`

---

## Endpoint Index

| # | Method | Path | Summary |
|---|--------|------|---------|
| 1 | `POST` | `/research-runs` | Create a new research run |
| 2 | `GET` | `/research-runs` | List runs in workspace |
| 3 | `GET` | `/research-runs/{run_id}` | Get run detail |
| 4 | `GET` | `/research-runs/{run_id}/attempts` | List attempts for a run |
| 5 | `GET` | `/research-runs/{run_id}/events` | List events for a run |
| 6 | `GET` | `/research-runs/{run_id}/artifacts` | List artifacts for a run |
| 7 | `GET` | `/research-runs/{run_id}/artifacts/{artifact_id}` | Get artifact detail |
| 8 | `GET` | `/research-runs/{run_id}/report` | Get final report |
| 9 | `POST` | `/research-runs/{run_id}/retry` | Retry failed/canceled run |
| 10 | `POST` | `/research-runs/{run_id}/cancel` | Cancel queued/running run |

---

## 1. `POST /research-runs` — Create Run

**Status Code**: `201 Created`

### Request Body (`CreateRunRequest`)

```json
{
  "snapshot_id": "string (required, min_length=1)",
  "conversation_id": "string | null",
  "trigger_message_id": "string | null",
  "idempotency_key": "string | null"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `snapshot_id` | `str` | Yes | Reference to `research_input_snapshots.snapshot_id` |
| `conversation_id` | `str \| null` | No | Back-link to workspace conversation |
| `trigger_message_id` | `str \| null` | No | Message that triggered the run |
| `idempotency_key` | `str \| null` | No | Unique key for idempotent create |

### Response (`RunResponse`)

```json
{
  "research_run_id": "string",
  "workspace_id": "string",
  "snapshot_id": "string",
  "conversation_id": "string | null",
  "trigger_message_id": "string | null",
  "result_message_id": "string | null",
  "status": "queued",
  "outcome": null,
  "current_attempt_id": "string",
  "current_attempt_number": 1,
  "idempotency_key": "string | null",
  "final_report_artifact_id": null,
  "latest_error_code": null,
  "latest_error_message": null,
  "created_at": "2026-06-26T00:00:00",
  "updated_at": "2026-06-26T00:00:00",
  "started_at": null,
  "completed_at": null,
  "canceled_at": null
}
```

### Error Codes

| Status | Condition |
|--------|-----------|
| `400` | Missing required `snapshot_id` |
| `403` | Workspace is archived |
| `404` | Snapshot not found |
| `409` | Duplicate `idempotency_key` (returns existing run) |

---

## 2. `GET /research-runs` — List Runs

**Status Code**: `200 OK`

### Response (`RunListResponse`)

```json
{
  "runs": [
    {
      "research_run_id": "string",
      "workspace_id": "string",
      "snapshot_id": "string",
      "status": "string",
      ...
    }
  ]
}
```

### Error Codes

| Status | Condition |
|--------|-----------|
| `403` | Workspace is archived |
| `404` | Workspace not found |

Notes: Runs are scoped to the workspace. Empty list returned if no runs exist.

---

## 3. `GET /research-runs/{run_id}` — Get Run

**Status Code**: `200 OK`

### Response (`RunResponse`)

Same schema as endpoint #1, with current status/outcome fields populated.

### Error Codes

| Status | Condition |
|--------|-----------|
| `403` | Workspace is archived |
| `404` | Run not found or belongs to different workspace |

---

## 4. `GET /research-runs/{run_id}/attempts` — List Attempts

**Status Code**: `200 OK`

### Response (`list[AttemptResponse]`)

```json
[
  {
    "attempt_id": "string",
    "research_run_id": "string",
    "attempt_number": 1,
    "status": "completed",
    "worker_id": "worker-12345",
    "heartbeat_at": "2026-06-26T00:00:00",
    "snapshot_checksum": "abc123...",
    "snapshot_schema_version": "1.0",
    "compiler_version": "phase4-compiler-v1",
    "engine_version": "string | null",
    "evidence_store_path": "/workspaces/.../evidence/evidence.db",
    "trace_dir": "/workspaces/.../traces",
    "artifact_dir": "/workspaces/.../artifacts",
    "error_code": null,
    "error_message": null,
    "failure_phase": null,
    "metrics_json": null,
    "created_at": "2026-06-26T00:00:00",
    "started_at": "2026-06-26T00:00:01",
    "finished_at": "2026-06-26T00:05:00"
  }
]
```

### Error Codes

| Status | Condition |
|--------|-----------|
| `403` | Workspace is archived |
| `404` | Run not found or cross-workspace |

---

## 5. `GET /research-runs/{run_id}/events` — List Events

**Status Code**: `200 OK`

### Response (`list[EventResponse]`)

```json
[
  {
    "event_id": "string",
    "research_run_id": "string",
    "attempt_id": "string",
    "sequence_number": 0,
    "event_type": "run_queued",
    "phase": "orchestration",
    "payload_json": null,
    "created_at": "2026-06-26T00:00:00"
  }
]
```

### Event Types

All values from `ResearchRunEventType` enum:
`run_queued`, `attempt_started`, `snapshot_validation_started`, `snapshot_validated`,
`source_scope_validation_started`, `source_scope_validated`, `settings_loaded`,
`coverage_validated`, `dag_planning_started`, `dag_planned`, `task_started`,
`task_completed`, `task_failed`, `coverage_trace_built`, `report_generation_started`,
`report_generated`, `cancel_requested`, `run_completed`, `run_failed`, `run_canceled`,
`worker_interrupted`

### Error Codes

| Status | Condition |
|--------|-----------|
| `403` | Workspace is archived |
| `404` | Run not found or cross-workspace |

---

## 6. `GET /research-runs/{run_id}/artifacts` — List Artifacts

**Status Code**: `200 OK`

### Response (`list[ArtifactResponse]`)

```json
[
  {
    "artifact_id": "string",
    "research_run_id": "string",
    "attempt_id": "string",
    "artifact_type": "final_report",
    "schema_version": "1.0",
    "content_json": null,
    "content_text": "# Research Report\n\n...",
    "file_path": "/workspaces/.../artifacts/final_report.md",
    "checksum": "abc123...",
    "metadata_json": "{\"word_count\": 5000}",
    "created_at": "2026-06-26T00:05:00"
  }
]
```

### Artifact Types

`compiled_input`, `dag_plan`, `dag_execution_trace`, `evidence_summary`,
`coverage_evidence_pack`, `coverage_trace`, `synthesis_findings`, `writer_trace`,
`run_manifest`, `final_report`, `engine_result`, `failure_diagnostic`

### Error Codes

| Status | Condition |
|--------|-----------|
| `403` | Workspace is archived |
| `404` | Run not found or cross-workspace |

---

## 7. `GET /research-runs/{run_id}/artifacts/{artifact_id}` — Get Artifact Detail

**Status Code**: `200 OK`

### Response (`ArtifactResponse`)

Same schema as individual item in endpoint #6 response.

### Error Codes

| Status | Condition |
|--------|-----------|
| `403` | Workspace is archived |
| `404` | Artifact not found or belongs to different run |

---

## 8. `GET /research-runs/{run_id}/report` — Get Final Report

**Status Code**: `200 OK`

### Response (`ReportResponse`)

```json
{
  "artifact_id": "string",
  "content_text": "# Research Report\n\n...",
  "file_path": "/workspaces/.../artifacts/final_report.md",
  "generated_at": "2026-06-26T00:05:00"
}
```

### Error Codes

| Status | Condition |
|--------|-----------|
| `403` | Workspace is archived |
| `404` | Run not found or cross-workspace |
| `404` | Report not ready (`final_report_artifact_id` is null) |
| `404` | Report artifact not found (data integrity issue) |

---

## 9. `POST /research-runs/{run_id}/retry` — Retry Run

**Status Code**: `200 OK`

### Request Body

No request body required.

### Response (`RetryResponse`)

```json
{
  "research_run_id": "string",
  "status": "queued",
  "new_attempt_id": "string",
  "new_attempt_number": 2
}
```

### Preconditions

| Condition | Error |
|-----------|-------|
| Run status is `failed` or `canceled` | Allowed |
| Run status is `completed` | `409 Conflict` (retry blocked) |
| Run status is `queued` or `running` | `409 Conflict` (retry blocked) |

### Side Effects

- Creates new `research_attempts` row with incremented `attempt_number`
- Creates new `research_run_events` entry
- Run status transitions: `failed` → `queued` or `canceled` → `queued`
- New `evidence_store_path`, `trace_dir`, `artifact_dir` for new attempt

### Error Codes

| Status | Condition |
|--------|-----------|
| `403` | Workspace is archived |
| `404` | Run not found or cross-workspace |
| `409` | Run not in retryable state |

---

## 10. `POST /research-runs/{run_id}/cancel` — Cancel Run

**Status Code**: `200 OK`

### Request Body

No request body required.

### Response (`CancelResponse`)

```json
{
  "research_run_id": "string",
  "status": "cancel_requested"
}
```

### Preconditions

| Condition | Error |
|-----------|-------|
| Run status is `queued` | Allowed → direct `canceled` |
| Run status is `running` | Allowed → `cancel_requested` (worker checks flag) |
| Run status is `completed`, `failed`, or `canceled` | `409 Conflict` (cancel blocked) |

### Side Effects

- Creates `cancel_requested` event
- For `queued` runs: also cancels the queued attempt
- Worker detects `cancel_requested` flag and stops execution, then transitions run to `canceled`

### Error Codes

| Status | Condition |
|--------|-----------|
| `403` | Workspace is archived |
| `404` | Run not found or cross-workspace |
| `409` | Run not in cancelable state |

---

## Common Error Response Format

All errors follow FastAPI default `HTTPException` format:

```json
{
  "detail": "Human-readable error message"
}
```

### Common Status Codes

| Status | Meaning |
|--------|---------|
| `400` | Bad request (validation error) |
| `403` | Workspace is archived (cannot mutate) |
| `404` | Resource not found or cross-workspace access |
| `409` | Conflict (invalid state transition) |
| `422` | Request validation failed (Pydantic) |

### Workspace Access Control

All endpoints call `WorkspaceAccessGuard.require_mutable_workspace(workspace_id)`, which rejects:
- Nonexistent workspaces → `404`
- Archived workspaces → `403`
