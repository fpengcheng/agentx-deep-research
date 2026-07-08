# AgentX v2 架构分析：RAG 配置、压缩漏斗、检索与 LangGraph 角色

## 一、5 级 RAG 配置文件

定义在 `configuration.py:35-123` 的 `RAG_PROFILE_OVERRIDES`，每一级是上一级的增量叠加。

### Level 1: baseline
- `enable_dag_research_planning: False`
- 原始 supervisor-researcher 扁平并行模式
- 搜索 API 返回摘要片段，无全文获取，无分块，无 SQLite 证据库

### Level 2: dag_snippet
- `enable_dag_research_planning: True`
- 启用 DAG 规划器 + CoveragePlanner + AsyncDAGExecutor（拓扑排序，依赖执行）
- 仍依赖搜索摘要，无全文摄入

### Level 3: dag_fulltext（+17 标志位）
- 核心新增：`enable_fulltext_ingestion`、`enable_chunk_level_evidence`、`enable_hybrid_retrieval`
- 全文获取 → 解析分块 → SQLite 证据存储 → 三级压缩漏斗
- 混合检索 + LLM 重排序 + 嵌入相似度 + MMR

### Level 4: dag_fulltext_claim_bound（+4 标志位）
- `enable_claim_evidence_outline`、`enable_claim_bound_writer`
- 声明-证据大纲构建 + `[[cite:CHUNK_ID]]` 结构化引用
- 写作器被约束为只引用实际存在的证据

### Level 5: dag_fulltext_claim_bound_verified（+9 标志位）
- `red_blue_enabled: True`、`enable_claim_level_verifier`
- Red-Blue 对抗验证引擎：Red 攻击方反驳声明 → Blue 修复方整合证据
- 主动搜索回写 + Before/After 指标对比

---

## 二、SQLite 证据库数据生命周期

### 数据来源
所有数据来自每个 DAG 任务执行时的实时写入。同一个 SQLite 文件跨所有任务共享。

### 写入路径

1. **搜索 + 全文摄入**（主要路径）：Tavily/DuckDuckGo 搜索 → 下载全文 → 解析分块 → 每个 chunk 调用 `store.add_evidence()`
2. **非全文模式**（dag_snippet 级别）：直接写入搜索摘要片段
3. **MCP 工具调用**：工具输出截断后写入

### 入库时机
- **压缩前**：全量 chunk 以 `selected_for_writer=False`、`selected_stage="raw_fulltext"` 写入
- **压缩后**：被选中的 chunk 通过 `store.update_evidence_quality()` 更新为 `selected_for_writer=True`

### 关键结论
入库的是压缩**前**的全量 chunk，压缩漏斗只是更新 `selected_for_writer` 标记。HybridChunkRetriever 面对的是全量原始数据，噪声较大。

---

## 三、压缩漏斗 vs HybridChunkRetriever

### 压缩漏斗（DAG 任务执行时）

| 维度 | 特征 |
|---|---|
| 时机 | 每个 DAG 任务执行中 |
| 数据范围 | 一个任务刚下载的 ~200 chunks |
| 方法 | L0 来源门控 → L1 嵌入+关键词融合 → L2 MMR → L3 writer 限制 |
| 目的 | 选高质量 chunk 给 task writer 写摘要 |
| 输入特征 | 高相关性、高冗余度（同文档多个变体 chunk） |

### HybridChunkRetriever（红蓝验证时）

| 维度 | 特征 |
|---|---|
| 时机 | 最终报告生成后 |
| 数据范围 | 整个 SQLite 库的所有 chunks（跨所有任务，3000+） |
| 方法 | BM25 FTS + 稠密嵌入 + RRF/校准融合 + 可选 LLM reranker |
| 目的 | 从全局证据中找支撑/反驳特定 claim 的 chunk |
| 输入特征 | 低信噪比、高分散度（大量与当前 claim 无关的 noise） |

### 为什么不重复
压缩漏斗是**生产者**（决定哪些 chunk 高质量入库），HybridChunkRetriever 是**消费者**（从全局库中检索已有 chunk 验证声明）。前后衔接，完全互补。

---

## 四、LangGraph 的角色

### 项目中的全部 LangGraph 引用

整个项目只有 4 处 import LangGraph：
- `deep_researcher.py`: `StateGraph`, `Command`
- `state.py`: `MessagesState`
- `utils.py`: `get_store`

### LangGraph 做了什么
作为**导演/编排骨架**，负责：
- 状态管理（AgentState/SupervisorState/ResearcherState）
- Checkpoint 持久化（节点间自动保存状态）
- 节点调度（决定"下一步执行哪个节点"）
- Command 路由（`Command(goto=...)` 动态流向）
- 子图嵌套（supervisor_subgraph、researcher_subgraph）

### LangGraph 不做什么
DAG 引擎和 Red-Blue 验证器对 LangGraph 是**黑盒调用**，只有一个 `await` 的关系：

```python
# DAG 引擎
dag_result = await run_dag_research_supervisor(state, config)
return Command(goto=END, update=dag_result)

# Red-Blue 验证
red_blue_result = await run_red_blue_verifier(...)
```

LangGraph 不知道内部发生的任何事（CoveragePlan、DAGPlan、检索、压缩、验证），也不参与 DAG 任务的 LLM 调用、搜索、并发执行。

### 三层套娃结构

```
顶层图: clarify → brief → supervisor_subgraph → final_report → END
                               │                       │
                               await                   await
                               ↓                       ↓
                          DAG 引擎              Red-Blue 验证
                       （黑盒调用）              （黑盒调用）
```

---

## 五、压缩漏斗改进（已实施）

### 参数调整（`configuration.py`）

| 参数 | 改前 | 改后 |
|---|---|---|
| `compression_l1_top_k` | 30 | 90 |
| `compression_l2_top_k` | 10 | 30 |
| `compression_l3_top_k` | 5 | 15 |

### L1 关键词融合（`compressor.py`）

- 改前：纯嵌入余弦相似度排序
- 改后：`0.7 × embedding_score + 0.3 × keyword_score` 融合排序
- 关键词提取：CJK 字符 unigram + 拉丁词 2+ 字符，Jaccard 式重叠计算
- 零额外 API 成本（纯 CPU 字符串匹配）

### MMR must_keep 调整

- 改前：L1 top 3 直接保送到 L2
- 改后：L1 top 5 直接保送到 L2

### 改进后漏斗

```
200 chunks
  │
  ├─ L0: source_gate（来源过滤）
  │
  ├─ L1: keyword + embedding 融合 → top 90
  │
  ├─ L2: MMR（top 5 直接保送）→ top 30
  │
  └─ L3: writer 限制 → top 15
```

### 未加入的能力

LLM reranker **不**适合放在压缩漏斗：
- 压缩漏斗候选集小（~200）、信噪比高，MMR 已足够
- LLM reranker 应留在 HybridChunkRetriever，用于验证检索的大规模低信噪比场景
- 放在压缩漏斗会导致每个 DAG 任务额外 LLM 调用，投入产出比不好

---

## 六、关键文件索引

| 文件 | 说明 |
|---|---|
| `src/open_deep_research/deep_researcher.py` | 主 LangGraph 图（4019 行） |
| `src/open_deep_research/configuration.py` | 200+ 配置字段 + RAG_PROFILE_OVERRIDES |
| `src/open_deep_research/engine/research_engine.py` | AgentXResearchEngine DAG 编排 |
| `src/open_deep_research/evidence/compressor.py` | 压缩漏斗实现 |
| `src/open_deep_research/evidence/evidence_store.py` | SQLite 证据存储 + FTS5 |
| `src/open_deep_research/retrieval/chunk_retriever.py` | HybridChunkRetriever（20+ 排序 profile） |
| `src/open_deep_research/retrieval/broker.py` | RetrievalBroker 源族路由 |
| `src/open_deep_research/verifier/evidence_binder.py` | 验证检索调用方 |
| `src/open_deep_research/evidence/mmr.py` | MMR 算法（λ=0.7） |
| `src/open_deep_research/memory/memory_recall.py` | 证据记忆召回（关键词匹配） |
