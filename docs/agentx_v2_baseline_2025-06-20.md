# AgentX v2 现状基线文档

> 生成日期：2025-06-20 | 最后提交：`aa04c07`

---

## 一、项目结构

```
open_deep_research/
  src/open_deep_research/   # 主包，16 个子包，~147 .py 文件，~40,000 行
  src/legacy/               # 已废弃 v1 代码（6 文件，3317 行），无引用
  src/security/auth.py      # LangGraph 认证
  tests/                    # 88 测试文件
  docs/                     # 文档
  scripts/                  # 28 个评测/分析脚本
  data/                     # 运行时数据（traces, evidence DB, reports, audits）
  configs/                  # 源策略 YAML 配置
```

### 16 个子包

| 子包 | 行数 | 职责 |
|---|---|---|
| `evidence/` | ~4,500 | 证据存储、压缩漏斗、嵌入、搜索 |
| `ingestion/` | ~3,500 | 文档获取、HTML/PDF 解析、分块 |
| `retrieval/` | ~4,000 | 检索代理、chunk retriever、源策略 |
| `verifier/` | ~4,500 | 红蓝验证流水线、声明提取、证据绑定 |
| `dag/` | ~1,680 | DAG 规划器、构建器、异步执行器 |
| `dynamic_dag/` | ~1,240 | 动态 DAG 修复循环 |
| `writer/` | ~1,620 | 覆盖面感知写作、声明绑定写作、引用渲染 |
| `engine/` | ~990 | AgentXResearchEngine 编排 |
| `search/` | ~800 | 统一搜索抽象 |
| `synthesis/` | ~660 | 综合引擎、洞察计划/卡片 |
| `coverage/` | ~1,110 | 覆盖面规划、检查、证据包 |
| `eval/` | ~1,900 | RAG 指标、检索指标 |
| `gap_repair/` | ~300 | 覆盖面缺口修复 |
| `memory/` | ~180 | 规范器、矛盾检测（召回已删除） |
| `reliability/` | ~200 | 提供商可靠性追踪 |
| `task_search/` | ~300 | 自适应多轮任务搜索 |

---

## 二、主图结构

```
START → clarify_with_user → write_research_brief → supervisor_subgraph → final_report_generation → END
```

- **supervisor_subgraph**：`supervisor ⇄ supervisor_tools`，DAG 模式下立即委托给 AgentXResearchEngine
- **researcher_subgraph**：`researcher ⇄ researcher_tools → compress_research`（旧扁平模式用）

---

## 三、配置体系

### 5 级 RAG Profile

| Profile | 关键开关 |
|---|---|
| `baseline` | 全关（扁平并行） |
| `dag_snippet` | DAG 规划 |
| `dag_fulltext` | + 全文摄入 + 证据库 + 混合检索 + 压缩漏斗 |
| `dag_fulltext_claim_bound` | + 声明大纲 + 声明绑定写作 + 引用渲染 |
| `dag_fulltext_claim_bound_verified` | + 红蓝验证 + 主动搜索 |

### 压缩漏斗参数（已改进）

| 参数 | 值 |
|---|---|
| L1 top_k | 90（嵌入+关键词融合） |
| L2 top_k | 30（MMR，must_keep=5） |
| L3 top_k | 15 |
| `max_chunks_for_task_writer` | 120 |

### 记忆召回

- `enable_memory_recall`：False（已退役）
- 代码已删除：`memory_recall.py`、`vector_index.py`、`hybrid_retriever.py`、`schemas.py`
- Broker 中 memory 源族固定 fallthrough

### 红蓝验证

- `red_blue_enabled`：False（需 verified profile 开启）
- `red_blue_mode`：standard
- `red_blue_enable_active_search`：True（verified profile 中）

---

## 四、关键数据流

### DAG 引擎执行流程

```
CoveragePlan → DAGPlan → AsyncDAGExecutor(10 tasks)
  → 每任务: 检索(RetrievalBroker) → 摄入(DocumentIngestionPipeline) 
           → 压缩漏斗(compress_evidence + compress_chunks) → task writer
  → 聚合(aggregate_dag_results) → 动态DAG修复 → 覆盖面检查
  → 缺口修复 → 综合(SynthesisEngine) → Writer输入构建
  → 返回 LangGraph state
```

### 证据入库流程

```
搜索(Serper/Tavily) → 下载文档 → 解析(HTML/PDF) → 分块(AdaptiveEvidenceChunker)
  → evidence_chunks 表(全量) → evidence 表(候选，经过 domain/total 限制)
  → 压缩漏斗 → selected_for_writer 标记 → task writer → 最终报告 writer
```

---

## 五、SQLite 证据库

10 张表：`evidence`、`documents`、`evidence_chunks`、`chunk_embeddings`、`retrieval_events`、`retrieval_runs`、`compression_runs`、`chunk_scores`、`claims`、`claim_support`

关键特性：
- 父子 chunk 同存于 `evidence_chunks`，靠 metadata 区分
- FTS5 全文索引支持 BM25 检索
- 向量嵌入 JSON 序列化存储（非向量索引）
- 跨 run 共享（默认路径 `data/evidence/evidence.db`），DRB 评测独立 DB

---

## 六、压缩漏斗

两个入口：
- `compress_evidence()`（evidence 行）：L0 来源门控 → L1 嵌入+关键词(90) → L2 MMR(30) → L3 上限(15)
- `compress_chunks()`（chunk 对象）：同上，额外 must_keep=5，含文档/域名上限

MMR λ=0.7（70% 相关性，30% 多样性）。

---

## 七、红蓝验证流水线

```
声明提取 → 风险评估 → 证据绑定(HybridChunkRetriever) 
  → Red 代理验证 → 主动搜索(standard/full) → Blue 代理修复 
  → 修订应用 → 审计输出
```

29 条声明中 65% 支持、20% 无支持，`verify_only_risky_claims=True` 导致无支持声明被跳过 Red 验证。

---

## 八、已删除/废弃内容

| 内容 | 状态 |
|---|---|
| 同 run 记忆召回 | 已删除 |
| 跨 run 记忆 | 从未实现 |
| `legacy/` 包 | 废弃，无引用 |
| GROBID/Marker 解析器 | 最小桩 |
| 迭代检索 (full mode) | 实验性，默认关 |

---

## 九、大规模文件（重构候选）

| 文件 | 行数 |
|---|---|
| `deep_researcher.py` | 4,018 |
| `configuration.py` | 2,488 |
| `chunk_retriever.py` | 1,815 |
| `evidence_store.py` | 1,400 |
| `rag_metrics.py` | 1,027 |
| `research_engine.py` | 984 |
| `verifier/pipeline.py` | 906 |
| `verifier/active_search.py` | 800 |
| `document_pipeline.py` | 800 |
| `evidence_binder.py` | 590 |
| `compressor.py` | 595 |
| `citation_renderer.py` | 584 |
| `chunker.py` | 588 |

---

## 十、关键架构问题

1. **evidence 表 vs evidence_chunks 表二重性**：同一 chunk 可能在两个表各存一份，逻辑复杂
2. **evidence 表无 run_id**：跨 run 污染无法追溯
3. **HybridChunkRetriever 只被验证使用**：能力未下沉到压缩漏斗
4. **配置爆炸**：~200 字段，profile 覆盖逻辑复杂
5. **状态膨胀**：AgentState ~50 字段，大量字段只用于追踪/审计
6. **chunk 嵌入 JSON 存储**：无向量索引，大规模检索受限
7. **红蓝验证 `verify_only_risky_claims`**：跳过了大部分声明的实际验证
