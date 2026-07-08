# AgentX 借鉴 RAGFlow 的检索文本与 Tokenizer 本地化改造方案

本文档用于指导 AgentX 将当前轻量检索层升级为长期可维护的结构化检索系统。目标不是把 RAGFlow 的 tokenizer 或搜索引擎整包搬进 AgentX，而是借鉴 RAGFlow 在检索字段、中文 token、重要词加权、表格/图片检索字段和 hybrid rerank 上的成熟思路，适配到 AgentX 当前的 `DocumentBlock -> EvidenceChunkRecord -> EvidenceStore -> HybridChunkRetriever` 架构。

## 0. 执行版摘要

本轮改造的核心不是“把 RAGFlow 接进来”，而是把 RAGFlow 成熟的检索文本工程本地化到 AgentX。最终代码必须是 AgentX 自有模块，不依赖 `/Users/pcfang/deepresearch-agent-x/RAGflow` 运行。

必须完成：

- 保留 `chunk.text` 作为证据原文，只用于引用、展示、回溯和前端阅读。
- 新增独立检索文本层：`embedding_text`、`fts_text`、`token_features`。
- embedding 使用自然语言增强后的 `embedding_text`，不能使用 tokenizer 分词串。
- FTS / BM25 使用 `fts_text`，把标题、章节、摘要、表格列、图片说明、重要词系统纳入 sparse 检索。
- Hybrid ranking 使用 `token_features` 做轻量加权，重点增强中文、标题、摘要、表格、图片、指标、数字、论文结构查询。
- embedding cache 必须感知 `embedding_text_hash` 或 builder version，避免检索文本变化后复用旧向量。
- Red-Blue / claim binding / writer / frontend 仍以原文 chunk 为引用依据，不能把检索增强词污染到报告引用。

明确不做：

- 不把 RAGFlow 的 Elasticsearch / Infinity / tenant / storage runtime 搬进 AgentX。
- 不让 embedding 模型吃 `content_ltks`、`content_sm_ltks` 这类分词字段。
- 不把检索增强文本展示给用户当作原文。
- 不为了兼容旧实现保留两套并行检索语义；旧路径只作为迁移 fallback。

验收通过标准：

- 上传 PDF / DOCX / HTML / Markdown / CSV / XLSX 后，chunk metadata 中能看到结构化 `retrieval_text`。
- 查询“摘要、方法、结果、表格、指标、图片、对比”等意图时，命中的 chunk 能明显使用标题、章节、表格、图片描述和重要词。
- embedding provider 收到的是 `embedding_text`，不是原始 `chunk.text`，也不是 tokenizer 输出。
- FTS 命中可以来自 `fts_text` 中的结构化字段，但最终报告引用仍回到原始 chunk。
- 修改 builder 规则后旧 embedding cache 不会静默复用。
- DRB-69 端到端不退化，且 retrieval trace 能解释 enhanced text / token feature 对排序的影响。

## 1. 结论

AgentX 当前检索层不是粗制滥造，已经具备：

- SQLite FTS5 + BM25。
- chunk embedding 缓存。
- hybrid ranking profiles。
- source filtering。
- TOC enhance。
- section context expansion。
- parent chunk expansion。
- table / visual intent boost。

但当前检索文本构造仍偏朴素：

- FTS 主要使用 `title + chunk.text`。
- embedding 主要使用 `chunk.text`。
- 解析阶段产生的 paper / table / image / caption / section metadata 没有系统进入检索字段。
- 中文 sparse 检索主要靠 simple bigram，不是成熟 tokenizer。
- RAGFlow 式 `title_tks / content_ltks / content_sm_ltks / important_kwd / important_tks / question_tks` 这类字段化检索特征还没有本地化。

长期正确方向：

```text
chunk.text
    只作为证据原文，用于引用、展示、回溯。

retrieval_text.embedding_text
    给 dense embedding 模型看的自然语言增强文本。

retrieval_text.fts_text
    给 SQLite FTS5 / BM25 的检索增强文本。

retrieval_text.token_features
    给 hybrid ranking / rerank 的结构化 token 特征。
```

不要让 embedding 直接吃 RAGFlow tokenizer 输出的分词串。embedding 应吃自然语言增强文本；RAGFlow tokenizer 思路主要用于 sparse retrieval 和 hybrid ranking。

## 2. RAGFlow 源码参考位置

本方案基于本地 RAGFlow 源码阅读，主要参考：

- `/Users/pcfang/deepresearch-agent-x/RAGflow/ragflow/rag/nlp/rag_tokenizer.py`
  - `RagTokenizer.tokenize()`
  - `RagTokenizer.fine_grained_tokenize()`
  - `tradi2simp`
  - `strQ2B`
  - `tag`
  - `freq`
- `/Users/pcfang/deepresearch-agent-x/RAGflow/ragflow/rag/nlp/__init__.py`
  - `tokenize()`
  - `tokenize_chunks()`
  - `tokenize_table()`
  - `doc_tokenize_chunks_with_images()`
  - `attach_media_context()`
- `/Users/pcfang/deepresearch-agent-x/RAGflow/ragflow/rag/nlp/query.py`
  - `FulltextQueryer.query_fields`
  - `question()`
  - query token weighting
  - synonym expansion
  - fine-grained token fallback
- `/Users/pcfang/deepresearch-agent-x/RAGflow/ragflow/rag/nlp/search.py`
  - `rerank()`
  - token similarity + vector similarity hybrid rerank
  - title / important / question token weighting
- `/Users/pcfang/deepresearch-agent-x/RAGflow/ragflow/rag/app/paper.py`
  - paper title / author / abstract / table tokenization
  - abstract `important_kwd`
- `/Users/pcfang/deepresearch-agent-x/RAGflow/ragflow/rag/app/naive.py`
  - general document chunk tokenization
- `/Users/pcfang/deepresearch-agent-x/RAGflow/ragflow/rag/app/table.py`
  - table-focused retrieval text construction

AgentX 当前相关源码：

- `src/open_deep_research/evidence/evidence_store.py`
  - FTS table: `evidence_chunks_fts`
  - `_normalize_fts_text()`
  - `_fts_tokens()`
  - `search_chunks_fts()`
  - `write_chunks()`
- `src/open_deep_research/retrieval/chunk_retriever.py`
  - `HybridChunkRetriever.retrieve()`
  - `_embed_query_and_chunks_with_cache()`
  - `_final_score()`
  - table / visual intent boost
  - section context expansion
  - parent expansion
- `src/open_deep_research/ingestion/chunker.py`
  - `_block_retrieval_text()`
  - `_build_chunk()`
- `src/open_deep_research/ingestion/document_blocks.py`
  - `DocumentBlock.to_chunk_metadata()`
- `src/open_deep_research/ingestion/paper_parser.py`
  - paper role / abstract / important keyword metadata
- `src/open_deep_research/ingestion/media_enhancer.py`
  - VLM visual descriptions

## 3. RAGFlow 做法和 AgentX 当前做法的核心区别

### 3.1 AgentX 当前更像“chunk 原文检索”

当前主路径：

```text
DocumentBlock.text
    -> EvidenceChunkRecord.text
    -> evidence_chunks_fts.title/text
    -> embedding(chunk.text)
```

当前 FTS 写入：

```text
title + normalized chunk.text
```

当前 embedding 输入：

```text
chunk.text
```

表格/图片如果有 `image_description`，`_block_retrieval_text()` 会把 `Visual description: ...` 拼进 chunk text，但整体仍是单一文本视角。

### 3.2 RAGFlow 更像“字段化检索特征”

RAGFlow 不是只存正文，它会生成多组检索字段：

```text
content_with_weight
content_ltks
content_sm_ltks
title_tks
title_sm_tks
important_kwd
important_tks
question_tks
doc_type_kwd
position_int
```

RAGFlow query 字段权重示例：

```text
title_tks^10
title_sm_tks^5
important_kwd^30
important_tks^20
question_tks^20
content_ltks^2
content_sm_ltks
```

RAGFlow rerank 会综合：

```text
token similarity
vector similarity
rank feature
```

并且 token similarity 不是只看正文，标题、问题词、重要词会被重复或加权。

### 3.3 差异带来的实际影响

如果用户问：

```text
这篇文档摘要讲了什么？
```

AgentX 当前主要依赖正文里出现“摘要/summary”等词，或者 embedding 语义相近。

RAGFlow 思路会让 abstract chunk 带有：

```text
important_kwd = ["abstract", "summary", "summarize", "总结", "概括"]
```

所以更容易命中摘要块。

如果用户问：

```text
表格里哪些指标变化最大？
```

AgentX 当前主要依赖表格转出的文本和视觉描述。

RAGFlow 思路会进一步强化：

```text
table columns
caption
metric names
numeric terms
table intent keywords
```

所以表格类问题更容易命中 table chunk。

如果用户问：

```text
Clearview AI 和普通图像搜索有什么不同？
```

AgentX 当前依赖 chunk text + embedding。

RAGFlow 思路会同时利用：

```text
title tokens
content tokens
important keywords
fine-grained Chinese tokens
entity tokens
```

排序会更稳。

## 4. 改造目标

本地化改造目标：

1. 保持 `chunk.text` 纯净。
   - 用于引用。
   - 用于前端展示。
   - 用于 evidence 原文回溯。
2. 新增独立 retrieval text 层。
   - `embedding_text`
   - `fts_text`
   - `token_features`
   - `important_terms`
3. 让 DeepDoc / paper parser / table parser / VLM media enhancer 的结构化结果进入检索。
4. 让中文检索从 simple bigram 升级为可维护 tokenizer。
5. 让 sparse retrieval、dense retrieval、hybrid ranking 分工清楚。
6. 不把 RAGFlow tenant / storage / task runtime 引入 AgentX。
7. 不直接依赖 sibling `/Users/pcfang/deepresearch-agent-x/RAGflow`。

## 5. 新增本地模块设计

建议新增：

```text
src/open_deep_research/retrieval/text_builder.py
src/open_deep_research/retrieval/tokenizer.py
src/open_deep_research/retrieval/field_weights.py
src/open_deep_research/retrieval/token_feature_ranker.py
```

也可以把 builder 放在 `ingestion/` 下，因为 retrieval text 应在 chunk 写库前生成：

```text
src/open_deep_research/ingestion/retrieval_text_builder.py
```

推荐最终结构：

```text
src/open_deep_research/retrieval/tokenizer.py
src/open_deep_research/retrieval/field_weights.py
src/open_deep_research/retrieval/token_feature_ranker.py
src/open_deep_research/ingestion/retrieval_text_builder.py
```

理由：

- tokenizer / ranking 属于 retrieval。
- builder 在 ingestion 阶段执行，负责把 document + chunk + metadata 折成检索文本。

## 6. 数据结构

新增 Pydantic 或 dataclass：

```python
class RetrievalTextPayload:
    display_text: str
    embedding_text: str
    fts_text: str
    token_features: dict[str, list[str]]
    important_terms: list[str]
    builder_version: str
    source_fields: dict[str, str]
```

写入 chunk metadata：

```json
{
  "retrieval_text": {
    "display_text": "...",
    "embedding_text": "...",
    "fts_text": "...",
    "important_terms": [],
    "token_features": {
      "title_tks": [],
      "title_sm_tks": [],
      "section_tks": [],
      "content_ltks": [],
      "content_sm_ltks": [],
      "important_kwd": [],
      "important_tks": [],
      "table_tks": [],
      "visual_tks": [],
      "entity_tks": [],
      "numeric_tks": []
    },
    "builder_version": "agentx-retrieval-text-v1"
  }
}
```

第一阶段不改 DB schema。长期可以新增表：

```sql
CREATE TABLE chunk_retrieval_texts (
    chunk_id TEXT PRIMARY KEY,
    embedding_text TEXT NOT NULL,
    fts_text TEXT NOT NULL,
    token_features_json TEXT,
    important_terms_json TEXT,
    builder_version TEXT NOT NULL,
    embedding_text_hash TEXT NOT NULL,
    fts_text_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
```

## 7. RetrievalTextBuilder 设计

Builder 输入：

```text
DocumentRecord
EvidenceChunkRecord
DocumentBlock-derived metadata
paper metadata
table metadata
image metadata
VLM description
source metadata
```

Builder 输出：

```text
embedding_text
fts_text
token_features
important_terms
```

### 7.1 embedding_text

原则：

- 必须是自然语言。
- 不使用分词串。
- 不重复过度。
- 不污染原文。
- 控制长度，避免 embedding provider 报 input too long。

通用模板：

```text
Document: {document.title}
Source type: {document.source_family}
Source quality: {document.source_quality_tier}
Section: {chunk.section_title or section_path}
Block type: {block_type}
Page: {page_num}

Content:
{chunk.text}
```

论文 abstract：

```text
Document: {title}
Document type: academic_or_report_pdf
Section: Abstract
Block type: abstract

This chunk is the abstract or summary of the document.

Content:
{abstract text}
```

表格：

```text
Document: {title}
Section: {section}
Block type: table
Caption: {caption}
Columns: {columns}

Table content:
{table markdown or normalized table text}

Visual description:
{image_description}
```

图片：

```text
Document: {title}
Section: {section}
Block type: figure
Caption: {caption}

Visual description:
{image_description}

Nearby text:
{nearby text if available}
```

### 7.2 fts_text

原则：

- 服务 sparse retrieval。
- 可重复重要字段模拟权重。
- 可加入 tokenized / fine-grained text。
- 可以包含 title、section、caption、important terms、table columns。
- 不用于展示。

第一阶段使用单列 FTS 增强文本：

```text
{chunk.text}

TITLE:
{title repeated 5x}

SECTION:
{section repeated 4x}

IMPORTANT:
{important_terms repeated 8x}

CAPTION:
{caption repeated 4x}

TABLE_FIELDS:
{table columns repeated 5x}

TOKENS:
{content_ltks}
{content_sm_ltks}
```

长期改成 FTS 多列：

```sql
CREATE VIRTUAL TABLE evidence_chunks_fts USING fts5(
    chunk_id UNINDEXED,
    document_id UNINDEXED,
    title,
    section,
    important,
    caption,
    table_fields,
    content,
    fine_tokens
);
```

然后 query 时按字段组合评分，或者对各列分别 BM25 后融合。

### 7.3 token_features

推荐字段：

```json
{
  "title_tks": [],
  "title_sm_tks": [],
  "section_tks": [],
  "content_ltks": [],
  "content_sm_ltks": [],
  "important_kwd": [],
  "important_tks": [],
  "table_tks": [],
  "visual_tks": [],
  "entity_tks": [],
  "numeric_tks": [],
  "source_tks": []
}
```

用途：

- hybrid ranking 加权。
- query intent boost。
- table / visual / abstract / method section 命中。
- verifier claim binding 精确实体命中。

## 8. 本地 tokenizer 设计

不直接引入 RAGFlow `infinity.rag_tokenizer` 作为硬依赖。第一阶段实现轻量本地 tokenizer。

### 8.1 输入归一

基础归一：

- lowercase 英文。
- Unicode NFKC。
- 全角转半角。
- 简单繁简转换可后续加入。
- URL / DOI / arXiv / 年份 / 百分比 / 货币 / 版本号保护。

### 8.2 英文 token

规则：

- `[A-Za-z0-9][A-Za-z0-9._+-]*`
- 保留模型名：`qwen3-vl-flash`、`gpt-5`、`glm-4.6v`。
- 保留组织名片段：`clearview`、`openai`、`z.ai`。

### 8.3 中文 token

第一阶段：

- 连续中文串。
- 2-gram。
- 3-gram。
- 数字 + 中文单位组合。

示例：

```text
人工智能治理
```

输出：

```text
人工智能治理
人工 工智 智能 能治 治理
人工 工智能 智能治 能治理
```

为了控制噪声：

- 长中文串最多生成前 N 个 gram。
- 对标题、section、important terms 的 grams 权重更高。
- 对普通正文 grams 权重较低。

### 8.4 表格 token

从 metadata / table payload 中提取：

- columns。
- header rows。
- row labels。
- units。
- numeric terms。
- caption。
- source sheet。

### 8.5 视觉 token

从 image / figure metadata 提取：

- caption。
- VLM description keywords。
- `figure`
- `chart`
- `trend`
- `diagram`
- `image`
- 中文：`图`、`图片`、`图表`、`趋势`、`结构图`、`流程图`。

### 8.6 Paper token

从 paper parser metadata 提取：

- title。
- authors。
- abstract role。
- keywords。
- section headings。
- references role。

abstract chunk important terms：

```text
abstract
summary
summarize
overview
摘要
总结
概括
要点
```

methods chunk：

```text
method
methods
methodology
approach
方法
实验
设计
流程
```

results chunk：

```text
result
results
finding
evaluation
结果
发现
评估
指标
```

## 9. EvidenceStore 改造

### 9.1 写 chunks 时使用 fts_text

当前：

```python
INSERT INTO evidence_chunks_fts (... title, text)
VALUES (... normalize(title), normalize(chunk.text))
```

改为：

```python
retrieval_text = chunk.metadata.get("retrieval_text") or {}
fts_text = retrieval_text.get("fts_text") or chunk.text
```

写入：

```text
title = normalized title field
text = normalized fts_text
```

### 9.2 兼容旧 chunk

如果 chunk 没有 retrieval_text：

```text
fallback to chunk.text
```

这样旧数据不崩。

### 9.3 重建 FTS 工具

新增脚本：

```text
scripts/rebuild_retrieval_text.py
scripts/rebuild_evidence_fts.py
```

用途：

- 对已有 workspace / evidence.db 重新生成 retrieval_text。
- 重建 FTS。
- 可选择是否重新生成 embeddings。

## 10. Embedding 改造

### 10.1 embedding 输入改为 embedding_text

当前：

```python
embed_texts([chunk.text for chunk in chunks])
```

改为：

```python
embed_texts([embedding_text_for(chunk) for chunk in chunks])
```

fallback：

```python
def embedding_text_for(chunk):
    retrieval_text = chunk.metadata.get("retrieval_text") or {}
    return retrieval_text.get("embedding_text") or chunk.text
```

### 10.2 embedding cache key

当前缓存 key 主要是：

```text
chunk_id + provider + model
```

长期应加入 text hash 或 builder version，避免 embedding_text 改了但缓存仍旧。

推荐升级为：

```text
chunk_id
embedding_provider
embedding_model
embedding_text_hash
builder_version
```

第一阶段可保守处理：

- metadata 里保存 `embedding_text_hash`。
- 如果 hash 变化，删除旧 embedding 或写新 version。

### 10.3 embedding text 长度限制

需要保留现有输入长度保护：

- user query: 3000 chars。
- claim verifier binding: query max + 300。
- generic chunk: 6000 chars 或配置项。

如果 `embedding_text` 太长：

```text
title + section + important context + first N chars content + visual/caption summary
```

不要直接截掉最前面的 metadata。

## 11. Hybrid ranking 改造

新增：

```text
TokenFeatureRanker
```

输入：

```text
query
chunk.token_features
query_intent
```

输出：

```text
token_feature_score
token_feature_reasons
```

### 11.1 query intent

轻量规则：

```text
abstract_intent:
  摘要 / 总结 / 概括 / abstract / summary / overview

table_intent:
  表 / 表格 / 指标 / 数据 / 对比 / 增长 / 下降 / trend / metric

visual_intent:
  图 / 图片 / 图表 / 趋势图 / figure / chart / diagram

method_intent:
  方法 / 如何 / 流程 / 实验 / method / methodology / approach

result_intent:
  结果 / 发现 / 结论 / evaluation / result / finding
```

### 11.2 scoring

第一阶段简单加分：

```text
title overlap
section overlap
important_kwd overlap
table_tks overlap
visual_tks overlap
entity_tks overlap
numeric_tks overlap
```

最终进入 `_final_score()`：

```text
final =
  existing final score
  + token_feature_boost
```

第二阶段把它作为一个正式 component：

```text
final =
  sparse_weight * bm25
  + dense_weight * embedding
  + token_feature_weight * token_feature_score
  + source_weight * source_quality
  + structure_weight * structure_score
```

## 12. Claim Binding / Red-Blue 适配

Red-Blue claim binding 当前容易遇到两个问题：

- claim 文本过长。
- dense candidate pool 过大时 provider 压力大。

改造后：

1. claim query 先生成 `VerificationQuery`。
2. FTS candidate 使用 `fts_text`。
3. dense rerank 使用 `embedding_text`。
4. token_feature_score 强化实体、数字、年份、section role。
5. 不把 citation 文本单独入 chunk embedding。
6. red-blue 默认仍应 bounded candidate pool，不全库 dense。

claim binding 更适合：

```text
FTS candidate retrieval
  -> token/entity/year/numeric filter
  -> bounded dense rerank
  -> citation-safe evidence binding
```

## 13. 和 DeepDoc / VLM / Paper Parser 的结合

本改造的价值在于吃到前面解析增强成果。

### 13.1 Paper parser

利用：

- `paper.role`
- abstract block。
- section heading。
- keywords。
- references。
- title。

生成：

```text
important_kwd
section_tks
embedding_text section context
```

### 13.2 Table

利用：

- `table.html`
- `table.markdown`
- `table.columns`
- `table.header_rows`
- `table.caption`
- `row_range`
- `source_sheet`

生成：

```text
table_tks
numeric_tks
caption_tks
table-aware embedding_text
```

### 13.3 Image / Figure

利用：

- `image_description`
- VLM output。
- caption。
- position。
- nearby section。

生成：

```text
visual_tks
caption_tks
visual-aware embedding_text
```

## 14. 前端和 API 影响

第一阶段不需要前端强改。

可在 chunk / evidence debug 面板增加：

- embedding text preview。
- FTS text preview。
- token features。
- important terms。
- retrieval text builder version。

前端不能默认展示完整 `fts_text`，因为它可能有重复词和检索增强噪声。默认展示仍用 `chunk.text`。

推荐展示：

```text
Evidence 原文
Retrieval features
  - Title tokens
  - Important terms
  - Section terms
  - Table terms
  - Visual terms
```

## 15. 实施阶段

### Phase 0: Audit

目标：

- 固定当前检索行为基线。
- 选 5-10 个真实查询作为 smoke set。

任务：

1. 记录当前 `chunk.text -> FTS -> embedding` 路径。
2. 记录当前 DRB-69 检索命中。
3. 记录本地上传 PDF 的摘要、表格、图片查询命中。
4. 导出当前 retrieval trace。

产出：

```text
docs/agentx_retrieval_text_baseline_audit.md
data/retrieval_text_eval/baseline/
```

### Phase 1: RetrievalTextBuilder

目标：

- 不改检索行为，只生成 metadata。

任务：

1. 新增 tokenizer。
2. 新增 RetrievalTextBuilder。
3. chunk 写库前生成 `metadata.retrieval_text`。
4. 增加单元测试。
5. 增加真实 PDF / DOCX / HTML / XLSX smoke。

验收：

- chunk.text 不变。
- metadata 有 retrieval_text。
- paper abstract 有 important terms。
- table 有 table terms。
- image 有 visual terms。

### Phase 2: FTS 使用 fts_text

目标：

- sparse retrieval 使用检索增强文本。

任务：

1. EvidenceStore.write_chunks 改用 `fts_text`。
2. 旧 chunk fallback 到 `chunk.text`。
3. 增加 FTS 重建脚本。
4. 增加摘要、表格、图片查询命中测试。

验收：

- “摘要/总结/概括”能更稳定命中 abstract chunk。
- “表格/指标/对比”能更稳定命中 table chunk。
- “图/趋势/图片”能更稳定命中 image/figure chunk。
- 普通文本查询无明显退化。

### Phase 3: Embedding 使用 embedding_text

目标：

- dense retrieval 看到自然语言结构上下文。

任务：

1. `_embed_query_and_chunks_with_cache()` 改用 `embedding_text`。
2. 增加 `embedding_text_hash`。
3. cache invalidation 支持 builder version。
4. 过长 embedding_text 安全裁剪。

验收：

- embedding 不再直接只吃 chunk.text。
- chunk.text 不被污染。
- cache 命中逻辑正确。
- provider 调用次数可控。

### Phase 4: TokenFeatureRanker

目标：

- hybrid ranking 使用字段化 token features。

任务：

1. 实现 query intent。
2. 实现 token feature overlap scoring。
3. 接入 `_final_score()` 或现有 boost layer。
4. 输出 score components。

验收：

- 摘要问题提升 abstract chunk。
- 表格问题提升 table chunk。
- 图像问题提升 figure/image chunk。
- 方法问题提升 Methods/方法 section。
- claim binding 更偏向实体、年份、数字匹配 chunk。

### Phase 5: Multi-column FTS

目标：

- 从重复词模拟权重升级为字段化 sparse retrieval。

任务：

1. 新建 FTS schema。
2. 写入 title / section / important / caption / table_fields / content / fine_tokens。
3. 实现字段级 BM25 或多查询融合。
4. 提供 migration/rebuild。

验收：

- 字段权重可调。
- title/important/caption 命中能显著提升排序。
- 中文 query 不因 bigram 噪声过度召回。

## 16. 验证方案

### 16.1 单元测试

新增：

```text
tests/retrieval/test_agentx_tokenizer.py
tests/retrieval/test_retrieval_text_builder.py
tests/retrieval/test_token_feature_ranker.py
```

覆盖：

- 中英文混合 token。
- 数字 / 年份 / 百分比 / DOI / model name。
- Chinese 2-gram / 3-gram。
- paper abstract important terms。
- table columns。
- visual description。
- embedding_text natural language format。
- fts_text enhancement。

### 16.2 集成测试

覆盖：

- PDF paper。
- PDF table。
- image-only or figure PDF。
- DOCX。
- HTML。
- XLSX / CSV。

检查：

- `chunk.metadata.retrieval_text`。
- FTS 写入使用 `fts_text`。
- embedding 使用 `embedding_text`。
- chunk.text 未变化。

### 16.3 真实查询 smoke

最小集合：

```text
摘要类:
  这篇文档的摘要讲了什么？

表格类:
  表格里对比了哪些指标？

图像类:
  图中展示了什么趋势？

论文方法:
  这篇论文/报告的方法是什么？

结果结论:
  主要发现和结论是什么？

实体对比:
  Clearview AI 和普通图像搜索有什么区别？
```

### 16.4 DRB-69 端到端

只跑 DRB-69：

- before / after retrieval trace diff。
- selected chunk ids。
- citation binding。
- report quality。
- provider call counts。

### 16.5 性能与成本

记录：

- FTS candidate count。
- dense candidate count。
- embedding cache hits / misses。
- embedding provider calls。
- retrieval latency。
- DB size 增量。

## 17. 风险和规避

### 17.1 fts_text 噪声变大

风险：

- 重复词模拟权重可能增加噪声。

规避：

- 每类字段设置最大 token 数。
- important terms 去重。
- content_sm_tokens 限长。
- query intent 才启用 table/visual 强 boost。

### 17.2 embedding_text 太长

风险：

- provider input too long。
- 成本增加。

规避：

- embedding_text builder 做预算。
- 标题/section/important 保留。
- content 截断。
- table 大文本只保留 header + top rows + summary。

### 17.3 cache 失效

风险：

- embedding_text 改了，旧 embedding 仍被复用。

规避：

- 加 `embedding_text_hash`。
- cache key 加 builder version。
- 提供 rebuild script。

### 17.4 引用污染

风险：

- 检索增强文本被用于报告引用。

规避：

- writer / citation / frontend 永远使用 `chunk.text`。
- retrieval_text 只用于 retrieval。

### 17.5 过度照搬 RAGFlow

风险：

- 引入 RAGFlow tenant/storage/search engine runtime，项目复杂度失控。

规避：

- 只借鉴字段和 tokenizer 思路。
- 不引入 sibling runtime dependency。
- 直接移植代码时保留 Apache 2.0 attribution。

## 18. License 和来源说明

RAGFlow 使用 Apache License 2.0。若直接移植 RAGFlow 源码片段，需要在 AgentX 对应文件头或函数注释中保留：

```text
Adapted from RAGFlow, Apache License 2.0.
Source: <RAGFlow source path>
Modifications: adapted to AgentX retrieval text / EvidenceChunkRecord architecture.
```

如果只是借鉴思想而不是复制源码，应在文档中保留源码参考位置即可。

本方案建议：

- 第一阶段自主实现轻量 tokenizer，不直接复制 `infinity.rag_tokenizer`。
- 若后续复制 RAGFlow token weighting / query logic，需要明确 attribution。

## 19. 最终目标状态

改造完成后，AgentX 检索链路应变为：

```text
Parser / DeepDoc / VLM
    -> DocumentBlock
    -> normalization
    -> EvidenceChunkRecord(text = original evidence text)
    -> RetrievalTextBuilder
        -> embedding_text
        -> fts_text
        -> token_features
    -> EvidenceStore
        -> evidence_chunks
        -> evidence_chunks_fts
        -> chunk_embeddings
    -> HybridChunkRetriever
        -> FTS/BM25 over fts_text
        -> dense embedding over embedding_text
        -> token_feature_score
        -> source / section / table / visual boosts
    -> evidence context
    -> claim binding / writer / frontend
```

质量目标：

- 原文引用不被检索增强污染。
- 中文检索明显强于 simple bigram。
- abstract / table / figure / method / result 查询能稳定命中特定结构 chunk。
- embedding 成本可控。
- chunk embedding 缓存可靠。
- DRB-69 不退化。
- 上传 PDF/DOCX/HTML/XLSX/CSV 后真实检索可验证。

## 20. 推荐下一步

下一步最合理执行顺序：

1. 实现 Phase 1：`RetrievalTextBuilder` + lightweight tokenizer，只写 metadata，不改变检索行为。
2. 用真实上传 PDF 和已有小样本数据确认 metadata 质量。
3. 再切 Phase 2：FTS 使用 `fts_text`。
4. 再切 Phase 3：embedding 使用 `embedding_text`。
5. 最后做 token feature scoring。

这样风险最低，也能逐步证明收益。
