# Phase 2 Workspace Checklist Audit

日期：2026-06-24 Asia/Shanghai

本文按 [AgentX_Research_Workspace_第二阶段_Vibe_Coding执行文档](/Users/pcfang/deepresearch-agent-x/open_deep_research/AgentX_Research_Workspace_第二阶段_Vibe_Coding执行文档.md:1) 的“阶段完成标准”逐项核对当前仓库现状。

状态说明：

- `已证明`
  - 当前代码与测试已经提供了较强证据
- `部分证明`
  - 有实现，但证据还不够强，或边界还未完全收口
- `未证明`
  - 当前仓库中还不能证明这项完成

## 1. 完成标准逐项核对

| 条目 | 状态 | 当前证据 |
| --- | --- | --- |
| FastAPI 原有骨架未被重复或推翻 | 已证明 | 仍沿用 `src/open_deep_research_app/main.py` 与原有 `health` 入口，只是在同一 app 上增量注册 router。 |
| Migration 正式落库并通过测试 | 已证明 | `src/open_deep_research_app/db/migrations.py`；`tests/app/test_workspace_migrations.py` 已覆盖 upgrade、UNIQUE、FK。 |
| Workspace 创建会初始化 Settings、Manifest 和 EvidenceStore | 已证明 | `WorkspaceLifecycleService.create_workspace()`；`tests/app/test_workspace_api.py`。 |
| Workspace 生命周期状态机有效 | 已证明 | `workspace/domain/transitions.py`、`WorkspaceLifecycleService`、`tests/app/test_workspace_unit.py`、`tests/app/test_workspace_api.py`、`tests/app/test_workspace_services.py` 已覆盖关键合法与非法边。 |
| 删除保护有效 | 已证明 | `protect/unprotect/delete` API 与 `tests/app/test_workspace_api.py`。 |
| Settings 更新创建新版本 | 已证明 | `WorkspaceLifecycleService.update_settings()`；`tests/app/test_workspace_api.py`。 |
| SourceAsset 与 WorkspaceSource 已分离 | 已证明 | `source_assets` / `workspace_sources` 表，`WorkspaceSourceService`，`tests/app/test_source_api.py`。 |
| URL / PDF / Text 均可进入 Ingestion 流程 | 已证明 | `WorkspaceSourceService` + `IngestionCoordinator` + `DocumentIngestionPipeline`；`tests/app/test_source_api.py`。 |
| IngestionJob 和 Event 可查询 | 已证明 | `sources.py` 中 `/ingestion-jobs` 路由；`tests/app/test_source_api.py`。 |
| EvidenceStore 按 Workspace 隔离 | 已证明 | `WorkspaceEvidenceStoreFactory`；双 workspace 测试已覆盖。 |
| Source 删除采用软删除 | 已证明 | `WorkspaceSourceService.delete_source()`；`tests/app/test_source_api.py`。 |
| 多 Conversation 数据模型与 API 可用 | 已证明 | `conversations/messages/attachments` 表与 API；`tests/app/test_conversation_api.py`。 |
| Message 不再直接属于 Workspace | 已证明 | `messages.conversation_id` + `ConversationService`；无 workspace 直挂 message 入口。 |
| ConversationAttachment 与长期资料分离 | 已证明 | attachment 上传不会创建 workspace source；`tests/app/test_conversation_api.py`。 |
| Attachment Promote 幂等 | 已证明 | `ConversationService.promote_attachment()`；`tests/app/test_conversation_api.py`。 |
| 所有存储路径通过 StorageAdapter / PathResolver | 已证明 | 当前产品层文件与 evidence 路径均通过 `LocalStorageAdapter` / `WorkspacePathResolver`；`tests/app/test_workspace_unit.py` 覆盖了路径逃逸防护。 |
| 所有 Workspace 资源经过 AccessGuard | 已证明 | 当前 workspace/source/conversation/attachment 主链均通过 AccessGuard 或基于 Workspace 归属校验；跨 Workspace 访问测试已覆盖。 |
| 核心错误码齐全 | 已证明 | `workspace/domain/errors.py` 已集中定义错误码；`tests/app/test_workspace_unit.py` 通过契约测试验证该集合覆盖第二阶段执行文档第 12 节列出的错误码要求，且多项错误码已有真实路径测试。 |
| 单元、集成和 API 测试通过 | 已证明 | `uv run pytest tests/app -q` 当前 `54 passed`。 |
| Workspace Health Check 可用 | 已证明 | `/api/workspaces/{workspace_id}/health`；`tests/app/test_workspace_api.py` 已覆盖 `healthy / degraded / unhealthy`。 |
| OpenAPI 与开发文档已更新 | 已证明 | `tests/app/test_openapi.py`、`docs/phase2_workspace_backend_progress.md`、`docs/phase2_workspace_api_reference.md`、`docs/phase2_workspace_delivery_report.md`。 |

## 2. 当前强证据

当前最强的工程证据来自：

- 代码：
  - `src/open_deep_research_app/workspace/`
  - `src/open_deep_research_app/db/migrations.py`
  - `src/open_deep_research/ingestion/document_pipeline.py`
- 测试：
  - `tests/app/test_workspace_api.py`
  - `tests/app/test_source_api.py`
  - `tests/app/test_conversation_api.py`
  - `tests/app/test_workspace_unit.py`
  - `tests/app/test_workspace_migrations.py`
  - `tests/app/test_workspace_services.py`
  - `tests/app/test_openapi.py`

## 3. 当前结论

按第二阶段执行文档第 20 节“阶段完成标准”逐项核对，当前 checklist 项已经具备较强工程证据支撑，可以把 **Phase 2 视为可封板状态**。

仍可继续优化、但不构成 Phase 2 阻塞项的内容包括：

- repository / lifecycle / compensation 的边界测试继续加深
- 交付文档进一步压缩为更正式的结题材料
- 后续阶段能力继续推进
