# Phase 2 Workspace API Reference

日期：2026-06-24 Asia/Shanghai

本文提供当前第二阶段 Workspace 产品后端的人工可读 API 清单，配合 `/openapi.json` 使用。

## 1. Base

- OpenAPI: `/openapi.json`
- Swagger UI: `/docs`
- ReDoc: `/redoc`

所有产品层接口当前都挂在 `/api` 前缀下。

## 2. Health

### `GET /api/health`

返回应用存活状态与当前 app schema version。

## 3. Workspaces

### `POST /api/workspaces`

创建 Workspace，并初始化：

- Settings V1
- `manifest.json`
- 独立 `evidence.db`

### `GET /api/workspaces`

列出 Workspace。

### `GET /api/workspaces/{workspace_id_or_slug}`

按 `workspace_id` 或 `slug` 读取 Workspace。

### `PATCH /api/workspaces/{workspace_id}`

更新 title / description。

### `POST /api/workspaces/{workspace_id}/archive`

切换到 `archived`。

### `POST /api/workspaces/{workspace_id}/restore`

从 `archived` 恢复到 `active`。

### `POST /api/workspaces/{workspace_id}/protect`

设置删除保护。

### `POST /api/workspaces/{workspace_id}/unprotect`

解除删除保护。

### `DELETE /api/workspaces/{workspace_id}`

删除 Workspace。

当前实现支持：

- 删除失败后保持 `deleting`
- 后续重试删除

### `GET /api/workspaces/{workspace_id}/health`

返回：

- database health
- storage health
- evidence store health
- issues 列表

## 4. Settings

### `GET /api/workspaces/{workspace_id}/settings`

读取当前 active settings version。

### `PUT /api/workspaces/{workspace_id}/settings`

写入新 Settings version，并切换 active version。

当前是版本追加，不覆盖旧版本。

### `GET /api/workspaces/{workspace_id}/settings/versions`

列出当前 Workspace 的 settings version 历史。

## 5. Sources

### `POST /api/workspaces/{workspace_id}/sources/url`

创建 URL source，并执行真实 ingestion。

### `POST /api/workspaces/{workspace_id}/sources/text`

创建 Text source，并执行真实 ingestion。

### `POST /api/workspaces/{workspace_id}/sources/pdf`

创建 PDF source，并执行真实 ingestion。

### `GET /api/workspaces/{workspace_id}/sources`

列出 Workspace sources。

### `GET /api/workspaces/{workspace_id}/sources/{workspace_source_id}`

读取一个 source。

### `DELETE /api/workspaces/{workspace_id}/sources/{workspace_source_id}`

软删除 source，不物理删除历史 Evidence。

### `POST /api/workspaces/{workspace_id}/sources/{workspace_source_id}/reingest`

创建新的 IngestionJob 并重新摄入，不覆盖旧 job。

## 6. Ingestion

### `GET /api/workspaces/{workspace_id}/ingestion-jobs`

列出当前 Workspace 的 ingestion jobs。

### `GET /api/workspaces/{workspace_id}/ingestion-jobs/{job_id}`

读取单个 ingestion job。

### `GET /api/workspaces/{workspace_id}/ingestion-jobs/{job_id}/events`

读取 job 的 append-only events。

## 7. Conversations

### `POST /api/workspaces/{workspace_id}/conversations`

创建 conversation。

### `GET /api/workspaces/{workspace_id}/conversations`

列出 conversations。

### `GET /api/workspaces/{workspace_id}/conversations/{conversation_id}`

读取单个 conversation。

### `PATCH /api/workspaces/{workspace_id}/conversations/{conversation_id}`

更新 conversation title。

### `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/archive`

归档 conversation。

### `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/restore`

恢复 conversation。

## 8. Messages

### `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/messages`

写入 message。

当前阶段只做持久化，不调用 LLM。

### `GET /api/workspaces/{workspace_id}/conversations/{conversation_id}/messages`

读取 conversation message 列表。

## 9. Attachments

### `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/attachments`

上传临时 attachment。

当前语义：

- 只创建 `SourceAsset + ConversationAttachment`
- 不自动进入长期 `WorkspaceSource`
- 不自动进入长期 `EvidenceStore`

### `GET /api/workspaces/{workspace_id}/conversations/{conversation_id}/attachments`

列出 conversation attachments。

### `POST /api/workspaces/{workspace_id}/attachments/{attachment_id}/promote`

把 attachment 晋升为长期 source。

当前语义：

- 幂等
- 会创建长期 `WorkspaceSource`
- 会创建新 `IngestionJob`
- 会触发真实 ingestion

## 10. 错误与状态

主要错误码目前集中在：

- `src/open_deep_research_app/workspace/domain/errors.py`

主要状态机 helper 目前集中在：

- `src/open_deep_research_app/workspace/domain/transitions.py`

这些错误码和状态机并不是终态；后续随着第二阶段继续收口，仍可能补充更完整覆盖。
