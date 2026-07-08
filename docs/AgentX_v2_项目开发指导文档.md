# AgentX v2 项目开发指导文档

## 目录

1. [项目概述](#1-项目概述)
2. [目录结构与模块职责](#2-目录结构与模块职责)
3. [配置系统](#3-配置系统)
4. [启动与编译入口](#4-启动与编译入口)
5. [主图执行流程](#5-主图执行流程)
6. [AgentX v2 DAG 引擎](#6-agentx-v2-dag-引擎)
7. [单任务执行流程](#7-单任务执行流程)
8. [证据检索与摄入](#8-证据检索与摄入)
9. [证据压缩与选择](#9-证据压缩与选择)
10. [Coverage 规划与检查](#10-coverage-规划与检查)
11. [DAG 动态修复](#11-dag-动态修复)
12. [Synthesis 与 Insight](#12-synthesis-与-insight)
13. [Writer 子系统](#13-writer-子系统)
14. [Red-Blue Verifier](#14-red-blue-verifier)
15. [数据模型与数据库 Schema](#15-数据模型与数据库-schema)
16. [Eval 与测试](#16-eval-与测试)
17. [扩展点与常见任务](#17-扩展点与常见任务)

---

## 1. 项目概述

AgentX v2 是一个基于 LangGraph 构建的深度研究代理系统。核心能力是将用户研究请求转化为结构化覆盖计划 → DAG 任务分解 → 并行检索/摄入/压缩 → Coverage 检查 → 合成 → 最终报告生成 → 红蓝声明验证的完整流水线。

### 核心设计原则

- **覆盖优先（Coverage-First）**：先定义研究维度，再按维度分解任务，执行后检查覆盖完整度
- **声明级可追溯（Claim-Level Traceability）**：报告中每句话都能追溯到原始证据 chunk
- **源质量约束（Source Quality Constraint）**：根据研究主题类型，约束可引用的源类型和质量
- **多级降级（Graceful Degradation）**：每个故障点都有 fallback 策略，单一故障不崩溃
- **声明验证闭环（Verification Loop）**：报告生成后通过 Red-Blue Verifier 逐声明验证

### 技术栈

| 组件 | 用途 |
|------|------|
| LangGraph | 工作流编排（StateGraph + Subgraph） |
| LangChain | LLM 集成（`init_chat_model`） |
| SQLite + FTS5 | 证据存储与全文检索引擎 |
| Pydantic v2 | 配置管理 + 所有数据结构 |
| MCP Adapters | 外部工具集成 |
| OpenAI-compatible Embeddings | 向量嵌入（默认 `text-embedding-v4`） |

---

## 2. 目录结构与模块职责

```
src/open_deep_research/
├── deep_researcher.py      # 主图定义（LangGraph StateGraph）
├── state.py                # 图状态定义（AgentState / SupervisorState / ResearcherState）
├── configuration.py        # 配置管理（150+ 配置项，Pydantic v2）
├── prompts.py              # 所有 LLM prompt 模板
├── utils.py                # 工具函数（搜索工具、MCP集成、Token管理）
├── manifest.py             # Run Manifest 生成（72种 artifact 追踪）
│
├── engine/                 # AgentX v2 核心引擎
│   └── research_engine.py  # 12层流水线编排器（AgentXResearchEngine）
│
├── coverage/               # Coverage 子系统
│   ├── schemas.py           # CoverageItem / CoveragePlan / CoverageTrace
│   ├── coverage_planner.py  # LLM 生成 Coverage Plan
│   ├── coverage_checker.py  # 事后统计 covered/weak/missing/contradicted
│   ├── coverage_validator.py # Coverage-DAG 绑定验证
│   └── coverage_evidence_pack_builder.py  # 为 Writer 构建证据包
│
├── dag/                    # DAG 子系统
│   ├── task_schema.py       # DAGPlan / ResearchTask / TaskOutput / 9状态枚举
│   ├── planner.py           # LLM 生成 DAG Plan + fallback
│   ├── dag_builder.py       # DAG 验证（Kahn环检测 + Coverage绑定）
│   ├── async_executor.py    # 并行执行器（优先级调度 + 重试 + 降级）
│   ├── trace_logger.py      # DAG 执行 trace 记录
│   └── result_aggregator.py # 聚合所有任务输出
│
├── dynamic_dag/            # 动态 DAG 修复
│   ├── schemas.py           # DynamicEvent / RepairDecision / DAGRevision
│   ├── orchestrator.py      # 修复主循环
│   ├── event_detector.py    # 事件检测（11种事件类型）
│   ├── repair_policy.py     # 修复决策策略
│   ├── budget_policy.py     # 预算管理
│   ├── dynamic_dag_planner.py # T_GAP 任务生成
│   └── revision_validator.py  # 动态修订验证
│
├── evidence/               # 证据子系统
│   ├── schema.py            # SearchResult / RetrievalResult / Evidence / CompressionResult
│   ├── evidence_store.py    # SQLite 持久化层（10张表 + FTS5）
│   ├── document_models.py   # DocumentRecord / EvidenceChunkRecord / ClaimRecord 等
│   ├── compressor.py        # 三级证据压缩（L0 Source Gate → L1 相似度 → L2 MMR → L3 Writer Limits）
│   ├── chunker.py           # 文本切块
│   ├── source_gate.py       # 源质量门禁
│   ├── quality.py           # 证据质量判定
│   ├── citation_contract.py # Chunk 引用资格判定
│   ├── mmr.py               # Maximal Marginal Relevance 算法
│   ├── sufficiency.py       # 证据充分性检查
│   ├── provider_router.py   # 搜索提供者路由（主/备 + 回退链）
│   ├── embedding.py         # 余弦相似度 + MMR 辅助
│   └── embeddings.py        # Embedding Provider（OpenAI-compatible + Mock fallback）
│
├── search/                 # 统一搜索抽象
│   ├── base.py              # SearchProvider ABC
│   ├── schema.py            # SearchRequest / SearchResult / SearchResponse
│   ├── chain.py             # SearchProviderChain（错误感知 fallback）
│   ├── cache.py             # 文件缓存
│   ├── errors.py            # 9级搜索错误层次
│   ├── registry.py          # Provider 名称 → 实例映射
│   └── providers/           # Serper / Tavily / DuckDuckGo 实现
│
├── retrieval/              # 检索子系统
│   ├── schemas.py           # RetrievalRequest / RetrievalTrace / BrokerRetrievalResult
│   ├── broker.py            # 源族路由 Broker（memory → web → academic → ...）
│   ├── chunk_retriever.py   # HybridChunkRetriever（FTS5 + Dense + 16种 ranking profile）
│   ├── source_policy.py     # 源族策略 + SourceRequirement 约束
│   ├── evidence_task.py     # Evidence-centric 检索轮次决策
│   ├── query_repair.py      # Query 修复
│   ├── query_constraints.py # 查询约束推断（journal/official/code/recent）
│   ├── retrieval_context.py # 结构化检索上下文
│   ├── retrieval_context_builder.py # Prompt 上下文构建器
│   ├── retrieval_evaluator.py      # Chunk 证据评估器
│   └── providers/           # Candidate Search Provider（web/academic/official/code）
│
├── ingestion/              # 全文摄入子系统
│   ├── document_pipeline.py # 主摄入管线（fetch → parse → clean → chunk → persist）
│   ├── fetcher.py           # HTTP 抓取器（proxy fallback）
│   ├── html_parser.py       # HTML 解析
│   ├── pdf_parser.py        # PDF 解析（PyMuPDF）
│   ├── pdf_parser_router.py # PDF 解析路由（Grobid → Marker → PyMuPDF）
│   ├── chunker.py           # 自适应段落级切块
│   ├── chunker_router.py    # 切块策略路由
│   ├── chunker_title.py     # 标题层级切块 + 表格感知切块
│   ├── text_cleaner.py      # 文本清洗
│   ├── canonicalize.py      # URL 规范化
│   ├── url_policy.py        # URL fetch 策略
│   ├── parser_output_adapter.py # 解析器输出适配
│   ├── document_blocks.py   # 结构化文档块模型
│   ├── snippet_fallback.py  # Snippet 降级证据写入
│   └── cache/               # Bad URL 缓存
│
├── synthesis/              # 合成子系统
│   ├── schemas.py           # SynthesisFinding / SynthesisResult
│   ├── synthesis_engine.py  # 确定性 coverage 级合成
│   ├── insight_plan.py      # Insight 计划
│   ├── insight_cards.py     # Insight Cards（6维分析）
│   └── insight_card_checker.py # Card 质量自检
│
├── writer/                 # Writer 子系统
│   ├── coverage_aware_writer.py     # Coverage-aware Writer 输入构建
│   ├── citation_renderer.py         # Citation 标记渲染（[[cite:ID]] → [N]）
│   ├── claim_bound_writer.py        # Claim-bound Writer Context
│   ├── writer_argument_input_builder.py # Writer Argument 构建
│   └── insight_preflight.py         # Insight Preflight 检查
│
├── verifier/               # Red-Blue Verifier
│   ├── schemas.py           # AtomicClaim / BoundEvidence / RedVerdict / RedBlueResult
│   ├── pipeline.py          # 主 pipeline（lite/standard/full 三种模式）
│   ├── claim_extractor.py   # 声明提取（确定性 + LLM 可选）
│   ├── evidence_binder.py   # 证据绑定（3条策略降级）
│   ├── rule_scanner.py      # 规则扫描（6种风险标志）
│   ├── red_agent.py         # Red 评审（LLM 逐声明判断）
│   ├── blue_agent.py        # Blue 修订（5种机械操作）
│   ├── active_search.py     # Active Search（standard/full 模式）
│   ├── iterative_retrieval.py  # 迭代检索（full 模式）
│   ├── revision_action.py   # 修订动作应用
│   ├── claim_query.py       # 声明查询构建
│   ├── coverage_audit.py    # Coverage 审计
│   └── audit_writer.py      # 审计报告写入
│
├── memory/                 # 记忆子系统
│   ├── schemas.py           # MemoryRecallRecord / MemoryRecallResult
│   ├── memory_recall.py     # 关键词 + 质量评分证据召回
│   ├── canonicalizer.py     # 证据去重
│   └── contradiction_memory.py  # 矛盾检测
│
├── reliability/            # 提供者可靠性
│   ├── schemas.py           # ProviderHealthRecord / ProviderErrorRecord
│   ├── policy.py            # 可靠性策略
│   └── trace_writer.py      # Trace 写入
│
├── gap_repair/             # Gap 修复
│   ├── schemas.py           # GapRepairTask
│   ├── engine.py            # Gap 修复引擎
│   └── trace_writer.py      # Trace 写入
│
├── task_search/            # 自适应任务搜索
│   ├── schemas.py           # SearchAction / TaskSearchDecision
│   ├── evaluator.py         # LLM 搜索评估
│   └── prompts.py           # 评估 Prompt
│
└── eval/                   # 评测指标
    ├── retrieval_metrics.py # BEIR 格式检索指标
    ├── rag_metrics.py       # RAG 指标
    └── rag_ablation.py      # Ablation 报告
```

---

## 3. 配置系统

### 3.1 配置加载链

```
RunnableConfig.configurable
  → 同名字段（最高优先级）
  → CONFIG_KEY_ALIASES 别名（如 evidence_db_path → evidence_store_path）
  → 环境变量（如 EVIDENCE_STORE_PATH）
  → ENV_KEY_ALIASES 别名（如 EVIDENCE_DB_PATH → EVIDENCE_STORE_PATH）
  → Pydantic 默认值
  → RAG_PROFILE_OVERRIDES（仅当字段未被上述显式配置时生效）
```

### 3.2 RAG Profile 预设

| Profile | 启用的功能 |
|---------|-----------|
| `baseline` | 仅禁用 DAG |
| `dag_snippet` | DAG + 搜索 snippet |
| `dag_fulltext` | DAG + 全文摄入 + chunk evidence + hybrid retrieval + structured blocks + parser routing + adaptive chunker + parent/child + sentence_window + table_aware + llm_reranker |
| `dag_fulltext_claim_bound` | dag_fulltext + claim outline + claim bound writer |
| `dag_fulltext_claim_bound_verified` | dag_fulltext_claim_bound + claim verifier + gap repair + red_blue full mode |

### 3.3 核心配置项

见 `/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/configuration.py` 第 273-2508 行。所有配置项都有 `x_oap_ui_config` metadata 以支持 Web UI 生成。

---

## 4. 启动与编译入口

### 4.1 langgraph.json

```json
{
    "graphs": {
      "Deep Researcher": "./src/open_deep_research/deep_researcher.py:deep_researcher"
    },
    "python_version": "3.11",
    "env": "./.env",
    "dependencies": ["."]
}
```

- 通过 `uvx langgraph dev` 启动 LangGraph Studio 服务
- 图名为 `deep_researcher`（即 `deep_researcher.py:3385` 处的编译对象）

### 4.2 图编译

```python
# deep_researcher.py:3367-3385
deep_researcher_builder = StateGraph(
    AgentState,
    input_schema=AgentInputState,
    context_schema=Configuration,
)
deep_researcher_builder.add_node("clarify_with_user", clarify_with_user)
deep_researcher_builder.add_node("write_research_brief", write_research_brief)
deep_researcher_builder.add_node("research_supervisor", supervisor_subgraph)
deep_researcher_builder.add_node("final_report_generation", final_report_generation)
deep_researcher_builder.add_edge(START, "clarify_with_user")
deep_researcher_builder.add_edge("research_supervisor", "final_report_generation")
deep_researcher_builder.add_edge("final_report_generation", END)
deep_researcher = deep_researcher_builder.compile()
```

### 4.3 运行方式

```bash
# 开发模式（LangGraph Studio）
uvx langgraph dev

# 直接运行（Python）
python -c "
from open_deep_research.deep_researcher import deep_researcher
import asyncio
async def main():
    result = await deep_researcher.ainvoke(
        {'messages': [{'role': 'user', 'content': '你的研究问题'}]},
        {'configurable': {...}}
    )
    print(result['final_report'])
asyncio.run(main())
"
```

---

## 5. 主图执行流程

### 5.1 节点序列

```
START
  │
  ▼
┌──────────────────────────┐
│ clarify_with_user        │  判断是否需要澄清
│ (L1677-1737)             │  → need_clarification? END
│ 模型: research_model     │  → else? write_research_brief
│ 输出: ClarifyWithUser    │
└──────────┬───────────────┘
           │ (goto write_research_brief)
           ▼
┌──────────────────────────┐
│ write_research_brief     │  将对话历史转为研究简报
│ (L1740-1802)             │  模型: research_model
│ 输出: ResearchQuestion   │  初始化 supervisor state
└──────────┬───────────────┘
           │ (goto research_supervisor)
           ▼
┌──────────────────────────┐
│ research_supervisor      │  子图入口
│ (L1664-1674)             │  → enable_dag? AgentXResearchEngine.run()
│                          │  → else? Supervisor 循环 + Researcher 子图
└──────────┬───────────────┘
           │ (goto END 或 final_report_generation)
           ▼
┌──────────────────────────┐
│ final_report_generation  │  最终报告生成
│ (L2700-3323)             │  Writer → Insight → Red-Blue → Citation → RAG Metrics
│ 最终输出: final_report   │
└──────────┬───────────────┘
           │
           ▼
          END
```

### 5.2 researcher 子图（非DAG 模式使用）

```
START → researcher → researcher_tools ↔ researcher（搜索循环）
  → compress_research → END
```

- `researcher`: 用 `research_model + tools` 决定下一步
- `researcher_tools`: 并行执行搜索/反思/MCP工具调用
- `compress_research`: 用 `compression_model` 清洗/压缩发现

### 5.3 关键数据结构

```python
# AgentState 核心字段
research_brief: str           # 研究简报
notes: list[str]              # aggregated findings
dag_plan: dict                # DAGPlan model dump
dag_task_outputs: dict        # task_id → TaskOutput
coverage_plan: dict           # CoveragePlan model dump
coverage_trace: dict          # CoverageTrace model dump
synthesis_findings: list[dict]
final_report_coverage_map: dict
coverage_evidence_pack: list[dict]
final_report: str
red_blue_audit: dict
```

---

## 6. AgentX v2 DAG 引擎

### 6.1 12层流水线

文件: `engine/research_engine.py`

```
输入: SupervisorState + config
  │
  ├─第1层: Coverage Planning          _plan_coverage()
  │  → generate_coverage_plan() LLM调用
  │  → 输出: CoveragePlan (5-12个 COV items)
  │  → 写入: coverage_plan.json
  │
  ├─第2层: DAG Planning               _plan_dag()
  │  → generate_dag_plan() LLM调用
  │  → 失败时: build_fallback_dag_plan() 确定性兜底
  │  → 输出: DAGPlan (T1..T_SYN + F1,F2)
  │  → 验证: DAGBuilder.validate()
  │  → 写入: dag_plan.json, task_plan.json
  │
  ├─第3层: DAG Execution              _execute_dag()
  │  → DAGBuilder.build_runtime_tasks()
  │  → AsyncDAGExecutor.execute()
  │  → aggregate_dag_results()
  │
  ├─第4层: [可选] Dynamic DAG Repair   run_dynamic_research_dag()
  │  → 检测事件 → 预算检查 → 生成 T_GAP 任务 → 执行 → 重算 coverage
  │
  ├─第5层: [可选] Fallback Task Execution  _execute_fallback_tasks()
  │  → 执行 F1,F2 备用任务
  │
  ├─第6层: Coverage-Controlled Artifacts  _build_coverage_controlled_artifacts()
  │  → build_coverage_trace()           (covered/weak/missing/contradicted)
  │  → [可选] Gap Repair
  │  → build_synthesis_result()
  │  → build_coverage_evidence_packs()
  │  → [可选] build_insight_plan/cards
  │  → build_coverage_aware_writer_inputs()
  │
  ├─第7-11层: Write Artifacts
  │  → 检索 trace, 压缩 trace, 证据 summary
  │  → canonicalize_evidence_rows()
  │  → build_contradiction_memory_trace()
  │  → build_reliability_traces()
  │  → build_run_manifest()
  │
  └─第12层: _build_result()
     → 组装包含所有 artifacts 的字典
     → 返回给 supervisor 节点
```

### 6.2 9状态任务机

任务状态流转（`dag/task_schema.py:109-121`, `dag/async_executor.py:352`）：

```
PENDING ──→ READY ──→ RUNNING ──→ SUCCESS (终态，不阻塞下游)
  │                                  │
  │                            FAILED (瞬态)
  │                              ├→ RETRYING → READY (重试)
  │                              └→ DEGRADED (重试耗尽，终态，不阻塞下游)
  │
  └──→ SKIPPED (依赖阻塞/超时，终态，阻塞下游)
  
全局超时: 非synthesis → SKIPPED, synthesis → FORCED_SYNTHESIS
```

### 6.3 AsyncDAGExecutor 关键方法

| 方法 | 作用 | 代码位置 |
|------|------|---------|
| `execute()` | 主循环，直到所有任务终态 | L237-260 |
| `_update_ready_tasks()` | PENDING → READY（依赖满足） | L235-246 |
| `_get_ready_tasks()` | 按优先级排序取前 N 个 | L248-252 |
| `_execute_task()` | 调用 task_runner，处理成功/失败 | L263-295 |
| `_handle_task_failure()` | RETRY 或 DEGRADE | L297-325 |
| `_run_synthesis_task()` | 聚合父任务输出 | L335-365 |
| `_force_synthesis_timeout()` | 全局超时处理 | L269-280 |
| `_mark_blocked_tasks_skipped()` | 依赖阻塞传播 | L227-238 |

---

## 7. 单任务执行流程

### 7.1 `_run_dag_research_task` 完整流程

文件: `deep_researcher.py:1236-1661`

```
初始化
├─ configurable, provider_name, store, start_time
├─ task_source_text (拼接 objective + query + must_include)
├─ 确定 max_rounds
└─ 加载 MCP 工具

for round in 1..max_rounds:

├─ 步骤A: 检索执行 (_run_single_retrieval)
│  ├─ A1: augment_query_for_source_constraints()
│  ├─ A2: infer_query_constraint()
│  ├─ A3: 路由 (RetrievalBroker 或 ProviderRouter)
│  ├─ A4: filter_results_for_source_constraints()
│  ├─ A5: store.add_retrieval_run()
│  ├─ A6: [fulltext模式] _retrieve_fulltext_candidates()
│  │       → _persist_fulltext_evidence()
│  │         (fetch → parse → clean → chunk → store)
│  ├─ A6: [snippet模式] chunk_search_results()
│  │       → store.add_evidence()
│  └─ A7: 返回 (retrieval, broker_trace, constraint_metadata)
│
├─ 步骤B: [可选] Evidence Round Decision (decide_evidence_round)
│
├─ 步骤C: 自适应搜索评估 (evaluate_and_decide)
│  → LLM判断: stop / search / call_tool
│
├─ 步骤D: [可选] MCP工具调用

步骤E: 证据压缩
├─ compress_evidence()    (旧版 evidence rows)
│  L0 Source Gate → L1 相似度 → L2 MMR → L3 Writer Limits
├─ compress_chunks()      (fulltext chunks)
│  同上 + 文档/域名限制 + source gate
└─ store.add_compression_run()

步骤F: 构建证据上下文 (_build_evidence_context)
步骤G: 任务摘要合成 (_synthesize_task_summary)
步骤H: 构建 TaskOutput
```

### 7.2 `_run_single_retrieval` 内部流程

文件: `deep_researcher.py:1051-1233`

```
1. 查询增强与约束推断
2. 两条检索路径:
   ├─ enable_retrieval_broker → RetrievalBroker.retrieve()
   │   源族路由: memory → web → academic → official_doc → code → mcp
   └─ else → ProviderRouter.retrieve()
        SearchClient → SearchProviderChain → 传统 ProviderRouter
3. process results → filter → store
4. [fulltext模式] 全文摄入
5. [snippet模式] chunk 搜索结果
```

---

## 8. 证据检索与摄入

### 8.1 检索架构

```
RetrievalBroker (retrieval/broker.py)
├─ choose_source_families()  → 按任务类型确定优先级
├─ memory recall             → recall_evidence() 关键词+质量评分
├─ web search                → ProviderRouter → SearchClient
├─ academic                  → AcademicCandidateProvider
├─ official_doc              → OfficialDocCandidateProvider
├─ code                      → CodeCandidateProvider
└─ mcp                       → retrieve_mcp()

ProviderRouter (evidence/provider_router.py)
├─ SearchClient (新路径)
│  └─ SearchProviderChain (serper → tavily → duckduckgo)
│     错误感知 fallback: 仅 FALLBACK_ERRORS 触发回退
└─ 传统重试路径
   └─ make_search_provider(provider_name)
       retry_attempts + timeout + min_effective_sources
```

### 8.2 全文摄入管线

文件: `ingestion/document_pipeline.py`

```
DocumentIngestionPipeline.ingest_candidate()
├─ 1. canonicalize_url()
├─ 2. 内容哈希去重 (已有相同内容 → 跳过)
├─ 3. DocumentFetcher.fetch()
│    ├─ direct connect
│    └─ proxy fallback
├─ 4. Parser:
│    ├─ HTMLParser (structured blocks)
│    └─ PDFParserRouter
│         ├─ Grobid (学术PDF)
│         ├─ Marker (布局复杂PDF)
│         └─ PyMuPDF (fallback)
├─ 5. TextCleaner.clean()
├─ 6. Chunker:
│    ├─ AdaptiveEvidenceChunker (section-aware, table-aware, parent/child)
│    ├─ ChunkerRouter (token/title_hierarchy/auto)
│    └─ Token Chunker (固定长度 + overlap)
├─ 7. Persist:
│    ├─ write_document()
│    ├─ write_chunks() → FTS5 同步
│    └─ write_chunk_embeddings()
└─ 返回: IngestionResult (status, document, chunks, metadata, error)
```

### 8.3 源族策略

文件: `retrieval/source_policy.py`

```python
SOURCE_POLICY = {
    "research":              ["web", "memory"],
    "analysis":              ["memory", "web"],
    "literature_review":     ["academic", "memory", "web"],
    "technical_comparison":  ["academic", "memory", "web"],
    "official_doc_analysis": ["official_doc", "web", "memory"],
    "code_or_repo_analysis": ["code", "official_doc", "web"],
    "gap_repair":            ["memory", "academic", "web", "mcp"],
}
```

YAML 策略文件: `configs/source_policies/`（academic.yaml, official.yaml, code.yaml, web_research.yaml）

### 8.4 HybridChunkRetriever

文件: `retrieval/chunk_retriever.py`（1815行）

**双路召回**: FTS5 全文搜索 + Dense Embedding 向量搜索

**16种排名 Profile**:
```
fts_only, dense_only, hybrid_current, bm25_embedding,
bm25_support_potential, bm25_source_quality,
beir_bm25_strong, beir_title_entity_boost, beir_gated_title_entity_boost,
hybrid_rrf_equal, hybrid_rrf_bm25_boost, hybrid_rrf_dense_boost,
hybrid_rrf_dense_80, hybrid_calibrated_dense_50/60/70/80,
hybrid_static_academic, hybrid_web_research, hybrid_official_source,
hybrid_with_reranker
```

**增强功能**: TOC Enhancement, Parent Expansion, LLM Reranker (qwen-flash)

---

## 9. 证据压缩与选择

### 9.1 三级压缩

文件: `evidence/compressor.py`

#### compress_evidence（旧版 evidence rows）

```
L0: Source Gate
  → is_evidence_row_writer_eligible()
  → 过滤: citation_unsafe, low_quality, non-compliant source

L1: Embedding Similarity
  → embed_with_fallback() 调外部 API
  → cosine_similarity() 计算 query-document 距离
  → 取 top l1_top_k（默认30）
  → 标记 selected_stage="L1"

L2: MMR Reranking
  → mmr_select_with_scores() 最大化相关性+多样性
  → 取 top l2_top_k（默认10）
  → 标记 selected_stage="L2_MMR"

L3: Writer Limits
  → 取 top l3_top_k（默认5）
  → 标记 selected_stage="writer", selected_for_writer=True
```

#### compress_chunks（fulltext chunks）

```
L0: Source Gate
  → explain_chunk_writer_eligibility()
  → 检查: citation_safe, source_quality_tier, language, source_constraint

L1: Chunk Score Ranking
  → 按 final_score 降序取 top-k

L2: MMR Reranking
  → 同样用 mmr_select_with_scores()

L3: Writer Limits
  → 每文档 ≤ max_chunks_per_document (3)
  → 每域名 ≤ max_chunks_per_domain (5)
  → 总 ≤ max_chunks_for_task_writer (25)
```

### 9.2 MMR 算法

文件: `evidence/mmr.py`

```python
def mmr_select(query_emb, doc_embs, docs, top_k, λ=0.7):
    # 迭代选择，每次平衡:
    #   λ * relevance(query, candidate)    # 相关性
    #   - (1-λ) * max_similarity(candidate, already_selected)  # 多样性
    selected = []
    remaining = list(range(len(docs)))
    for _ in range(top_k):
        best = argmax(remaining, λ*rel - (1-λ)*max_sim)
        selected.append(best)
    return selected
```

---

## 10. Coverage 规划与检查

### 10.1 Coverage Planner

文件: `coverage/coverage_planner.py`

- LLM 调用, prompt: `coverage_planner_prompt`（`prompts.py:215-254`）
- 生成 5-12 个 CoverageItem, 含: coverage_id, description, category, priority, required_source_families
- 失败时调用 `build_fallback_coverage_plan()` 确定性兜底

### 10.2 Coverage Checker

文件: `coverage/coverage_checker.py`

```python
build_coverage_trace(coverage_plan, task_outputs, evidence_rows):
    for each coverage_item:
        # 收集关联的证据行
        linked_evidence = _collect_evidence(...)
        
        # 判定状态:
        if contradiction_reasons:
            status = CONTRADICTED
        elif not evidence_ids:
            status = MISSING
        elif best_quality in {high, medium} and count >= 2:
            status = COVERED
        else:
            status = WEAK
        
        # 高优先级弱项标记推荐动作
        if priority == HIGH and status in {WEAK, MISSING, CONTRADICTED}:
            recommended_action = "research_level_gap_retrieval"
```

### 10.3 Coverage Evidence Pack Builder

文件: `coverage/coverage_evidence_pack_builder.py`

- 为每个 coverage item 选择最相关证据
- 过滤: selected_for_writer=True, evidence_quality ≥ medium
- 去重: URL+title 组合键, excerpt 指纹
- 输出: `CoverageEvidencePack`（含 top_evidence, depth_score, writer_instruction）

---

## 11. DAG 动态修复

### 11.1 修复循环

文件: `dynamic_dag/orchestrator.py`

```
for revision in 1..max_dynamic_revisions:

1. build_coverage_depth_trace()
   → 计算每个 coverage 的深度分数
   → is_shallow = covered 但 depth_score < 0.67

2. detect_dynamic_events()
   → 检测 7 种事件类型:
     COVERAGE_MISSING / WEAK / SHALLOW / CONTRADICTED,
     RETRIEVAL_EMPTY,
     TASK_DEGRADED,
     PROVIDER_UNAVAILABLE

3. build_budget_state()
   → 检查 5 维约束:
     max_dynamic_revisions, max_total_dynamic_tasks, max_total_tasks,
     max_queries_per_coverage, max_new_evidence_per_coverage

4. decide_repair()
   → TARGETED_REPAIR / WRITE_GAP_NOTE / NO_REPAIR

5. [TARGETED_REPAIR] generate_targeted_repair_revision()
   → 创建 T_GAP_001 任务

6. validate_revision()

7. AsyncDAGExecutor.execute(new_tasks)

8. 重算 coverage_trace → 迭代
```

---

## 12. Synthesis 与 Insight

### 12.1 Synthesis Engine

文件: `synthesis/synthesis_engine.py`

确定性覆盖率级合成（不需要 LLM）：
```python
build_synthesis_result(coverage_trace, task_outputs, gap_repair_summary):
    for each coverage item:
        finding = SynthesisFinding(
            finding_id, coverage_ids,
            statement (从 task output 汇总),
            evidence_ids, confidence,
            limitations, contradictions
        )
    return SynthesisResult(findings, trace)
```

### 12.2 Insight Layer

```
InsightPlan (insight_plan.py):
  → 检测任务原型 (protocol_comparison vs general_research)
  → 定义分析维度: mechanism, problem_solved, baseline,
    key_difference, tradeoff, judgment
  → 指定 section targets 和 warnings

InsightCards (insight_cards.py):
  → 从 coverage synthesis 和 evidence packs 生成结构化卡片
  → 每个卡片包含 6 维分析
  → 写入 insight_cards.json

InsightCard Checker (insight_card_checker.py):
  → 确定性自检: 检查每个卡片是否包含所有必需分析字段
```

---

## 13. Writer 子系统

### 13.1 Coverage-Aware Writer

文件: `writer/coverage_aware_writer.py`

```python
build_coverage_aware_writer_inputs(
    coverage_trace, synthesis_findings, gap_repair_summary,
    coverage_evidence_packs, evidence_gap_notes,
    insight_plan, insight_cards, writer_argument_input,
    retrieval_context
):
    # 构建 final_report_coverage_map
    for each coverage item:
        section = {
            coverage_id, status, priority,
            synthesis_finding, evidence_pack,
            writer_instruction (must_include, depth_requirements,
                                 source_constraints)
        }

render_coverage_aware_findings(...):
    # 渲染成 Writer prompt 文本
    # covered → 详细段落指令
    # weak → 保守写 + 局限性标注
    # missing → Evidence Gap Note 指令
```

### 13.2 Citation Renderer

文件: `writer/citation_renderer.py`

```python
render_chunk_citations(report, store):
    # 1. 解析所有 [[cite:CHUNK_ID]] 标记
    # 2. 查 EvidenceStore 验证 chunk 存在
    # 3. Source gate 检查 (citation_safe, quality_tier)
    # 4. 替换为 [1], [2], [3]...
    # 5. 生成 ### Chunk Sources 部分
    return CitationRenderResult(rendered_text, references, missing, invalid)
```

### 13.3 Insight Preflight

文件: `writer/insight_preflight.py`

基于固定 rubric 评估报告分析质量：
- 检查 6 个维度: mechanism, problem_solved, baseline, key_difference, tradeoff, judgment
- 输出: estimated_insight_quality (0-1), missing_dimensions, concrete_revision_instructions, should_revise
- 当 `should_revise=True` 且 `enable_insight_one_shot_revision=True` 时触发 writer revision

---

## 14. Red-Blue Verifier

### 14.1 三种模式

文件: `verifier/pipeline.py`

| 模式 | 步骤 |
|------|------|
| **lite** | 提取 → 绑定 → 规则扫描 → Red评审 → Blue修订 |
| **standard** | lite + active search（外部搜索修复高风险声明） |
| **full** | standard + iterative retrieval（多轮检索到置信度阈值） |

### 14.2 步骤详解

```
步骤1: Claim Extraction (claim_extractor.py)
  → 分句 + 类型分类 + 风险评级
  → 提取 citation markers ([[cite:CHUNK_ID]])
  → 最多 red_blue_max_claims (50) 条
  → 写入 claims.json + claims 表

步骤2: Evidence Binding (evidence_binder.py)
  3条策略按优先级:
  策略1: Citation Marker → store.get_chunk()
  策略2: Chunk Retrieval → HybridChunkRetriever (FTS5+Dense)
  策略3: Legacy Embedding Fallback
  → Error isolation: 单条失败不终止

步骤3: Rule Scanning (rule_scanner.py)
  确定性检测: no_evidence, citation_missing,
              low_quality_evidence, citation_unsafe_source,
              source_constraint_violation, overclaim_risk

步骤4: Red Review (red_agent.py)
  LLM 逐声明判断:
  - supported / partially_supported / weakly_supported
  - unsupported / contradicted / needs_more_context
  - source_constraint_violation

步骤5: [standard/full] Active Search (active_search.py)
  → 选择高风险 unsupported 声明
  → 重新搜索 → 全文摄入 → 再绑定 → 再评审

步骤6: [full] Iterative Retrieval
  → 多轮检索直到 min_confidence_to_stop

步骤7: Blue Revision (blue_agent.py)
  5种机械操作:
  - VERIFY (不改), ADD_CITATION (加引用)
  - DELETE (删), MODIFY (换引用源)
  - NEEDS_HUMAN_REVIEW

步骤8: Apply Revisions (revision_action.py)
  → 增量编辑，不动其余部分

步骤9: Build Audit (audit_writer.py)
  → red_blue_audit.json 含 summary + details
```

### 14.3 持久化顺序

```
1. extract_claims → 写 claims.json (artifact dir)
2. write claims to EvidenceStore (persist_claims_before_binding)
3. bind_claims_to_evidence
4. scan_claim_risks
5. review_claims_with_red_agent (LLM)
6. [optional: active_search → rebind → re-review]
7. [optional: iterative_retrieval]
8. generate_revision_actions (LLM)
9. apply_revision_actions
10. _persist_claim_support_trace
    → write claims (overwrites) + write claim_supports
11. write claim_evidence_bindings.json / red_verdicts.json / ...
12. build_red_blue_audit → write red_blue_audit.json
```

---

## 15. 数据模型与数据库 Schema

### 15.1 EvidenceStore 表结构

文件: `evidence/evidence_store.py`

| 表名 | 用途 | 关键列 |
|------|------|--------|
| `evidence` | 主证据表 | id, task_id, query, source_url, title, chunk_text, evidence_quality, selected_stage, selected_for_writer, relevance_score, mmr_score, metadata(TEXT JSON) |
| `retrieval_runs` | 检索运行记录 | task_id, query, provider, retrieval_status, source_count, effective_source_count |
| `compression_runs` | 压缩运行记录 | task_id, raw_tokens, compressed_tokens, compression_ratio, raw_chunks, selected_chunks, strategy |
| `documents` | 源文档 | document_id, canonical_url, title, domain, source_family, citation_safe, source_quality_tier, language, credibility_score, content_hash |
| `evidence_chunks` | 文档 chunks | chunk_id, document_id, text, section_title, page_num, char_start, char_end, token_count, metadata_json |
| `chunk_embeddings` | Chunk 向量 | chunk_id, embedding_provider, embedding_model, embedding_dimension, vector_json |
| `chunk_scores` | Chunk 评分 | score_id, run_id, chunk_id, task_id, bm25_score, embedding_score, mmr_score, final_score, final_rank, ranking_profile |
| `retrieval_events` | 检索事件 | event_id, run_id, task_id, query, num_candidates, num_fetched, num_documents_written, num_chunks_written |
| `claims` | 验证声明 | claim_id, run_id, claim_text, claim_type, risk_level, metadata_json |
| `claim_support` | 声明支持 | claim_id, chunk_id, run_id, support_label, support_score, binding_method, repair_round |
| `evidence_chunks_fts` | FTS5 全文索引 | chunk_id(unindexed), document_id(unindexed), title, text |

### 15.2 FTS5 全文搜索

```sql
-- 执行 FTS5 搜索
SELECT c.*, bm25(evidence_chunks_fts) AS bm25_score
FROM evidence_chunks_fts
JOIN evidence_chunks c ON c.chunk_id = evidence_chunks_fts.chunk_id
JOIN documents d ON d.document_id = c.document_id
WHERE evidence_chunks_fts MATCH ?
  AND d.source_family IN (?,?,?)
ORDER BY bm25_score ASC
LIMIT ?
```

### 15.3 关键模型

**TaskOutput** (`dag/task_schema.py:136-196`):
```python
class TaskOutput:
    task_id, task_type, status, summary, key_findings
    sources, raw_notes
    retrieval_status, search_provider, fallback_used
    source_count, effective_source_count
    evidence_ids, coverage_ids, evidence_quality
    latency_seconds, error, metadata (自由dict)
```

**CoverageEvidencePack** (`coverage/coverage_evidence_pack_builder.py:63-83`):
```python
dataclass CoverageEvidencePack:
    coverage_id, coverage_description, coverage_status
    coverage_depth_score
    top_evidence: list[EvidenceSnippet]
    source_diversity, evidence_coverage
    high_value_excerpts, missing_details, writer_instruction
```

**RedBlueResult** (`verifier/schemas.py:173-182`):
```python
class RedBlueResult:
    before_report, after_report
    audit: dict  # 来自 audit_writer.build_red_blue_audit()
    artifact_dir: str
```

---

## 16. Eval 与测试

### 16.1 Mini-Eval 系统

目录: `tests/drb_mini_eval/`

```
common.py  → 核心 eval 逻辑
├── _agent_success_blocker()    (标记单 run 成功/失败)
├── build_agent_output_gate()   (实验是否可评分)
├── build_metric_acceptance_report()  (candidate vs baseline)
├── write_eval_v2_artifacts()   (生成 eval_summary.json 等)
└── run_official_evaluation()   (调 DRB RACE/FACT 评分器)

run_agent.py              → 运行单实验
run_mini_eval.py          → 运行单题 mini-eval
run_ablation.py           → Ablation 实验
run_metric_gate_pair.py   → baseline vs candidate 对比
run_official_eval.py      → 官方 RACE/FACT 评分
build_official_subset.py  → 构建 3 题子集
export_official_raw_data.py  → 导出 raw_data
```

### 16.2 测试文件

```
tests/
├── test_coverage_evidence_pack.py  → Coverage pack 和 alignment trace 测试
├── test_eval_v2.py                 → Eval gate 和 agent_success_blocker 测试
├── test_dag.py                     → DAG 构建和执行测试
├── test_red_blue_verifier.py       → Verifier 集成测试
├── test_evidence_store.py          → EvidenceStore 测试
├── test_chunk_retriever.py         → ChunkRetriever 测试
├── test_retrieval_metrics.py       → 检索指标测试
├── test_synthesis_writer.py        → Synthesis + Writer 测试
├── test_gap_repair.py              → Gap Repair 测试
├── test_memory_recall.py           → Memory Recall 测试
└── ... (45+ files)
```

### 16.3 运行测试

```bash
# 运行所有测试
python -m pytest tests/

# 运行特定测试
python -m pytest tests/test_coverage_evidence_pack.py -xvs

# 运行 mini-eval
python tests/drb_mini_eval/run_mini_eval.py \
  --experiment-name my-experiment \
  --config-file tests/drb_mini_eval/configs/agentx_v2_controlled.json
```

---

## 17. 扩展点与常见任务

### 17.1 新增 Ranking Profile

1. 在 `RetrievalRankingProfile` enum 中添加新值（`retrieval/chunk_retriever.py:116-139`）
2. 在 `_final_score()` 方法中添加新分支（`chunk_retriever.py:900-1075`）

### 17.2 新增 Source Family

1. 在 `SourceFamily` enum 中添加新值（`retrieval/schemas.py`）
2. 在 `SOURCE_POLICY` dict 中配置任务类型 → families 映射（`retrieval/source_policy.py:17-57`）
3. 在 `FULLTEXT_SOURCE_FAMILIES` set 中添加（`retrieval/source_policy.py:59-69`）
4. 在 `RetrievalBroker._provider_for_source_family()` 中注册 provider（`retrieval/broker.py:230-239`）

### 17.3 新增搜索 Provider

1. 在 `search/providers/` 中创建新文件
2. 实现 `SearchProvider` ABC（`search/base.py`）
3. 在 `search/registry.py` 的 `create_provider()` 中注册

### 17.4 新增配置项

1. 在 `Configuration` 类中添加新 `Field()`（`configuration.py`）
2. 配置自动从 `RunnableConfig.configurable` 或环境变量解析
3. 自动获得 Web UI 支持（`x_oap_ui_config` metadata）

### 17.5 新增 Verifier 模式

1. 在 `verifier/pipeline.py` 的 `run_red_blue_verifier()` 中添加新分支
2. 配置 `red_blue_mode` 接受新值

### 17.6 修改 Writer 行为

1. `writer/coverage_aware_writer.py` - 修改 coverage map 和 writer 指令生成
2. `prompts.py:final_report_generation_prompt` - 修改最终报告 prompt

### 17.7 Trace 文件位置

所有 trace 写入 `configurable.dag_trace_dir`（默认 `data/traces/`）:
```
data/traces/
├── coverage_plan.json
├── dag_plan.json / task_plan.json
├── coverage_trace.json
├── synthesis_findings.json
├── coverage_evidence_pack.json
├── final_report_coverage_map.json
├── final_report_input_findings.md
├── dag_task_trace.json
├── dag_execution_summary.json
├── budget_trace.json
├── retrieval_trace.json / retrieval_broker_trace.json
├── compression_trace.json
├── evidence_summary.json
├── writer_trace.json
├── citation_render_trace.json
├── claim_evidence_outline.json
├── claim_evidence_bindings.json
├── red_blue_audit.json
├── coverage_claim_alignment_trace.json
├── rag_metrics.json
├── run_manifest.json
├── model_usage_trace.json
├── insight_plan.json / insight_cards.json
└── evidence.db (EvidenceStore)
```

### 17.8 LLM 调用点汇总

| 调用点 | 模型 | 代码位置 |
|--------|------|---------|
| 用户澄清 | `research_model` | `deep_researcher.py:L1699-1718` |
| 研究简报生成 | `research_model` | `L1757-1776` |
| Coverage Plan 生成 | `research_model` | `coverage/coverage_planner.py` |
| DAG Plan 生成 | `research_model` | `dag/planner.py:L238-246` |
| 任务搜索评估 | `task_search_model` | `deep_researcher.py:L1349-1357` |
| 任务摘要合成 | `research_model` | `L326-359` |
| 网页摘要 | `summarization_model` | `utils.py:L304-315` |
| LLM Reranker | `llm_reranker_model` | `retrieval/chunk_retriever.py:L1529-1567` |
| 最终报告 Writer | `final_report_model` | `deep_researcher.py:L2278-2301` |
| Insight Revision | `final_report_model` | `L2973-2977` |
| Red Review | `research_model` | `verifier/red_agent.py` |
| Blue Revision | `research_model` | `verifier/blue_agent.py` |

---

*文档基于代码完整阅读生成，涵盖所有模块、数据模型、执行流程和扩展点。*
