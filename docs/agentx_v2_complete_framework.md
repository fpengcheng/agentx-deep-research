# AgentX v2 完整框架文档

> 生成日期：2025-06-20 | 提交：`aa04c07` | 包版本：0.0.16

## 一、项目骨架

### 入口

- `langgraph.json` → `deep_researcher.py:deep_researcher`（编译后的 StateGraph）
- 认证：`src/security/auth.py`
- Python 3.11

### 顶层 StateGraph

```
START → clarify_with_user → write_research_brief → supervisor_subgraph → final_report_generation → END
```

4 节点，3 个 Command 动态路由，1 个编译子图。

### 状态（state.py, 172 行）

- `AgentState(MessagesState)`：50+ 字段的主状态，覆盖研究全生命周期
- `SupervisorState`、`ResearcherState`：子图隔离
- `override_reducer`：自定义 reducer 控制覆盖逻辑
- 结构化输出模型：`ConductResearch`、`ResearchComplete`、`ClarifyWithUser`、`ResearchQuestion`

### 提示词（prompts.py, 511 行）

7 个模板常量：澄清、研究简报、主管、DAG 规划、覆盖面规划、研究员、压缩、最终报告。

---

## 二、配置体系（configuration.py, 2489 行）

### Configuration 类：~200 字段

| 组 | 关键字段 |
|---|---|
| 通用 | `max_structured_output_retries(3)`, `allow_clarification`, `rag_profile` |
| DAG | `enable_dag_research_planning`, `max_dag_tasks(8)`, `max_task_retries(2)`, `dag_global_timeout(600)` |
| 摄入 | `enable_fulltext_ingestion`, `enable_chunk_level_evidence`, `enable_adaptive_evidence_chunker`, `max_chunks_per_document(3)` |
| 检索 | `retrieval_ranking_profile`, `enable_llm_reranker`, `enable_retrieval_broker(True)` |
| 压缩 | `compression_l1_top_k(90)`, `l2(30)`, `l3(15)`, `max_chunks_for_task_writer(120)` |
| 验证 | `red_blue_enabled`, `red_blue_mode(standard)`, `red_blue_max_claims(50)` |
| 模型 | `research_model(deepseek-v4-pro)`, `final_report_model`, `compression_model` |
| 搜索 | `search_api(SERPER)`, `search_provider_chain`, `max_search_results(5)` |
| 记忆 | `enable_memory_recall(False)` — 已退役 |

### 5 级 RAG Profile

`baseline` → `dag_snippet` → `dag_fulltext` → `dag_fulltext_claim_bound` → `dag_fulltext_claim_bound_verified`

每级增量叠加 ~4-20 个标志位。

### 配置解析

`from_runnable_config()`：RunnableConfig > 环境变量 > 默认值。Profile 覆盖仅在未显式设置时生效。

---

## 三、DAG 引擎（engine/research_engine.py, 985 行）

### AgentXResearchEngine

```
run():
  _plan_coverage()        → CoveragePlan (LLM)
  _plan_dag()             → DAGPlan (LLM)
  _execute_dag()          → AsyncDAGExecutor
  run_dynamic_research_dag() → 动态修复（可选）
  _build_coverage_controlled_artifacts() → 覆盖面追踪 + 缺口修复 + 综合 + Writer 输入
  _execute_fallback_tasks() → 回退任务（可选）
  _write_*_artifacts()    → 各种 trace 写入
  _build_result()         → 返回 30+ 字段的状态更新 dict
```

### DAG 子模块

| 文件 | 行数 | 职责 |
|---|---|---|
| `dag/planner.py` | 283 | LLM 生成 DAGPlan；`build_fallback_dag_plan()` 兜底 |
| `dag/dag_builder.py` | 331 | DAGBuilder：验证 + 拓扑排序 + 循环检测 |
| `dag/async_executor.py` | 353 | AsyncDAGExecutor：有界并发 + 重试/降级 + 全局超时 |
| `dag/result_aggregator.py` | 417 | 聚合任务输出 → 最终上下文 + evidence rows |
| `dag/trace_logger.py` | 105 | 状态转换日志 + trace 持久化 |
| `dag/task_schema.py` | 197 | ResearchTask、TaskOutput、DAGPlan、枚举 |

### 覆盖面（coverage/）

| 文件 | 职责 |
|---|---|
| `coverage_planner.py` (116 行) | LLM 生成 CoveragePlan |
| `coverage_checker.py` (197 行) | 构建 CoverageTrace |
| `coverage_evidence_pack_builder.py` (558 行) | 构建 CoverageEvidencePack |
| `coverage_validator.py` (89 行) | 验证 + 绑定 DAG 任务 |
| `schemas.py` (82 行) | CoverageItem、CoveragePlan、CoverageTrace |

### 动态 DAG（dynamic_dag/）

| 文件 | 职责 |
|---|---|
| `orchestrator.py` (392 行) | 有界修复循环：检测 → 决策 → 创建 T_GAP 任务 → 执行 → 验证 |
| `event_detector.py` (213 行) | 从 trace 中检测覆盖面/检索/质量事件 |
| `repair_policy.py` (120 行) | 基于预算/优先级/历史决定修复策略 |
| `budget_policy.py` (81 行) | 预算追踪 + 耗尽检查 |
| `dynamic_dag_planner.py` (149 行) | 创建定向修复任务 |
| `revision_validator.py` (36 行) | 用 DAGBuilder 验证修订有效性 |

---

## 四、检索流水线

### RetrievalBroker（retrieval/broker.py, 154 行）

```
源族路由:
  web → ProviderRouter(Serper/Tavily/DuckDuckGo) → SearchProviderChain
  mcp → retrieve_mcp()
  memory → 已退役（固定 fallthrough）
  academic/code/official → ProviderRouter
```

返回 `BrokerRetrievalResult(retrieval, trace)`。每个 DAG 任务调用一次。

### ProviderRouter（evidence/provider_router.py, 232 行）

封装 `SearchClient`/`SearchProviderChain`，provider 链式回退 + 去重 + 查询规范化（380 字符上限）。

### HybridChunkRetriever（retrieval/chunk_retriever.py, 1816 行）

全功能混合检索：SQLite FTS5(BM25) + 稠密嵌入 + RRF 融合 + 标题实体评分 + LLM reranker。**仅在红蓝验证中被调用，DAG 任务检索不走这里。**

20 种排序 profile：`fts_only`、`dense_only`、`hybrid_rrf_*`、`hybrid_calibrated_*`、`hybrid_with_reranker` 等。

### 搜索抽象（search/, ~800 行）

```
SearchClient → SearchProviderChain → [SerperSearchProvider, TavilySearchProvider, DuckDuckGoSearchProvider]
                                    ├── 重试 + 错误感知回退
                                    └── 磁盘缓存（可选）
```

- `search/base.py`：SearchProvider 抽象基类
- `search/chain.py`：链式执行 + 速率限制/认证错误检测
- `search/cache.py`：确定性缓存键 + JSON 磁盘缓存
- `search/registry.py`：provider 工厂
- `search/providers/*.py`：Serper(105 行)、Tavily(113 行)、DuckDuckGo(86 行)

---

## 五、摄入流水线（ingestion/, ~3,500 行）

### DocumentIngestionPipeline（document_pipeline.py, 800 行）

`ingest_candidate()` 端到端流水线：
1. `DocumentFetcher` → HTTP 获取（直连 → 代理 → snippet 回退）
2. `HTMLParser`/`PDFParser` → 解析
3. `TextCleaner` → 清洗
4. `AdaptiveEvidenceChunker` / `TextChunker` → 分块
5. `EvidenceStore.write_document()` + `write_chunks()` → 持久化

### 解析器

| 文件 | 职责 |
|---|---|
| `html_parser.py` (241 行) | BeautifulSoup 解析，ensemble 模式多策略择优 |
| `pdf_parser.py` (381 行) | PyMuPDF 解析，页面/字节预算控制 |
| `pdf_parser_router.py` (191 行) | PyMuPDF/GROBID/Marker 路由 |
| `grobid_parser.py` (39 行) | GROBID 桩（需外部服务） |
| `marker_parser.py` (24 行) | Marker 桩（需外部命令） |

### 分块器

| 文件 | 职责 |
|---|---|
| `chunker.py` (588 行) | TextChunker（段落感知）+ AdaptiveEvidenceChunker（父/子分块） |
| `chunker_router.py` (217 行) | 分块方法路由（token/title_hierarchy/auto） |
| `chunker_title.py` (304 行) | TitleHierarchyChunker（章节感知）+ TableAwareChunker |

### 父子 Chunk

```python
# AdaptiveEvidenceChunker / ChunkerRouter
return [*parents, *children]  # 父在前，子在后

# parent: chunk_level="parent", retrieval_role="section_overview", should_cite=False
# child:  chunk_level="child",  retrieval_role="claim_evidence",   parent_chunk_id=P...
# parent.child_chunk_ids = [C0, C1, C2, ...]
```

---

## 六、证据存储（evidence/evidence_store.py, 1400 行）

### SQLite 10 张表

| 表 | 用途 |
|---|---|
| `evidence` | 候选证据行（每任务每条 chunk 一行） |
| `documents` | 源文档元数据 |
| `evidence_chunks` | 文档分块（父子同存） |
| `chunk_embeddings` | 向量嵌入 JSON 存储 |
| `retrieval_events` | 分块级检索事件 |
| `retrieval_runs` | 每任务检索尝试 |
| `compression_runs` | 每任务压缩统计 |
| `chunk_scores` | 分块评分（BM25+嵌入+MMR+来源） |
| `claims` | 验证声明 |
| `claim_support` | 声明-证据支撑关系 |
| `evidence_chunks_fts` | FTS5 虚拟表 |

### 证据入库关键路径

```python
# deep_researcher.py _persist_fulltext_evidence()
selected_chunks = ingestion.chunks[:max_chunks_per_document]  # 已改为全量
for chunk in selected_chunks:
    if legacy_rows_written >= max_chunks_total: break          # 120
    if domain_chunk_counts[domain] >= max_chunks_per_domain:  continue  # 5
    store.add_evidence(chunk_text=chunk.text, metadata={chunk_id, parent_chunk_id, ...})
```

---

## 七、压缩漏斗（evidence/compressor.py, 595 行）

### 两个入口

**`compress_evidence()`**（evidence 行）：
```
L0: is_evidence_row_writer_eligible()    来源门控
L1: _fuse_scores(embedding, keyword)     嵌入(70%)+关键词(30%) → top 90
L2: mmr_select_with_scores(λ=0.7)       MMR → top 30, must_keep=5
L3: 文档/域名/总量上限                    → top 15
```

**`compress_chunks()`**（chunk 对象）：
同 L0→L3，使用 `explain_chunk_writer_eligibility()` + source requirement。

### 关键词评分（新增）

```python
_tokenize():  CJK 单字 unigram + 拉丁词 2+ 字符
_keyword_score():  Jaccard 重叠
_fuse_scores():  0.7 * embedding + 0.3 * keyword
```

### MMR（evidence/mmr.py, 64 行）

标准贪心 MMR 算法，λ=0.7。

---

## 八、红蓝验证（verifier/, ~4,500 行）

### 流水线（verifier/pipeline.py, 907 行）

```
run_red_blue_verifier():
  1. extract_claims_for_verifier()     → 29 条声明
  2. scan_claim_risks()               → 风险标记
  3. bind_claims_to_evidence()        → HybridChunkRetriever 绑定
  4. review_claims_with_red_agent()   → Red 代理判决
  5. run_active_search_for_claims()   → 主动搜索（standard/full）
  6. generate_revision_actions()      → Blue 代理修复
  7. apply_revision_actions()         → 应用到报告
  8. build_red_blue_audit()           → 审计产物
```

### 子模块

| 文件 | 行数 | 职责 |
|---|---|---|
| `claim_extractor.py` | 550 | 启发式声明提取 + 可选 LLM 提取 |
| `evidence_binder.py` | 590 | HybridChunkRetriever + 标记解析 + FTS 回退 |
| `red_agent.py` | 435 | LLM 攻击性验证 |
| `blue_agent.py` | 212 | LLM 修复行动生成 |
| `active_search.py` | 800 | 为无支撑声明执行 web 搜索 |
| `iterative_retrieval.py` | 368 | 多轮检索验证（full 模式） |
| `audit_writer.py` | 425 | 构建完整审计产物 |
| `coverage_audit.py` | 127 | 声明到覆盖面映射 |
| `rule_scanner.py` | 90 | 基于规则的声明风险扫描 |

### schemas.py（182 行）

AtomicClaim、BoundEvidence、ClaimEvidenceBinding、RedVerdict、RevisionAction、ActiveSearchCandidate/Record/Result、IterativeRetrievalClaimRecord/Round/Result、RedBlueResult。

---

## 九、写作器（writer/, ~1,620 行）

| 文件 | 职责 |
|---|---|
| `coverage_aware_writer.py` (345 行) | 构建 `final_report_coverage_map` + writer trace |
| `claim_bound_writer.py` (406 行) | 声明-证据大纲 + 声明绑定写作上下文 |
| `citation_renderer.py` (584 行) | `[[cite:chunk_id]]` → 编号引用 + 来源格式化 |
| `insight_preflight.py` (172 行) | 报告洞察质量评估 |
| `writer_argument_input_builder.py` (35 行) | 从洞察计划构建结构化论据输入 |

---

## 十、综合与洞察（synthesis/, ~660 行）

| 文件 | 职责 |
|---|---|
| `synthesis_engine.py` (77 行) | 构建 SynthesisResult |
| `insight_plan.py` (133 行) | 生成结构化洞察计划 |
| `insight_cards.py` (280 行) | 构建分析卡片 |
| `insight_card_checker.py` (65 行) | 卡片确定性验证 |

---

## 十一、记忆模块（memory/, ~180 行，精简后）

| 文件 | 职责 |
|---|---|
| `canonicalizer.py` (86 行) | 证据去重规范化 |
| `contradiction_memory.py` (46 行) | 矛盾检测追踪 |
| `memory_trace_writer.py` (31 行) | 规范化/矛盾追踪写入 |

已删除：`memory_recall.py`、`vector_index.py`、`hybrid_retriever.py`、`schemas.py`

---

## 十二、缺口修复（gap_repair/, ~300 行）

`run_gap_repair()`：识别高优先级覆盖面缺口 → 有界检索修复 → GapRepairSummary。

---

## 十三、评测（eval/, ~1,900 行）

| 文件 | 职责 |
|---|---|
| `rag_metrics.py` (1027 行) | compute_rag_metrics()：证据利用、引用覆盖、声明支撑率等 |
| `retrieval_metrics.py` (571 行) | 每任务检索质量指标 |
| `rag_ablation.py` (269 行) | RAG 配置对比消融报告 |

---

## 十四、工具函数（utils.py, 1499 行）

**模型**：`build_chat_model()`（DeepSeek 适配）| **搜索工具**：`tavily_search`、`duckduckgo_search`、`serper_search` | **MCP**：`load_mcp_tools` | **Token**：`is_token_limit_exceeded`、`get_model_token_limit` | **结构化输出**：`get_structured_output_kwargs`、`prepare_structured_output_messages`

---

## 十五、跨模块依赖关系

```
deep_researcher.py ──→ engine ──→ dag + dynamic_dag + coverage + synthesis + writer
                    ──→ evidence (compressor, store, quality, chunker)
                    ──→ retrieval (broker, schemas, candidate providers)
                    ──→ verifier (pipeline)
                    ──→ memory (canonicalizer, contradiction)
                    ──→ configuration, prompts, utils, state, manifest

verifier ──→ retrieval/chunk_retriever ──→ evidence/evidence_store
                                         ──→ evidence/embeddings

retrieval/broker ──→ evidence/provider_router ──→ search/

ingestion ──→ evidence/evidence_store (documents + chunks)
```

---

## 十六、已删除/退役内容

| 内容 | 状态 |
|---|---|
| 同 run 记忆召回 | 已删除（`memory_recall.py` 等 5 文件） |
| `legacy/` 包 | 废弃，6 文件 3317 行 |
| GROBID/Marker 解析器 | 最小桩 |
| `enable_cross_run_memory` | 配置存在但无实现 |
| `enable_iterative_task_retrieval` | 实验性，默认关闭 |
| `enable_full_replan` | P0 禁用 |
| `red_blue_enable_iterative_retrieval` | 实验性 full 模式 |

## 十七、大规模文件清单

13 个超过 500 行的文件：`deep_researcher.py`(4019)、`configuration.py`(2489)、`chunk_retriever.py`(1816)、`evidence_store.py`(1400)、`rag_metrics.py`(1027)、`research_engine.py`(985)、`pipeline.py`(907)、`active_search.py`(800)、`document_pipeline.py`(800)、`evidence_binder.py`(590)、`compressor.py`(595)、`citation_renderer.py`(584)、`chunker.py`(588)
