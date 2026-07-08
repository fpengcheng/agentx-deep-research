# AgentX Research Workspace — 阶段二准备：项目完整现状

> 生成日期：2025-06-20 | 分支：research-workspace-mvp | 最新提交：b765fc4

## 一、当前代码状态

### 1.1 产品层（已完成，阶段一）

```
src/open_deep_research_app/
  main.py                    FastAPI 入口，create_app()，lifespan 初始化
  api/health.py              GET /api/health，唯一已实现端点
  core/config.py             AppSettings(data_dir, app_db_path, workspace_root)
  core/errors.py             AppError + app_error_handler
  db/app_db.py               SQLite 连接，init_app_db()，app_metadata 表
  db/migrations.py           run_migrations() → init_app_db()
  storage/paths.py           get_data_dir/get_app_db_path/get_workspace_root/ensure_app_storage_dirs
  schemas/common.py          HealthResponse, ErrorBody, ErrorResponse
```

**AppSettings 默认值**：
| 字段 | 环境变量 | 默认值 |
|---|---|---|
| data_dir | AGENTX_APP_DATA_DIR | Path("data") |
| app_db_path | AGENTX_APP_DB_PATH | Path("data/app.db") |
| workspace_root | AGENTX_WORKSPACE_ROOT | Path("data/workspaces") |
| enable_cors | AGENTX_ENABLE_CORS | True |

**app.db 当前结构**：仅 app_metadata(key, value, updated_at) 表，schema_version='1'。

**路径函数**：
- `get_workspace_root()` → `data/workspaces/`
- `ensure_app_storage_dirs()` → 创建 data/、data/workspaces/、data/app.db 所在目录

### 1.2 核心引擎（改动后）

**最后一次改动（aa04c07）**：
- 删除同 run 记忆召回（memory_recall.py 等 5 文件）
- 压缩漏斗 L1 加入关键词融合（嵌入 70% + 关键词 30%）
- L1/L2/L3 参数提为 90/30/15
- 取消 `[:max_chunks_per_document]` 盲目截断，全量进漏斗
- `max_chunks_for_task_writer` 从 25 提为 120
- Source policy 移除 memory 源族

### 1.3 AgentX 配置关键默认值

| 字段 | 默认值 | 说明 |
|---|---|---|
| evidence_store_path | `"data/evidence/evidence.db"` | 所有 run 共享 |
| dag_trace_dir | `"data/traces"` | trace 文件目录 |
| enable_dag_research_planning | False | baseline profile，DAG profile 覆盖为 True |
| rag_profile | `"baseline"` | 默认不开任何高级功能 |

**配置解析链**：`RunnableConfig["configurable"]` → 环境变量 → Pydantic 默认值 → RAG profile 覆盖

### 1.4 AgentX 主图

```
START → clarify_with_user → write_research_brief → supervisor_subgraph → final_report_generation → END
```

4 节点，supervisor_subgraph 内部是 `supervisor ⇄ supervisor_tools`。

## 二、关键入口与调用链

### 2.1 图调用方式

```python
# 评测/测试中
graph = deep_researcher_builder.compile(checkpointer=MemorySaver())
final_state = await graph.ainvoke(
    {"messages": [{"role": "user", "content": "研究问题"}]},
    {"configurable": {"thread_id": "...", "rag_profile": "..."}},
)
```

### 2.2 DAG 模式完整链路

```
graph.ainvoke()
  → supervisor_subgraph
    → supervisor_tools
      → run_dag_research_supervisor(state, config)
        → AgentXResearchEngine(state, config, task_runner=...)
          → engine.run()
            → 1. _plan_coverage() → generate_coverage_plan(LLM)
            → 2. _plan_dag() → generate_dag_plan(LLM)
            → 3. _execute_dag() → AsyncDAGExecutor
                每任务: _run_dag_research_task()
                  → _run_single_retrieval()
                    → RetrievalBroker.retrieve() 或 ProviderRouter
                  → _persist_fulltext_evidence()
                    → DocumentIngestionPipeline(fetch→parse→clean→chunk→persist)
                  → compress_evidence() + compress_chunks()
                  → _synthesize_task_summary(LLM)
            → 4. run_dynamic_research_dag() 可选
            → 5. _build_coverage_controlled_artifacts()
            → 6. 返回 state 更新 dict
```

### 2.3 EvidenceStore 实例化位置

EvidenceStore 在以下位置被创建，路径来自 `Configuration.evidence_store_path`：
1. `_run_dag_research_task()` — 每任务一个实例
2. `AgentXResearchEngine._hydrate_aggregated_evidence_rows()`
3. `AgentXResearchEngine._repair_gaps()`
4. `canonicalize_evidence_rows()`
5. `final_report_generation` 中多处（citation renderer、RAG metrics 等）

### 2.4 摄入流水线入口

`_persist_fulltext_evidence()` 是唯一入口，签名为：
```python
def _persist_fulltext_evidence(
    *, task, retrieval_query, filtered_results, retrieval_status,
    configurable, config, store, retrieval_broker_trace,
    source_constraint_metadata, round_number
) -> int
```
需要调用方提供已实例化的 `EvidenceStore` 和 `Configuration`。

`_build_document_ingestion_pipeline(configurable)` 返回 `DocumentIngestionPipeline`，artifact_dir 设为 `evidence_store_path.parent / "artifacts"`。

## 三、数据库表结构

### 3.1 产品层 app.db（阶段一产物）

```
app_metadata(key TEXT PK, value TEXT, updated_at TEXT)
```

### 3.2 证据层 evidence.db（AgentX 引擎，不变）

11 张表：

| 表 | 作用 |
|---|---|
| evidence | 候选证据行（进压缩漏斗的条目） |
| documents | 源文档元数据（URL/标题/域名/质量评分） |
| evidence_chunks | 文档分块（父子同存，metadata_json 区分） |
| chunk_embeddings | 向量嵌入（JSON 存储） |
| retrieval_runs | 检索尝试记录（API/状态/来源数） |
| compression_runs | 压缩漏斗记录（入/出数量/策略） |
| retrieval_events | 分块检索事件 |
| chunk_scores | 块评分（BM25/嵌入/MMR/来源质量） |
| claims | 红蓝验证声明 |
| claim_support | 声明-证据绑定关系 |
| evidence_chunks_fts | FTS5 全文索引 |

## 四、路径关系

```
项目根目录
├── data/                          ← AppSettings.data_dir 默认值
│   ├── app.db                     ← 产品层数据库（阶段一）
│   ├── workspaces/                ← 工作区根（阶段一创建目录，无内容）
│   │   └── {workspace_id}/        ← 下一阶段创建
│   ├── evidence/
│   │   └── evidence.db            ← AgentX 证据库默认路径
│   ├── traces/                    ← AgentX trace 默认路径
│   └── reports/                   ← AgentX 报告默认路径
```

**关键事实**：
- `evidence_store_path` 默认 `data/evidence/evidence.db` — 所有 run 共享
- `dag_trace_dir` 默认 `data/traces` — 所有 run 共享（无 thread_id 子目录，但评测脚本会覆盖）
- `workspace_root` 默认 `data/workspaces` — 产品层独占，AgentX 不碰
- AppSettings 和 Configuration 是两套完全独立的配置系统，路径不互通

## 五、需要注意的点

### 5.1 两套配置不互通

AppSettings 和 Configuration 各自独立。AppSettings 管产品层路径，Configuration 管 AgentX 引擎路径。Workspace 化时需要把 `workspace_id` 路径注入到 AgentX 的 `evidence_store_path` 和 `dag_trace_dir` 中。

### 5.2 EvidenceStore 散落在多处

EvidenceStore 不是在统一的地方创建的，是在多个函数内部各自 `EvidenceStore(configurable.evidence_store_path)`。Workspace 化意味着每个 Workspace 需要独立的 evidence.db 路径，需要确保所有创建点都拿到正确的路径。

### 5.3 摄入流水线依赖完整 DAG 上下文

当前没有独立的"摄入一个 URL/PDF/文本"API。`_persist_fulltext_evidence()` 需要 ResearchTask、search results、已配置的 EvidenceStore。Workspace Source Library 需要一个新的摄入入口，复用 `DocumentIngestionPipeline` 但独立于 DAG 研究流程。

### 5.4 app.db 目前只有 app_metadata 表

Workspace、Source 等业务表还没建。阶段二需要设计并创建这些表，同时保持已有 app_metadata 不变。

### 5.5 ingestion.chunks 格式

`DocumentIngestionPipeline.ingest_candidate()` 产出 `ingestion.chunks` 是 `list[EvidenceChunkRecord]`。写入 EvidenceStore 时需要调用 `store.write_document()` → `store.write_chunks()` → 然后逐 chunk 调 `store.add_evidence()`。Source Library 的摄入流程需要复制这个写库逻辑。

### 5.6 父子 chunk 存储

父 chunk 和子 chunk 都存在 `evidence_chunks` 表，靠 `metadata_json` 中的 `chunk_level` 区分。父 chunk 有 `child_chunk_ids` 列表，子 chunk 有 `parent_chunk_id`。Workspace Source Library 必须保证这个 metadata 正确写入。

### 5.7 配置注入链路

当前评测脚本覆盖路径的方式是直接在 `config["configurable"]` 里设 `evidence_store_path` 和 `dag_trace_dir`。阶段二的产品层调用 AgentX 时，需要在 `config` 中注入 Workspace 专属路径。

### 5.8 阶段一测试用 TestClient 触发 lifespan

`test_health.py` 用 `with TestClient(app) as client:` 触发 lifespan。阶段二测试中如果涉及 app.db 表结构变更，需要在测试前确保 migrations 跑过。

### 5.9 阶段一唯一注册的路由是 health

FastAPI app 目前只有 `health.router`，prefix `/api`。阶段二新增的路由需要 `include_router` 到同一个 app 实例。

### 5.10 DB 连接是每操作新建

`get_connection()` 每调用创建新连接，用完关闭。没有连接池。SQLite 连接 timeout=30 秒。

### 5.11 阶段一和核心引擎完全隔离

`open_deep_research_app/` 没有任何 import 指向 `open_deep_research/`。阶段二如果要调用 AgentX 引擎（如 `DocumentIngestionPipeline`），需要新增跨包导入。
