# AgentX v2 架构对话总结

日期：2025-06-20

---

## 一、5 级 RAG 配置

- `baseline`：原始 supervisor-researcher 扁平并行
- `dag_snippet`：+ DAG 规划 + CoveragePlanner
- `dag_fulltext`：+ 全文摄入 + SQLite 证据库 + 三级压缩漏斗 + 混合检索
- `dag_fulltext_claim_bound`：+ 声明-证据大纲 + `[[cite:CHUNK_ID]]` 引用
- `dag_fulltext_claim_bound_verified`：+ Red-Blue 对抗验证 + 主动搜索

## 二、LangGraph 的角色

LangGraph 是骨架（编排层），AgentX 16 个子包是血肉：

- LangGraph 做：StateGraph 节点调度、Command 动态路由、Checkpoint 持久化、子图嵌套
- DAG 引擎和红蓝验证对 LangGraph 是黑盒调用，只有一个 `await` 的关系

## 三、SQLite 证据库数据流

```
搜索 → 下载全文 → 分块 → evidence_chunks 表(全量) → evidence 表(候选) → 压缩漏斗 → writer
```

- 默认共享 DB：`data/evidence/evidence.db`
- DRB 评测：每道题独立 DB
- 跨 run 数据积累存在，但只有红蓝验证在利用

## 四、压缩漏斗

### 原始参数（已改进）

| 参数 | 改前 | 改后 |
|---|---|---|
| L1 top_k | 30 | 90 |
| L2 top_k | 10 | 30 |
| L3 top_k | 5 | 15 |
| must_keep | 3 | 5 |

### L1 打分的改进

改前：纯嵌入余弦相似度
改后：嵌入(70%) + 关键词 Jaccard 重叠(30%) 融合

关键词提取：CJK 单字 unigram + 拉丁词 2+ 字符，零额外 API 成本。

### 压缩漏斗 vs HybridChunkRetriever

| | 压缩漏斗 | HybridChunkRetriever |
|---|---|---|
| 阶段 | DAG 任务执行中 | 红蓝验证 |
| 数据 | 单任务 ~200 chunks | 全库 3000+ chunks |
| 目的 | 选 chunk 给 writer | 找支撑证据 |
| 方法 | L1→L2→L3 过滤 | BM25+嵌入+RRF+LLM reranker |

两者互补，不重复。

## 五、红蓝验证

- 4 个模式：`off` / `lite`(无主动搜索) / `standard`(一轮检索) / `full`(迭代)
- DRB-69 跑 standard：29 条声明，19 支持，6 无支持，1 矛盾
- 声明无支撑率 20.7%，6 条未触发 Red 攻击验证（`verify_only_risky_claims=True` 全部跳过了）
- 红蓝验证本身耗时 438 秒（~7 分钟）

## 六、记忆召回

### 功能分析
- 同 run 内跨任务关键词召回，`recall_evidence()` 全表扫描 + 规则打分
- 两个问题：1) 跨任务污染破坏 DAG 独立性；2) RetrievalBroker 短路逻辑（memory 成功→跳 web）
- 跨 run 从未实现（`enable_cross_run_memory=False`）
- 结论：同 run 内有有害无益，已删除

### 删除内容
- `memory/memory_recall.py`、`vector_index.py`、`hybrid_retriever.py`、`schemas.py`
- `write_memory_recall_trace` 函数
- Broker 中 `_retrieve_memory` 方法
- Source policy 中 memory 源族
- `enable_memory_recall` 默认 → False

## 七、父子 Chunk 与证据筛选

### 定义
- parent：整章节 child 文本拼接，粗粒度，`should_cite: False`
- child：段落级分块，细粒度，`should_cite: True`
- 同存于 `evidence_chunks` 表，靠 metadata 区分

### 问题
```python
# chunker_router.py 返回顺序
return [*parents, *children]

# deep_researcher.py 截断
selected_chunks = ingestion.chunks[:max_chunks_per_document]  # [:3]
```
父 chunk 全排在前 3 位 → 只有父 chunk 进 evidence 表 → 子 chunk 全部丢弃。
压缩漏斗对粗粒度父 chunk 做 L1/L2/L3 意义不大。

### 修复
- 删除 `[:max_chunks_per_document]` 截断，全量 chunk 进压缩漏斗
- `max_chunks_for_task_writer` 从 25 提到 120，让 L1=90 有足够候选池
- 压缩漏斗成为真正的守门员

## 八、DRB-69 运行分析

| 指标 | 值 |
|---|---|
| 下载文档 | 72 篇 |
| chunk 总数 | 2616 |
| evidence 行 | 313 |
| selected_for_writer | 129 |
| 数据库大小 | 114MB |
| 耗时 | 30 分钟（超时） |

### 慢的原因
```
DAG 任务执行(10 tasks): ~15 分钟 (50%)
红蓝验证:             ~7 分钟  (23%)
最终报告 LLM:         ~3 分钟  (10%)
后续处理(RAG指标等):  ~3 分钟  (10%)
其他:                 ~2 分钟  (7%)
```
没有单一瓶颈，是"全功能开启"的累加效应。

## 九、后续改进方向

1. 红蓝验证 `verify_only_risky_claims` 可考虑关掉，让无支撑声明走完整 Red 攻击验证
2. 跨 run 记忆层可用 HybridChunkRetriever 的能力重建（不在同 run 内召回）
3. `max_chunks_per_domain=5` 可适当放宽
4. 非 benchmark 场景可关 `enable_rag_metrics_export`
