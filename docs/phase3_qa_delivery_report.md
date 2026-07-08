# Phase 3 QA Delivery Report

日期：2026-06-25 Asia/Shanghai

本文按 Phase 3 交付要求，记录最终交付内容、验证结果与结论。

## 1. 交付摘要

本次 Phase 3 已交付一个完整的 Workspace QA 后端闭环：

- 用户在 Workspace Conversation 中提交问题
- 后端读取 `context_refs`
- 收缩本轮可用 Source scope
- 检索当前 Workspace `evidence.db`
- 构建 EvidencePack
- 组装多轮上下文
- 生成带 citation 的回答
- 校验并渲染 citation
- 原子保存 `Assistant Message + MessageCitation + QARun`

## 2. 代码交付

### Phase 3 QA 代码

- [src/open_deep_research_app/qa/application/qa_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/qa_service.py:1)
- [src/open_deep_research_app/qa/application/context_ref_resolver.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/context_ref_resolver.py:1)
- [src/open_deep_research_app/qa/application/query_resolver.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/query_resolver.py:1)
- [src/open_deep_research_app/qa/application/evidence_pack_builder.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/evidence_pack_builder.py:1)
- [src/open_deep_research_app/qa/application/context_assembler.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/context_assembler.py:1)
- [src/open_deep_research_app/qa/application/citation_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/citation_service.py:1)
- [src/open_deep_research_app/qa/application/parent_context_expander.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/application/parent_context_expander.py:1)
- [src/open_deep_research_app/qa/infrastructure/workspace_retrieval_adapter.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/infrastructure/workspace_retrieval_adapter.py:1)
- [src/open_deep_research_app/qa/infrastructure/llm_gateway.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/infrastructure/llm_gateway.py:1)
- [src/open_deep_research_app/qa/infrastructure/repositories.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/infrastructure/repositories.py:1)
- [src/open_deep_research_app/qa/api/routes.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/api/routes.py:1)
- [src/open_deep_research_app/qa/api/schemas.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/api/schemas.py:1)

### Migration

- [src/open_deep_research_app/db/migrations.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/db/migrations.py:1)

新增 revision 4：

- `qa_runs`
- `message_citations`

## 3. 文档交付

- [docs/phase3_qa_architecture.md](/Users/pcfang/deepresearch-agent-x/open_deep_research/docs/phase3_qa_architecture.md:1)
- [docs/phase3_retrieval_mapping_audit.md](/Users/pcfang/deepresearch-agent-x/open_deep_research/docs/phase3_retrieval_mapping_audit.md:1)
- [docs/phase3_qa_api_reference.md](/Users/pcfang/deepresearch-agent-x/open_deep_research/docs/phase3_qa_api_reference.md:1)
- [docs/phase3_qa_backend_progress.md](/Users/pcfang/deepresearch-agent-x/open_deep_research/docs/phase3_qa_backend_progress.md:1)
- [docs/phase3_qa_checklist_audit.md](/Users/pcfang/deepresearch-agent-x/open_deep_research/docs/phase3_qa_checklist_audit.md:1)
- [docs/phase3_qa_delivery_report.md](/Users/pcfang/deepresearch-agent-x/open_deep_research/docs/phase3_qa_delivery_report.md:1)

## 4. 验证结果

本地已完成：

```bash
uv run ruff check src/open_deep_research_app tests/app
python -m compileall src/open_deep_research_app tests/app
uv run pytest tests/app -q
```

结果：

- `ruff` 通过
- `compileall` 通过
- `tests/app` = `66 passed`

## 5. 关键验收路径

当前已经由自动化与实现共同支持的关键路径：

### Retrieval Test

- 指定 Workspace
- 指定 Source scope
- 返回 chunk、score、trace、warning

### Evidence Detail

- 读取 chunk detail
- 校验 Workspace 归属
- 返回 parent context

### Responses

- 读取 user message
- 构建 `QARun`
- 生成 assistant message
- 校验并持久化 citations
- 幂等复答返回同一个 `qa_run_id`

### Insufficient Evidence

- 空检索返回资料不足回答
- 不生成伪 citation

## 6. 结论

Phase 3 当前可以按“Workspace QA 后端闭环完成”收口。

更准确地说：

- 产品层主链已实现
- 本地质量门已通过
- 文档交付已齐全
- 后续若继续推进，重点应转向更细的 profile 测试与更强的运行观测，而不是继续补 Phase 3 基础功能
