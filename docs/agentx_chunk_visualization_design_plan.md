# AgentX Chunk 可视化完整改造方案

日期：2026-07-07

## 1. 结论

Chunk 可视化不是单纯把 chunk 文本列出来。对 AgentX 来说，它应该完整回答三个问题：

1. 用户上传或系统摄取的 source 是否被正确解析、清洗、归一化、切分。
2. 某个 research run 实际用了哪些 chunk，以及这些 chunk 如何支撑 task、coverage、claim、citation、report。
3. 用户点击报告引用、QA 引用或 evidence 时，能否回到 chunk、source、原文位置和结构化 payload。

因此本方案采用三层视图：

```text
Workspace Source Chunk Inspector
  检查长期资料库里的 source 是怎么解析和切 chunk 的。

Run Evidence Chunk Inspector
  检查一次深度研究运行中实际使用了哪些 evidence chunks。

Citation / Evidence Trace Drawer
  从报告、QA、claim、citation 快速回溯到 chunk 和 source。
```

第一阶段不要做复杂大图。最优先的是可检查、可筛选、可回溯、可真实验收。

## 2. 背景

AgentX 已经增强了数据摄取链路：

- TXT / Markdown / PDF / DOCX / HTML / CSV / XLSX 上传。
- PDF DeepDoc / OCR / layout / table / visual payload 增强。
- 强清洗、归一化、title resolver、adaptive chunker。
- EvidenceStore 持久化 `documents` 和 `evidence_chunks`。
- 深度研究运行中有 run-scoped `evidence.db`。
- 研究流程中有 task、coverage、claim、citation、red-blue audit、retrieval trace。

但前端原本的问题是：用户只能隐约看到 source 已上传、报告有引用、evidence 有文本，却看不清底层链路：

```text
source 文件
  -> parser 解析块
  -> normalization 清洗归一
  -> chunker 切分
  -> retrieval 命中
  -> DAG task / coverage 使用
  -> claim binding
  -> citation
  -> report / QA 输出
```

这导致两个实际问题：

- 数据清洗解析质量无法被用户验证。
- 深度研究报告的证据链无法被用户完整理解。

Chunk 可视化的目标就是把这条链路产品化。

## 3. 概念边界

必须先把几个词拆清楚，否则前端会越来越混乱。

### 3.1 Source

Source 是来源级对象。

包括：

- 用户上传文件。
- 用户粘贴 URL。
- workspace 中长期保存的资料。
- run 中搜索、active search、iterative retrieval 找到并摄取的网页。

Source 不是 chunk。Source 是文档、网页或数据表的来源壳。

### 3.2 Chunk

Chunk 是 source 解析、清洗、归一化后切出来的可检索片段。

Chunk 需要记录：

- `chunk_id`
- `document_id`
- `chunk_index`
- text / markdown
- token count / char range
- section path
- page / sheet / html heading
- block types
- layout types
- positions
- table / visual / equation / code payload
- normalization metadata
- parent / child / previous / next lineage

Chunk 是检索和证据绑定的最小可视化单位。

### 3.3 Evidence

Evidence 是“被研究流程实际使用的 chunk 或证据对象”。

不是所有 chunk 都是 evidence。只有当 chunk 被 retrieval、task、coverage、claim、citation、QA 使用时，它才进入 evidence 语义。

UI 命名建议：

- Workspace Source 页面：`Parsed Chunks`
- Research Run 页面：`Evidence Chunks`
- 报告/QA 抽屉：`Evidence Detail`

### 3.4 Citation

Citation 是报告或 QA 输出里的引用锚点。

Citation 应该能追溯到：

```text
citation key
  -> report section / answer span
  -> claim
  -> supporting chunk ids
  -> document ids
  -> source title / URL / file
  -> retrieval query / DAG task
```

Citation 不是 source，也不是 chunk。它是用户可见输出中的引用入口。

## 4. RAGFlow 可借鉴点

RAGFlow 的价值不在于照搬 UI 样式，而在于它把“文档处理后是什么样”暴露给用户。

本地参考源码位置：

```text
upstream-ragflow/web/src/pages/chunk/
upstream-ragflow/web/src/hooks/use-chunk-request.ts
upstream-ragflow/web/src/interfaces/database/dataset.ts
upstream-ragflow/web/src/components/document-preview/
upstream-ragflow/web/src/components/pdf-drawer/
upstream-ragflow/web/src/pages/dataset/testing/
upstream-ragflow/web/src/pages/dataset/knowledge-graph/
```

RAGFlow 后端和解析相关源码：

```text
upstream-ragflow/deepdoc/parser/
upstream-ragflow/internal/handler/chunk.go
upstream-ragflow/internal/service/chunk_types.go
upstream-ragflow/internal/ingestion/chunk_engine.go
```

可借鉴设计：

- 文档列表显示解析状态、chunk 数量、parser 配置。
- chunk list 支持搜索、分页、启用/禁用、详情查看。
- chunk 数据模型区分 text/table/image。
- document preview 与 chunk positions 关联。
- testing 页面能展示 retrieval 命中 chunk。
- knowledge graph 是更高阶视图，不作为第一阶段核心。

AgentX 不应照搬的地方：

- 不把所有网络搜索结果自动塞进长期知识库。
- 不把 chunk 管理做成通用知识库产品的主路径。
- 不允许用户随意编辑 run evidence chunk，run evidence 应保持可复现。
- 不把复杂 graph 放在第一阶段阻塞基础验收。

## 5. AgentX 当前相关代码

核心 ingestion / evidence 链路：

```text
src/open_deep_research/ingestion/
src/open_deep_research/evidence/evidence_store.py
src/open_deep_research/evidence/document_models.py
src/open_deep_research/retrieval/
src/open_deep_research/writer/
src/open_deep_research/verifier/
```

前端当前主要接入点：

```text
frontend/src/pages/SourcePanelPage.tsx
frontend/src/pages/ResearchRunDetailPage.tsx
frontend/src/features/sources/
frontend/src/features/research-runs/
frontend/src/widgets/EvidenceDrawer/EvidenceDrawer.tsx
frontend/src/features/research-runs/components/RunDetailEvidenceGraph.tsx
```

后端 read model 推荐位置：

```text
src/open_deep_research_app/ui_read_models/application/chunk_inspector_service.py
src/open_deep_research_app/ui_read_models/domain/models.py
src/open_deep_research_app/ui_read_models/api/routes.py
```

当前已出现的接口形态应以 `/ui/` read model 路径为准：

```text
GET /api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks
GET /api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks/{chunk_id}

GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks/{chunk_id}
```

后续新增能力也应放在 `/ui/` read model 下，避免和写入型 workspace/source/research-run API 混在一起。

## 6. 总体信息架构

### 6.1 Workspace Source Chunk Inspector

入口：

```text
Workspace
  -> Sources
  -> Source Detail
  -> Parsed Chunks
```

用途：

- 检查上传文件有没有被正确解析。
- 检查清洗归一化是否保留了标题、段落、表格、图片、公式、代码。
- 检查 chunk 是否过大、过小、缺 section、缺 position、重复。
- 检查 table / visual payload 是否进入可检索证据层。

它面向“资料入库质量检查”。

### 6.2 Run Evidence Chunk Inspector

入口：

```text
Research Runs
  -> Run Detail
  -> Evidence Chunks
```

用途：

- 查看本次 research run 的 run-scoped evidence.db。
- 查看哪些 chunk 被 retrieval 命中。
- 查看 chunk 与 DAG task、coverage、claim、citation 的关系。
- 查看 selected_for_writer、verified、support label。

它面向“深度研究证据链检查”。

### 6.3 Citation / Evidence Trace Drawer

入口：

```text
Report citation click
QA citation click
Claim evidence click
Evidence map click
```

用途：

- 快速查看单个 evidence/chunk。
- 看 citation 对应的 claim 和 supporting chunks。
- 跳转到 Source Chunk Inspector 或 Run Evidence Chunk Inspector。

它面向“快速回溯”，不承载完整调试界面。

### 6.4 Document Position Viewer

入口：

```text
Chunk detail
  -> page / sheet / section / position
```

用途：

- PDF：页图 + position overlay。
- DOCX/Markdown/HTML：section path / heading path。
- CSV/XLSX：sheet、row range、column range。

这属于第二阶段之后，不阻塞第一阶段。

### 6.5 Chunk Lineage / Graph

入口：

```text
Run Detail
  -> Evidence Map
  -> Focus source / chunk / claim / citation
```

用途：

- 让用户理解 source -> document -> chunk -> task -> coverage -> claim -> citation。
- 第一版用关系表和分栏，不强行上复杂力导向图。

## 7. 后端 Read Model 设计

### 7.1 统一模型

核心响应模型建议保持一套：

```text
ChunkDocumentView
ChunkQualitySummaryView
ChunkListItemView
ChunkNeighborsView
ChunkDetailView
SourceChunkListView
RunChunkListView
ChunkGraphView
```

字段建议：

```json
{
  "chunk_id": "CHK_...",
  "document_id": "DOC_...",
  "chunk_index": 0,
  "text_preview": "...",
  "token_count": 312,
  "char_start": 0,
  "char_end": 1200,
  "page_num": 1,
  "page_range": [1, 2],
  "section_title": "Methodology",
  "section_path": ["Report", "Methodology"],
  "block_types": ["heading", "paragraph", "table"],
  "layout_types": ["title", "text", "table"],
  "has_table": true,
  "has_visual": false,
  "has_equation": false,
  "has_code": false,
  "quality_flags": [],
  "positions": [[1, 80, 520, 120, 220]],
  "retrieval_routes": ["fts", "dense", "section_expansion"],
  "task_ids": ["T1"],
  "coverage_ids": ["COV_1"],
  "claim_ids": ["CLAIM_1"],
  "citation_keys": ["S1"],
  "support_labels": ["supports"],
  "final_score": 0.84,
  "selected_for_writer": true,
  "verified": true
}
```

### 7.2 Source Chunk List

API：

```text
GET /api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks
```

数据来源：

```text
workspace_sources.document_id
workspace evidence.db.documents
workspace evidence.db.evidence_chunks
```

响应应包含：

- source/document 基础信息。
- chunk 列表。
- quality summary。
- file kind / source type / parser metadata。

### 7.3 Source Chunk Detail

API：

```text
GET /api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/chunks/{chunk_id}
```

响应应包含：

- 完整 chunk text。
- markdown 渲染 payload。
- structured payload。
- metadata。
- previous / next / parent / child。
- source document 信息。

### 7.4 Run Chunk List

API：

```text
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks
```

数据来源：

```text
research_runs
research_attempts.evidence_store_path
run-scoped evidence.db.documents
run-scoped evidence.db.evidence_chunks
run-scoped evidence.db.chunk_scores
run-scoped evidence.db.claims
run-scoped evidence.db.claim_support
traces/retrieval_trace.json
traces/task_evidence_trace.json
traces/coverage_evidence_pack.json
traces/final_report_coverage_map.json
traces/writer_trace.json
red_blue audit outputs
```

第一版可以先接 evidence.db 内已有的 chunk_scores 和 claim_support。第二版再合并 trace 文件，把 coverage、citation、writer selection 补完整。

### 7.5 Run Chunk Detail

API：

```text
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks/{chunk_id}
```

响应应在 Source Chunk Detail 基础上增加：

- retrieval route。
- task usage。
- coverage usage。
- claim support。
- citation usage。
- selected_for_writer。
- verification result。
- attempt_id / evidence_store_path。

### 7.6 Chunk Graph API

Graph 不应一次返回全量大图。设计成 focus API：

```text
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph?focus=source&id=...
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph?focus=chunk&id=...
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph?focus=claim&id=...
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph?focus=citation&id=...
```

节点类型：

```text
source
document
chunk
retrieval_query
dag_task
coverage_item
claim
citation
report_section
```

边类型：

```text
source_has_document
document_has_chunk
query_retrieved_chunk
task_used_chunk
coverage_supported_by_chunk
claim_supported_by_chunk
citation_points_to_chunk
report_section_uses_citation
```

第一版前端可以用关系表展示 graph，不必马上引入复杂图组件。

### 7.7 Page Image / Overlay API

PDF overlay 后续 API：

```text
GET /api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/documents/{document_id}/pages/{page_num}/image
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/documents/{document_id}/pages/{page_num}/image
```

原则：

- 只按需生成 page image。
- 缓存 thumbnail，避免每次打开重渲染 PDF。
- 无 page image 时展示 page number + positions 数值。
- 不要求 DOCX/HTML/XLSX 第一版做 overlay。

## 8. 前端设计

### 8.1 推荐目录

为了减少重复，建议抽出通用 chunk feature：

```text
frontend/src/features/chunks/
  api.ts
  types.ts
  mappers.ts
  components/
    ChunkInspector.tsx
    ChunkList.tsx
    ChunkDetailPanel.tsx
    ChunkQualitySummary.tsx
    StructuredPayloadRenderer.tsx
    TableChunkRenderer.tsx
    VisualChunkRenderer.tsx
    EquationRenderer.tsx
    CodeChunkRenderer.tsx
    ChunkLineagePanel.tsx
    ChunkUsagePanel.tsx
```

已有 `frontend/src/features/sources/` 中的 chunk mapper 可以先保留，但长期应迁移到 `features/chunks`，让 Source 页面和 Research Run 页面共用同一套组件。

### 8.2 Source Detail 页面

页面位置：

```text
frontend/src/pages/SourcePanelPage.tsx
```

目标 UI：

```text
Source Detail
  Overview
  Parsed Chunks
  Parsed Structure
  Quality
  Activity
```

Parsed Chunks 布局：

```text
Summary bar:
  total chunks | table chunks | visual chunks | equation chunks | flags

Toolbar:
  search | type filter | flag filter | section/page filter

Main:
  left: chunk list
  right: chunk detail
```

Chunk list 字段：

```text
Index | Type | Section | Page/Sheet | Tokens | Flags | Preview
```

Chunk detail 分区：

```text
Content
  rendered markdown
  raw text toggle

Origin
  source title
  document id
  section path
  page / sheet / char range
  positions

Structured Payload
  table renderer
  visual renderer
  equation renderer
  code renderer

Quality
  token count
  flags
  parser confidence
  normalization metadata

Lineage
  previous / next chunk
  parent / child chunks
```

### 8.3 Research Run Detail 页面

页面位置：

```text
frontend/src/pages/ResearchRunDetailPage.tsx
```

目标是将原来弱的 `Evidence` tab 升级为 `Evidence Chunks`，避免 Evidence / Source / Map 重复。

建议 tab：

```text
Overview
Coverage
Tasks
Sources
Evidence Map
Evidence Chunks
Audit
Artifacts
```

Evidence Chunks 布局：

```text
Summary:
  documents | chunks | verified | selected for writer | claims | citations

Filters:
  source | task | coverage | claim | citation | route | verified | selected

Table:
  Chunk | Source | Type | Route | Score | Task | Claim | Citation | Verified

Detail:
  chunk content
  usage relation
  structured payload
  source location
```

Run 页面不要再只显示“evidence item 文本表”。如果新的 chunk inspector 已接入，旧 evidence table 应降级为 legacy/debug 折叠项，避免用户困惑。

### 8.4 Evidence Drawer

位置：

```text
frontend/src/widgets/EvidenceDrawer/EvidenceDrawer.tsx
```

职责：

- 快速展示单个 evidence/chunk。
- 显示 source、document、chunk、claim、citation。
- 提供跳转按钮：
  - Open source chunks
  - Open run evidence chunks
  - Open citation trace

不应承载：

- 完整 chunk 列表。
- 完整 source 解析结构。
- 复杂 graph。

### 8.5 Citation Trace

报告引用点击后应该展示：

```text
Citation S3
  Report section: ...
  Claim: ...
  Support label: supports / contradicts / insufficient
  Supporting chunks:
    CHK_...
    CHK_...
  Source:
    title / URL / file
  Retrieval:
    query / route / score
```

如果 citation 只有 document/source 级引用，没有 chunk 绑定，UI 应明确显示：

```text
This citation is source-level only. No chunk-level binding was recorded.
```

这比假装有 chunk 更可靠。

### 8.6 PDF Overlay

PDF overlay 设计：

```text
left: chunk list
center: page image
right: chunk detail
```

交互：

- 点击 chunk，跳到对应 page。
- 高亮 positions。
- 多页 chunk 显示 page tabs。
- hover position 显示 block type / confidence。

降级：

- 没有 page image：显示 page number 和 bbox。
- 没有 bbox：显示 section/page metadata。
- image-only PDF 如果只有 VLM/OCR payload，显示 visual payload 和 OCR 文本。

## 9. Structured Renderer

### 9.1 Table Renderer

必须支持：

- markdown table。
- HTML table fallback。
- row / column metadata。
- sheet name。
- row range / column range。
- caption。
- parse quality flags。

UI 约束：

- 横向滚动。
- 不让表格撑爆页面。
- 原始 JSON 默认折叠。

### 9.2 Visual Renderer

必须支持：

- image ref。
- visual kind。
- VLM description。
- OCR text。
- caption。
- context above / below。
- chart/table distinction。
- data points 如果存在则展示。

如果图片文件可访问，显示缩略图；不可访问时只显示 payload。

### 9.3 Equation Renderer

公式优先通过 markdown renderer + KaTeX/MathJax 展示。

字段：

- raw equation。
- normalized equation。
- surrounding context。
- render error fallback。

如果渲染失败，显示原始公式文本，不应空白。

### 9.4 Code Renderer

Markdown / HTML code block：

- 保留语言。
- 等宽字体。
- 支持复制。
- 第一版不强制复杂 syntax highlight。

## 10. Chunk 质量诊断

### 10.1 文件级指标

```text
total_chunks
total_tokens
avg_tokens
max_tokens
empty_or_near_empty_chunks
oversized_chunks
chunks_without_section
chunks_without_position
table_chunks
visual_chunks
equation_chunks
duplicate_chunk_hashes
```

### 10.2 Chunk 级 flags

```text
empty_text
near_empty
oversized
missing_section
missing_position
table_without_markdown
visual_without_description
equation_unrenderable
code_language_missing
high_noise_ratio
header_footer_leak
duplicate_text
```

这些 flags 用于诊断和过滤，不应默认阻断 ingestion。

## 11. 与深度研究链路的关系

Chunk 可视化不是独立工具，它要服务 AgentX 的完整深度研究链路。

### 11.1 与 Retrieval

Run Evidence Chunk Inspector 应展示：

- query。
- retrieval route。
- rank。
- score。
- matched terms。
- section expansion 是否追加。
- table / visual intent boost 是否生效。

第一版可以只展示已有 route 和 score，后续再接完整 retrieval trace。

### 11.2 与 DAG Task

应展示：

- 哪个 task 用了该 chunk。
- task 的 coverage item。
- task output 是否引用该 chunk。

### 11.3 与 Coverage

应展示：

- coverage item id。
- coverage label。
- gap/filled 状态。
- chunk 是否进入 coverage evidence pack。

### 11.4 与 Claim Binding

应展示：

- claim id。
- claim text。
- support label。
- binding method。
- supporting / contradicting / insufficient。

### 11.5 与 Citation

应展示：

- citation key。
- citation text。
- report section。
- chunk ids。
- source ids。

当前 citation trace 可能不完整。方案要求后续补齐，不应把 citation_keys 永久留空。

## 12. 非目标

第一版明确不做：

- 不做全量知识图谱产品。
- 不做 chunk 在线编辑器。
- 不允许编辑 run evidence chunk。
- 不把所有 run evidence 自动 promote 到 workspace source。
- 不用 mock 数据验收。
- 不为了 overlay 一次性生成所有 PDF 页面图。

可以后续考虑：

- workspace chunk 禁用/启用。
- 手动 merge/split chunk。
- chunk 标注质量反馈。
- chunk rerank/debug replay。

## 13. 分阶段执行计划

### Phase 1：Workspace Source Chunk Inspector

目标：让用户能真实检查上传资料的解析和切分结果。

后端：

- 实现 source chunks list/detail API。
- 从 workspace evidence.db 读取 document/chunk。
- 解析 metadata 中的 section、page、position、table、visual、equation、code。
- 生成 quality summary 和 flags。

前端：

- Source Detail 增加 `Parsed Chunks`。
- 实现 chunk list/detail。
- 实现 structured payload renderer。
- 移除或弱化旧的简单 chunk preview，避免重复。

验收：

- TXT / MD / PDF / DOCX / HTML / CSV / XLSX fixture 都能打开。
- CSV/XLSX 能看到 table payload。
- PDF 能看到 page metadata。
- DOCX/HTML 能看到 section/heading 信息。

### Phase 2：Run Evidence Chunk Inspector

目标：让用户能检查一次 deep run 实际用到哪些 evidence chunks。

后端：

- 实现 run chunks list/detail API。
- 从 run-scoped evidence.db 读取 chunks、scores、claims、claim_support。
- 合并 task、coverage、citation trace。
- 标记 verified、selected_for_writer、support_labels。

前端：

- Research Run Detail 增加或替换为 `Evidence Chunks` tab。
- 支持 by source/task/claim/citation/route/verified 筛选。
- 点击 chunk 展示 usage relation。

验收：

- 真实 run 能看到 run evidence chunks。
- 至少一个 claim 能回到 supporting chunk。
- 至少一个 citation 能回到 chunk 或明确显示 source-level only。

### Phase 3：Citation Trace 打通

目标：报告/QA 引用能回到证据链。

后端：

- 建立 citation -> chunk/source/document/read model。
- 合并 writer trace、citation renderer trace、claim support。
- 对缺失 chunk binding 的 citation 明确标注原因。

前端：

- 报告引用点击打开 trace drawer。
- QA 引用点击打开 trace drawer。
- drawer 可跳到 run chunk detail。

验收：

- Report citation 点击不再只是显示 source 文本。
- 能看到 claim、chunk、source、report section。

### Phase 4：PDF Page Overlay

目标：PDF chunk 能回到原文页内位置。

后端：

- 按需 page thumbnail。
- positions 坐标标准化。
- thumbnail cache。

前端：

- page viewer。
- bbox overlay。
- selected chunk highlight。

验收：

- text PDF fixture 能定位 page。
- image-only PDF 能展示 OCR/VLM payload。
- 无 bbox 时稳定降级。

### Phase 5：Chunk Graph / Flow

目标：展示 source -> chunk -> task -> claim -> citation 的关系。

后端：

- focus-mode chunk graph API。
- 分页和节点数量限制。

前端：

- 第一版用分栏关系表。
- 后续再考虑 graph 组件。

验收：

- focus source 能看到 chunks。
- focus chunk 能看到 task/claim/citation。
- focus citation 能看到 supporting chunk/source。

## 14. 数据集与验收资料

优先使用小批量真实 fixture，不使用大规模 OmniDocBench 做前端验收。

当前 compact fixture workspace：

```text
workspace_id: 019f3bc3-299c-7b33-9bc2-c7b754813b7c
seed result: data/agentx_ingestion_eval/seed_workspace_result.json
```

覆盖类型：

```text
TXT
Markdown
PDF text/table
PDF image-only
DOCX
HTML
CSV
XLSX
```

验收原则：

- 后端 API 用真实 evidence.db。
- 前端 UI 用真实浏览器或 Playwright。
- 不接受只在单元测试里 mock 出 chunk 的结论。

## 15. 测试计划

### 15.1 后端测试

建议测试文件：

```text
tests/app/test_source_api.py
tests/app/test_openapi.py
tests/app/test_chunk_inspector_api.py
```

覆盖：

- source chunk list。
- source chunk detail。
- run chunk list。
- run chunk detail。
- missing source。
- missing chunk。
- cross-workspace isolation。
- DOCX / HTML / CSV / XLSX structured payload。
- claim support usage。

### 15.2 前端测试

建议测试：

```text
frontend/src/features/sources/__tests__/sources.test.tsx
frontend/src/features/research-runs/__tests__/research-runs.test.tsx
frontend/src/features/chunks/__tests__/chunk-inspector.test.tsx
```

覆盖：

- Parsed Chunks 渲染。
- table payload 渲染。
- visual/equation/code 降级渲染。
- type filter。
- flag filter。
- click chunk opens detail。
- Run Evidence Chunks 展示 task/claim/citation usage。

### 15.3 真实 UI 验收

步骤：

1. 启动后端和前端。
2. 打开 fixture workspace。
3. 打开 Source 页面。
4. 分别打开 DOCX、HTML、CSV、XLSX、PDF source。
5. 检查 Parsed Chunks。
6. 点击 chunk，检查 detail。
7. 如果有真实 run，打开 Research Run Detail。
8. 检查 Evidence Chunks。
9. 点击 claim/citation/evidence，确认能回到 chunk。

通过标准：

- 真实页面无白屏。
- chunk list 和 detail 来自真实 API。
- 表格不撑爆页面。
- 长文本不撑爆页面。
- 没有 chunk binding 的 citation 有明确降级说明。

## 16. 当前完成状态记录

截至本文档生成时，代码中已经出现或部分完成的方向包括：

- Source chunk list/detail read model。
- Run chunk list/detail read model。
- Source 页面 Parsed Chunks 展示。
- Research Run Detail 的 Evidence Chunks tab。
- Run chunk detail 中展示 usage、structured payload、location、focused graph。
- citation_keys 已从 report citation graph 合并进 run chunk usage。
- chunk graph focus API 已提供 `focus=chunk|claim|citation|task|document|source` 的局部关系边。
- Report citation resolver 已优先读取 `report_citation_graph_items`，并在 EvidenceDrawer 中展示 citation key、claim ids、chunk ids、document ids、source refs、trace status、resolution status/source。
- 如果 report citation 只有 source-level / evref 证据而没有 chunk binding，EvidenceDrawer 会明确显示 source-level 降级说明。
- Source / Run PDF page image API 已实现按需渲染和缓存：
  - `GET /api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/documents/{document_id}/pages/{page_num}/image`
  - `GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/documents/{document_id}/pages/{page_num}/image`
- Source / Run PDF page geometry API 已实现：
  - `GET /api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}/documents/{document_id}/pages/{page_num}`
  - `GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/documents/{document_id}/pages/{page_num}`
- Source Parsed Chunks 和 Run Evidence Chunks 已接入 PDF Page Preview；当 chunk positions 和 page geometry 存在时，前端会渲染 bbox overlay。
- QA message citations 已改为真实按钮，点击后打开 EvidenceDrawer 并解析 message citation。
- OpenAPI schema 对 chunk routes 和 chunk graph route 的覆盖。
- 后端和前端目标单测。
- 真实浏览器验收已覆盖：
  - Source Parsed Chunks：fixture PDF source 加载真实 PDF page image，4 个 bbox overlays 渲染。
  - Run Evidence Chunks：真实 completed run 加载 739 chunks，chunk detail 显示 PDF Page Preview、Usage、Focused Graph、Location。
  - Report citation drawer：真实 report citation 点击后显示 Citation Trace，并对 source-level citation 给出明确降级说明。
  - QA citation drawer：真实 QA citation `[1]` 点击后打开 EvidenceDrawer，显示 Chunk bound。

仍不能宣称完整完成的部分：

- 当前 overlay 只在 positions 坐标与 PDF page geometry 都存在时渲染；缺少 bbox 的 chunk 会稳定降级到 page preview + position metadata。
- 暂未提供 workspace chunk 在线编辑、手动 merge/split、全量知识图谱产品化，这些仍属于非目标。

## 17. 完成定义

完整 chunk 可视化改造完成必须同时满足：

1. Workspace source 能看 parsed chunks。
2. Run detail 能看 evidence chunks。
3. Chunk detail 能看完整 text、metadata、structured payload、neighbors。
4. Table / visual / equation / code 都有专门或明确降级 renderer。
5. Claim/citation/report/QA 能回到 chunk 或明确说明只有 source-level binding。
6. PDF 至少能 page-level 定位；有 bbox 时能 overlay。
7. 所有页面使用真实 API 和真实 evidence.db 验收。
8. 旧的弱 evidence/chunk preview 不再和新 inspector 并列制造概念重复。

## 18. 推荐下一步

截至当前实现记录，Phase 1 到 Phase 4 的核心链路已经打通：

```text
Source Parsed Chunks
Run Evidence Chunks
Report / QA Citation Trace Drawer
PDF Page Preview + bbox overlay
```

因此下一步不应继续堆新的概念，而应做生产化收敛：

1. 用更多真实上传文件补充小样本验收，重点覆盖 DOCX、HTML、CSV、XLSX、扫描 PDF、表格 PDF。
2. 清理旧 Evidence 预览入口，保证用户主路径只理解 `Parsed Chunks`、`Evidence Chunks`、`Citation Trace` 三个概念。
3. 对 PDF bbox 坐标做更多边界测试，包括旋转页、多栏页、无 bbox 页、OCR 页。
4. 给 chunk graph 增加节点数量保护和空状态说明，避免大 run 打开时前端过载。
5. 将真实验收用的 workspace/run/source/report/conversation 固化到 acceptance 文档，便于后续回归。

明确不建议马上做的事情：

- 不做在线 chunk 编辑、merge/split，避免破坏 run evidence 的可复现性。
- 不把局部 chunk graph 扩展成全量知识图谱产品。
- 不为了视觉效果引入复杂图形库；先保证真实证据链能被稳定查看。
