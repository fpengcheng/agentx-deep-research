# Phase 3 QA Architecture

日期：2026-06-25 Asia/Shanghai

本文描述当前 Phase 3 Workspace QA 后端架构与调用链。

## 1. 总体调用链

```text
FastAPI Route
→ WorkspaceQAService
→ ContextRefResolver
→ ConversationalQueryResolver
→ WorkspaceRetrievalAdapter
→ ParentContextExpander
→ EvidencePackBuilder
→ ContextAssembler
→ WorkspaceQALLMGateway
→ CitationService
→ Repository Transaction
```

这条链不引入新的 LangGraph 图，而是维持产品层同步编排。

## 2. 模块分层

### API

- [src/open_deep_research_app/qa/api/routes.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/api/routes.py:1)
- [src/open_deep_research_app/qa/api/schemas.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/api/schemas.py:1)

职责：

- 暴露 Retrieval Test / Evidence / Responses / QARun / Citation 接口
- 绑定 `WorkspaceContext`
- 复用统一错误响应与 `X-Request-ID`

### Domain

- [src/open_deep_research_app/qa/domain/enums.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/domain/enums.py:1)
- [src/open_deep_research_app/qa/domain/models.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/domain/models.py:1)
- [src/open_deep_research_app/qa/domain/errors.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/domain/errors.py:1)

职责：

- 定义 `QARunStatus` / `QAMode`
- 定义 `SourceScope` / `ResolvedContext` / `RetrievalItem` / `EvidencePack` / `QAResult`
- 收口 Phase 3 错误码契约

### Application

- [src/open_deep_research_app/qa/application/qa_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/qa_service.py:1)
- [src/open_deep_research_app/qa/application/context_ref_resolver.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/context_ref_resolver.py:1)
- [src/open_deep_research_app/qa/application/query_resolver.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/query_resolver.py:1)
- [src/open_deep_research_app/qa/application/evidence_pack_builder.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/evidence_pack_builder.py:1)
- [src/open_deep_research_app/qa/application/context_assembler.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/context_assembler.py:1)
- [src/open_deep_research_app/qa/application/citation_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/citation_service.py:1)
- [src/open_deep_research_app/qa/application/parent_context_expander.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/parent_context_expander.py:1)
- [src/open_deep_research_app/qa/application/retrieval_test_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/retrieval_test_service.py:1)

职责：

- 把产品层 `context_refs` 解析成允许的 Source scope
- 生成 retrieval query
- 将 retrieval result 收缩成 token-budget 受控的 EvidencePack
- 组装多轮对话上下文
- 校验 citation，并在失败时执行一次 repair
- 在单事务中保存 Assistant Message、MessageCitation、QARun

### Infrastructure

- [src/open_deep_research_app/qa/infrastructure/workspace_retrieval_adapter.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/infrastructure/workspace_retrieval_adapter.py:1)
- [src/open_deep_research_app/qa/infrastructure/llm_gateway.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/infrastructure/llm_gateway.py:1)
- [src/open_deep_research_app/qa/infrastructure/repositories.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/infrastructure/repositories.py:1)
- [src/open_deep_research_app/qa/infrastructure/token_counter.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/infrastructure/token_counter.py:1)

职责：

- 复用 AgentX `EvidenceStore` 与 `HybridChunkRetriever`
- 以 Workspace 隔离方式读取独立 `evidence.db`
- 持久化 `qa_runs` 与 `message_citations`
- 提供 deterministic token 粗估

## 3. 数据边界

### 产品层数据库

`app.db` 负责：

- `conversations`
- `messages`
- `workspace_sources`
- `qa_runs`
- `message_citations`

### Evidence 数据库

每个 Workspace 独立 `evidence.db` 负责：

- `documents`
- `chunks`
- FTS
- embedding / retrieval 相关数据

Phase 3 不复制、不重写 AgentX Core 的 evidence schema。

## 4. 关键策略

### 4.1 Source 与 Document 过滤

- 默认只允许 `ready + active` Source
- 默认只允许当前 `workspace_sources.document_id`
- 旧版本 document 不参与默认回答

### 4.2 Citation Safe 策略

- 外部来源继续遵循 AgentX Core 的 `citation_safe`
- Workspace 自有 `text/pdf` 资料允许在产品层被引用
- 回答只从 `EvidencePack` 中取 citation

### 4.3 失败策略

- LLM 失败：`QARun -> failed`
- citation 校验失败：允许一次 repair
- repair 再失败：`QARun -> failed`
- 空 EvidencePack：返回 `insufficient_evidence`

## 5. 事务边界

成功路径下，在同一 SQLite 事务中完成：

- 创建 assistant message
- 创建 message citations
- `QARun -> succeeded`

因此不会出现：

- 已有 assistant message 但没有 `QARun`
- 已有 `QARun` 成功但 citation 未落库

## 6. 可观测性

当前复用已有产品层可观测能力：

- 统一错误结构
- `X-Request-ID`
- `request_id` 透传
- 可审计的 `retrieval_trace_json`
- 可审计的 `evidence_pack_json`

## 7. 与 Phase 2 / AgentX Core 的关系

Phase 3 复用了：

- Phase 2 的 `WorkspaceContext` / `AccessGuard` / `ConversationService` / `WorkspaceSourceRepository`
- AgentX Core 的 `EvidenceStore` / `HybridChunkRetriever` / `build_chat_model()` / Citation 渲染组件

没有新增第二套：

- Evidence store
- 向量库
- FTS schema
- Message 存储模型
- Workspace 隔离机制
