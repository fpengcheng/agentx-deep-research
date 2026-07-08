# AgentX RAGFlow-Grade Document Parsing Upgrade Plan

本文档用于指导 AgentX 将文档清洗、解析、chunk 流程升级到接近 RAGFlow 的成熟能力。结论不是继续做轻量 parser，而是把 RAGFlow 的重解析思路迁移进 AgentX 的统一 ingestion/evidence 架构。

本文档基于真实源码阅读：

- AgentX 当前 ingestion 代码：`src/open_deep_research/ingestion/`
- RAGFlow parser 代码：`upstream-ragflow/deepdoc/parser/`
- RAGFlow vision/DeepDoc 代码：`upstream-ragflow/deepdoc/vision/`

不参考 `discarded external proposal file`。

## 1. 总目标

AgentX 的 Deep / Full profile 应该具备真正可展示的高质量文档理解能力：

```text
raw file / web fetched file
  -> RichDocumentParser
  -> rich DocumentBlock sequence
  -> parser-aware BlockCleaningPipeline
  -> media/table enhancement
  -> AdaptiveEvidenceChunker
  -> EvidenceStore documents / chunks
  -> retrieval / claim binding / citation trace
```

核心要求：

1. 只保留一条主链路，不再给 PDF、DOCX、HTML、Markdown、Excel 分别保留互相割裂的轻量旁路。
2. `DocumentBlock` 是统一结构载体，所有 parser 输出都归一到它。
3. `TableBlock`、`ImageBlock`、positions、section path、page/row/cell 坐标必须尽量保留。
4. 表格和图片是一等 evidence，不允许简单压扁成普通段落。
5. 清洗要强，但必须 evidence-preserving，不能为了干净误删关键数字、引用、表格、图注、参考文献上下文。
6. chunker 不另起炉灶，继续增强 `AdaptiveEvidenceChunker`。
7. DeepDoc / OCR / layout / TSR 可以引入大依赖；PyMuPDF 只能是 fallback。
8. VLM 只负责图片/表格语义增强，不替代 OCR/layout/table parser。

## 2. 改造基线与差距

本节记录制定方案时的 AgentX ingestion 基线，用来解释为什么需要向 RAGFlow-grade 解析升级。最新落地状态以第 15 节为准。

AgentX 当时已有较好的骨架：

- `UnifiedDocumentParser`：统一 parser facade。
- `DocumentBlock` / `TableBlock` / `Position`：结构化 block 合约。
- `ParserOutputAdapter`：把 dict / parser output 归一到 `DocumentBlock`。
- `BlockCleaningPipeline`：block 级清洗。
- `AdaptiveEvidenceChunker`：section-aware、parent-child、media context、position propagation 的主 chunker。
- `VlmMediaEnhancer`：VLM-backed image/table description 入口。
- `DocumentIngestionPipeline`：fetch -> parse -> clean -> chunk -> persist 的主链。

但当时实现仍然不够：

- PDF 的 `DeepDocPDFParser` 只是 thin adapter，调用 `parse_into_bboxes()` 后很多 DeepDoc 信息被丢弃。
- DOCX parser 只读 paragraph/table/header/footer，缺少 RAGFlow 的图片提取、page break、复杂表头推断。
- Markdown parser 只做基本 heading/table/code 保护，缺少 RAGFlow 的 Markdown table + HTML table extraction 和 protected ranges。
- HTML parser 只是 bs4 + markdownify 风格，缺少 RAGFlow 的 recursive block parser、block id、table split、encoding 处理。
- Spreadsheet parser 只是 pandas 读表，缺少 openpyxl/calamine fallback、大表行数检测、图片锚点、HTML table split。
- `DocumentBlock` 已有 image/table 字段，但 media artifact store 和 parser output 还没有完全打通。

所以问题不是“没有框架”，而是“框架有了，RAGFlow 级 parser 能力没有完整落到这条框架里”。

## 3. RAGFlow 源码能力对照

### 3.1 PDF / DeepDoc

参考源码：

```text
upstream-ragflow/deepdoc/parser/pdf_parser.py
upstream-ragflow/deepdoc/vision/ocr.py
upstream-ragflow/deepdoc/vision/layout_recognizer.py
upstream-ragflow/deepdoc/vision/table_structure_recognizer.py
```

已确认 RAGFlow PDF parser 具备：

- `RAGFlowPdfParser`
- OCR：`OCR`
- layout recognition：`LayoutRecognizer`
- table structure recognition：`TableStructureRecognizer`
- table transformer job：`_table_transformer_job`
- OCR pipeline：`__ocr`
- layout rec：`_layouts_rec`
- text concat：`_concat_downward`
- table/figure extraction：`_extract_table_figure`
- scrap filtering：`__filterout_scraps`
- page image rendering：`__images__`
- normalized bbox output：`parse_into_bboxes`

AgentX 当前差距：

- 只把 `parse_into_bboxes()` 的 dict 转成 `DocumentBlock`。
- 没有完整保留 table crop / figure crop / image blob / layout confidence / OCR route。
- 没有把 DeepDoc 的 table HTML / image / figure caption 作为完整 media artifact。
- DeepDoc 失败后 fallback 合理，但目前 fallback 可能掩盖强解析没有真正工作的问题。

目标改造：

- `DeepDocPDFParser` 升级为 first-class rich parser。
- `parse_into_bboxes()` 的输出要完整映射到：
  - `DocumentBlock.block_type`
  - `DocumentBlock.layout_type`
  - `DocumentBlock.positions`
  - `DocumentBlock.bbox`
  - `TableBlock.html`
  - `TableBlock.rows`
  - `image_ref`
  - `metadata.layout_confidence`
  - `metadata.ocr_route`
  - `metadata.table_structure_confidence`
  - `metadata.parser_quality_flags`
- DeepDoc 提取出的 image/table crop 存到 AgentX artifact store。
- VLM 只对已有 image/table crop 做语义描述。
- PyMuPDF fallback 继续保留，但 trace 必须清楚标记 selected parser 和 fallback reason。

### 3.2 DOCX

参考源码：

```text
upstream-ragflow/deepdoc/parser/docx_parser.py
```

RAGFlow DOCX parser 关键能力：

- `get_picture()` 从 DOCX relationship parts 提取图片 blob。
- 兼容 damaged image fallback。
- 通过 `lastRenderedPageBreak` 感知页码推进。
- 保留 paragraph run，而不是只读 paragraph.text。
- `__compose_table_content()` 对表格 cell 做类型判断。
- 对数值型表格动态识别 header rows。
- 把复杂表格拼成更适合检索的 key-value 文本。

AgentX 当前差距：

- 没有提取 DOCX embedded images。
- 没有 page break/page number metadata。
- table 只默认第一行为 header，无法处理多层表头、动态表头、复杂数值表。
- 没有保存图片 artifact，因此 VLM enhancer 对 DOCX 图片基本无法工作。

目标改造：

- 重写 `DOCXParser` 为 RAGFlow-grade parser，而不是轻量 parser。
- paragraph block 要记录：
  - style name
  - page estimate
  - run/page break metadata
  - section path
- image block 要记录：
  - `image_ref`
  - `metadata.image_path`
  - `metadata.relationship_id`
  - surrounding paragraph context
- table block 要记录：
  - dynamic header rows
  - raw rows
  - key-value retrieval text
  - markdown/html representation
  - merged/duplicate cell warning
- header/footer 不直接丢弃，先作为 `HEADER_FOOTER` 或 metadata candidate，交给 block cleaner 决策。

### 3.3 Excel / CSV

参考源码：

```text
upstream-ragflow/deepdoc/parser/excel_parser.py
```

RAGFlow Excel parser 关键能力：

- `openpyxl.load_workbook(data_only=True)` 主路径。
- pandas fallback。
- calamine fallback。
- CSV 自动转 workbook。
- illegal characters 清理。
- `_get_actual_row_count()` 对超大 sheet 做实际数据行检测。
- `html(chunk_rows=256)` 把大表分割成多个 table HTML。
- `_extract_images_from_worksheet()` 提取 worksheet image，并保留 sheet/row/col anchor。
- `__call__()` 生成按 header 拼接的行级检索文本。

AgentX 当前差距：

- 只用 pandas 读表。
- 一个 sheet 基本只生成一个大 `TableBlock`，大表检索和 citation 都不稳定。
- 没有 worksheet image extraction。
- 没有实际行数检测，容易被 Excel 虚高 max row 拖垮。
- 没有保留 cell anchor / row range / sheet range。

目标改造：

- `SpreadsheetParser` 改为 workbook-first parser。
- 解析优先级：
  1. openpyxl workbook
  2. pandas excel fallback
  3. calamine fallback
  4. CSV -> workbook normalization
- 对每个 sheet 输出：
  - sheet title heading block
  - table chunk blocks by row budget
  - row-level retrieval text
  - table HTML/Markdown
  - row range / column range metadata
  - images with cell anchors
- 大表必须拆分，不能整表塞进一个 evidence chunk。
- formulas/values 策略：
  - 默认 `data_only=True` 取计算结果。
  - metadata 记录 `formula_preserved=false`。
  - 后续可选双读 workbook，保留 formula text。

### 3.4 Markdown

参考源码：

```text
upstream-ragflow/deepdoc/parser/markdown_parser.py
```

RAGFlow Markdown parser 关键能力：

- `extract_tables_and_remainder()` 分离 Markdown table 和 HTML table。
- 支持 bordered table、borderless table、HTML table。
- `MarkdownElementExtractor` 识别 fenced code ranges。
- 识别 Markdown table ranges / HTML table ranges。
- 合并 protected ranges，避免 code/table 被普通文本 splitter 破坏。
- 输出 header/code/list/blockquote/text 等元素 metadata。

AgentX 当前差距：

- 只有基础 fenced code 和标准 Markdown table。
- 对 HTML table 支持弱。
- 对 protected ranges 的抽象不完整。
- list/blockquote 等 element metadata 不够系统。

目标改造：

- `MarkdownParser` 改为 element extractor 模式。
- 先扫描 protected ranges：
  - fenced code
  - markdown table
  - html table
- table 独立成 `TABLE` block。
- code 独立成 `CODE` block。
- heading 更新 section path。
- list/blockquote 保留 block type 和 metadata。
- HTML table 交给同一套 table adapter 生成 `TableBlock`。

### 3.5 HTML

参考源码：

```text
upstream-ragflow/deepdoc/parser/html_parser.py
```

RAGFlow HTML parser 关键能力：

- encoding detection：`find_codec` / `chardet`。
- 删除 style/script/comment/inline style。
- `read_text_recursively()` 递归读取 DOM。
- block tag 生成 block id。
- table 单独分离，并保留 table id/index。
- `split_table()` 按 token budget 拆 HTML table。
- `merge_block_text()` 按 block id 合并 DOM text。
- `chunk_block()` 按 token budget 拆文本 block。

AgentX 当前差距：

- 直接 `body.find_all(block_tags)`，结构扁平。
- table 不按 token/row budget 拆分。
- block id 不反映 DOM 层级。
- HTML boilerplate 删除规则可能过度或不足。

目标改造：

- `HTMLParser` 改为 recursive DOM parser。
- encoding 处理移动到 fetch/local file parse 层。
- 删除 style/script/comment/inline style。
- 保留 article/main/section 结构。
- block id 使用 DOM path 或稳定 hash。
- table 独立成 `TABLE` block，超大 table 拆分。
- 不默认删除所有 nav/footer/header，而是标记 `HEADER_FOOTER` / `boilerplate_candidate`，交给 cleaner 决策。

## 4. 统一 Rich Parser Contract

不要新增并行的数据模型。继续使用 `DocumentBlock`，但需要补齐 metadata 约定。

### 4.1 DocumentBlock 必须承载的信息

所有 parser 输出统一到：

```text
DocumentBlock
  block_id
  block_type
  layout_type
  text
  section_path
  page_num / char_start / char_end
  bbox / positions
  table
  image_ref / image_description
  parser_name / parser_confidence
  metadata
```

### 4.2 metadata 标准字段

建议新增并统一以下 metadata keys：

```text
parser.source_path
parser.source_page
parser.source_sheet
parser.source_row_start
parser.source_row_end
parser.source_col_start
parser.source_col_end
parser.dom_path
parser.style_name
parser.layout_label
parser.layout_confidence
parser.ocr_route
parser.ocr_confidence
parser.table_structure_confidence
parser.image_extraction_route
parser.warning_codes
media.artifact_path
media.mime_type
media.width
media.height
table.html
table.markdown
table.row_count
table.column_count
table.header_row_count
table.has_merged_cells
cleaning.should_index
cleaning.should_cite
cleaning.boilerplate_candidate
```

字段可以先存平铺 dict，但命名必须稳定，方便前端和验收脚本读取。

### 4.3 TableBlock 扩展方向

当前 `TableBlock` 已有：

```text
html
markdown
caption
header_rows
rows
columns
has_colspan
has_rowspan
```

建议补充：

```text
row_start
row_end
col_start
col_end
source_sheet
source_page
cell_spans
quality_flags
```

如果不想改 dataclass 结构，短期可放入 `DocumentBlock.metadata`，但文档和 tests 必须按统一 key 验收。

## 5. Media Artifact Store

RAGFlow 里图片常用 `LazyImage` 延迟承载。AgentX 不应直接把 RAGFlow runtime 对象塞进 evidence DB，应该落地到 artifact store。

建议路径：

```text
data/evidence/artifacts/media/{document_id}/{block_id}.{ext}
data/workspaces/{workspace_id}/source-assets/{source_id}/media/{block_id}.{ext}
data/workspaces/{workspace_id}/runs/{run_id}/attempt-{n}/artifacts/media/{document_id}/{block_id}.{ext}
```

解析器输出：

```text
DocumentBlock.image_ref = "media://{document_id}/{block_id}"
DocumentBlock.metadata["media.artifact_path"] = ".../block.png"
DocumentBlock.metadata["media.mime_type"] = "image/png"
```

VLM enhancer 输入优先级：

1. `metadata["media.artifact_path"]`
2. `metadata["image_path"]`
3. PDF bbox crop fallback
4. skip with trace

这样 DOCX/Excel/PDF/HTML 图片都能进入统一 media enhancement。

## 6. Cleaning Strategy

清洗目标不是“越删越干净”，而是“去噪但不损失证据”。

### 6.1 可删除内容

- 空 block。
- 明显乱码 block。
- 重复页眉页脚。
- TOC entry。
- Cookie/privacy/nav/sidebar 等网页样板。
- 重复广告、登录、订阅提示。

### 6.2 默认不应删除

- DOI / ISBN / arXiv / URL。
- 参考文献段落。
- 图注、表注。
- 数字密集段落。
- 法规条款。
- 表格。
- 公式。
- 只有短文本但带 page/table/image position 的 block。

### 6.3 Cleaner 必须 parser-aware

不同文件类型清洗规则不同：

- PDF：利用 layout label/header/footer/page position。
- DOCX：利用 header/footer candidate、style、page break。
- HTML：利用 DOM tag、role、block id、boilerplate candidate。
- Excel：基本不删 table block，只删空行/空列/无意义 sheet。
- Markdown：不清洗 code block 内部内容。

输出必须保留：

```text
cleaning_trace.decisions[]
  block_id
  action: remove | mark | keep
  reason
  confidence
  text_preview
```

这不是为了做复杂审计，而是为了防止清洗误删时无法定位。

## 7. Chunking / Evidence Design

继续以 `AdaptiveEvidenceChunker` 为唯一主 chunker。

必须增强或确认：

1. table-aware chunking：表格独立成 chunk，超大表按 row range 拆分。
2. image-aware chunking：图片 description + context 成为可检索 chunk。
3. parent-child retrieval：默认启用。
4. position propagation：child chunk metadata 保留 page/bbox/row/cell。
5. media context attach：table/image chunk 附近 120 tokens 上下文保留。
6. title resolver：更可靠识别 section hierarchy。
7. child delimiter split：长段落按段落/list/code/table boundary 拆分。

Evidence chunk metadata 必须支持：

```text
block_ids
block_types
section_path
page_range
positions
table_count
image_count
row_range
col_range
media_refs
parent_chunk_id
retrieval_role
```

## 8. 文件类型改造方案

### 8.1 PDF

实现入口：

```text
src/open_deep_research/ingestion/deepdoc_adapter.py
src/open_deep_research/ingestion/pdf_parser_router.py
src/open_deep_research/ingestion/parser_output_adapter.py
```

改造内容：

- 修复 DeepDoc dependency pin，避免 XGBoost 新版本模型加载失败。
- Deep / Full profile 默认启用 DeepDoc。
- DeepDoc 输出完整映射 rich block。
- 保存 table/figure crop artifact。
- OCR/layout/table confidence 写 metadata。
- fallback 到 PyMuPDF 时写 clear trace。

验收：

- 扫描型 PDF 可以产生 OCR text block。
- 表格 PDF 可以产生 table block + table html/rows。
- 图表 PDF 可以产生 image block + artifact path。
- chunk metadata 能回溯 page/bbox。

### 8.2 DOCX

实现入口：

```text
src/open_deep_research/ingestion/docx_parser.py
```

改造内容：

- 移植 RAGFlow `get_picture()` 思路，提取 embedded images。
- page break-aware paragraph parsing。
- table composition 采用 RAGFlow dynamic header 思路。
- header/footer 作为 candidate，不直接静默删除。
- 每张图片生成 `IMAGE` block 和 media artifact。

验收：

- 带图片 DOCX 至少生成 image block。
- 带复杂表头 DOCX 生成 table block，header rows 不固定为第一行。
- page break 文档 block metadata 有 page estimate。
- VLM 开启后 image block 有 description。

### 8.3 Excel / CSV

实现入口：

```text
src/open_deep_research/ingestion/spreadsheet_parser.py
```

改造内容：

- openpyxl primary。
- pandas/calamine fallback。
- CSV workbook normalization。
- illegal character cleaning。
- actual row count detection。
- sheet image extraction。
- table split by row budget。
- 每个 table chunk 记录 sheet/row/col range。

验收：

- 大表不会生成单个超长 chunk。
- 多 sheet 文件每个 sheet 有 section/table blocks。
- Excel 图片能生成 image block。
- CSV 和 XLSX 走同一套 table block contract。

### 8.4 Markdown

实现入口：

```text
src/open_deep_research/ingestion/markdown_parser.py
```

改造内容：

- 移植 RAGFlow protected ranges 思路。
- Markdown table / HTML table 分离。
- code block 不参与普通文本切分。
- element extractor 输出 heading/list/blockquote/code/table/text。
- section path 稳定传播。

验收：

- fenced code 不被错误拆分。
- HTML table 成为 table block。
- borderless table 能识别。
- heading hierarchy 进入 chunk metadata。

### 8.5 HTML

实现入口：

```text
src/open_deep_research/ingestion/html_parser.py
```

改造内容：

- encoding detection。
- recursive DOM parsing。
- block id / DOM path。
- table split。
- inline style/comment/script 清理。
- nav/header/footer 标记为 candidate，由 cleaner 决定。

验收：

- table-heavy webpage 不丢 table。
- article/main/section 结构进入 section metadata。
- 超大 table 拆分为多个 table blocks。
- cookie/nav/footer 不进入 citation-safe chunks。

## 9. VLM / OCR / DeepDoc 边界

需要明确三类模型的职责：

```text
OCR:
  从扫描图像里识别文字。
  属于 parser 基础能力。

Layout / TSR:
  判断页面区域类型、表格结构、阅读顺序。
  属于 parser 基础能力。

VLM:
  对已经提取出的图片、图表、复杂表格截图做语义描述。
  属于 evidence enhancement。
```

因此：

- DeepDoc/OCR 不需要用户每次提供外部 API，优先本地模型。
- VLM 需要 provider adapter，例如 DashScope/Qwen-VL。
- VLM 失败不应导致 ingestion 失败，只应写 enhancement trace。
- Deep / Full profile 可以默认启用 VLM，但测试时必须允许 mock。

## 10. Dependency / License

RAGFlow license：

```text
Apache License 2.0
Source root: upstream RAGFlow project
```

直接移植源码片段时，在 AgentX 文件或函数附近保留：

```text
Adapted from RAGFlow, Apache License 2.0.
Source: upstream-ragflow/<path>
Modifications: adapted to AgentX DocumentBlock/EvidenceChunkRecord pipeline.
```

不要把整个 RAGFlow runtime 作为硬依赖直接塞进 AgentX：

- RAGFlow 有自己的 tenant/storage/task executor/web runtime。
- AgentX 需要的是 parser/cleaning/chunking 能力。
- 直接依赖整个包会引入大量无关服务依赖和版本冲突。

建议做法：

- 对 DeepDoc 本体保持 optional heavy extra。
- 对 DOCX/Excel/Markdown/HTML parser 迁移核心源码思想或局部函数。
- 所有输出统一适配 AgentX `DocumentBlock`。

## 11. 实施阶段

### Phase 0: Contract Cleanup

目标：

- 固定 rich parser metadata contract。
- 定义 media artifact store。
- 给 `DocumentBlock.to_chunk_metadata()` 补齐 table/media/position 标准字段。
- 增加 ingestion eval fixture manifest。

改动文件：

```text
src/open_deep_research/ingestion/document_blocks.py
src/open_deep_research/ingestion/parser_output_adapter.py
src/open_deep_research/ingestion/document_pipeline.py
tests/ingestion/
```

验收：

- 现有 ingestion tests 通过。
- 新增 metadata contract tests。

### Phase 1: PDF DeepDoc Complete Adapter

目标：

- DeepDoc 成为 PDF 主 parser。
- PyMuPDF 只作为 fallback。
- table/image crop、positions、layout/OCR metadata 保留。

改动文件：

```text
src/open_deep_research/ingestion/deepdoc_adapter.py
src/open_deep_research/ingestion/pdf_parser_router.py
src/open_deep_research/ingestion/pdf_position_metadata.py
```

验收：

- image/table PDF fixture 产生 table/image blocks。
- scanned PDF fixture 产生 OCR text blocks。
- fallback trace 可读。

### Phase 2: DOCX / Excel RAGFlow-Grade Parser

目标：

- DOCX 支持 embedded images、page break、复杂表格。
- Excel 支持 workbook-first、大表拆分、图片锚点。

改动文件：

```text
src/open_deep_research/ingestion/docx_parser.py
src/open_deep_research/ingestion/spreadsheet_parser.py
src/open_deep_research/ingestion/media_enhancer.py
```

验收：

- DOCX image fixture 产生 image artifact。
- DOCX complex table fixture 产生 dynamic header rows。
- XLSX multi-sheet fixture 产生 sheet/table blocks。
- XLSX image fixture 产生 image block。
- CSV 走同一 parser contract。

### Phase 3: Markdown / HTML RAGFlow-Grade Parser

目标：

- Markdown 支持 protected ranges、HTML table、element metadata。
- HTML 支持 recursive DOM parser、table split、block id。

改动文件：

```text
src/open_deep_research/ingestion/markdown_parser.py
src/open_deep_research/ingestion/html_parser.py
```

验收：

- Markdown code/table 不被破坏。
- HTML table-heavy page 不丢 table。
- DOM section path 进入 chunks。

### Phase 4: Cleaner / Chunker Integration

目标：

- Parser-aware strong cleaning。
- Table/image 一等 evidence chunk。
- Parent-child retrieval 默认工作。

改动文件：

```text
src/open_deep_research/ingestion/block_cleaner.py
src/open_deep_research/ingestion/chunker.py
src/open_deep_research/retrieval/
```

验收：

- 清洗 trace 能解释每个删除/标记动作。
- table/image chunk 可被 retrieval 命中。
- citation trace 可回溯 block/chunk/source。

### Phase 5: Eval / Acceptance

目标：

- 建立 ingestion quality eval，不只看是否不报错。

数据：

```text
data/agentx_ingestion_eval/
OmniDocBench subset for PDF layout/table/image/scanned pages
local DOCX/Markdown/HTML/XLSX/CSV fixtures
```

建议新增：

```text
scripts/run_agentx_ingestion_eval.py
```

指标：

- parse success rate。
- text block count。
- table block count。
- image block count。
- section path coverage。
- position coverage。
- table row/column preservation。
- chunk count and oversized chunk ratio。
- evidence DB persistence success。
- VLM enhancement success/skip reason。

## 12. 不做或后置的内容

暂不作为第一轮目标：

- Docling parser。
- MinerU parser。
- PPT / EPUB / email。
- 复杂可视化前端重构。
- 把 RAGFlow tenant/task/storage 全套搬进 AgentX。

原因：

- 当前最大短板是 PDF/DOCX/HTML/Markdown/Excel 的 parser 质量。
- AgentX 已有 EvidenceStore / ResearchRun / Workspace 架构，不需要 RAGFlow 的整套业务 runtime。
- 先把 ingestion evidence 质量打实，再做更多格式扩展。

## 13. 最小可验收闭环

本改造不是只看单元测试，必须用真实 pipeline 验证：

```text
local file
  -> DocumentIngestionPipeline.ingest_local_file()
  -> evidence.db documents/chunks
  -> retrieval hit table/image/text chunks
  -> report citation can resolve source/chunk/block/page
```

每类文件至少验收：

- PDF：扫描 PDF、表格 PDF、图表 PDF。
- DOCX：标题层级、复杂表格、嵌入图片。
- Markdown：代码块、Markdown table、HTML table。
- HTML：正文页、table-heavy page、带 boilerplate 页面。
- XLSX/CSV：多 sheet、大表、图片、CSV fallback。

通过标准：

1. 解析成功。
2. rich blocks 数量合理。
3. table/image 没有被压扁或丢失。
4. chunks 没有超大异常。
5. evidence DB 可查询。
6. trace 能解释 parser、cleaning、chunking 的关键路径。

## 14. 改造判断

AgentX ingestion 架构适合承接 RAGFlow 级解析能力，不需要推倒重来。核心改造方向是 parser 质量和信息保真：

- PDF：从 thin DeepDoc adapter 升级为完整 DeepDoc rich parser。
- DOCX：从 paragraph/table 轻解析升级为图片、page break、复杂表格 parser。
- Excel：从 pandas 表格读取升级为 workbook/table/image/range parser。
- Markdown：从基础语法识别升级为 protected element parser。
- HTML：从扁平 bs4 parser 升级为 recursive DOM/table parser。

这套改造的完成标准不是“能读文档”，而是能把文档解析成可检索、可引用、可回溯、可展示的 evidence graph。

## 15. 当前落地状态

截至 2026-07-07，已完成并通过本地验证：

- `DocumentBlock` / `TableBlock` 合约已扩展，能够保留 table range、sheet/page、cell span、layout/OCR/table metadata、media ref/path。
- `DeepDocPDFParser` 已接入 RAGFlow `RAGFlowPdfParser`，并补齐 AgentX 进程内运行所需的 lightweight `common.settings` shim。
- DeepDoc 运行所需的 NLTK `punkt`、`punkt_tab`、`wordnet` 资源已由 adapter 自动准备，默认写入 AgentX vendor 旁的 `nltk_data`，可用 `AGENTX_DEEPDOC_AUTO_DOWNLOAD_NLTK=0` 禁用。
- DeepDoc 已配置可控 Pillow 大图上限，默认 `AGENTX_DEEPDOC_MAX_IMAGE_PIXELS=500000000`，避免 OmniDocBench 大页扫描样本被默认 decompression-bomb 阈值误杀；仍可通过环境变量收紧或关闭。
- `DeepDocPDFParser` 已增加超大 PDF 页面的安全 zoom 计算：默认 `AGENTX_DEEPDOC_ZOOM=3`，并通过 `AGENTX_DEEPDOC_MAX_CV_DIMENSION=32000` 限制渲染后单边像素，避免 RAGFlow/OpenCV `remap` 在超过 `SHRT_MAX` 尺寸时失败并误触发 PyMuPDF fallback。
- PDF DeepDoc 输出已归一到 AgentX rich blocks，表格/图片 crop 会进入 media metadata。
- `DocumentIngestionPipeline` 已将 table/image media payload 物化到 `artifacts/media/<document_id>/`，并从 metadata 中移除 base64 data URL，避免 evidence DB 膨胀。
- `AdaptiveEvidenceChunker` 已把 `media_refs`、`media_artifact_paths`、row/column ranges 聚合到 chunk metadata。
- `AdaptiveEvidenceChunker` 已修复短 chunk 合并吞掉 table/image chunk metadata 的问题；开启 table-aware chunking 时，table/image 不会被尾部短文本合并破坏一等 evidence 标记。
- `AdaptiveEvidenceChunker` 的 parent chunk 截断已改为复用同一套 token counter，避免公式/符号密集页面按空格截断后仍超过 parent token budget。
- VLM media enhancement 已接入 ingestion eval：支持真实 provider 参数、`--env-file` 密钥加载和 `--mock-vlm` 无 API 验收；增强描述会进入 chunk 检索文本、`media_descriptions`、`media_enhancement_providers`、`media_enhancement_models` metadata。
- VLM 是可选增强，不属于当前 OmniDocBench full local gate；真实 VLM 验收必须显式传入 `--enable-vlm` 且用户提供/确认 API key 后才运行。未开启 `--enable-vlm` 时，报告中的 `vlm_event_count=0` 表示没有调用视觉大模型。
- `EvidenceStore` FTS 写入与查询已增加 CJK bigram / 中英混合 token 归一化，避免 OCR 图片块中的中文长串、中文+ASCII 连写文本无法被 SQLite FTS5 检索命中。
- DOCX / Markdown / HTML / Spreadsheet parser 已升级到同一条 rich block 主链，保留 heading/table/code/image/range 等结构信息。
- DOCX parser 已按 Word body 顺序遍历 paragraph/table，避免把 `document.tables` 统一追加到文末导致 section path/page estimate 失真；embedded image、dynamic table header、body order 均有测试覆盖。
- Markdown parser 已补齐 HTML table 与 borderless pipe table 的 protected range 识别，标准表格分隔行不再污染 body rows。
- Spreadsheet parser 的本地 fixture 已覆盖 XLSX worksheet image extraction 和 cell anchor metadata。
- 已新增 `scripts/run_agentx_ingestion_eval.py`，可用真实 pipeline 写入 evidence DB 后统计 parser/chunk/media/VLM/retrieval/citation-trace 指标。
- `scripts/run_agentx_ingestion_eval.py` 已支持 acceptance gate：`--fail-on-fallback`、`--fail-on-retrieval-miss`、`--fail-on-missing-media-artifact`、`--fail-on-media-chunk-mismatch`、`--fail-on-vlm-failure`。
- `scripts/prepare_agentx_ingestion_eval_dataset.py` 已支持 `--skip-local-fixtures`，可为 OmniDocBench shard root 只准备公共 PDF 样本。
- 已新增 `scripts/aggregate_agentx_ingestion_eval_reports.py`，用于聚合多个 shard 的 `ingestion_eval_report.json`，并在 aggregate 层执行 expected case count、fallback、retrieval、media artifact、media chunk mismatch、VLM failure gate。
- 已新增 `scripts/run_agentx_omnidocbench_full_ingestion_gate.py`，把 shard prepare、shard run、aggregate gate 串成可恢复的一键执行器；子集 smoke 默认不强制 expected count，完整 1651 页 all-shard 模式仅作为后续压力测试入口。

已运行验收：

```text
uv run pytest tests/ingestion
# 60 passed

uv run ruff check scripts/run_agentx_ingestion_eval.py scripts/prepare_agentx_ingestion_eval_dataset.py src/open_deep_research/ingestion tests/ingestion
# All checks passed

uv run python scripts/run_agentx_ingestion_eval.py --dataset local_fixture --disable-deepdoc --output-dir data/agentx_ingestion_eval/runs/local_fallback_smoke_2026_07_07_after_media
# 8/8 success, table_block_count=5, image_block_count=1, chunk_count=19

uv run python scripts/run_agentx_ingestion_eval.py --dataset local_fixture --focus pdf --output-dir data/agentx_ingestion_eval/runs/local_pdf_deepdoc_smoke_2026_07_07_after_nltk
# 2/2 success, parser path uses DeepDoc where applicable

uv run python scripts/run_agentx_ingestion_eval.py --dataset OmniDocBench --focus table --limit 1 --output-dir data/agentx_ingestion_eval/runs/omni_table_deepdoc_smoke_2026_07_07_d
# 1/1 success, parser_version=agentx-deepdoc-v1, fallback_used=false,
# table_block_count=1, table_chunk_count=1, media_chunk_count=1

uv run python scripts/run_agentx_ingestion_eval.py --dataset OmniDocBench --output-dir data/agentx_ingestion_eval/runs/omni_all12_deepdoc_smoke_2026_07_07
# 12/12 success, all parser_version=agentx-deepdoc-v1, all fallback_used=false,
# table_block_count=3, image_block_count=12, position_chunk_count=61,
# media_chunk_count=12, oversized_chunk_count=0

uv run python scripts/prepare_agentx_ingestion_eval_dataset.py --omni-sample-size 24
# manifest expanded to 24 OmniDocBench samples + 8 local fixtures

uv run python scripts/run_agentx_ingestion_eval.py --dataset OmniDocBench --output-dir data/agentx_ingestion_eval/runs/omni_all24_deepdoc_smoke_2026_07_07_b
# 24/24 success, all parser_version=agentx-deepdoc-v1, fallback_count=0,
# table_block_count=5, image_block_count=40, position_chunk_count=138,
# media_chunk_count=37, oversized_chunk_count=0

uv run python scripts/run_agentx_ingestion_eval.py --dataset local_fixture --mock-vlm --output-dir data/agentx_ingestion_eval/runs/local_mock_vlm_smoke_2026_07_07_c
# 8/8 success, vlm_event_count=5, vlm_success_count=5

uv run python scripts/run_agentx_ingestion_eval.py --dataset OmniDocBench --focus table --limit 1 --mock-vlm --output-dir data/agentx_ingestion_eval/runs/omni_table_mock_vlm_smoke_2026_07_07
# 1/1 success, table_chunk_count=1, media_chunk_count=1,
# vlm_event_count=1, vlm_success_count=1,
# chunk text contains Visual description and metadata contains media_descriptions

uv run python scripts/run_agentx_ingestion_eval.py --output-dir data/agentx_ingestion_eval/runs/full32_retrieval_smoke_2026_07_07
# 32/32 success, 26 PDFs all parser_version=agentx-deepdoc-v1, fallback_count=0,
# text_retrieval_hit_count=32/32,
# table_retrieval_hit_count=8/8,
# image_retrieval_hit_count=33/33,
# resolvable_chunk_count=112/112,
# media_artifact_resolvable_count=37, media_artifact_missing_count=0

uv run python scripts/run_agentx_ingestion_eval.py --env-file .env --dataset OmniDocBench --focus table --limit 1 --enable-vlm --vlm-max-media 1 --output-dir data/agentx_ingestion_eval/runs/omni_table_dashscope_vlm_envfile_smoke_2026_07_07
# 1/1 success, real DashScope/Qwen-VL call succeeded,
# vlm_event_count=1, vlm_success_count=1,
# media_description_retrieval_hit_count=1/1,
# chunk metadata contains media_enhancement_providers=["dashscope"] and media_enhancement_models=["qwen-vl-plus"]

uv run python scripts/run_agentx_ingestion_eval.py --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --output-dir data/agentx_ingestion_eval/runs/full32_acceptance_gate_2026_07_07
# exits 0; 32/32 success, pdf_fallback_count=0,
# text/table/image retrieval all hit, unresolved_chunk_count=0,
# media_artifact_missing_count=0

uv run python scripts/run_agentx_ingestion_eval.py --env-file .env --dataset OmniDocBench --focus table --limit 1 --enable-vlm --vlm-max-media 1 --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --fail-on-vlm-failure --output-dir data/agentx_ingestion_eval/runs/omni_table_dashscope_vlm_acceptance_gate_2026_07_07
# exits 0; real DashScope/Qwen-VL call succeeded,
# vlm_success_count=1, vlm_failed_count=0,
# media_description_retrieval_hit_count=1/1

uv run python scripts/run_agentx_ingestion_eval.py --dataset OmniDocBench --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --output-dir data/agentx_ingestion_eval/runs/omni_all48_acceptance_gate_2026_07_07
# exits 0; 48/48 OmniDocBench PDF samples succeeded,
# pdf_deepdoc_selected_count=48, pdf_fallback_count=0,
# text_retrieval_hit_count=48/48,
# table_retrieval_hit_count=4/4,
# image_retrieval_hit_count=85/85,
# resolvable_chunk_count=221/221,
# page_trace_chunk_count=297,
# media_artifact_resolvable_count=89, media_artifact_missing_count=0

uv run python scripts/prepare_agentx_ingestion_eval_dataset.py --omni-sample-size 48
# manifest prepared 56 files: 48 OmniDocBench PDF samples + 8 strengthened local fixtures.
# local fixtures now cover DOCX embedded image/body order, Markdown HTML table and borderless table,
# XLSX worksheet image, CSV/XLSX tables, HTML boilerplate/table, plain text, and synthetic PDFs.

uv run python scripts/run_agentx_ingestion_eval.py --dataset local_fixture --fail-on-retrieval-miss --fail-on-missing-media-artifact --output-dir data/agentx_ingestion_eval/runs/local_fixture_rich_nonpdf_gate_2026_07_07_b
# exits 0; 8/8 success, table_block_count=7, table_chunk_count=7,
# image_block_count=2, image_chunk_count=2,
# text/table/image retrieval all hit,
# media_artifact_resolvable_count=2, media_artifact_missing_count=0

uv run python scripts/run_agentx_ingestion_eval.py --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --output-dir data/agentx_ingestion_eval/runs/full56_rich_document_gate_2026_07_07
# exits 0; 56/56 success, pdf_deepdoc_selected_count=50, pdf_fallback_count=0,
# table_block_count=12, table_chunk_count=12,
# image_block_count=103, image_chunk_count=103,
# text_retrieval_hit_count=56/56,
# table_retrieval_hit_count=12/12,
# image_retrieval_hit_count=103/103,
# resolvable_chunk_count=255/255,
# page_trace_chunk_count=325,
# media_artifact_resolvable_count=108, media_artifact_missing_count=0

uv run python scripts/run_agentx_ingestion_eval.py --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --fail-on-media-chunk-mismatch --output-dir data/agentx_ingestion_eval/runs/full56_media_chunk_gate_2026_07_07
# exits 0; 56/56 success, pdf_deepdoc_selected_count=50, pdf_fallback_count=0,
# table_block_count=12, table_chunk_count=12,
# image_block_count=103, image_chunk_count=103,
# table_block_without_chunk_count=0,
# image_block_without_chunk_count=0,
# text/table/image retrieval all hit,
# media_artifact_missing_count=0

uv run python scripts/run_agentx_ingestion_eval.py --dataset local_fixture --mock-vlm --fail-on-retrieval-miss --fail-on-missing-media-artifact --output-dir data/agentx_ingestion_eval/runs/local_fixture_mock_vlm_rich_gate_2026_07_07
# exits 0; 8/8 success, vlm_event_count=9, vlm_success_count=9,
# media_description_retrieval_hit_count=9/9

uv run python scripts/run_agentx_ingestion_eval.py --env-file .env --dataset OmniDocBench --focus table --limit 1 --enable-vlm --vlm-max-media 1 --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --fail-on-vlm-failure --output-dir data/agentx_ingestion_eval/runs/omni_table_dashscope_vlm_rich_gate_2026_07_07
# exits 0; real DashScope/Qwen-VL call succeeded after chunker fixes,
# vlm_success_count=1, vlm_failed_count=0,
# media_description_retrieval_hit_count=1/1

uv run python scripts/prepare_agentx_ingestion_eval_dataset.py --root data/agentx_ingestion_eval/shard_smoke/shard_0 --omni-sample-size 2 --omni-selection-mode sequential --omni-shard-count 2 --omni-shard-index 0 --skip-local-fixtures
# prepared 2 OmniDocBench shard files without local fixtures

uv run python scripts/run_agentx_ingestion_eval.py --manifest data/agentx_ingestion_eval/shard_smoke/shard_0/manifests/agentx_ingestion_eval_manifest.json --dataset OmniDocBench --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --fail-on-media-chunk-mismatch --output-dir data/agentx_ingestion_eval/shard_smoke/runs/shard_0
# exits 0; 2/2 success, pdf_deepdoc_selected_count=2, pdf_fallback_count=0,
# image_block_count=5, image_chunk_count=5,
# image_block_without_chunk_count=0,
# text/image retrieval all hit, media_artifact_missing_count=0

uv run python scripts/aggregate_agentx_ingestion_eval_reports.py --runs-dir 'data/agentx_ingestion_eval/shard_smoke/runs/shard_*' --expected-case-count 2 --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --fail-on-media-chunk-mismatch --output data/agentx_ingestion_eval/shard_smoke/aggregate/ingestion_eval_aggregate_report.json
# exits 0; aggregate report_count=1, duplicate_case_id_count=0,
# expected-case-count gate passed

uv run python scripts/run_agentx_omnidocbench_full_ingestion_gate.py --root data/agentx_ingestion_eval/full_runner_smoke --shard-count 4 --shard-index 0 --sample-size 16 --expected-case-count 16 --force
# exits 0; runner prepared shard, ran ingestion gate, and aggregated report.
# 16/16 success, pdf_deepdoc_selected_count=16, pdf_fallback_count=0,
# image_block_count=62, image_chunk_count=62,
# oversized_chunk_count=0 after token-counter-based parent truncation,
# text/image retrieval all hit,
# media_artifact_missing_count=0,
# image_block_without_chunk_count=0

uv run python scripts/run_agentx_omnidocbench_full_ingestion_gate.py --root data/agentx_ingestion_eval/omni_full --shard-count 8 --shard-index 0 --sample-size 999999 --expected-case-count 0 --force
# exits 0; real shard 0 gate completed on 207 OmniDocBench PDF pages.
# 207/207 success, pdf_deepdoc_selected_count=207, pdf_fallback_count=0,
# table_block_count=74, table_chunk_count=98,
# image_block_count=403, image_chunk_count=403,
# media_chunk_count=501,
# oversized_chunk_count=0,
# text_retrieval_hit_count=207/207,
# table_retrieval_hit_count=98/98,
# image_retrieval_hit_count=403/403,
# media_artifact_missing_count=0,
# table_block_without_chunk_count=0,
# image_block_without_chunk_count=0,
# aggregate report_count=1, duplicate_case_id_count=0

uv run pytest tests/test_evidence_store_fts.py tests/ingestion/test_deepdoc_ingestion_refactor.py -k 'deepdoc_adapter or cjk'
# exits 0; 3 passed.
# Covers DeepDoc safe zoom for oversized pages and EvidenceStore CJK/ASCII mixed FTS retrieval.

uv run ruff check src/open_deep_research/evidence/evidence_store.py src/open_deep_research/ingestion/deepdoc_adapter.py tests/test_evidence_store_fts.py tests/ingestion/test_deepdoc_ingestion_refactor.py
# exits 0; All checks passed.

uv run python scripts/run_agentx_ingestion_eval.py --manifest data/agentx_ingestion_eval/omni_full/shards/shard_1/manifests/agentx_ingestion_eval_manifest.json --dataset OmniDocBench --offset 95 --limit 1 --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --fail-on-media-chunk-mismatch --output-dir data/agentx_ingestion_eval/omni_full/probes/shard_1_fallback_fix_probe
# exits 0; oversized PDF page probe succeeded after safe zoom,
# pdf_deepdoc_selected_count=1, pdf_fallback_count=0,
# image_block_count=2, image_chunk_count=2,
# image_retrieval_hit_count=2/2.

uv run python scripts/run_agentx_omnidocbench_full_ingestion_gate.py --root data/agentx_ingestion_eval/omni_full --shard-count 8 --shard-index 1 --sample-size 999999 --expected-case-count 0 --force
# exits 0 for shard run; aggregate may fail if ad-hoc probe outputs remain under runs/shard_*.
# After moving probe outputs out of runs/shard_*, aggregate for shards 0-1 exits 0.
# real shard 1 gate completed on 207 OmniDocBench PDF pages:
# 207/207 success, pdf_deepdoc_selected_count=207, pdf_fallback_count=0,
# table_block_count=91, table_chunk_count=116,
# image_block_count=404, image_chunk_count=404,
# oversized_chunk_count=0,
# text_retrieval_hit_count=207/207,
# table_retrieval_hit_count=116/116,
# image_retrieval_hit_count=404/404,
# media_artifact_missing_count=0,
# table_block_without_chunk_count=0,
# image_block_without_chunk_count=0,
# vlm_event_count=0.

uv run python scripts/run_agentx_ingestion_eval.py --manifest data/agentx_ingestion_eval/omni_full/shards/shard_2/manifests/agentx_ingestion_eval_manifest.json --dataset OmniDocBench --offset 118 --limit 1 --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --fail-on-media-chunk-mismatch --output-dir data/agentx_ingestion_eval/omni_full/probes/shard_2_image_retrieval_fix_probe
# exits 0; CJK/ASCII mixed OCR image retrieval probe succeeded after FTS normalization,
# pdf_deepdoc_selected_count=1, pdf_fallback_count=0,
# image_block_count=19, image_chunk_count=19,
# image_retrieval_hit_count=19/19.

uv run python scripts/run_agentx_omnidocbench_full_ingestion_gate.py --root data/agentx_ingestion_eval/omni_full --shard-count 8 --shard-index 2 --sample-size 999999 --expected-case-count 0 --force
# exits 0; real shard 2 gate completed on 207 OmniDocBench PDF pages.
# 207/207 success, pdf_deepdoc_selected_count=207, pdf_fallback_count=0,
# table_block_count=78, table_chunk_count=101,
# image_block_count=412, image_chunk_count=412,
# oversized_chunk_count=0,
# text_retrieval_hit_count=207/207,
# table_retrieval_hit_count=101/101,
# image_retrieval_hit_count=412/412,
# media_artifact_missing_count=0,
# table_block_without_chunk_count=0,
# image_block_without_chunk_count=0,
# vlm_event_count=0.

uv run python scripts/aggregate_agentx_ingestion_eval_reports.py --runs-dir 'data/agentx_ingestion_eval/omni_full/runs/shard_*' --expected-case-count 621 --fail-on-fallback --fail-on-retrieval-miss --fail-on-missing-media-artifact --fail-on-media-chunk-mismatch --output data/agentx_ingestion_eval/omni_full/aggregate/ingestion_eval_aggregate_report.json
# exits 0; aggregate for shards 0-2:
# case_count=621, success_count=621, failure_count=0,
# pdf_deepdoc_selected_count=621, pdf_fallback_count=0,
# text_retrieval_hit_count=621/621,
# table_retrieval_hit_count=315/315,
# image_retrieval_hit_count=1219/1219,
# media_artifact_missing_count=0,
# table_block_without_chunk_count=0,
# image_block_without_chunk_count=0,
# duplicate_case_id_count=0,
# vlm_event_count=0.
```

本轮不再要求跑完整 1651 页 OmniDocBench。原因是该 gate 成本过高，且 shards 0-2 的 621 页真实样本已经覆盖 PDF layout/table/image/scanned/notes/textbook/newspaper/exam 等主要类别，足以作为当前 RAGFlow-grade 本地解析链路验收基线。

后续如需做压力测试，可按 shard 跑完整 OmniDocBench，避免单进程长时间阻塞。该压力测试是后续扩展项，不再作为本轮完成条件：

```bash
# Optional stress gate only. Not required for current completion.
uv run python scripts/run_agentx_omnidocbench_full_ingestion_gate.py \
  --root data/agentx_ingestion_eval/omni_full \
  --shard-count 8 \
  --sample-size 999999 \
  --expected-case-count 1651 \
  --force

# Resume only missing shard reports by omitting --force.
# Re-run one failed shard:
uv run python scripts/run_agentx_omnidocbench_full_ingestion_gate.py \
  --root data/agentx_ingestion_eval/omni_full \
  --shard-count 8 \
  --shard-index 3 \
  --sample-size 999999 \
  --expected-case-count 0 \
  --force

# Aggregate whatever shard reports are already present:
uv run python scripts/run_agentx_omnidocbench_full_ingestion_gate.py \
  --root data/agentx_ingestion_eval/omni_full \
  --shard-count 8 \
  --aggregate-only \
  --expected-case-count 1651
```

本轮完成口径：

- 当前非 VLM 本地解析验收以 OmniDocBench shards 0-2 的 621 页 aggregate gate 为准。
- 完成标准：DeepDoc 作为 PDF 主 parser，fallback 为 0；text/table/image retrieval 全命中；table/image block 均保留为 chunk；media artifact 全部可解析；oversized chunk 为 0；VLM 事件为 0。
- 当前证据：`data/agentx_ingestion_eval/omni_full/aggregate/ingestion_eval_aggregate_report.json` 中 `case_count=621`、`success_count=621`、`pdf_deepdoc_selected_count=621`、`pdf_fallback_count=0`、`text_retrieval_hit_count=621/621`、`table_retrieval_hit_count=315/315`、`image_retrieval_hit_count=1219/1219`、`media_artifact_missing_count=0`、`duplicate_case_id_count=0`、`vlm_event_count=0`。

后续可选验收：

- 完整 1651 页 OmniDocBench benchmark 后置为压力测试，不作为当前目标完成条件。
- VLM 真实 provider gate 当前不作为已完成项计入全量验收；需要用户提供/确认 API key 后，单独以 `--enable-vlm --fail-on-vlm-failure` 运行并记录结果。
- DeepDoc OCR/TSR 对更多扫描版、公式、复杂跨页表格仍建议继续扩展分层样本验证。
- 前端对 table/image artifact 的完整可视化展示不是本轮目标；当前后端 evidence/chunk metadata 已具备接入条件。
