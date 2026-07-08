# AgentX RAGFlow DeepDoc Ingestion and Chunking Refactor Guide

本文档用于指导 AgentX 后续将数据清洗、解析、chunk 流程升级为更接近 RAGFlow 的成熟实现。本文档只基于 RAGFlow 真实源码和 AgentX 当前源码分析，不使用 `discarded external proposal file`。

## 目标结论

Deep / Full profile 不再满足于 PyMuPDF 纯文本块，也不再保留多套冗余清洗解析链路。目标是收敛为一条主链：

```text
UnifiedDocumentParser
  -> BlockCleaningPipeline strong cleaning
  -> AdaptiveEvidenceChunker enhanced
  -> parent-child retrieval enabled by default
  -> writer/citation binds to child evidence
```

PyMuPDF 只能作为 fallback parser。强解析、强清洗、media evidence、parent-child retrieval 是 Deep / Full profile 的默认能力。

## 已确认设计决策

1. 重 OCR / DeepDoc 可以引入，大依赖可以接受。
2. 如需外部 API 做 image/table VLM enhancement，测试前明确说明需要哪些 API key。
3. Deep / Full profile 走强解析，不再以 PyMuPDF 纯文本块为主。
4. 清洗解析只走一套主链，不保留重复 parser/chunker 体系。
5. 清洗规则采用强清洗，但必须保留 trace。
6. table/image 作为一等 evidence，不压扁成普通文本。
7. `AdaptiveEvidenceChunker` 是唯一主 chunker，增强它而不是新建重复 chunker。
8. `AdaptiveEvidenceChunker` 需要增加：
   - media-context attach
   - better title resolver
   - child delimiter split
   - position propagation
9. parent-child retrieval 默认启用。
10. 第一批文件类型优先支持：
    - PDF
    - DOCX
    - Markdown
    - HTML
    - Excel / CSV
11. 可以参考或移植 RAGFlow 源码，但必须保留来源说明和 Apache 2.0 license 合规记录。

## License and Attribution

RAGFlow license:

```text
upstream-ragflow/LICENSE
Apache License 2.0
```

如果直接移植 RAGFlow 源码片段，需要在 AgentX 对应文件头或函数注释中保留：

```text
Adapted from RAGFlow, Apache License 2.0.
Source: <RAGFlow source path>
Modifications: adapted to AgentX DocumentBlock/EvidenceChunkRecord pipeline.
```

不建议把整个 RAGFlow 包作为依赖直接引入。RAGFlow 当前 `pyproject.toml` 要求 Python `>=3.13,<3.14`，而 AgentX 当前项目是 Python `>=3.10`，本地主要按 3.11 运行。正确方式是移植必要源码和思想，适配到 AgentX 本地 ingestion/evidence 架构。

真实启用 RAGFlow DeepDoc adapter 时，使用 AgentX 的 optional extra 安装本地重依赖：

```bash
uv sync --extra deepdoc-runtime
```

macOS 上 RAGFlow DeepDoc 的 `xgboost` 依赖需要 OpenMP runtime。如出现 `Library not loaded: @rpath/libomp.dylib`，先安装：

```bash
brew install libomp
```

如果未安装该 extra，Deep / Full profile 仍会进入同一条强解析主链，但 DeepDoc attempt 会写入 `pdf_parse_trace.parser_attempts`，状态为 `skipped` / `deepdoc_unavailable`，然后 fallback 到本地 PDF parser。测试中外部 API 和 VLM 能力使用 mock，不应阻塞主链。

## RAGFlow Source Map

### 0. RAGFlow ingestion path layers

RAGFlow 当前不是只有一条 ingestion 实现，后续借鉴时必须分层看：

```text
Python DataFlow 新流程：
  rag/flow/pipeline.py
  rag/flow/parser/parser.py
  rag/flow/chunker/token_chunker.py
  rag/flow/tokenizer/tokenizer.py

旧 Python task executor / app parser 兼容流程：
  api/db/services/document_service.py
  api/db/services/task_service.py
  rag/svr/task_executor.py
  rag/app/naive.py
  rag/app/table.py
  rag/app/picture.py

Go ingestion / DeepDoc client 原型：
  cmd/ingestor.go
  internal/ingestion/*
  internal/deepdoc/*
```

AgentX 的主参考对象是 Python DataFlow 新流程和 DeepDoc parser 本体。旧 `rag/app/naive.py` 不能整体移植，但必须记录为兼容来源，因为 `rag/flow/parser/parser.py` 仍会局部复用 `rag.app.naive.Docx`、`rag.app.naive.Markdown` 等 parser 能力。

Go 侧 ingestion/deepdoc 不作为 AgentX 主迁移来源。`cmd/ingestor.go` 带 `//go:build ignore`，`internal/ingestion` 当前更接近任务状态/checkpoint 原型，`internal/deepdoc/ocr.go` 和 `internal/deepdoc/tsr.go` 不是完整 Python DeepDoc OCR/TSR 替代实现。可以参考其远端 DLA client 边界，但不要把 Go worker 当成清洗解析 chunk 主链。

### 1. 顶层 parser flow

参考源码：

```text
upstream-ragflow/rag/flow/parser/parser.py
upstream-ragflow/rag/flow/parser/schema.py
upstream-ragflow/rag/app/naive.py
```

关键点：

- `Parser._invoke` 按文件后缀分发。
- `_pdf`, `_doc`, `_docx`, `_markdown`, `_html`, `_spreadsheet`, `_slides`, `_code`, `_image`, `_email`, `_epub` 分别做 parser-specific normalization。
- DataFlow parser 会局部复用旧 `rag/app/naive.py` 的 DOCX / Markdown 等 parser；AgentX 只借鉴其行为，不迁移旧 task executor。
- 输出最终被归一成 text/table/image 风格的 JSON items。

AgentX 不应移植 RAGFlow 顶层 flow/canvas/tenant/storage 体系，只借鉴 parser output contract。

### 2. PDF DeepDoc parser

参考源码：

```text
upstream-ragflow/deepdoc/parser/pdf_parser.py
upstream-ragflow/deepdoc/vision/ocr.py
upstream-ragflow/deepdoc/vision/layout_recognizer.py
upstream-ragflow/deepdoc/vision/table_structure_recognizer.py
```

关键能力：

- pdfplumber / OCR 融合。
- CID / PUA / replacement char / subset font garbled detection。
- layout recognition: text/title/table/figure/header/footer/reference。
- table structure recognition。
- 多栏排序。
- table/figure crop and normalized output。

AgentX 改造方向：

- `PDFParserRouter` 不能只记录外部 parser attempt 后固定选择 PyMuPDF。
- Deep / Full profile 应优先走强 parser。
- PyMuPDF fallback 只在强 parser 不可用或失败时使用。
- parser attempt、selected parser、fallback reason、quality warnings 必须写入 metadata trace。

### 3. PDF coordinate normalization

参考源码：

```text
upstream-ragflow/rag/flow/parser/pdf_chunk_metadata.py
```

最值得直接移植/改造的函数思想：

- `extract_pdf_positions`
- `normalize_pdf_item_metadata`
- `merge_pdf_positions`
- `build_pdf_position_fields`
- `finalize_pdf_chunk`
- `reorder_multi_column_bboxes`

AgentX 改造方向：

- 强化 `DocumentBlock.positions`。
- chunk metadata 保留 `positions`, `page_num`, `bbox`, `page_range`。
- citation trace 可以从 report citation 回溯到 PDF 页内区域。
- table/image/text chunk 都要保留 position propagation。

### 4. Parser cleaning utilities

参考源码：

```text
upstream-ragflow/rag/flow/parser/utils.py
upstream-ragflow/rag/nlp/__init__.py
```

关键能力：

- `remove_toc`
- `remove_toc_pdf`
- `remove_toc_word`
- `extract_docx_header_footer_texts`
- `remove_header_footer_docx_sections`
- `remove_header_footer_html_blob`
- `enhance_media_sections_with_vision`

AgentX 改造方向：

- 新增 `BlockCleaningPipeline`，替代当前单纯 `TextCleaner.clean(text)` 作为主清洗入口。
- 清洗发生在 `DocumentBlock` 层，而不是只在整篇字符串层。
- 强清洗默认开启，但所有删除和标记动作必须写 trace。
- 不静默删除 citation-heavy 内容。

### 5. Non-PDF parsers

参考源码：

```text
upstream-ragflow/deepdoc/parser/docx_parser.py
upstream-ragflow/deepdoc/parser/markdown_parser.py
upstream-ragflow/deepdoc/parser/html_parser.py
upstream-ragflow/deepdoc/parser/excel_parser.py
upstream-ragflow/deepdoc/parser/ppt_parser.py
upstream-ragflow/deepdoc/parser/txt_parser.py
```

第一阶段只做：

- DOCX
- Markdown
- HTML
- Excel / CSV

PPT 可后续补，Email / EPUB 暂缓。

AgentX 改造方向：

- 本地文件 ingestion 不能只分 PDF 和 `read_text`。
- 新增 unified file parser router：

```text
PDF -> DeepDoc/OCR parser -> DocumentBlock[]
DOCX -> docx parser -> DocumentBlock[]
Markdown -> markdown parser with table/code protection -> DocumentBlock[]
HTML -> HTML parser with table/heading structure -> DocumentBlock[]
Excel/CSV -> sheet/table parser -> DocumentBlock[]
```

### 6. Token chunker and media context

参考源码：

```text
upstream-ragflow/rag/flow/chunker/token_chunker.py
upstream-ragflow/rag/nlp/__init__.py
```

关键能力：

- text/table/image 分开处理。
- table/image 附加 `context_above` 和 `context_below`。
- text chunk 可按 delimiter 切。
- `children_delimiters` 生成更细 child chunk。

AgentX 改造方向：

- 不新增重复主 chunker。
- 在 `AdaptiveEvidenceChunker` 内合并：
  - media context attach
  - child delimiter split
  - table/image independent evidence chunk
  - parent-child chunk metadata

### 7. Title hierarchy and group chunking

参考源码：

```text
upstream-ragflow/rag/flow/chunker/title_chunker/title_chunker.py
upstream-ragflow/rag/flow/chunker/title_chunker/common.py
upstream-ragflow/rag/flow/chunker/title_chunker/hierarchy_chunker.py
upstream-ragflow/rag/flow/chunker/title_chunker/group_chunker.py
```

关键能力：

- PDF outline 优先。
- regex family 自动选择标题层级。
- layout title/head fallback。
- hierarchy mode 和 group mode。

AgentX 改造方向：

- 增强现有 `TitleHierarchyChunker` 的 title resolver。
- 但主入口仍由 `AdaptiveEvidenceChunker` 调用，不再保留重复主 chunker。
- title 识别顺序应为：

```text
parser-provided section_path
  -> PDF/DOCX outline
  -> regex family selection
  -> layout title/head fallback
```

## AgentX Target Files

### 1. Unified parser and ingestion pipeline

当前文件：

```text
src/open_deep_research/ingestion/document_pipeline.py
src/open_deep_research/ingestion/pdf_parser_router.py
src/open_deep_research/ingestion/pdf_parser.py
src/open_deep_research/ingestion/html_parser.py
src/open_deep_research/ingestion/parser_output_adapter.py
src/open_deep_research/ingestion/document_blocks.py
```

需要新增或重构：

```text
src/open_deep_research/ingestion/unified_parser.py
src/open_deep_research/ingestion/block_cleaner.py
src/open_deep_research/ingestion/pdf_position_metadata.py
src/open_deep_research/ingestion/deepdoc_adapter.py
src/open_deep_research/ingestion/docx_parser.py
src/open_deep_research/ingestion/markdown_parser.py
src/open_deep_research/ingestion/spreadsheet_parser.py
```

目标：

- `document_pipeline.py` 只调用一个 parser facade 和一个 cleaner。
- Deep / Full profile 默认使用 strong parser + strong cleaner。
- PyMuPDF fallback 统一经过同一 output adapter 和 cleaner，不形成第二套链路。

### 2. Document block contract

当前文件：

```text
src/open_deep_research/ingestion/document_blocks.py
src/open_deep_research/ingestion/parser_output_adapter.py
```

需要强化字段和 adapter：

- `block_type`
- `layout_type`
- `positions`
- `bbox`
- `table.html`
- `table.markdown`
- `table.caption`
- `image_ref`
- `image_description`
- `parser_confidence`
- `is_garbled`
- `cleaning_decisions`
- `should_index`
- `should_cite`

### 3. Cleaning

当前文件：

```text
src/open_deep_research/ingestion/text_cleaner.py
```

需要改造：

- `TextCleaner` 降级为字符串 fallback cleaner。
- 新增 `BlockCleaningPipeline` 作为主路径。
- 强清洗 trace 写入 `parsed.metadata["cleaning_trace"]` 和 document metadata。

清洗决策类型：

```text
toc_removed
header_removed
footer_removed
reference_marked
garbled_removed_or_fallback
boilerplate_removed
empty_block_removed
media_context_attached
```

### 4. Chunking

当前文件：

```text
src/open_deep_research/ingestion/chunker.py
src/open_deep_research/ingestion/chunker_title.py
src/open_deep_research/ingestion/chunker_router.py
```

目标：

- `AdaptiveEvidenceChunker` 成为唯一主 chunker。
- `ChunkerRouter` 不再作为 Deep / Full profile 的并行主链，可保留兼容入口。
- `chunker_title.py` 的 title resolver 逻辑可被 `AdaptiveEvidenceChunker` 调用。

需要增强：

- media-context attach
- better title resolver
- child delimiter split
- position propagation
- table/image independent chunk
- parent-child metadata

### 5. Retrieval and citation

当前已有基础：

```text
src/open_deep_research/retrieval/chunk_retriever.py
src/open_deep_research/retrieval/retrieval_context_builder.py
src/open_deep_research/evidence/evidence_store.py
src/open_deep_research/writer/citation_renderer.py
src/open_deep_research/evidence/citation_contract.py
```

现状：

- `chunk_retriever._expand_to_parents` 已存在。
- `EvidenceStore.get_parent_chunk` / `get_sibling_chunks` 已存在。
- citation renderer 已避免直接引用 parent chunk。
- retrieval context builder 已兼容 `mom_id` / `parent_chunk_id`。

需要做：

- Deep / Full profile 默认 `enable_parent_expansion=True`。
- prompt context 使用 parent section，但保留 matched child markers。
- citation / claim binding 永远绑定 child chunk。
- 前端 evidence trace 后续可展示 parent section + child highlight。

## Profile Configuration Direction

Deep / Full profile 应默认启用：

```text
enable_fulltext_ingestion=True
enable_structured_document_blocks=True
enable_pdf_parser_router=True
enable_ingestion_quality_trace=True
enable_adaptive_evidence_chunker=True
enable_parent_child_chunks=True
enable_parent_expansion=True
enable_sentence_window_metadata=True
enable_table_aware_chunking=True
```

需要新增或明确的配置：

```text
parser_profile = "strong"
enable_deepdoc_parser = True
enable_ocr_parser = True
enable_block_cleaning = True
block_cleaning_mode = "strong"
enable_media_evidence = True
enable_media_context = True
enable_child_delimiter_split = True
enable_position_propagation = True
enable_vlm_media_enhancement = False
```

`enable_vlm_media_enhancement` 默认 False。需要外部 API 时再开启。

## Implementation Phases

### Phase 1: Contract and trace foundation

目标：

- 不先引入全部重依赖，先把统一 contract 打稳。
- 新增 block cleaner、position metadata、parser output adapter 强化。

工作：

1. 新增 `pdf_position_metadata.py`，移植/改造 RAGFlow PDF position normalization。
2. 强化 `DocumentBlock` 和 `ParserOutputAdapter`。
3. 新增 `BlockCleaningPipeline`。
4. `document_pipeline.py` 接入统一 block cleaner。
5. metadata trace 输出：
   - parser trace
   - cleaning trace
   - chunk quality trace

验收：

- PDF/HTML 当前测试通过。
- cleaning trace 可看到删除/标记原因。
- chunk metadata 有 positions/page_range/block_ids/block_types。

### Phase 2: Strong parser chain

目标：

- Deep / Full profile 不再以 PyMuPDF 为主。
- 建立强 parser facade。

工作：

1. 新增 `deepdoc_adapter.py`。
2. 接入 RAGFlow DeepDoc PDF parser 关键能力。
3. 接入 DOCX parser。
4. 接入 Markdown parser。
5. 接入 Excel/CSV parser。
6. HTML parser 强化为 block/table/title oriented。

验收：

- 上传 PDF/DOCX/Markdown/HTML/Excel 都产生 `DocumentBlock[]`。
- table/image 是独立 block。
- parser failure 有 fallback 和 trace。
- Deep / Full profile 默认走 strong parser。

### Phase 3: AdaptiveEvidenceChunker consolidation

目标：

- 不做重复 chunker。
- 所有 deep/full ingestion 进入增强版 `AdaptiveEvidenceChunker`。

工作：

1. media-context attach。
2. better title resolver。
3. child delimiter split。
4. position propagation。
5. table/image independent evidence chunk。
6. parent-child metadata 标准化：

```text
chunk_level = child | parent
retrieval_role = claim_evidence | section_overview
parent_chunk_id
child_chunk_ids
should_cite
```

验收：

- child chunk 可检索。
- parent chunk 可作为上下文。
- parent chunk 不可直接 cite。
- table/image chunk 带上下文和 source position。

### Phase 4: Retrieval default and frontend trace readiness

目标：

- parent-child retrieval 默认启用。
- evidence trace 可解释 parser/clean/chunk/retrieval 全链路。

工作：

1. Deep / Full profile 默认 `enable_parent_expansion=True`。
2. retrieval trace 写出 parent expansion。
3. writer context 显示 parent + child evidence markers。
4. citation renderer 保持 child citation。

验收：

- report citation 可以回溯 child chunk。
- child chunk 可以回溯 parent section。
- parent section 可以回溯 source document 和 PDF positions。

## Non-goals

以下内容不做：

1. 不引入 RAGFlow 顶层 runtime。
2. 不引入 RAGFlow tenant / storage / canvas / task queue。
3. 不保留轻量解析链和强解析链并行竞争。
4. 不把 table/image 默认 flatten 成普通文本。
5. 不默认静默调用 VLM。
6. 不优先做 Email / EPUB / PPT。

## Testing Requirements

### Local tests

建议新增/更新：

```text
tests/ingestion/test_pdf_position_metadata.py
tests/ingestion/test_block_cleaner.py
tests/ingestion/test_unified_parser.py
tests/ingestion/test_adaptive_chunker_media_context.py
tests/ingestion/test_parent_child_position_propagation.py
```

### Real ingestion smoke

至少覆盖：

```text
PDF with text
PDF scanned/garbled fallback
PDF with table/image
DOCX with heading/table
Markdown with fenced code/table
HTML with heading/table/nav/footer
Excel/CSV
```

### API-dependent tests

默认不需要外部 API。

只有开启以下能力时才需要 API：

```text
enable_vlm_media_enhancement=True
```

届时需要明确：

```text
OPENAI_API_KEY or compatible vision provider key
VISION_MODEL
```

## Final Architecture Shape

最终期望链路：

```text
source candidate / uploaded file
  -> UnifiedDocumentParser
       -> DeepDoc PDF / DOCX / Markdown / HTML / Excel parser
       -> fallback parser if needed
       -> DocumentBlock[]
  -> BlockCleaningPipeline
       -> strong cleaning
       -> cleaning trace
  -> AdaptiveEvidenceChunker
       -> title-aware sectioning
       -> media context
       -> child delimiter split
       -> parent-child chunks
       -> position propagation
  -> EvidenceStore
       -> documents
       -> child evidence chunks
       -> parent context chunks
  -> Retrieval
       -> retrieve child
       -> expand parent
  -> Writer / Citation
       -> use parent context
       -> cite child evidence
```

这条链路是后续修改的唯一主方向。

## AgentX Current Landing Status

截至 2026-07-06，本分支已完成以下落地：

1. `UnifiedDocumentParser` 已作为主 parser facade 接入 `DocumentIngestionPipeline`。
2. PDF 默认先尝试 RAGFlow DeepDoc adapter；失败或模型不可用时只 fallback 到 PyMuPDF block parser。
3. DOCX / Markdown / HTML / Excel / CSV / plain text 均会产出 `DocumentBlock[]`。
4. `BlockCleaningPipeline` 已接入，`block_cleaning_mode` 不再空转；Deep / Full profile 默认 `strong`。
5. `AdaptiveEvidenceChunker` 已增强：
   - media context attach
   - title resolver
   - child delimiter split
   - position propagation 开关
   - table/image 独立 child evidence chunk
   - parent-child chunks
6. Deep / Full profile 通过 `_build_document_ingestion_pipeline()` 注入 `AdaptiveEvidenceChunker`。
7. Workspace source 上传/URL/text ingestion 也已显式使用同一套 strong parser + strong cleaner + adaptive chunker。
8. `DocumentRecord.parser_version` 已优先记录真实 parser trace / parse_quality，而不是只按 MIME type 写死。
9. 外部 VLM/API 能力默认关闭；测试路径使用 `MockMediaEnhancer`。

已做的真实 smoke：

```text
HF_HUB_OFFLINE=1 uv run --extra deepdoc-runtime python ...
```

结果：

- DeepDoc adapter import 可用。
- 本地没有完整 DeepDoc HF model snapshot 时，真实 PDF parse 会记录 DeepDoc failed attempt。
- fallback 到 `pymupdf_blocks` 成功。
- `dag_fulltext` pipeline 可完成：
  - local PDF -> parse -> clean -> adaptive chunk -> evidence.db
  - 写入 parent chunk 和 child chunk
  - trace 保留 DeepDoc failure reason 和 selected fallback parser

仍需后续真实验收：

1. 下载/准备 RAGFlow DeepDoc 本地模型后，跑真实 DeepDoc PDF OCR/layout/table smoke。
2. 用 table-rich PDF / scanned PDF / image-heavy PDF 验证 DeepDoc 成功路径。
3. 如启用 VLM media enhancement，需要明确 vision provider API key 和模型配置。
