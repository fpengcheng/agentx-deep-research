# AgentX 借鉴 RAGFlow 的强归一化层改造方案

本文档用于指导 AgentX 在文档清洗、解析、VLM 增强、chunk 之前补齐一层明确的强归一化层。目标不是照搬 RAGFlow 的 tenant / storage / task runtime，而是借鉴 RAGFlow 在 parser 输出归一、视觉内容回填、坐标/表格/图片结构保真方面的成熟做法，适配到 AgentX 当前 `DocumentBlock -> BlockCleaning -> AdaptiveEvidenceChunker -> EvidenceStore` 架构。

## 1. 结论

AgentX 现在已经有轻量归一化：

- `ParserOutputAdapter`
- `DocumentBlock`
- `pdf_position_metadata`
- `BlockCleaningPipeline`
- `VlmMediaEnhancer`
- `AdaptiveEvidenceChunker`

但它还不是 RAGFlow 级强归一化层。当前实现更像：

```text
Parser raw output
  -> 尽量转成 DocumentBlock
  -> 清洗
  -> chunker 尽量保留 metadata
```

RAGFlow 更接近：

```text
Parser raw output
  -> parser-specific normalization
  -> layout / position / table / figure / caption / VLM enrichment normalization
  -> stable section/item contract
  -> chunk natural consumption
```

AgentX 应补齐的核心是：

```text
RawParserOutput
  -> NormalizedDocument
  -> NormalizedBlock
  -> NormalizedTablePayload
  -> NormalizedVisualPayload
  -> NormalizedChunkInputSpan
  -> EvidenceChunk
```

这层应该成为 DeepDoc、DOCX、Markdown、HTML、Excel、VLM 输出进入清洗和 chunk 的唯一中间协议。

## 2. RAGFlow 源码参考位置

本方案参考以下本地源码位置：

### 2.1 PDF / DeepDoc parser

```text
upstream-ragflow/deepdoc/parser/pdf_parser.py
upstream-ragflow/deepdoc/vision/layout_recognizer.py
upstream-ragflow/deepdoc/vision/table_structure_recognizer.py
```

关键能力：

- OCR / layout / TSR 输出统一进入 box/item。
- layout label 参与阅读顺序、caption、table、figure 处理。
- table caption / figure caption 会被识别并合并。
- PDF 页坐标和 chunk 高亮链路保持强关联。

### 2.2 parser flow normalization

```text
upstream-ragflow/rag/flow/parser/parser.py
upstream-ragflow/rag/flow/parser/utils.py
```

关键能力：

- `_pdf`、`_doc`、`_docx`、`_markdown`、`_html`、`_spreadsheet`、`_image` 等 parser-specific normalization。
- 不同 parser 输出最终被折成可 chunk 的 section/item。
- 图片、表格、OCR、VLM 结果在 parser 层就回填到文本。

### 2.3 PDF position normalization

```text
upstream-ragflow/rag/flow/parser/pdf_chunk_metadata.py
```

AgentX 已部分移植到：

```text
src/open_deep_research/ingestion/pdf_position_metadata.py
```

当前已完成：

- `[page, x0, x1, top, bottom]` 格式归一。
- `positions` / `position_int` / `page_num_int` / `page_range` / `top_int` chunk-facing 字段。

仍缺：

- page size / coordinate system provenance。
- normalized block merge 后的位置传播策略。
- caption/table/figure 合并后的位置归并。

### 2.4 VLM figure / image enhancement

```text
upstream-ragflow/deepdoc/parser/figure_parser.py
upstream-ragflow/deepdoc/parser/mineru_parser.py
upstream-ragflow/rag/prompts/vision_llm_describe_prompt.md
upstream-ragflow/rag/prompts/vision_llm_figure_describe_prompt.md
upstream-ragflow/rag/prompts/vision_llm_figure_describe_prompt_with_context.md
```

关键能力：

- VLM 是 parser 增强器，不是后验 QA 工具。
- VLM 输出回填到 section/chunk text。
- 可带 `context_above` / `context_below`，但只用于消歧。
- prompt 先区分数据图与普通图，再决定输出结构。

AgentX 已开始模仿：

```text
src/open_deep_research/ingestion/media_enhancer.py
```

当前已完成：

- RAGFlow-inspired built-in prompt profiles:
  - `page_markdown_transcription_v1`
  - `visual_figure_parse_v1`
  - `visual_figure_parse_with_context_v1`
- VLM 输出 JSON payload。
- `visual_kind` / `transcribed_text` / `markdown_table` / `data_points` 等字段。
- 回填 `block.text`、`block.image_description`、`block.table.markdown`、`metadata["media.visual_payload"]`。

仍缺：

- 强 schema。
- payload 字段进入 chunk metadata。
- table markdown 解析成 rows / columns。
- visual payload 质量门控。

## 3. AgentX 当前差距

### 3.1 现在的中间层太轻

当前核心类型：

```text
src/open_deep_research/ingestion/document_blocks.py
```

`DocumentBlock` 已经承载：

- `block_type`
- `layout_type`
- `section_path`
- `page_num`
- `bbox`
- `positions`
- `table`
- `image_ref`
- `image_description`
- `metadata`

但它同时承担 parser output、normalization output、chunk input 三种角色，职责偏混杂。

问题：

- parser-specific 清洗和归一没有独立 trace。
- table、visual、caption、position、quality 都塞在 `metadata`。
- chunker 只能“捞 metadata”，不能基于强类型 contract 做决策。
- VLM 输出虽然回填了 text，但结构化字段还没有成为 chunk input 的一等字段。

### 3.2 表格归一不足

当前 `TableBlock` 有：

- `html`
- `markdown`
- `caption`
- `header_rows`
- `rows`
- `columns`
- `cell_spans`
- `row_start` / `row_end`
- `col_start` / `col_end`

但现实中很多路径只填了 `markdown/html/text`，没有保证：

- `rows` 一定存在。
- `columns` 一定存在。
- `header_rows` 与 `rows` 一致。
- `markdown_table` VLM 输出会被解析回 `TableBlock.rows`。
- merged cells / colspan / rowspan 会被稳定表示。

### 3.3 视觉 payload 还没有进入 chunk schema

当前 VLM payload 存在 block metadata：

```text
metadata["media.visual_payload"]
metadata["media.visual_kind"]
metadata["media.description"]
```

chunker 当前主要聚合：

```text
media_descriptions
media_enhancement_providers
media_enhancement_models
```

还没聚合：

- `visual_kinds`
- `visual_payloads`
- `visible_text`
- `data_points`
- `axes_labels`
- `legend_labels`
- `units`
- `unclear_regions`
- `visual_confidence`
- `prompt_profile`

### 3.4 caption 与 media 绑定不够强

RAGFlow 的 DeepDoc / TSR 会比较重视 caption 与 table / figure 的绑定。AgentX 目前主要靠：

- parser block 顺序
- `section_path`
- `context_above/context_below`
- VLM prompt 上下文

缺少明确的：

```text
caption_block_id
caption_text
caption_relation = table_caption | figure_caption | ambiguous
```

### 3.5 归一化 trace 不够完整

现在有 parse trace、cleaning trace、media enhancement trace，但缺少一份统一的：

```text
normalization_trace.json
```

它应该说明：

- 每个 raw item 变成哪个 normalized block。
- 类型为何被改写。
- 哪些 block 被合并。
- 哪些 caption 被绑定。
- 哪些 VLM payload 回填了文本。
- 哪些 table markdown 被解析成 rows。
- 哪些字段因低置信度只保留为辅助 metadata。

## 4. 目标架构

新增强归一化层：

```text
Parser raw output
  -> ParserOutputAdapter
  -> StrongNormalizationPipeline
       - TypeNormalizer
       - TextNormalizer
       - PositionNormalizer
       - CaptionBinder
       - TableNormalizer
       - VisualPayloadNormalizer
       - QualityAnnotator
       - ChunkInputBuilder
  -> BlockCleaningPipeline
  -> AdaptiveEvidenceChunker
  -> EvidenceStore
```

建议新增模块：

```text
src/open_deep_research/ingestion/normalization/
  __init__.py
  schemas.py
  pipeline.py
  type_normalizer.py
  text_normalizer.py
  position_normalizer.py
  caption_binder.py
  table_normalizer.py
  visual_normalizer.py
  quality.py
  trace.py
```

不要把所有逻辑继续塞进 `DocumentBlock` 或 `media_enhancer.py`。

## 5. 目标 schema

### 5.1 NormalizedDocument

```python
@dataclass
class NormalizedDocument:
    document_id: str
    title: str | None
    content_type: str | None
    source_url: str | None
    parser_name: str
    parser_version: str
    blocks: list[NormalizedBlock]
    warnings: list[str]
    trace: dict
```

### 5.2 NormalizedBlock

```python
@dataclass
class NormalizedBlock:
    block_id: str
    raw_item_id: str | None
    block_type: NormalizedBlockType
    layout_type: NormalizedLayoutType
    text: str
    normalized_text: str
    section_path: list[str]
    page_num: int | None
    positions: list[Position]
    table: NormalizedTablePayload | None
    visual: NormalizedVisualPayload | None
    caption: NormalizedCaptionPayload | None
    quality: NormalizedBlockQuality
    metadata: dict
```

### 5.3 NormalizedBlockType

建议严格枚举：

```text
title
heading
paragraph
list_item
table
figure
image
chart
equation
code
caption
reference
footnote
header_footer
page
unknown
```

注意：`chart` 应该成为 first-class type。现在 AgentX 只有 `image/table`，不够表达 VLM 识别出的图表。

### 5.4 NormalizedTablePayload

```python
@dataclass
class NormalizedTablePayload:
    html: str | None
    markdown: str | None
    caption: str | None
    columns: list[str]
    header_rows: list[list[str]]
    rows: list[list[str]]
    row_start: int | None
    row_end: int | None
    col_start: int | None
    col_end: int | None
    cell_spans: list[dict]
    source: str  # deepdoc_tsr | html | markdown | spreadsheet | vlm
    confidence: str
    warnings: list[str]
```

关键要求：

- `markdown` 存在时尝试解析 rows/columns。
- VLM 输出 `markdown_table` 后必须进入 `source="vlm"` 的解析路径。
- 不确定单元格保留 `unclear` 标记，不猜测。

### 5.5 NormalizedVisualPayload

```python
@dataclass
class NormalizedVisualPayload:
    visual_kind: str  # table | chart | figure | page | screenshot | unknown
    transcribed_text: str
    markdown_table: str | None
    visible_text: list[str]
    data_points: list[str]
    axes_labels: list[str]
    legend_labels: list[str]
    units: list[str]
    unclear_regions: list[str]
    confidence: str
    provider: str | None
    model: str | None
    prompt_profile: str
    image_source: str | None
```

这个 schema 是当前 `media.visual_payload` 的正式化版本。

### 5.6 NormalizedBlockQuality

```python
@dataclass
class NormalizedBlockQuality:
    text_quality: str       # high | medium | low
    structure_quality: str  # high | medium | low
    visual_quality: str     # high | medium | low | none
    position_quality: str   # high | medium | low | none
    is_garbled: bool
    is_boilerplate: bool
    should_index: bool
    should_cite: bool
    warnings: list[str]
```

## 6. 各 normalizer 职责

### 6.1 TypeNormalizer

输入：

- parser `doc_type_kwd`
- parser `layout_type`
- `DocumentBlock.block_type`
- VLM `visual_kind`

输出：

- `NormalizedBlockType`
- `NormalizedLayoutType`

规则：

- DeepDoc `figure` + VLM `chart` -> `chart`
- DeepDoc `table` -> `table`
- table caption -> `caption` + `caption_relation=table_caption`
- figure caption -> `caption` + `caption_relation=figure_caption`
- image with VLM `page` -> `page`

### 6.2 TextNormalizer

职责：

- Unicode 空白归一。
- OCR CID / PUA / replacement char 检测。
- 多余换行压缩。
- 保留代码块、表格、公式边界。
- 给 block 打 `is_garbled`。

这层与 `BlockCleaningPipeline` 区别：

- TextNormalizer 负责“把文本变干净、可比较”。
- BlockCleaningPipeline 负责“是否删除/标记 boilerplate”。

### 6.3 PositionNormalizer

基于现有：

```text
src/open_deep_research/ingestion/pdf_position_metadata.py
```

继续增强：

- 保留 `coordinate_space`。
- 保留 `page_width/page_height`。
- block 合并时 merge positions。
- caption 绑定后把 caption position 与 media position 都记录。

输出：

```text
positions
page_num_int
page_range
top_int
position_quality
```

### 6.4 CaptionBinder

职责：

- 根据 layout label、相邻位置、section/order 绑定 caption 到 table/figure/chart。
- 记录：

```text
caption_text
caption_block_id
caption_relation
caption_confidence
```

规则：

- table 附近的 `table caption` 优先绑定 table。
- figure 附近的 `figure caption` 优先绑定 figure/chart。
- 无法确定则保留独立 caption，不强绑。

### 6.5 TableNormalizer

输入来源：

- DeepDoc TSR HTML
- HTML parser table
- Markdown table
- Spreadsheet table
- DOCX table
- VLM `markdown_table`

输出：

- 统一 `NormalizedTablePayload`

必须做：

- Markdown table -> rows/columns。
- HTML table -> markdown + rows/columns。
- empty columns fallback。
- cell count 不一致时记录 warning。
- VLM table 不覆盖 parser table，除非 parser table 为空或质量较低。

合并策略：

```text
parser table structured rows > parser html > parser markdown > VLM markdown_table > plain text
```

但如果 parser table 明显乱码或空表，允许 VLM table 升级为主表。

### 6.6 VisualPayloadNormalizer

输入：

- VLM raw response
- current `media.visual_payload`

输出：

- `NormalizedVisualPayload`

规则：

- JSON response 正常解析。
- fenced code block 自动剥离。
- 非 JSON fallback 为 `transcribed_text`。
- `visual_kind` 限定枚举。
- 列表字段统一为 `list[str]`。
- confidence 限定 `high|medium|low`。

### 6.7 QualityAnnotator

职责：

- 结合 parser confidence、VLM confidence、文本质量、表格结构质量、坐标质量。
- 决定：

```text
should_index
should_cite
quality warnings
```

示例规则：

- VLM confidence low：可 index，但默认不作为高可信 citation。
- table rows 为空但 markdown 存在：medium。
- position 缺失：不阻塞 index，但 `position_quality=none`。
- garbled text：默认不 index，除非 VLM transcription 高质量补齐。

## 7. 与 AgentX 当前流程结合

### 7.1 推荐新流程

当前：

```text
parse
  -> adapt_parsed_document
  -> enhance_media_blocks
  -> clean_blocks
  -> chunk_blocks
```

建议：

```text
parse
  -> ParserOutputAdapter
  -> VlmMediaEnhancer  # optional, produces visual payload
  -> StrongNormalizationPipeline
  -> BlockCleaningPipeline
  -> AdaptiveEvidenceChunker
```

也可以把 VLM 放进 normalizer 内部：

```text
parse
  -> ParserOutputAdapter
  -> StrongNormalizationPipeline(
       visual_enhancer=VlmMediaEnhancer(...)
     )
  -> BlockCleaningPipeline
  -> AdaptiveEvidenceChunker
```

第二种更成熟，但改动更大。建议分阶段。

### 7.2 DocumentBlock 是否保留

保留。

不要推翻现有 `DocumentBlock`，而是新增：

```text
NormalizedBlock <-> DocumentBlock adapter
```

原因：

- 当前 parser/chunker/test 已依赖 `DocumentBlock`。
- 一次性替换风险大。
- 强归一化层可以先输出增强后的 `DocumentBlock`，同时保留 normalized trace。

阶段性实现：

```python
normalized = StrongNormalizationPipeline().normalize(blocks)
blocks = normalized.to_document_blocks()
```

### 7.3 VLM 在归一化层的位置

VLM 应属于 parser repair / visual normalization，不属于 verifier。

正确定位：

```text
VLM = optional visual parser enhancer
```

它处理：

- 图片
- 图表
- table crop
- page screenshot / scanned page fallback

它不处理：

- claim truth verification
- report-level conclusion
- 引用充分性判断

## 8. 分阶段落地计划

### Phase 1: Schema 与 trace 先行

新增：

```text
src/open_deep_research/ingestion/normalization/schemas.py
src/open_deep_research/ingestion/normalization/trace.py
```

实现：

- `NormalizedVisualPayload`
- `NormalizedTablePayload`
- `NormalizedBlockQuality`
- payload parser helpers
- trace writer

验收：

- VLM JSON / 非 JSON / fenced JSON 都归一。
- `visual_kind` 非法值降级为 `unknown`。
- 列表字段稳定为 list[str]。

### Phase 2: Visual payload 进入 chunk metadata

改：

```text
src/open_deep_research/ingestion/chunker.py
```

新增 chunk metadata：

```text
visual_kinds
visual_payloads
visible_text
visual_data_points
visual_axes_labels
visual_legend_labels
visual_units
visual_unclear_regions
visual_confidences
media_prompt_profiles
```

验收：

- mock VLM table/chart case chunk metadata 可见这些字段。
- real Qwen VLM smoke 中 `visual_payloads` 存在。
- FTS 可搜索 `visible_text` / `data_points`。

### Phase 3: TableNormalizer

新增：

```text
src/open_deep_research/ingestion/normalization/table_normalizer.py
```

能力：

- markdown table parse。
- html table parse。
- VLM markdown_table -> rows/columns。
- merge parser table + VLM table。

验收：

- VLM 输出 markdown table 后 `TableBlock.rows/columns` 被填充。
- HTML parser table 与 VLM table 不互相覆盖错误。
- Excel parser 原有 rows/columns 不被降级。

### Phase 4: CaptionBinder

新增：

```text
src/open_deep_research/ingestion/normalization/caption_binder.py
```

能力：

- 绑定 adjacent caption。
- 结合 layout type。
- 记录 caption relation。

验收：

- figure caption + image block 合并 metadata。
- table caption + table block 合并 metadata。
- ambiguous caption 不强绑。

### Phase 5: StrongNormalizationPipeline 接入

新增：

```text
src/open_deep_research/ingestion/normalization/pipeline.py
```

接入：

```text
DocumentIngestionPipeline._persist_parsed_candidate
```

位置：

```text
parsed = self._adapt_parsed_document(...)
parsed = self._enhance_media_blocks(...)
parsed = self._normalize_blocks(...)
cleaned_blocks = self._clean_blocks(...)
```

验收：

- 所有 parser smoke 通过。
- DeepDoc PDF / DOCX / HTML / Markdown / Excel 保持兼容。
- normalization trace 写入 artifact。

### Phase 6: Page-level VLM transcription

这一步谨慎启用，不默认。

能力：

- 对 scanned page / parser low-content page 做 VLM page transcription。
- 借鉴 RAGFlow `vision_llm_describe_prompt.md`。
- 输出 Markdown transcription。

限制：

- 只在 Deep / Full profile 且显式启用。
- 不替代 DeepDoc OCR，作为 fallback / supplement。
- 必须有 max pages / max media budget。

验收：

- scanned PDF low-content 页面可补充文本。
- VLM failure 不导致 ingestion failure。
- trace 记录 page transcription source。

## 9. 验收矩阵

### 9.1 单元测试

新增测试文件：

```text
tests/ingestion/test_normalized_visual_payload.py
tests/ingestion/test_table_normalizer.py
tests/ingestion/test_caption_binder.py
tests/ingestion/test_strong_normalization_pipeline.py
```

覆盖：

- JSON payload parse。
- 非 JSON fallback。
- markdown table parse。
- caption binding。
- block -> normalized -> block roundtrip。

### 9.2 集成测试

使用现有：

```text
tests/ingestion/test_vlm_media_enhancer.py
tests/ingestion/test_deepdoc_ingestion_refactor.py
```

新增断言：

- `visual_payloads` 出现在 chunk metadata。
- `visual_data_points` 可检索。
- VLM table markdown 进入 rows/columns。

### 9.3 真实 smoke

只跑小样本：

```bash
uv run python scripts/run_agentx_ingestion_eval.py \
  --env-file .env \
  --dataset OmniDocBench \
  --focus table \
  --limit 1 \
  --enable-vlm \
  --vlm-provider qwen3vl_flash \
  --vlm-max-media 1 \
  --fail-on-vlm-failure \
  --fail-on-retrieval-miss
```

通过标准：

```text
vlm_success_count >= 1
media_description_retrieval_hit_count == media_description_retrieval_query_count
visual_payloads present in chunk metadata
table rows/columns present when markdown_table returned
```

## 10. 设计边界

### 10.1 不做的事

- 不引入 RAGFlow tenant / canvas / task executor。
- 不把 RAGFlow runtime 作为硬依赖。
- 不让 VLM 替代 OCR / layout / TSR。
- 不默认大规模调用 VLM。
- 不把低置信 VLM 输出当成强事实。

### 10.2 必须保留的事

- RAGFlow Apache 2.0 attribution。
- parser fallback trace。
- VLM provider/model/prompt profile trace。
- mock VLM 测试路径。
- real VLM 只跑小样本验收。

## 11. 与现有文档关系

已有：

```text
docs/agentx_deepdoc_ingestion_chunking_guide.md
docs/agentx_deepdoc_full_document_parsing_upgrade_plan.md
```

这两份偏 parser 能力和整体升级。本文件专门定义：

```text
parser 输出之后、clean/chunk 之前的强归一化层
```

后续代码改造应以本文档作为 normalization 层指导，以 full parsing upgrade plan 作为 parser 能力指导。

## 12. 最小可执行下一步

最合理的下一步不是继续改 prompt，而是：

1. 新增 `ingestion/normalization/schemas.py`。
2. 把当前 `VlmMediaEnhancer._parse_payload()` 迁移成 `NormalizedVisualPayload.from_model_output()`。
3. 改 chunker，传播 visual payload 到 chunk metadata。
4. 新增 table markdown parser，把 VLM `markdown_table` 回填成 `TableBlock.rows/columns`。
5. 跑 mock VLM + Qwen small smoke。

这一组改完，AgentX 才算真正从“VLM caption 增强”升级到“RAGFlow-style visual normalization layer”。

## 13. RAGFlow 强归一化层的真实设计启发

RAGFlow 的强点不是单个 parser 更强，而是它把不同 parser 的输出尽量折到一套可消费结构里，再交给后续 chunk / retrieval。AgentX 借鉴时应抓住这套结构化思想，而不是复制 RAGFlow 的 tenant、canvas、task executor 或存储运行时。

### 13.1 parser 输出先规整成 section/item

RAGFlow `ragflow/rag/flow/parser/parser.py` 的 `_pdf`、`_docx`、`_spreadsheet`、`_markdown`、`_html` 都有共同倾向：

```text
原始 parser 输出
  -> text
  -> doc_type_kwd
  -> layout_type
  -> positions
  -> image
  -> table html / markdown
```

这说明强归一化层要解决的第一件事是“统一下游 contract”，不是“清洗掉更多文本”。AgentX 对应应该统一到：

```text
DocumentBlock
  + normalized.type
  + normalized.layout_type
  + normalized.text
  + normalized.position
  + normalized.table
  + normalized.visual
  + normalized.caption
  + normalized.quality
```

### 13.2 视觉增强是 parser repair，不是报告阶段能力

RAGFlow `ragflow/rag/flow/parser/utils.py::enhance_media_sections_with_vision()` 对 `image/table` item 调 VLM，然后把解析文本直接追加回 item text。

AgentX 当前 `VlmMediaEnhancer` 已接近这个方向，但还差一层正式 schema。正确改法是：

```text
VLM raw text / JSON
  -> NormalizedVisualPayload
  -> 回填 DocumentBlock.text / image_description / table.markdown
  -> 进入 chunk metadata
```

不要把 VLM 描述只当成 UI 展示字段。它必须参与后续 ingestion、chunk、FTS 检索、evidence 追溯。

### 13.3 表格要从“文本块”升级成“结构块”

RAGFlow `deepdoc/vision/table_structure_recognizer.py` 的核心不是生成一段 table 文本，而是识别：

```text
caption
header rows
body rows
colspan / rowspan
cell text
HTML table
```

AgentX 不需要第一阶段完整复刻 TSR 的视觉模型，但必须在 normalization 层完成统一结构：

```text
html / markdown / spreadsheet cells / VLM markdown_table
  -> rows
  -> columns
  -> header_rows
  -> caption
  -> cell_spans
  -> quality_flags
```

否则后续 retrieval 只能搜到一段 Markdown，无法稳定做表格证据、表格引用和行列级解释。

### 13.4 caption 是证据定位的一部分

RAGFlow 的 table/figure 处理会尝试把 caption 识别并放回 table/figure 语义里。AgentX 现在 caption 仍然更像普通 block，容易出现：

```text
caption 独立成 chunk
table/image 独立成 chunk
检索时二者分离
报告引用时不知道 caption 属于谁
```

强归一化层必须提供：

```text
caption_text
caption_block_id
caption_relation
caption_confidence
caption_position
```

不要求强行合并 block，但必须建立绑定关系。

### 13.5 坐标不能只是 PDF 高亮辅助

RAGFlow 的 `pdf_chunk_metadata.py` 思路是把位置当成 chunk metadata 的核心部分。AgentX 已有 `pdf_position_metadata.py`，但 normalization 层还要补齐：

```text
position source
coordinate space
page width / height
position merge policy
media crop position
caption position
```

这样后续前端 Evidence Map、PDF 高亮、source -> chunk -> claim 回溯才不会断。

## 14. AgentX 专属强归一化 contract

AgentX 的目标不是做通用知识库，而是服务深度研究。因此 normalization 输出必须同时满足四类消费方：

```text
1. BlockCleaningPipeline
2. AdaptiveEvidenceChunker
3. EvidenceStore / retrieval
4. frontend trace / evidence map
```

建议所有归一化字段写入 `DocumentBlock.metadata` 的稳定命名空间，同时保留 `DocumentBlock.table`、`image_description` 等现有字段，避免一次性替换风险。

### 14.1 metadata 命名空间

推荐命名：

```text
normalization.version
normalization.pipeline
normalization.warnings
normalization.quality

table.normalized
table.source
table.confidence
table.rows
table.columns
table.header_rows
table.cell_spans
table.warning_codes

media.visual_payload
media.visual_kind
media.visible_text
media.data_points
media.axes_labels
media.legend_labels
media.units
media.unclear_regions
media.visual_confidence
media.prompt_profile

caption.text
caption.block_id
caption.relation
caption.confidence
caption.position

position.coordinate_space
position.page_width
position.page_height
position.source
position.quality
```

### 14.2 chunk metadata 输出 contract

`AdaptiveEvidenceChunker` 必须从 block metadata 汇总出 chunk-facing 字段：

```text
has_table
table_count
table_sources
table_rows
table_columns
table_captions

has_visual
visual_kinds
visual_payloads
visible_text
visual_data_points
visual_axes_labels
visual_legend_labels
visual_units
visual_unclear_regions
visual_confidences
media_prompt_profiles

caption_texts
caption_relations

positions
page_range
position_quality

normalization_quality
normalization_warnings
```

注意：chunk metadata 不应该只放 summary。要保留足够结构化 payload，让前端和 checker 可以回溯。

### 14.3 EvidenceStore contract

EvidenceStore 不需要理解所有 normalization 逻辑，但必须完整保存：

```text
chunk.text
chunk.metadata.visual_payloads
chunk.metadata.table_*
chunk.metadata.caption_*
chunk.metadata.positions
chunk.metadata.normalization_*
```

检索层可以先不做复杂结构化 SQL 查询，但 FTS text 必须包含：

```text
visible_text
data_points
table markdown / row text
caption text
VLM transcription
```

否则“解析增强了但检索搜不到”，等于没有完成。

## 15. 归一化层与现有模块的边界

### 15.1 不替代 parser

DeepDoc、DOCX、Markdown、HTML、Spreadsheet parser 仍负责尽量抽取原始结构。

Normalization 负责：

```text
字段统一
类型规整
表格结构补齐
视觉 payload 规整
caption 绑定
质量标注
位置传播
trace 记录
```

### 15.2 不替代 BlockCleaningPipeline

`BlockCleaningPipeline` 仍负责删除或标记低价值内容，例如 boilerplate、header/footer、重复段落。

Normalization 只负责把内容变成稳定结构，不应该大量删除 block。删除策略放在 cleaning，原因是：

```text
parser repair 需要尽量保留事实
cleaning policy 需要可配置
research trace 要能解释内容为何被丢弃
```

### 15.3 不替代 chunker

Normalization 不负责切 chunk。它只给 chunker 更好的输入：

```text
clean block text
section path
table payload
visual payload
caption binding
position metadata
quality metadata
```

Chunker 再决定：

```text
是否保留 table 独立 chunk
是否 parent-child chunk
是否重复 section header
是否附带 media context
```

### 15.4 不替代 verifier

Normalization 只说明“文档里有什么、结构是什么、解析质量如何”。它不判断报告 claim 是否成立。

Verifier 继续处理：

```text
claim extraction
claim evidence binding
red-blue audit
active search
iterative retrieval
```

不要把数据清洗解析和事实验证混在一起。

## 16. 可考虑删除或合并的冗余点

这次改造应该避免越做越散。以下重复点建议合并：

### 16.1 VLM payload parser 不应散落在 enhancer

当前 `VlmMediaEnhancer._parse_payload()` 应迁移或委托给：

```text
ingestion/normalization/visual_normalizer.py
```

`media_enhancer.py` 只负责调用 provider 和拿到 raw response。

### 16.2 table markdown parse 不应在多个 parser 各写一套

统一放到：

```text
ingestion/normalization/table_normalizer.py
```

DOCX / Markdown / HTML / Spreadsheet / VLM 都调用同一套 table normalization helper。

### 16.3 caption 绑定不应靠 prompt 隐式完成

VLM prompt 可以利用上下文，但 caption 绑定必须是显式 metadata。

### 16.4 quality 判断不应散在 checker

checker 负责验收 trace 和 evidence 完整性，不负责判断 parser block 质量。parser block 质量应该在 normalization 阶段产生：

```text
NormalizedBlockQuality
```

checker 只读取这些字段并判断是否满足某个 profile 的验收门槛。

## 17. 推荐最终实现顺序

### Step 1: schema 和 helper 先落地

新增：

```text
src/open_deep_research/ingestion/normalization/schemas.py
src/open_deep_research/ingestion/normalization/visual_normalizer.py
src/open_deep_research/ingestion/normalization/table_normalizer.py
src/open_deep_research/ingestion/normalization/caption_binder.py
src/open_deep_research/ingestion/normalization/quality.py
src/open_deep_research/ingestion/normalization/pipeline.py
```

先不要重写所有 parser。

### Step 2: 接入到 `DocumentIngestionPipeline`

唯一入口：

```text
parsed = self._adapt_parsed_document(...)
parsed = self._enhance_media_blocks(...)
parsed = self._normalize_blocks(...)
cleaned_blocks = self._clean_blocks(...)
chunks = self.chunker.chunk_blocks(...)
```

这保证所有来源都走同一套 normalization。

### Step 3: chunk metadata 传播

先改 `AdaptiveEvidenceChunker` 聚合 metadata，不改 retrieval 算法。

验收目标：

```text
visual payload 已经进入 evidence.db chunk metadata
table rows/columns 已经进入 chunk metadata
caption relation 已经进入 chunk metadata
position fields 未丢失
```

### Step 4: retrieval smoke

用小样本确认：

```text
visible text 可搜到
table data point 可搜到
caption 可搜到
chunk metadata 可回溯到 source block
```

不要第一阶段就做大规模 benchmark。

### Step 5: 前端展示再接

前端不是第一步。等 evidence.db 和 trace 已经有稳定字段后，再接：

```text
Normalization Trace
Visual Payload
Table Structure
Caption Binding
Source Position
Quality Warnings
```

否则前端只会展示一堆不稳定临时字段。

## 18. 最终验收标准

完成后应该能回答以下问题：

```text
一个 PDF table 是从 DeepDoc TSR、HTML、Markdown、Spreadsheet 还是 VLM 来的？
一个 chart 的 visible text、data points、axes labels 是否进入 chunk metadata？
一个 figure/table 的 caption 绑定到了哪个 block？
一个 chunk 的 page/bbox/positions 是否保留？
一个 VLM 输出是哪个 provider/model/prompt profile 生成的？
一个 low-quality block 为什么仍被 index 或为什么不能 cite？
前端能否从 evidence chunk 回到 source document / page / block / caption / visual payload？
```

如果这些问题答不上来，就说明只是做了“增强文本描述”，还没有完成 RAGFlow-style 强归一化层。
