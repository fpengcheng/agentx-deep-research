# Phase 4 Research Control API Reference

日期：2026-06-25

所有端点均在 `/api` 路径下。

## Plan Draft Generation

### POST /api/workspaces/{workspace_id}/research-plan-drafts/generate
LLM 生成 Plan 草案预览（不写数据库）。

## Research Plans

### POST /api/workspaces/{workspace_id}/research-plans
创建 ResearchPlan + Version 1 draft。

### GET /api/workspaces/{workspace_id}/research-plans
列出 Workspace 下所有 Plans。

### GET /api/workspaces/{workspace_id}/research-plans/{plan_id}
获取单个 Plan。

### GET /api/workspaces/{workspace_id}/research-plans/{plan_id}/versions
列出 Plan 的所有版本。

### POST /api/workspaces/{workspace_id}/research-plans/{plan_id}/versions
基于最新版本创建新 Draft Version。

### PUT /api/workspaces/{workspace_id}/research-plans/{plan_id}/versions/{version_id}
整体替换 Draft 内容（需要 expected_content_hash）。

### POST /api/workspaces/{workspace_id}/research-plans/{plan_id}/versions/{version_id}/confirm
确认 Plan Version（通过 PlanValidator，执行版本事务）。

### POST /api/workspaces/{workspace_id}/research-plans/{plan_id}/archive
归档 Plan。

## Coverage Draft Generation

### POST /api/workspaces/{workspace_id}/research-plans/{plan_id}/coverage-drafts/generate
LLM 生成 Coverage 草案预览（基于已确认 Plan）。

## Coverage Plans

### POST /api/workspaces/{workspace_id}/research-plans/{plan_id}/coverage-plans
创建 CoveragePlan + Version 1 draft。

### GET /api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}
获取 Coverage Plan。

### GET /api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions
列出所有版本。

### POST /api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions
创建新 Coverage Version。

### PUT /api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions/{version_id}
整体替换 Draft Items（需要 expected_content_hash）。

### POST /api/workspaces/{workspace_id}/coverage-plans/{coverage_plan_id}/versions/{version_id}/confirm
确认 Coverage Version（通过 CoverageValidator）。

## Research Input Snapshots

### POST /api/workspaces/{workspace_id}/research-input-snapshots
编译 ResearchInputSnapshot（确定性编译，不调 LLM）。

### GET /api/workspaces/{workspace_id}/research-input-snapshots
列出所有 Snapshot。

### GET /api/workspaces/{workspace_id}/research-input-snapshots/{snapshot_id}
获取单个 Snapshot。

## 错误码

| Code | HTTP |
|------|------|
| RESEARCH_PLAN_NOT_FOUND | 404 |
| RESEARCH_PLAN_ARCHIVED | 409 |
| PLAN_VERSION_NOT_FOUND | 404 |
| PLAN_VERSION_NOT_DRAFT | 409 |
| PLAN_VERSION_CONFLICT | 409 |
| PLAN_DRAFT_ALREADY_EXISTS | 409 |
| PLAN_VALIDATION_FAILED | 422 |
| PLAN_DRAFT_GENERATION_FAILED | 502 |
| COVERAGE_PLAN_NOT_FOUND | 404 |
| COVERAGE_VERSION_NOT_FOUND | 404 |
| COVERAGE_VERSION_NOT_DRAFT | 409 |
| COVERAGE_VERSION_STALE | 409 |
| COVERAGE_VERSION_CONFLICT | 409 |
| COVERAGE_DRAFT_ALREADY_EXISTS | 409 |
| COVERAGE_VALIDATION_FAILED | 422 |
| COVERAGE_DEPENDENCY_NOT_FOUND | 422 |
| COVERAGE_DEPENDENCY_CYCLE | 422 |
| COVERAGE_KEY_QUESTION_UNMAPPED | 422 |
| PLAN_COVERAGE_VERSION_MISMATCH | 422 |
| RESEARCH_INPUT_COMPILE_FAILED | 422 |
