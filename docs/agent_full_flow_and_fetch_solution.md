# AgentX v2 — 项目全流程文档

> **生成时间:** 2026-06-13  
> **说明:** 本文档纯描述当前代码实现，不含方案建议。

---

## 源代码文件总览（112 个文件）

```
src/open_deep_research/
├── deep_researcher.py          (3000行) 主 LangGraph 流程
├── state.py                    状态定义
├── configuration.py             (~2000行) 可配置项(~100个开关)
├── prompts.py                  所有 LLM 提示词
├── utils.py                    (~1550行) 工具函数
├── manifest.py                 运行清单生成
│
├── engine/                     AgentX v2 研究引擎
│   └── research_engine.py      覆盖规划→DAG→合成→洞察→写入 全流程编排
│
├── dag/                        静态 DAG 计划与执行
│   ├── task_schema.py          任务数据结构
│   ├── planner.py              LLM 生成 DAG 计划
│   ├── dag_builder.py          验证与构建运行时任务
│   ├── async_executor.py       依赖感知并发执行器
│   ├── result_aggregator.py    结果聚合
│   └── trace_logger.py         日志追踪
│
├── dynamic_dag/                动态 DAG 修订（初次执行后的补充任务）
│   ├── orchestrator.py         动态编排
│   ├── event_detector.py       事件检测
│   ├── dynamic_dag_planner.py  动态规划
│   ├── repair_policy.py        修复策略
│   ├── revision_validator.py   修订验证
│   ├── budget_policy.py        预算控制
│   └── schemas.py / trace_writer.py
│
├── coverage/                   覆盖规划与检查
│   ├── coverage_planner.py     LLM 生成覆盖项
│   ├── coverage_checker.py     对照 DAG 结果检查覆盖完整性
│   ├── coverage_validator.py   验证覆盖计划
│   ├── coverage_evidence_pack_builder.py  证据打包
│   └── schemas.py / trace_writer.py
│
├── retrieval/                  源感知检索
│   ├── broker.py               RetrievalBroker 路由
│   ├── schemas.py              检索请求/响应/追踪 数据结构
│   ├── chunk_retriever.py      (1300行) HybridChunkRetriever + 16种排序策略
│   ├── source_policy.py        源策略 (YAML + 规则)
│   ├── query_constraints.py    查询约束推断
│   ├── query_repair.py         查询修复
│   ├── evidence_task.py        证据任务决策
│   ├── retrieval_evaluator.py  LLM 证据质量评估
│   ├── broker_trace_writer.py  追踪写入
│   └── providers/              候选提供者
│       ├── candidate.py        Web/Academic/Code/OfficialDoc
│       ├── mcp_provider.py     MCP 工具
│       ├── memory_provider.py  记忆召回
│       └── base.py
│
├── search/                     统一搜索抽象层（新增）
│   ├── schema.py               SearchRequest/SearchResult/SearchResponse
│   ├── errors.py               九级错误体系 + FALLBACK_ERRORS
│   ├── base.py                 SearchProvider 抽象类
│   ├── chain.py                ProviderChain fallback
│   ├── registry.py             提供者注册工厂
│   ├── cache.py                文件缓存 (SHA256 key, 7天TTL)
│   └── providers/
│       ├── serper.py           Serper (Google Search)
│       ├── tavily.py           Tavily
│       └── duckduckgo.py      DuckDuckGo
│
├── evidence/                   证据存储与压缩
│   ├── schema.py               证据/检索 数据结构
│   ├── search_provider.py      搜索提供者实现
│   ├── provider_router.py      提供者路由+重试
│   ├── evidence_store.py       SQLite 持久化
│   ├── chunker.py              搜索结果分块
│   ├── compressor.py           三重压缩 (L1→L2→L3)
│   ├── mmr.py                  最大边际相关多样性
│   ├── embedding.py            嵌入相似度
│   ├── embeddings.py           嵌入提供者 (Mock/OpenAI兼容)
│   ├── quality.py              证据质量
│   ├── source_gate.py          来源门控
│   ├── sufficiency.py          充分性检查
│   ├── document_models.py      文档数据模型
│   └── *trace.py               多种追踪写入器
│
├── ingestion/                  文档摄取
│   ├── document_pipeline.py    摄取管线主入口
│   ├── fetcher.py              HTTP 下载（双通道直连+代理）
│   ├── html_parser.py          BeautifulSoup + markdownify
│   ├── pdf_parser.py           PyMuPDF
│   ├── pdf_parser_router.py    GROBID/Marker/PyMuPDF 路由
│   ├── grobid_parser.py        GROBID 科学PDF
│   ├── marker_parser.py        Marker 布局PDF
│   ├── chunker.py              自适应分块 (父/子)
│   ├── text_cleaner.py         文本清洗
│   ├── document_blocks.py      结构化文档块
│   ├── canonicalize.py         URL 规范化
│   ├── url_policy.py           URL 策略
│   ├── snippet_fallback.py     片段回退
│   ├── fetch_observability.py  抓取可观测性
│   └── cache/bad_url_cache.py  不良URL缓存
│
├── gap_repair/                 覆盖差距修复
│   └── engine.py               检索→证据补充
│
├── synthesis/                  跨任务综合
│   ├── synthesis_engine.py     覆盖级综合引擎
│   ├── insight_plan.py         洞察规划
│   ├── insight_cards.py        洞察卡片
│   ├── insight_card_checker.py 卡片确定性检查
│   └── schemas.py / trace_writer.py
│
├── writer/                     最终报告生成
│   ├── claim_bound_writer.py   声明界限写作
│   ├── coverage_aware_writer.py 覆盖感知写作
│   ├── citation_renderer.py    引用渲染 ([[cite:chunk_id]]→[1])
│   ├── insight_preflight.py    洞察预检
│   └── trace_writer.py
│
├── verifier/                   Red-Blue 验证
│   ├── pipeline.py             run_red_blue_verifier 主流程
│   ├── red_agent.py            LLM 红色审查
│   ├── blue_agent.py           蓝色修订
│   ├── claim_extractor.py      声明提取
│   ├── evidence_binder.py      证据绑定
│   ├── rule_scanner.py         规则扫描
│   ├── active_search.py        主动搜索
│   ├── iterative_retrieval.py  多轮迭代检索
│   ├── revision_action.py      修订应用
│   ├── audit_writer.py         审计写入
│   ├── coverage_audit.py       覆盖审计
│   └── schemas.py
│
├── eval/                       评估指标
│   ├── retrieval_metrics.py    BEIR 风格指标
│   ├── rag_metrics.py          RAG 特定指标
│   └── rag_ablation.py         消融分析
│
├── memory/                     证据记忆
│   ├── memory_recall.py        历史证据召回
│   ├── canonicalizer.py        证据规范
│   ├── contradiction_memory.py 矛盾检测
│   ├── hybrid_retriever.py     混合检索占位
│   ├── vector_index.py         向量索引
│   └── schemas.py / trace_writer.py
│
├── reliability/                提供者可靠性
│   └── policy.py               健康+错误+回退追踪
│
└── task_search/                任务搜索评估
    └── evaluator.py            LLM 评估+决策
```

---

## 一、配置层

### 文件: `configuration.py` (~2000行)

所有配置通过 `Configuration` Pydantic 模型管理，约 100 个可切换字段。配置来源优先级：

```
RunnableConfig (configurable dict) → 环境变量 → 默认值
```

**五大 `rag_profile` 预设：**

| Profile | 含义 |
|---------|------|
| `baseline` | 无 DAG，无 RAG，纯旧式 supervisor |
| `dag_snippet` | DAG + 代码片段级证据 |
| `dag_fulltext` | + 全文摄取 + chunk + 混合检索 |
| `dag_fulltext_claim_bound` | + 声明界限写作 + chunk 引用 |
| `dag_fulltext_claim_bound_verified` | + Red-Blue 全验证 |

**搜索相关字段：**
- `search_api`: `SearchAPI` 枚举 (ANTHROPIC/OPENAI/DUCKDUCKGO/TAVILY/SERPER/NONE)
- `search_provider`: 字符串，主搜索提供者 (默认 `"serper"`)
- `search_provider_fallbacks`: 备选列表 (默认 `["duckduckgo", "local_mock"]`)
- `search_provider_chain`: 提供者链 (默认 `["serper", "tavily", "duckduckgo"]`)

**模型字段（5 个独立 LLM 角色）：**
- `research_model`: 主管+研究者 (默认 `deepseek:deepseek-v4-pro`)
- `summarization_model`: 网页摘要 (默认 `deepseek:deepseek-v4-flash`)
- `compression_model`: 研究压缩 (默认 `deepseek:deepseek-v4-pro`)
- `final_report_model`: 最终报告 (默认 `deepseek:deepseek-v4-pro`)
- `task_search_model`: 搜索评估 (默认 None，走 research_model)

**嵌入字段：**
- `embedding_provider`: `"openai_compatible"` (默认 DashScope text-embedding-v4)
- `embedding_model`: `"text-embedding-v4"`
- `disable_embedding_when_mock`: `True` 时 mock 嵌入会抛异常

---

## 二、状态层

### 文件: `state.py`

**三种核心状态类型：**

`AgentState` (继承 `MessagesState`) — 主状态，包含所有 trace 数据、DAG 产出、验证结果。

`SupervisorState` — 主管子图状态，含 `supervisor_messages` + `research_brief`。

`ResearcherState` — 研究者子图状态，含 `researcher_messages` + `research_topic`。

**结构化输出模型：** `ConductResearch`, `ResearchComplete`, `ClarifyWithUser`, `ResearchQuestion`。

---

## 三、主流程

### 文件: `deep_researcher.py` (~3000行)

主 LangGraph 工作流：

```
START → clarify_with_user → write_research_brief → supervisor
                                                       ↓
                                         [DAG 路径]     [旧式路径]
                                       run_dag_        supervisor +
                                       research_       supervisor_tools
                                       supervisor          ↓
                                            ↓         researcher →
                                        END          researcher_tools
                                                         ↓
                                                   compress_research
                                                         ↓
                                                       END
                                           ↓
                                   final_report_generation
                                           ↓
                                   [Red-Blue Verifier]
                                           ↓
                                         END
```

#### 3.1 澄清阶段

`clarify_with_user()` (行 1380)：LLM 判断是否需要反问用户。`allow_clarification=false` 时跳过。

`write_research_brief()` (行 1443)：LLM 将用户消息转为结构化研究摘要 `ResearchQuestion`。

#### 3.2 旧式 Supervisor 路径

`supervisor()` (行 1508)：LLM 主管用 `ConductResearch`、`ResearchComplete`、`think_tool` 三个工具规划和委派研究。

`supervisor_tools()` (行 1559)：并行执行 `ConductResearch` 工具调用（受 `max_concurrent_research_units` 限制）。

`researcher()` (行 1704)：个体研究者用 `web_search`、`think_tool`、MCP 工具以 ReAct 模式循环搜索。

`researcher_tools()` (行 1771)：执行工具调用，迭代到 `max_react_tool_calls` 上限或 `ResearchComplete`。

`compress_research()` (行 1847)：LLM 将研究结果压缩为结构化摘要。

#### 3.3 DAG Supervisor 路径

当 `enable_dag_research_planning=true` 时，`supervisor_tools()` 调 `run_dag_research_supervisor()` (行 1367)，创建 `AgentXResearchEngine` 并注入：
- `task_runner = _run_dag_research_task` — DAG 任务执行函数
- `coverage_planner = generate_coverage_plan` — 覆盖计划生成
- `dag_planner = generate_dag_plan` — DAG 计划生成

`_run_dag_research_task()` (行 941) — 每个 DAG 任务的完整管线：

```
for round in 1..max_rounds:
  ① _run_single_retrieval()      # 搜索+摄取+持久化
  ② decide_evidence_round()      # 证据驱动: 还需要更多吗?
  ③ evaluate_and_decide()        # LLM 评估: 换 query 还是停?

④ compress_evidence()            # L1 相似度 → L2 MMR → L3 精选
⑤ _synthesize_task_summary()    # LLM 基于证据写任务摘要
```

`_run_single_retrieval()` (行 756) — 一轮检索的完整路径：

```
augment_query_for_source_constraints()
  ↓
[Broker 开启] RetrievalBroker.retrieve() → 内存/web/MCP 依次尝试
[Broker 关闭] ProviderRouter.retrieve()  → 主+备依次重试
  ↓
filter_results_for_source_constraints()   → URL 域名过滤
  ↓
[全文摄取开启] _retrieve_fulltext_candidates()  → 候选提供者搜索
  ↓  _persist_fulltext_evidence()
  ↓  → DocumentIngestionPipeline.ingest_candidate()
  ↓  → DocumentFetcher.fetch()
  ↓  → HTMLParser/PDFParserRouter.parse()
  ↓  → AdaptiveEvidenceChunker → EvidenceStore
  ↓
[否则] chunk_search_results() → store.add_evidence()
```

#### 3.4 最终报告生成

`final_report_generation()` (行 2347)：消费 DAG 聚合后的 `findings` + 覆盖感知上下文 → LLM 生成最终报告。支持主模型+备选模型的 fallback。

#### 3.5 Red-Blue 验证器

在主流程结束后可选调用 `run_red_blue_verifier()`（见第九节）。

---

## 四、引擎层

### 文件: `engine/research_engine.py` (~970行)

`AgentXResearchEngine` 编排完整 DAG 生命周期：

```
run()
 ├─ _plan_coverage()            → CoveragePlan (COV_001...)
 ├─ _plan_dag()                 → DAGPlan (T1...T_SYN)
 ├─ _execute_dag()              → AsyncDAGExecutor 并发
 ├─ [可选] run_dynamic_research_dag()  → 动态修订
 ├─ _build_coverage_controlled_artifacts()
 │   ├─ build_coverage_trace()  → 覆盖稽核
 │   ├─ [可选] run_gap_repair() → 差距修复
 │   ├─ build_synthesis_result()→ 综合发现
 │   ├─ build_coverage_evidence_packs()
 │   └─ build_insight_cards()   → 洞察卡片
 ├─ _execute_fallback_tasks()   → 回退任务
 ├─ _build_dag_context_note()   → [DAG_AGGREGATED_CONTEXT_BEGIN]...
 └─ _build_result()             → 包含所有 artifact 的字典
```

---

## 五、DAG 执行层

### 文件: `dag/`

**`task_schema.py`** — 数据结构：
- `DAGPlan`: 包含 `tasks: list[DAGTaskPlan]`
- `DAGTaskPlan`: task_id, title, task_type (research/analysis/synthesis), objective, query, dependencies, priority, coverage_ids, preferred_source_families
- `ResearchTask`: 运行时任务，含 state/retry_count/result
- `TaskOutput`: 任务产出 (summary, key_findings, sources, evidence_ids, metadata)

**`planner.py`** — LLM 生成 DAG 计划：
- `generate_dag_plan()` 用 `dag_planner_prompt` + `DAGPlan` 结构化输出
- `build_fallback_dag_plan()` 纯 Python 兜底生成（LLM 调用失败时）
- `build_dag_planner()` 构建 `research_model.with_structured_output(DAGPlan)`

**`dag_builder.py`** — 构建运行时任务：验证 task_id、依赖关系、覆盖率映射。

**`async_executor.py`** — `AsyncDAGExecutor`：
- 依赖感知：只运行依赖已就绪的任务
- 并发限制：`max_dag_concurrency`
- 重试+降级：`max_task_retries` 次后标记 DEGRADED
- 全局超时：`dag_global_timeout` 后强制合成
- 优先级排序：HIGH → MEDIUM → LOW

---

## 六、动态 DAG 层

### 文件: `dynamic_dag/`

初次 DAG 执行后，检测覆盖缺口并动态创建补充任务：

- `event_detector.py`: 检测事件（覆盖不足、矛盾、证据质量低）
- `dynamic_dag_planner.py`: 为新事件规划 T_GAP 任务
- `orchestrator.py`: 编排修订循环（受 `max_dynamic_revisions` 限制）
- `repair_policy.py`: 修复策略（高优先度/预算/尝试上限）
- `revision_validator.py`: 验证修复后的覆盖改进
- `budget_policy.py`: 任务预算控制（`max_total_tasks`、`max_total_dynamic_tasks`）

---

## 七、搜索层

### 7.1 新搜索抽象层

### 文件: `search/` (当前 12 个文件, ~740行)

**`schema.py`**:
- `SearchRequest`: query, max_results, search_type(web/news/scholar/images), country, locale, freshness_days, include_raw
- `SearchResult`: title, url, snippet, published_date, provider, rank, score, raw
- `SearchResponse`: query, provider, results, cached, fallback_from, latency_ms

**`errors.py`** — 九级错误：
- 不发 fallback: `SearchConfigError`, `SearchAuthError`, `SearchBadRequestError`
- 发 fallback: `SearchRateLimitedError`, `SearchQuotaExceededError`, `SearchTimeoutError`, `SearchNetworkError`, `SearchTemporaryError`
- 最终: `SearchProviderChainError`

**`base.py`** — `SearchProvider` 抽象类: `name + async search(request) → list[SearchResult]`

**`chain.py`** — `SearchProviderChain`: 顺序执行提供者，只对 FALLBACK_ERRORS 切换。

**`cache.py`**:
- 缓存键: `SHA256(provider + query + max_results + country + locale + search_type)`
- 存储: `.cache/search/*.json`
- TTL: 7 天 (环境变量 `SEARCH_CACHE_TTL_SECONDS`)

**`registry.py`** — `create_provider(name)` 工厂: serper/tavily/duckduckgo

**三个提供者实现：**
- `providers/serper.py`: POST google.serper.dev, Header X-API-KEY, 错误映射(401→Auth, 429→RateLimit, 5xx→Temporary)
- `providers/tavily.py`: POST api.tavily.com, Bearer 认证, 错误映射(432→QuotaExceeded)
- `providers/duckduckgo.py`: duckduckgo-search 包, 错误映射(202 Ratelimit→RateLimited)

**主入口 `__init__.py`**:
- `SearchClient`: 包装 ProviderChain + 缓存
- `create_search_client(provider_names)`: 按名字列表创建
- `create_search_client_from_env()`: 从 `SEARCH_PROVIDER_CHAIN` 或 `SEARCH_API` 环境变量读取

### 7.2 旧搜索层 (证据级)

### 文件: `evidence/search_provider.py`

`evidence` 包有自己的 `SearchProvider` 抽象（与 `search.base.SearchProvider` 不同，这里返回 `evidence.schema.SearchResult`）：
- `DuckDuckGoSearchProvider`: 三个后端顺序尝试 (lite/html/auto)
- `TavilySearchProvider`: async httpx POST
- `SerperSearchProvider`: **委托给新 `search.providers.serper.SerperSearchProvider`**
- `LocalMockSearchProvider`: 返回模拟数据
- `make_search_provider(name)`: 工厂

### 文件: `evidence/provider_router.py`

`ProviderRouter` 是旧搜索层和新搜索层之间的桥梁：
- `retrieve()` 方法先尝试 `_retrieve_via_search_client()` (新层)，失败再走旧式 `for provider in [primary, fallback1, ...]; retry`
- 每个 provider 有无结果的判断基于 `min_effective_sources`（有效来源的最小数量）

### 7.3 搜索引擎调用入口

**六条路径：**

| 路径 | 触发条件 | 新层 |
|------|---------|:--:|
| `ProviderRouter.retrieve()` | DAG 任务 (Broker 关闭时) | ✅ 优先级 |
| `RetrievalBroker` → 内部 `ProviderRouter` | DAG 任务 (Broker 开启时) | ✅ 通过 ProviderRouter |
| `ProviderRouter` (Active Search) | Red-Blue 验证器主动搜索 | ✅ 通过 ProviderRouter |
| `RetrievalBroker` (Gap Repair) | 覆盖差距修复 | ✅ 通过 ProviderRouter |
| `@tool` 函数 (researcher) | 旧式 supervisor (baseline profile) | 部分 (`_search_as_formatted_text`) |
| `SearchClient` 直接调用 | 测试/脚本 | ✅ 直接使用 |

---

## 八、检索层

### 8.1 检索代理

### 文件: `retrieval/broker.py` — `RetrievalBroker`

`retrieve()` 函数按 `SOURCE_POLICY[task_type]` 顺序尝试 source family：

```
for source_family in [memory, mcp, web, academic, ...]:
  memory → _retrieve_memory()  → recall_evidence() → SQLite 查询历史
  mcp    → retrieve_mcp()      → 外部 MCP 工具
  web    → ProviderRouter      → 搜索 API (Serper/Tavily/DDG)
  其他   → _provider_for_source_family() 返回 None → 跳过
  ↓ 成功 → 立即返回 BrokerRetrievalResult
  ↓ 全部失败 → fallback_retrieval (status=failed)
```

`SOURCE_POLICY` 字典 (source_policy.py 行 17-57)：任务类型→来源家族优先顺序。如 `literature_review → ["academic", "memory", "web"]`。

### 8.2 源策略

### 文件: `retrieval/source_policy.py`

- `SourceFamily` 枚举: web, academic, official_doc, code, mcp, memory, local
- `SOURCE_POLICY`: 9 种任务类型的来源家族映射
- 四个 YAML 配置文件: `configs/source_policies/{academic,code,official,web_research}.yaml`
- `SourceRequirement`: 声明式约束 (allowed_families, disallowed_families, require_peer_reviewed, require_official, min_publication_year, citation_safe_only...)
- `document_source_filter_reasons()`: 对给定文档返回不合规原因列表
- `source_requirement_score()`: 0.0-1.0 合规评分
- `document_citation_safe()`: 来源引用安全性
- `document_source_quality_score()`: 来源质量评分 (peer_reviewed_journal=0.9, web=0.5...)

### 8.3 查询约束

### 文件: `retrieval/query_constraints.py`

- `QueryConstraint`: 从任务文本推断的结构化约束
- `requires_peer_reviewed_journal_sources()`: 关键词匹配 ("only cite" + "journal article")
- `augment_query_for_source_constraints()`: 仅对学术期刊硬约束追加关键词 ("peer-reviewed journal article DOI English-language academic journal") — 纯规则，零 LLM
- `filter_results_for_source_constraints()`: URL 域名过滤 (JOURNAL_DOMAINS 白名单 23 个 vs NON_JOURNAL_DOMAINS 黑名单 12 个)
- `infer_query_constraint()`: 从 query + task_text 推断完整约束（也检测 official/code/recent 关键词）

### 8.4 候选提供者

### 文件: `retrieval/providers/candidate.py`

每个来源家族有对应的候选提供者，基于 `SearchProviderCandidateAdapter` 封装：

| 提供者 | 来源家族 | 查询后缀 |
|--------|---------|---------|
| `WebCandidateProvider` | web | 无 |
| `AcademicCandidateProvider` | academic | "peer-reviewed journal article DOI" |
| `OfficialDocCandidateProvider` | official_doc | "site:.gov OR site:.edu OR site:.org" |
| `CodeCandidateProvider` | code | "github repository" |

### 8.5 混合块检索器

### 文件: `retrieval/chunk_retriever.py` (~1300行)

`HybridChunkRetriever.retrieve()`:

```
1. search_chunks_fts(query)           → SQLite FTS5 + bm25() → 稀疏候选 top-80
2. _eligible_matches()                → 源门控过滤
3. [需要 dense] _dense_pool_matches() → 所有 writer-eligible chunk
   _embedding_scores()                → 缓存感知的嵌入向量+余弦相似度
   _select_dense_matches()            → top-80
4. _merge_candidate_matches()         → 合并 FTS + dense 去重
5. EvidenceEvaluator                  → relevance/support_potential/source_quality 评分
6. 逐 chunk 多维度评分               → BM25/Dense/RRF/TitleEntity/SourceQuality/Freshness
7. _final_score(profile=...)          → 按排序配置加权组合
8. _apply_gated_title_entity_promotions() → 仅 BEIR_GATED
9. 排序、截断 top-K、持久化 chunk_scores
```

**16 种排序配置：**

| Profile | 公式 |
|---------|------|
| `fts_only` | bm25_score |
| `dense_only` | embedding_score |
| `bm25_embedding` | 0.70×bm25 + 0.30×embedding |
| `beir_bm25_strong` | 0.94×bm25 + 0.03×embedding + 0.02×support + 0.01×quality |
| `hybrid_rrf_equal` | 0.50×bm25_rrf + 0.50×embedding_rrf |
| `hybrid_rrf_bm25_boost` | 0.70×bm25_rrf + 0.30×embedding_rrf |
| `hybrid_rrf_dense_boost` | 0.40×bm25_rrf + 0.60×embedding_rrf |
| **`hybrid_rrf_dense_80`** | **0.20×bm25_rrf + 0.80×embedding_rrf** |
| `hybrid_calibrated_dense_50/60/70/80` | 等权→密集偏向 (含 support+quality) |
| `hybrid_static_academic` | 学术领域 (60% bm25 + 20% embedding + ...) |
| `hybrid_web_research` | 网络研究 (40% bm25 + 20% embedding + 质量+新鲜度) |
| `hybrid_official_source` | 官方来源 (45% bm25 + 20% embedding + 20% 约束) |
| `hybrid_with_reranker` | LLM 重排序（需额外配置） |
| `hybrid_current` | 当前混合（已弃用） |

**嵌入计算流程 (`_embedding_scores()`)**:
- 使用 `openai_compatible` 提供者 (DashScope text-embedding-v4) 生成查询和块嵌入
- 缓存策略: (provider, model, chunk_id) 三元组持久化，后续查询直接命中缓存
- 回退: 主提供者异常 → fallback_provider → mock 兜底
- `disable_embedding_when_mock=true` 时 mock 回退直接抛异常

**BM25 (FTS5) 实现 (`evidence_store.py`)**:
- SQLite FTS5 虚拟表: `CREATE VIRTUAL TABLE evidence_chunks_fts USING fts5(chunk_id, document_id, title, text)`
- 查询: `_build_fts_query()` 将 token 分词 → OR 子句 (上限 20 个)
- 排序: `bm25(evidence_chunks_fts)` 内置函数 (越小越相关)
- 写入: 每个 chunk 持久化时同步写入 FTS 索引

---

## 九、证据层

### 9.1 证据存储

### 文件: `evidence/evidence_store.py` — `EvidenceStore`

SQLite 持久化，表结构：

| 表 | 用途 |
|----|------|
| `evidence` | 旧版证据行 (snippet 级) |
| `documents` | 全文文档记录 |
| `evidence_chunks` | 文档块 |
| `evidence_chunks_fts` | FTS5 虚拟表 |
| `chunk_scores` | 每个 chunk 的评分 |
| `chunk_embeddings` | 缓存的嵌入向量 (provider, model, chunk_id) |
| `retrieval_events` | 每次检索事件 |
| `claims` | 验证器提取的声明 |
| `claim_support` | 声明-证据支持关系 |

### 9.2 压缩

### 文件: `evidence/compressor.py`

`compress_evidence()` — 对旧版证据行的三重压缩：
```
L0: SourceGate 过滤 → 不合格证据 (source_constraint_violation, low_content)
L1: embedding 相似度 → top-{compression_l1_top_k} (默认30)
L2: MMR 多样性重排 → top-{compression_l2_top_k} (默认10)
L3: 原始保留 → top-{compression_l3_top_k} (默认5)
```

`compress_chunks()` — 对 chunk 级证据的相同流程：
```
L0: SourceGate + 源要求过滤
L1: chunk 评分排序 → top-(2×max_chunks)
L2: MMR 多样性 → top-max_chunks
L3: 写入限制 (per-document limit, per-domain limit)
```

### 9.3 MMR

### 文件: `evidence/mmr.py`

`mmr_select_with_scores()`: 标准 MMR 算法，平衡相似度 (余弦) 和多样性 (与已选集合的相似度)。

### 9.4 来源门控

### 文件: `evidence/source_gate.py`

`SourceGateDecision` 在检索和压缩两个阶段拦截：
- `low_content` → 拒绝
- `source_constraint_violation` → 拒绝
- `source_constraint_score < 0.5` → 拒绝
- `source_family_not_allowed` → 拒绝

`is_chunk_writer_eligible()` → `explain_chunk_writer_eligibility()` 返回结构化决策。

### 9.5 证据质量

### 文件: `evidence/quality.py`

`aggregate_task_evidence_quality()`: 从任务的所有证据行聚合质量 (high/medium/low/none)。`determine_initial_evidence_quality()`: 根据检索状态和证据元数据确定初始质量。

### 9.6 充分性

### 文件: `evidence/sufficiency.py`

`check_task_sufficiency()`: 检查证据数量、独立文档数量是否满足最小要求。

---

## 十、摄取层

### 10.1 文档抓取

### 文件: `ingestion/fetcher.py` — `DocumentFetcher`

```python
def __init__(self, artifact_dir, connect_timeout=12.0, read_timeout=120.0,
             max_content_size_bytes=30MB, max_retries=0, user_agent="...", proxy_url=None):
```

`fetch(url)` 方法 — 双通道下载：
1. 直连 (`proxy=None`): `requests.get(url, timeout=(connect_timeout, read_timeout))`
2. 如果直连是 connect 级失败且配置了 proxy (`FETCH_PROXY_URL` 环境变量) → 代理
3. connect_timeout 和 read_timeout 独立配置，TCP 握手不超过 12 秒

`_is_connect_failure()`: 检测是否是连接级失败（ConnectTimeout、ConnectionRefused、NoRouteToHost...）。

`_is_no_proxy()`: 检查 NO_PROXY 环境变量。

### 10.2 文档摄取管线

### 文件: `ingestion/document_pipeline.py` — `DocumentIngestionPipeline`

`ingest_candidate(candidate, store, source_family)`:

```
1. canonicalize_url() → 规范化URL
2. 按规范化URL查缓存 → 命中 → 返回缓存的 document+chunks
3. _load_and_parse_candidate():
   a. 如果 candidate 有 raw_content → 直接解析文本
   b. 否则 → DocumentFetcher.fetch()
   c. 如果 fetch 失败 → 返回 error
4. TextCleaner 清洗
5. 按内容 hash 查缓存 (跨URL去重)
6. DocumentRecord 写入
7. AdaptiveEvidenceChunker 分块 → EvidenceStore 持久化
8. 写入 chunk_scores + retrieval_events
9. 返回 IngestionResult(document, chunks, error)
```

PDF/HTML 路由在 `_load_and_parse_candidate()`:
```
fetch_result.raw_bytes_path + content_type
  → PDF → pdf_parser.parse_file()
  → HTML → HTMLParser.parse()
```

### 10.3 解析器

| 解析器 | 文件 | 技术 |
|--------|------|------|
| HTMLParser | `html_parser.py` | BeautifulSoup + markdownify |
| PDFParser | `pdf_parser.py` | PyMuPDF (fitz) |
| PDFParserRouter | `pdf_parser_router.py` | GROBID/Marker/PyMuPDF 路由 |
| GROBIDParser | `grobid_parser.py` | 外部 GROBID 服务 |
| MarkerParser | `marker_parser.py` | 外部 Marker 命令 |

`PDFParserRouter` 基于 `inspect_pdf()` 的检测结果路由：科学论文→GROBID，表格/扫描→Marker，默认→PyMuPDF。

### 10.4 分块

### 文件: `ingestion/chunker.py`

`TextChunker`: 标准滑动窗口分块 (target=800 tokens, overlap=120)。

`AdaptiveEvidenceChunker`: 自适应父子分块：
- 子块 (child): 120-720 tokens
- 父块 (parent): 800-2200 tokens
- meta: parent_chunk_id, section_title, page_num, sentence_window, table_aware

### 10.5 URL 策略与降级

`ingestion/url_policy.py`: URL 评估策略。

`ingestion/snippet_fallback.py`: 下载失败时的搜索摘要替代方案。

`ingestion/cache/bad_url_cache.py`: 已知无法访问 URL 的缓存，避免重复尝试。

`ingestion/fetch_observability.py`: 抓取过程的可观测性追踪。

---

## 十一、顶层流程之外的其他管线

### 11.1 覆盖规划与检查

### 文件: `coverage/`

`coverage_planner.py`: LLM 从研究摘要生成覆盖项 (COV_001, COV_002, ...)。每个覆盖项包括描述、类别、优先级、预期证据类型、所需来源家族。

`coverage_checker.py`: 对照 DAG 任务输出计算覆盖状态 (covered/weak/missing/contradicted)。

`coverage_validator.py`: 验证覆盖计划的完整性和一致性。

`coverage_evidence_pack_builder.py`: 为每个覆盖维度构建证据包。

### 11.2 Gap Repair

### 文件: `gap_repair/engine.py`

`run_gap_repair()`: 取高优先级覆盖缺口，构建 `GapRepairTask`，通过 `RetrievalBroker` 重新搜索，将新证据写回 `EvidenceStore`。

### 11.3 综合与洞察层

### 文件: `synthesis/`

`synthesis_engine.py`: 从覆盖追踪 + 任务输出合成 `SynthesisFinding` (finding_id, statement, coverage_ids, evidence_ids, confidence, limitations)。

`insight_plan.py`: 生成分析结构规划。

`insight_cards.py`: 生成带结构化分析维度的卡牌（机制、问题、基线对比、核心差异、权衡、判断）。

`insight_card_checker.py`: 确定性检查卡牌是否具备必需的分析字段。

### 11.4 写作层

### 文件: `writer/`

`claim_bound_writer.py`: `ClaimEvidenceOutline` — 声明-证据对照表。`keepable_items` 进入 writer context，`excluded_items` (drop/repair) 被过滤。

`coverage_aware_writer.py`: 构建覆盖感知的写作输入——覆盖图 + 综合发现 + 差距修复摘要 + 证据包。

`citation_renderer.py`: 将 `[[cite:CHUNK_ID]]` 标记转换为 `[1]`, `[2]`... 的编号引用。验证时执行 source gate 检查（chunk 是否存在、文档是否存在、是否 writer-eligible、是否可引用）。

`insight_preflight.py`: 在最终报告生成前运行轻量级自省检查。

### 11.5 任务搜索评估

### 文件: `task_search/evaluator.py`

`evaluate_and_decide()`: LLM 评估当前搜索轮次的状态，决定 `action` (stop/search/call_tool) 和下一个搜索查询。支持 Layer 3 MCP 工具调用。

---

## 十二、验证层

### 文件: `verifier/pipeline.py` — `run_red_blue_verifier()`

三种模式：

| 模式 | 行为 |
|------|------|
| `lite` | 声明提取→证据绑定→规则扫描→修订，无主动搜索 |
| `standard` | + 一轮主动搜索（从活跃搜索中添加新证据→重新绑定→重新验证） |
| `full` | + 最多 3 轮迭代检索（多轮搜索+验证，附带停止条件） |

完整管线：
```
1. extract_claims_for_verifier()       → 从报告中提取原子声明 (max 16)
2. bind_claims_to_evidence()           → 声明→证据块 绑定
3. scan_claim_risks()                  → 规则扫描 (no_evidence, overclaim, citation_missing...)
4. review_claims_with_red_agent()      → LLM 红色审查 → verdict (supported/unsupported/contradicted...)
5. [standard] run_active_search_for_claims() → 为高风险声明主动搜索
6. [full] run_iterative_retrieval()    → 多轮迭代检索
7. generate_revision_actions()         → 蓝色修订操作
8. apply_revision_actions()            → 应用修改 → 输出 after_report
9. build_red_blue_audit()              → 构建审计报告
10. _persist_claim_support_trace()    → 持久化支持追踪
```

所有声明、绑定、判决和修订都持久化到 SQLite 的 `claims` 和 `claim_support` 表。所有 artifact 写入 `data/audits/red_blue/`。

### 文件: `verifier/red_agent.py`

`review_claims_with_red_agent()`: 用 `final_report_model` 对高风险声明做 LLM 审查。默认只审查 `need_llm_review` 的声明（受 `red_blue_max_claims_to_verify` 限制）。返回 `RedVerdict` (claim_id, verdict, issue_type, severity, reason, suggested_action, confidence)。

### 文件: `verifier/blue_agent.py`

`generate_revision_actions()`: 基于红色判决生成修订操作 (MODIFY/DELETE/ADD_CITATION/NEEDS_HUMAN_REVIEW)。

### 文件: `verifier/active_search.py`

`run_active_search_for_claims()`: 对高风险声明构建事实核查查询，通过 `ProviderRouter` 搜索新证据，写回 `EvidenceStore`。

### 文件: `verifier/iterative_retrieval.py`

`run_iterative_retrieval()`: 多轮检索循环 (受 `red_blue_max_retrieval_rounds` 和 `max_total_active_search` 限制)。每轮后重新绑定、重新审查。

---

## 十三、证据记忆层

### 文件: `memory/`

`memory_recall.py`: 从同一 `EvidenceStore` 中根据 query/coverage 召回历史证据。支持跨 run 召回 (`enable_cross_run_memory`)。

`canonicalizer.py`: 证据行去重+标准化。

`contradiction_memory.py`: 检测跨证据矛盾。

`hybrid_retriever.py`: 未来 BM25+embedding 混合检索的占位符。

`vector_index.py`: 简单向量索引。

---

## 十四、可观测性

### 模型使用追踪

### 文件: `utils.py`

`build_model_usage_trace()` / `write_model_usage_trace()`: 记录每次 LLM 调用的 token 用量到 JSON trace 文件。

`extract_model_usage()`: 从 LangChain 消息的 `usage_metadata` 提取 input/output/total tokens。

### Provider 可靠性追踪

### 文件: `reliability/`

`build_reliability_traces()`: 从 retrieval broker trace 提取 provider_health / provider_error / fallback 追踪。

### 运行清单

### 文件: `manifest.py`

`build_run_manifest()` / `write_run_manifest()`: 一次完整运行的所有产出文件及配置摘要。

---

## 十五、评估层

### 文件: `eval/`

`retrieval_metrics.py`: BEIR 风格指标 (Precision/Recall/NDCG/MAP/MRR at K)。`compute_retrieval_metrics()`, `compute_candidate_contribution()`, `compute_ranking_delta_summary()`。

`rag_metrics.py`: RAG 特定指标 (full-text ratio, claim support rate, citation validity, source compliance)。

`rag_ablation.py`: 消融分析框架。

---

## 十六、提示词

### 文件: `prompts.py`

所有 LLM 提示词模板：

| 变量名 | 用途 | 包含变量 |
|--------|------|---------|
| `clarify_with_user_instructions` | 是否需要反问用户 | `{messages}`, `{date}` |
| `transform_messages_into_research_topic_prompt` | 消息→研究摘要 | `{messages}`, `{date}` |
| `lead_researcher_prompt` | 主管研究分解 | `{date}`, `{max_concurrent}`, `{max_iterations}` |
| `dag_planner_prompt` | LLM 生成 DAG 计划 | `{research_brief}`, `{coverage_plan}`, `{max_dag_tasks}`, `{date}`, `{fallback_task_rule}`, `{fallback_tasks_schema}` |
| `coverage_planner_prompt` | LLM 生成覆盖项 | `{research_brief}`, `{max_coverage_items}`, `{date}` |
| `research_system_prompt` | 个体研究者 | `{date}`, `{mcp_prompt}` |
| `compress_research_system_prompt` | 压缩研究结果 | `{date}` |
| `final_report_generation_prompt` | 生成最终报告 | `{research_brief}`, `{messages}`, `{date}`, `{findings}` |
| `summarize_webpage_prompt` | 摘要网页内容 | `{webpage_content}`, `{date}` |

---

## 十七、配置预设完整展开 (dag_fulltext_claim_bound_verified)

以 `rag_profile=dag_fulltext_claim_bound_verified` 为例，实际生效的约 60 个标志：

```
# DAG
enable_dag_research_planning=true     max_dag_tasks=8          max_dag_concurrency=3
enable_coverage_planner=true          max_coverage_items=8     enable_coverage_checker=true
enable_retrieval_broker=true          enable_memory_recall=true
enable_gap_repair=true                enable_synthesis_engine=true
enable_coverage_aware_writer=true     enable_run_manifest=true

# 动态
enable_dynamic_research_dag=true      max_dynamic_revisions=3
enable_targeted_repair=true           enable_fallback_dag_tasks=true

# 全文
enable_fulltext_ingestion=true        enable_chunk_level_evidence=true
enable_hybrid_retrieval=true          retrieval_ranking_profile=hybrid_rrf_dense_80
enable_structured_document_blocks=true
enable_html_parser_ensemble=true      enable_pdf_parser_router=true
enable_adaptive_evidence_chunker=true  enable_parent_child_chunks=true
enable_sentence_window_metadata=true   enable_table_aware_chunking=true

# 压缩
enable_compression_funnel_trace=true   enable_source_gate_explain=true
enable_coverage_aware_compression=true

# 写作
enable_claim_evidence_outline=true    enable_claim_bound_writer=true
enable_claim_outline_trace=true       enable_citation_render_trace=true

# 验证
enable_claim_level_verifier=true      enable_claim_level_gap_repair=true
red_blue_enabled=true                 red_blue_mode=full
red_blue_enable_active_search=true    red_blue_enable_iterative_retrieval=true
enable_verifier_before_after_metrics=true

# 消融
enable_retrieval_ablation_trace=true  disable_embedding_when_mock=true
```
