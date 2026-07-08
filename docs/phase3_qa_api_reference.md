# Phase 3 QA API Reference

日期：2026-06-25 Asia/Shanghai

本文记录当前已经开放的 Phase 3 QA API。

## 1. Retrieval

### `POST /api/workspaces/{workspace_id}/retrieval-tests`

用途：

- 只验证 Workspace-aware 检索链
- 不创建 `Assistant Message`
- 不写入 `QARun`
- 不写入 `MessageCitation`

请求要点：

- `query`
- `workspace_source_ids`
- `profile`
- `top_k`
- `rerank`
- `context_refs`

返回要点：

- `results`
- `trace`
- 每个 chunk 的 `score` / `retrieval_channels` / `citation_safe`

### `GET /api/workspaces/{workspace_id}/evidence/{chunk_id}`

用途：

- 返回单个 chunk 的可展示 evidence detail
- 校验 chunk 的 Workspace 归属
- 返回 `parent_context`

返回要点：

- `chunk_id`
- `document_id`
- `workspace_source_id`
- `source_title`
- `source_type`
- `source_url`
- `storage_key`
- `page_num`
- `section_title`
- `text`
- `parent_chunk_id`
- `parent_context`

## 2. Responses

### `POST /api/workspaces/{workspace_id}/conversations/{conversation_id}/responses`

用途：

- 读取 user message 与 `context_refs`
- 解析 Source scope
- 生成 retrieval query
- 检索本 Workspace `evidence.db`
- 构建 EvidencePack
- 生成带 citation 回答
- 原子保存 `Assistant Message + MessageCitation + QARun`

请求示例：

```json
{
  "user_message_id": "msg_xxx",
  "mode": "workspace_qa"
}
```

成功返回要点：

- `qa_run_id`
- `status`
- `assistant_message`
- `citations`
- `warnings`
- `insufficient_evidence`

资料不足时：

- `status` 仍为 `succeeded`
- `citations` 为空
- `insufficient_evidence=true`
- `assistant_message.content` 为资料不足提示

## 3. QA Runs

### `GET /api/workspaces/{workspace_id}/qa-runs`

用途：

- 列出当前 Workspace 的 QA runs

返回要点：

- `qa_run_id`
- `conversation_id`
- `user_message_id`
- `assistant_message_id`
- `status`
- `retrieval_profile`
- `insufficient_evidence`
- `created_at`
- `updated_at`

### `GET /api/workspaces/{workspace_id}/qa-runs/{qa_run_id}`

用途：

- 读取单个 `QARun`

返回要点：

- `source_scope_json`
- `evidence_pack_json`
- `retrieval_trace_json`
- `error_code`
- `error_message`

## 4. Citations

### `GET /api/workspaces/{workspace_id}/conversations/{conversation_id}/messages/{message_id}/citations`

用途：

- 读取一个 assistant message 已持久化的 citation 明细

返回要点：

- `citation_index`
- `chunk_id`
- `document_id`
- `workspace_source_id`
- `source_title`
- `source_type`
- `source_url`
- `page_num`
- `section_title`
- `text_snapshot`
- `parent_chunk_id`

## 5. 当前接口实现位置

- [src/open_deep_research_app/qa/api/routes.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/api/routes.py:1)
- [src/open_deep_research_app/qa/api/schemas.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/qa/api/schemas.py:1)

## 6. 边界说明

- 当前 Phase 3 不做流式输出
- 当前 Phase 3 不做 Web Search
- 当前 Phase 3 不做跨 Workspace 检索
- 当前 Phase 3 不做 Report Follow-up

这些限制与 Phase 3 纲领文档边界保持一致。
