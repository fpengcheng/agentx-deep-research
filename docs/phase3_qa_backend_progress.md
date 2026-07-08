# Phase 3 QA Backend Progress

日期：2026-06-25 Asia/Shanghai

本文记录 Phase 3 当前已经完成的 Workspace QA 后端闭环实现。

## 1. 当前阶段结论

Phase 3 的后端主链已经落地并完成本地验证：

- Retrieval mapping audit 已完成
- `app.db` revision 4 已完成
- Retrieval Test / Evidence Detail / Responses / QARun / MessageCitation API 已开放
- Workspace 内多轮资料问答、EvidencePack、Citation 校验、原子持久化已打通

当前最准确的表述是：

> Phase 3 已完成 Workspace QA 后端闭环，本地质量门结果为 `ruff 通过 / compileall 通过 / tests/app 66 passed`。

## 2. 已完成能力

### 2.1 前置审计

- [docs/phase3_retrieval_mapping_audit.md](/Users/pcfang/deepresearch-agent-x/open_deep_research/docs/phase3_retrieval_mapping_audit.md:1)

确认了：

- active document 的产品层事实源为 `workspace_sources.document_id`
- 旧版 document 仍会保留在 `evidence.db`
- Phase 3 检索必须显式执行 `active source + active document` 过滤

### 2.2 Revision 4

已新增：

- `qa_runs`
- `message_citations`

位置：

- [src/open_deep_research_app/db/migrations.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/db/migrations.py:1)

### 2.3 QA Package

已新增完整 Phase 3 QA 目录：

- `src/open_deep_research_app/qa/domain/`
- `src/open_deep_research_app/qa/application/`
- `src/open_deep_research_app/qa/infrastructure/`
- `src/open_deep_research_app/qa/api/`

### 2.4 Retrieval 与 Answer 主链

已打通：

- `ContextRefResolver`
- `ConversationalQueryResolver`
- `WorkspaceRetrievalAdapter`
- `ParentContextExpander`
- `EvidencePackBuilder`
- `ContextAssembler`
- `WorkspaceQALLMGateway`
- `CitationService`
- `WorkspaceQAService`

关键实现：

- [src/open_deep_research_app/qa/application/qa_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/qa_service.py:1)
- [src/open_deep_research_app/qa/application/citation_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/citation_service.py:1)
- [src/open_deep_research_app/qa/infrastructure/workspace_retrieval_adapter.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/infrastructure/workspace_retrieval_adapter.py:1)
- [src/open_deep_research_app/qa/infrastructure/llm_gateway.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/infrastructure/llm_gateway.py:1)

### 2.5 API Slice

当前已开放：

- `POST /api/workspaces/{workspace_id}/retrieval-tests`
- `GET /api/workspaces/{workspace_id}/evidence/{chunk_id}`
- `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/responses`
- `GET /api/workspaces/{workspace_id}/qa-runs`
- `GET /api/workspaces/{workspace_id}/qa-runs/{qa_run_id}`
- `GET /api/workspaces/{workspace_id}/conversations/{conversation_id}/messages/{message_id}/citations`

位置：

- [src/open_deep_research_app/qa/api/routes.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/api/routes.py:1)
- [src/open_deep_research_app/qa/api/schemas.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/api/schemas.py:1)

## 3. 关键实现决策

### 3.1 检索边界

- 只读取当前 Workspace 独立 `evidence.db`
- 只允许 `business_status=active` 且 `ingestion_status=ready` 的 Source 参与检索
- 默认排除非 active document
- `context_refs` 会收缩本轮允许使用的 Source scope

### 3.2 Citation 边界

- 回答中的 citation 必须来自本轮 `EvidencePack`
- 有证据时必须带 citation
- citation 校验失败会触发一次 repair
- repair 仍失败时，`QARun` 标记为 `failed`，不保存伪成功回答

### 3.3 Workspace 本地资料策略

- 对 Workspace 自有 `text/pdf` 资料，QA 产品层允许 citation-safe 兜底
- 对 URL 等外部来源，仍保留 AgentX Core 的保守 `citation_safe` 判定

这保证了：

- 用户自己的资料可以正常被引用
- 网络来源不会因为产品层而被放宽

## 4. 当前测试状态

本地已跑并通过：

```bash
uv run ruff check src/open_deep_research_app tests/app
python -m compileall src/open_deep_research_app tests/app
uv run pytest tests/app -q
```

当前 app 测试结果：

- `66 passed`

本阶段相关测试文件包括：

- [tests/app/test_qa_domain.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_qa_domain.py:1)
- [tests/app/test_qa_migrations.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_qa_migrations.py:1)
- [tests/app/test_retrieval_test_api.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_retrieval_test_api.py:1)
- [tests/app/test_qa_api.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_qa_api.py:1)
- [tests/app/test_workspace_unit.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/tests/app/test_workspace_unit.py:1)

## 5. 剩余观察

Phase 3 主链已经完成，但仍有两类后续可选深化项：

- 增加更细的 app 层 dense / fusion / rerank 定向测试，而不仅依赖共享 `HybridChunkRetriever`
- 把当前 rule-based citation repair 升级为更强的模型化 repair 提示链

这些不阻塞本次 Phase 3 后端封板。
