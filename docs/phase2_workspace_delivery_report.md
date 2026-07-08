# Phase 2 Workspace Delivery Report

日期：2026-06-24 Asia/Shanghai

本文按第二阶段执行文档第 22 节要求，记录当前已完成实现、数据库变更、API 清单、测试结果、验收演示和仍未完成事项。

## 1. 实现摘要

当前阶段已经完成并验证了以下主链：

- Workspace 创建、查询、更新、归档、恢复、保护、删除、健康检查
- WorkspaceContext 已进入 Workspace / Source / Conversation 主链
- Workspace Settings V1 初始化与 Settings 版本更新
- Workspace 独立 EvidenceStore 初始化与按 Workspace 隔离
- SourceAsset / WorkspaceSource 分层
- URL / PDF / Text 三类 Source 的真实摄入
- IngestionJob / IngestionEvent 的记录与查询
- Conversation / Message 分层
- Message `context_refs` 同 Workspace 校验
- ConversationAttachment 的临时资料语义
- Attachment Promote 为长期 WorkspaceSource 并触发真实 ingestion
- 状态机约束、跨 Workspace 隔离、删除重试补偿、request correlation 的关键路径

本阶段复用了现有代码，而没有重写 AgentX 核心：

- 复用 `EvidenceStore`
- 复用 `DocumentIngestionPipeline`
- 复用现有 PDF / HTML / text 解析与 chunking 主链
- 对 `DocumentIngestionPipeline` 只做最小增量，新增 `ingest_local_file(...)`

## 2. 文件变更清单

### 新增或扩展的产品层核心目录

- `src/open_deep_research_app/workspace/domain/`
- `src/open_deep_research_app/workspace/infrastructure/`
- `src/open_deep_research_app/workspace/application/`
- `src/open_deep_research_app/workspace/api/`

### 关键文件

- [src/open_deep_research_app/db/migrations.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/db/migrations.py:1)
- [src/open_deep_research_app/db/app_db.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/db/app_db.py:1)
- [src/open_deep_research_app/main.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/main.py:1)
- [src/open_deep_research_app/workspace/application/lifecycle_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/application/lifecycle_service.py:1)
- [src/open_deep_research_app/workspace/application/source_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/application/source_service.py:1)
- [src/open_deep_research_app/workspace/application/conversation_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/application/conversation_service.py:1)
- [src/open_deep_research_app/workspace/domain/errors.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/domain/errors.py:1)
- [src/open_deep_research_app/workspace/domain/transitions.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/domain/transitions.py:1)
- [src/open_deep_research/ingestion/document_pipeline.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/ingestion/document_pipeline.py:1)

## 3. 数据库变更

当前 `app.db` migration revision：`3`

### Revision 2

新增表：

- `workspaces`
- `workspace_settings_versions`

新增索引：

- `idx_workspaces_status_updated_at`
- `idx_workspaces_owner_user_id`
- `idx_workspaces_organization_id`
- `idx_workspace_settings_versions_unique`
- `idx_workspace_settings_versions_workspace`

### Revision 3

新增表：

- `source_assets`
- `workspace_sources`
- `ingestion_jobs`
- `ingestion_events`
- `conversations`
- `messages`
- `conversation_attachments`

新增索引 / 约束：

- `source_assets.content_hash UNIQUE`
- `source_assets.storage_key UNIQUE`
- `idx_workspace_sources_workspace`
- `ingestion_jobs.idempotency_key UNIQUE`
- `idx_ingestion_jobs_workspace_source`
- `idx_ingestion_events_job_created`
- `idx_conversations_workspace`
- `idx_messages_conversation_created`
- `idx_conversation_attachments_conversation`

兼容策略：

- 不修改现有 AgentX / EvidenceStore 表
- `app_metadata` 保留
- migration 通过正式 revision 累进，而非 `create_all`

## 4. API 清单

### Health

- `GET /api/health`

### Workspaces

- `POST /api/workspaces`
- `GET /api/workspaces`
- `GET /api/workspaces/{workspace_id_or_slug}`
- `PATCH /api/workspaces/{workspace_id}`
- `POST /api/workspaces/{workspace_id}/archive`
- `POST /api/workspaces/{workspace_id}/restore`
- `POST /api/workspaces/{workspace_id}/protect`
- `POST /api/workspaces/{workspace_id}/unprotect`
- `DELETE /api/workspaces/{workspace_id}`
- `GET /api/workspaces/{workspace_id}/health`

### Settings

- `GET /api/workspaces/{workspace_id}/settings`
- `PUT /api/workspaces/{workspace_id}/settings`
- `GET /api/workspaces/{workspace_id}/settings/versions`

### Sources

- `POST /api/workspaces/{workspace_id}/sources/url`
- `POST /api/workspaces/{workspace_id}/sources/text`
- `POST /api/workspaces/{workspace_id}/sources/pdf`
- `GET /api/workspaces/{workspace_id}/sources`
- `GET /api/workspaces/{workspace_id}/sources/{workspace_source_id}`
- `DELETE /api/workspaces/{workspace_id}/sources/{workspace_source_id}`
- `POST /api/workspaces/{workspace_id}/sources/{workspace_source_id}/reingest`

### Ingestion

- `GET /api/workspaces/{workspace_id}/ingestion-jobs`
- `GET /api/workspaces/{workspace_id}/ingestion-jobs/{job_id}`
- `GET /api/workspaces/{workspace_id}/ingestion-jobs/{job_id}/events`

### Conversations

- `POST /api/workspaces/{workspace_id}/conversations`
- `GET /api/workspaces/{workspace_id}/conversations`
- `GET /api/workspaces/{workspace_id}/conversations/{conversation_id}`
- `PATCH /api/workspaces/{workspace_id}/conversations/{conversation_id}`
- `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/archive`
- `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/restore`

### Messages

- `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/messages`
- `GET /api/workspaces/{workspace_id}/conversations/{conversation_id}/messages`

### Attachments

- `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/attachments`
- `GET /api/workspaces/{workspace_id}/conversations/{conversation_id}/attachments`
- `POST /api/workspaces/{workspace_id}/attachments/{attachment_id}/promote`

## 5. 测试结果

当前已跑过并通过：

```bash
uv run ruff check src/open_deep_research_app tests/app
uv run pytest tests/app -q
uv run python -m compileall src/open_deep_research_app tests/app
```

当前 app 测试结果：

- `54 passed`

测试覆盖文件：

- [tests/app/test_health.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_health.py:1)
- [tests/app/test_app_bootstrap.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_app_bootstrap.py:1)
- [tests/app/test_workspace_api.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_workspace_api.py:1)
- [tests/app/test_source_api.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_source_api.py:1)
- [tests/app/test_conversation_api.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_conversation_api.py:1)
- [tests/app/test_workspace_unit.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_workspace_unit.py:1)
- [tests/app/test_workspace_migrations.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_workspace_migrations.py:1)
- [tests/app/test_workspace_services.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_workspace_services.py:1)
- [tests/app/test_openapi.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_openapi.py:1)

## 6. 验收演示

当前已有自动化证据支持的典型演示路径：

### Workspace 创建结果

- 创建 Workspace
- 自动生成 Settings V1
- 自动写入 `manifest.json`
- 自动初始化独立 `evidence.db`
- `GET /api/workspaces/{workspace_id}/health` 返回 `healthy`
- manifest 缺失时 Health Check 返回 `unhealthy`
- `evidence.db` 缺失时 Health Check 返回 `degraded`

### 一个 PDF 或 URL 摄入结果

- PDF 上传后生成 `SourceAsset + WorkspaceSource + IngestionJob`
- URL 创建后先生成 `WorkspaceSource`，再抓取、入库、补齐 asset
- 真实 chunk 会写入当前 Workspace 独立 `evidence.db`
- Reingest 创建新 Job，不覆盖旧 Job
- Reingest 失败时保留上一次 `ready` 的 source/evidence 状态

### 两个 Workspace Evidence 隔离结果

- `Workspace A` 与 `Workspace B` 拥有不同的 `evidence.db`
- 跨 Workspace 访问 source / ingestion job / conversation / attachment promote 会被阻断

### 一个 Attachment Promote 结果

- 上传临时 attachment 不会创建长期 `WorkspaceSource`
- 调用 promote 后创建长期 `WorkspaceSource`
- promote 幂等返回同一个结果
- message `context_refs` 引用 source / conversation / attachment 时会做同 Workspace 校验

### 一次 archive / restore / protect / delete 结果

- archive 后禁止新增 Source
- restore 后恢复写能力
- protect 后 delete 返回 `WORKSPACE_PROTECTED`
- delete 失败后保留 `deleting` 状态，可再次重试

## 7. 未完成事项

从第二阶段执行文档第 20 节“阶段完成标准”看，当前主链已经具备收尾条件。

当前仍可继续优化、但不阻塞第二阶段封板的项主要是：

- repository / lifecycle / compensation 的边界测试还能继续加深
- 阶段交付文档还可以进一步压缩整合成更正式的结题材料
- 后续阶段能力尚未开始，这不属于第二阶段阻塞项
