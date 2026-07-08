# Research Flow State Machine

## 1. States

```
created
coverage_plan_generating
coverage_plan_review
coverage_plan_confirming
dag_plan_generating
dag_plan_review
dag_plan_confirming
research_run_starting
research_running
research_completed
report_generating
report_processing
completed
failed
cancelled
```

## 2. Normal Flow

```
created
→ coverage_plan_generating
→ coverage_plan_review
→ coverage_plan_confirming
→ dag_plan_generating
→ dag_plan_review
→ dag_plan_confirming
→ research_run_starting
→ research_running
→ research_completed
→ report_generating
→ report_processing
→ completed
```

## 3. Auto-Confirm Rules

### Coverage Plan
- Entry: `coverage_plan_review` sets `coverage_plan_review_deadline_at = now + 60s`
- When: `status=coverage_plan_review AND auto_confirm_coverage_plan=true AND now >= deadline`
- Worker action: confirm coverage plan → generate DAG plan

### DAG Plan
- Entry: `dag_plan_review` sets `dag_plan_review_deadline_at = now + 60s`
- When: `status=dag_plan_review AND auto_confirm_dag_plan=true AND now >= deadline`
- Worker action: confirm DAG plan → start research run

## 4. Failure Handling

Any stage can fail:
- `status = failed`
- `failed_stage = current stage`
- `error_code = specific error`
- `error_message = human-readable`
- `retryable = true/false`

Retry re-enters the failed stage.

## 5. Cancellation

Cancellable: coverage_plan_generating, coverage_plan_review, dag_plan_generating, dag_plan_review
After run start: not cancellable, show "Run started, see Runs page for details"

## 6. Worker Responsibilities

```
scan expired coverage_plan_review → auto-confirm → generate DAG plan
scan expired dag_plan_review → auto-confirm → start research run
scan research_running → detect run completed → trigger report generation
scan report_generating → detect report completed → enter report_processing
```

## 7. Active Session Rule

One active ResearchSession per workspace. Active = any status except completed/failed/cancelled.
Opening /research with an active session resumes it. No active session shows the new session form.
