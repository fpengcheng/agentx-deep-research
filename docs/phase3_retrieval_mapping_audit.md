# Phase 3 Retrieval Mapping Audit

日期：2026-06-25 Asia/Shanghai

本文按 [AgentX Research Workspace Phase 3 编程指导技术文档](/Users/pcfang/deepresearch-agent-x/open_deep_research/AgentX%20Research%20Workspace%20Phase%203%20编程指导技术文档.md:1) 第 6 节要求，对当前 Phase 2 基线中的 `WorkspaceSource -> IngestionJob -> document_id -> evidence_chunks` 关系做前置审计。

## 1. 结论摘要

当前仓库已经具备进入 Phase 3 的最低前提，但**存在一个真实的映射缺口**：

- 当前 active document 映射仅保存在 `workspace_sources.document_id`
- reingest 成功后会直接覆盖这个字段
- 历史 document 仍保留在 `evidence.db`
- 当前没有独立的 `workspace_source_documents` 历史映射表
- Phase 3 的检索实现如果不显式做 source/document 过滤，旧 document 会重新进入候选集

因此，Phase 3 可以开始，但应遵循这条约束：

> 在 revision 4 的 QA 检索链里，必须以 `workspace_sources.document_id` 作为 **active document 的唯一事实源**，并在检索阶段显式过滤 source 的 `active + ready` 与 document 的 `active_document_id`。

## 2. 必查问题逐项回答

### 2.1 WorkspaceSource 当前有效 document_id 存在哪里？

当前存储位置：

- `app.db.workspace_sources.document_id`

对应代码：

- [src/open_deep_research_app/db/migrations.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/db/migrations.py:122)
- [src/open_deep_research_app/workspace/infrastructure/repositories.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/infrastructure/repositories.py:390)
- [src/open_deep_research_app/workspace/application/source_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/application/source_service.py:282)

结论：

- 当前只有一个“当前有效 document_id”字段
- 没有版本化 source-document 关系表

### 2.2 Reingest 后旧 document 是否仍在 evidence.db？

是，仍在。

原因：

- `DocumentIngestionPipeline` 会向 `documents` / `evidence_chunks` 表写入新文档与新分块
- 成功 reingest 后只会把 `workspace_sources.document_id` 切到新值
- 旧 document/chunk 没有被物理删除

对应代码：

- [src/open_deep_research/ingestion/document_pipeline.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/ingestion/document_pipeline.py:277)
- [src/open_deep_research/evidence/evidence_store.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/evidence/evidence_store.py:485)
- [src/open_deep_research/evidence/evidence_store.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/evidence/evidence_store.py:565)

### 2.3 旧 document 是否会参与默认检索？

**如果不额外过滤，会。**

原因：

- 现有 `EvidenceStore.search_chunks_fts()` 直接在 `evidence_chunks` / `evidence_chunks_fts` / `documents` 上检索
- 它不知道 `workspace_sources.document_id` 哪个才是 active
- 它也不知道 `WorkspaceSource.business_status` 和 `ingestion_status`

对应代码：

- [src/open_deep_research/evidence/evidence_store.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/evidence/evidence_store.py:705)

结论：

- 这是 Phase 3 的真实阻塞点之一
- 必须在 `WorkspaceRetrievalAdapter` 中做 active source + active document 过滤

### 2.4 workspace_source_id 是否写入 document/chunk metadata？

是，当前已经写入。

来源：

- `WorkspaceSourceService._enrich_ingested_records()`

写入字段：

- `workspace_id`
- `workspace_source_id`
- `asset_id`
- `ingestion_job_id`
- `source_type`
- `source_locator`
- `parser_version`
- `chunker_version`

对应代码：

- [src/open_deep_research_app/workspace/application/source_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/application/source_service.py:612)

### 2.5 document_id 能否稳定反查 WorkspaceSource？

**可以反查，但目前不是通过正式关系表，而是靠 metadata 和当前 `workspace_sources.document_id`。**

现状：

- active document:
  - 可通过 `workspace_sources.document_id = document_id` 反查
- 历史 document:
  - 可通过 `documents.metadata.workspace_source_id` 反查

限制：

- 历史版本没有专门的 source-document 映射表
- 所以反查逻辑需要依赖 metadata 约定，不够稳健

### 2.6 Source 软删除后旧 chunks 是否仍能被召回？

**在当前基线下，仍可能被召回。**

原因：

- soft delete 只把 `workspace_sources.business_status` 设为 `deleted`
- `documents` / `evidence_chunks` 不会同步删除
- 底层 `EvidenceStore` 也不会自动读取 app.db 的 source 状态

对应代码：

- [src/open_deep_research_app/workspace/application/source_service.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research_app/workspace/application/source_service.py:701)
- [src/open_deep_research/evidence/evidence_store.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/evidence/evidence_store.py:705)

结论：

- Phase 3 的检索适配层必须把 soft-deleted source 过滤掉

### 2.7 一个 Source 是否可能对应多个 document 版本？

是。

原因：

- reingest 成功后，旧 document 仍保留，新 document 变成当前 `workspace_sources.document_id`
- 当前没有 `workspace_source_documents` 表去显式记录多版本历史，但物理上已经是一对多

## 3. 当前数据流真实形态

当前最准确的数据流是：

```text
WorkspaceSource
  ├── current_asset_id
  ├── document_id                # 当前 active document
  └── ingestion jobs (1..n)

IngestionJob
  └── 生成一个 document + 多个 chunks

documents.metadata
  └── workspace_source_id

chunks.metadata
  └── workspace_source_id
```

也就是说：

- `workspace_sources.document_id` 是当前 active document 指针
- `documents/chunks metadata.workspace_source_id` 是历史反查线索

## 4. Phase 3 实施建议

### 4.1 短期可行方案

Phase 3 第一版先不引入 `workspace_source_documents` 新表，也能启动开发，但必须遵守：

1. `workspace_sources.document_id` 视为 active document 唯一事实源
2. 检索前先根据 `WorkspaceSource` 得到允许的 active document 集合
3. 检索结果只保留：
   - `business_status = active`
   - `ingestion_status = ready`
   - `document_id ∈ active_document_ids`
4. `context_refs` 中显式 source scope 同样只映射到 active document

### 4.2 中期更稳方案

当 Phase 3 QA 主链打通后，可以增补：

```sql
workspace_source_documents
```

用途：

- 显式记录 source 和 document 的历史关系
- 标记 active / inactive
- 保留 reingest 版本链

但这不是启动 Phase 3 的硬前置条件。

## 5. 前置阻塞判断

对照 Phase 3 文档第 6.3 节：

- 无法从 Source 定位 active document：
  - **否**，当前可从 `workspace_sources.document_id` 定位
- 无法从 chunk 反查 Source：
  - **否**，当前 chunk/document metadata 中已写 `workspace_source_id`
- Source filter 无法真正下推：
  - **是，当前仍未下推，需要在 Phase 3 适配层实现**
- 旧版本 document 会和新版本同时被检索：
  - **是，如果直接用当前 EvidenceStore 检索会发生**
- soft-delete Source 的 chunk 仍进入默认检索：
  - **是，如果不加产品层过滤会发生**

因此当前 Phase 3 的**真实前置阻塞条件**是：

1. 需要先实现 Workspace-aware retrieval adapter
2. 需要把 active source + active document 过滤接到检索链

这两个条件满足后，Phase 3 可以安全继续。
