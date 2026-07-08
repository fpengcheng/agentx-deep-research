# AgentX Research Workspace Phase 2 Backend Progress

日期：2026-06-23 Asia/Shanghai

本文记录当前仓库中第二阶段 Workspace 产品后端的已落地能力、数据库 revision、已开放 API，以及仍未完成的 Phase 2 缺口。

## 1. 当前定位

本仓库当前已经不只是 AgentX v2 研究引擎，还包含一套正在落地的 Workspace 产品层后端。

当前实现重点是第二阶段文档中的前半部分：

- Workspace Identity 与 Lifecycle
- Workspace Settings Version
- Workspace-scoped EvidenceStore
- SourceAsset / WorkspaceSource
- IngestionJob / IngestionEvent
- Conversation / Message
- ConversationAttachment / Promote

尚未进入下一阶段的能力：

- Workspace QA 回答生成
- ContextAssemblyPolicy
- ResearchPlan / Coverage 完整产品层
- AgentX Research Run 产品层
- Report / Verifier 工作台

## 2. 数据库 Revision

当前 `app.db` migration revision 已到 `3`。

### Revision 1

- `app_metadata`

### Revision 2

- `workspaces`
- `workspace_settings_versions`

### Revision 3

- `source_assets`
- `workspace_sources`
- `ingestion_jobs`
- `ingestion_events`
- `conversations`
- `messages`
- `conversation_attachments`

迁移文件：

- [src/open_deep_research_app/db/migrations.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/db/migrations.py:1)

## 3. 已落地模块

### App 基础

- [src/open_deep_research_app/main.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/main.py:1)
- [src/open_deep_research_app/core/config.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/core/config.py:1)
- [src/open_deep_research_app/core/errors.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/core/errors.py:1)

### Workspace Domain / Infra / Services

- [src/open_deep_research_app/workspace/domain/](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/domain:1)
- [src/open_deep_research_app/workspace/infrastructure/](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/infrastructure:1)
- [src/open_deep_research_app/workspace/application/](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/application:1)
- [src/open_deep_research_app/workspace/api/](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/api:1)

### 对 AgentX 内核的最小增量复用

- `WorkspaceEvidenceStoreFactory` 包装现有 `EvidenceStore`
- `WorkspaceSourceService` / `IngestionCoordinator` 复用现有 `DocumentIngestionPipeline`
- [src/open_deep_research/ingestion/document_pipeline.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/ingestion/document_pipeline.py:1) 增加了 `ingest_local_file(...)`，用于本地 PDF / Text Source 的统一摄入

## 4. 已开放 API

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

## 5. 当前已验证闭环

已通过自动化测试验证的典型闭环包括：

### Workspace 基础闭环

- 创建 Workspace
- 自动创建 Settings V1
- 自动写入 manifest
- 自动初始化独立 `evidence.db`
- Workspace Health Check 返回 `healthy`
- manifest 缺失时 Workspace Health Check 返回 `unhealthy`
- `evidence.db` 缺失时 Workspace Health Check 返回 `degraded`

### Source / Ingestion 闭环

- Text Source 真实写入当前 Workspace EvidenceStore
- PDF Source 真实写入当前 Workspace EvidenceStore
- URL Source 真实抓取并写入当前 Workspace EvidenceStore
- Reingest 创建新 Job，不覆盖旧 Job
- Reingest 失败时会保留上一次 `ready` 的 source/evidence 状态
- Source 删除采用软删除

### Conversation / Attachment 闭环

- 一个 Workspace 内创建多个 Conversation
- Message 正确挂到 Conversation，而不是 Workspace
- Message `context_refs` 会校验资源属于同一 Workspace
- ConversationAttachment 上传后不自动进入长期 Source
- Attachment Promote 会创建长期 WorkspaceSource 并触发真实 ingestion
- 重复 Promote 幂等返回已有结果

### 隔离与状态机

- 不同 Workspace 使用独立 `evidence.db`
- 跨 Workspace 访问 ingestion job 被阻断
- 跨 Workspace 访问 source / conversation / message context refs 被阻断
- 跨 Workspace promote attachment 被阻断
- archived Workspace 禁止新 Source
- archived Conversation 禁止新 Message 和新 Attachment
- protected Workspace 禁止删除

## 6. 当前测试与验证

当前已跑过并通过的命令：

```bash
uv run ruff check src/open_deep_research_app tests/app
uv run pytest tests/app -q
uv run python -m compileall src/open_deep_research_app tests/app
```

当前 app 测试结果：

- `54 passed`

当前还补入了基础结构化日志覆盖，至少已有这些关键事件名：

- `workspace_created`
- `workspace_archived`
- `workspace_access_blocked`
- `ingestion_started`
- `ingestion_stage_changed`
- `ingestion_completed`
- `attachment_promoted`

同时，HTTP 层现在也具备基础 request correlation：

- 响应头包含 `X-Request-ID`
- 错误响应 `details` 中会回传 `request_id`

错误信息保护也已有基础落地：

- reingest 失败时不会把本机绝对路径直接暴露给客户端

测试文件：

- [tests/app/test_health.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_health.py:1)
- [tests/app/test_app_bootstrap.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_app_bootstrap.py:1)
- [tests/app/test_workspace_api.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_workspace_api.py:1)
- [tests/app/test_source_api.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_source_api.py:1)
- [tests/app/test_conversation_api.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_conversation_api.py:1)
- [tests/app/test_workspace_unit.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_workspace_unit.py:1)
- [tests/app/test_workspace_migrations.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_workspace_migrations.py:1)
- [tests/app/test_workspace_services.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_workspace_services.py:1)
- [tests/app/test_openapi.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_openapi.py:1)

## 7. 与第二阶段执行文档相比仍未完成的项

下面这些仍不能宣称“第二阶段全部完成”：

- Repository / 删除行为测试还可以继续加深
- Workspace Source / Conversation / Attachment 的更多失败补偿路径还可继续补
- 第二阶段是否可以作为“最终结题文档”提交，仍值得再做一次更严格的人工审计

更重要的是，后续阶段能力仍未开始：

- Workspace QA 回答生成
- ContextAssembly / EvidencePack
- Plan / Coverage 产品层
- AgentX Research Run 产品层
- Report / Verifier UI 工作台

## 8. 当前结论

当前仓库已经不再只是 Phase 2 的“骨架准备”，而是已经具备一个可运行的 Workspace 产品后端主链雏形：

- Workspace 是长期研究项目
- SourceAsset 是不可变原始资料
- WorkspaceSource 是长期资料关系
- ConversationAttachment 是临时资料
- EvidenceStore 已按 Workspace 隔离
- Settings 已使用不可变版本
- Ingestion 已有 Job、Event、真实入库和幂等性基础
- Conversation / Message 已正确分层

但还不能把第二阶段整体目标宣称为完全结束。当前状态更准确的描述是：

> **Phase 2 主链已落地，正在继续向执行文档的完整验收口径收口。**
