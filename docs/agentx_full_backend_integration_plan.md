# AgentX 完整后端能力接入方案

Status: implementation plan
Date: 2026-07-03

本文档沉淀完整讨论后的 AgentX 接入方案。目标不是把 AgentX 200+ 底层配置项全部暴露给前端，而是让前端少量清晰选择可以真实触发完整 AgentX v2 后端能力，并保留审计、复跑、验收和精细调试能力。

## 1. 总目标

用户从前端启动一次研究时，应能选择：

- Depth: `Deep` / `Verified Lite` / `Verified Standard` / `Verified Full`
- Review Mode: `Guided` / `Auto`
- Source Scope: `Workspace Only` / `Workspace + Web` / `Web For Gaps`
- Model Matrix: 默认简单，专家模式可精确到每个模型调用点

后端必须把这些选择解析成真实 AgentX 配置，并保存到 run/report/verifier 元数据中。最终目标是：

```text
Verified Full + Auto + Web For Gaps
= coverage/DAG 自动确认
+ full-text RAG
+ chunk-level evidence
+ claim-bound writer
+ Red-Blue full verifier
+ active search
+ iterative retrieval
+ write-back
+ audit artifacts
```

## 2. AgentX 后端完整能力

AgentX v2 完整能力包括：

| 能力 | 后端模块 |
| --- | --- |
| Coverage planning | `src/open_deep_research/coverage/` |
| Static DAG planning | `src/open_deep_research/dag/` |
| Async DAG execution | `src/open_deep_research/engine/research_engine.py` |
| Dynamic DAG repair | `src/open_deep_research/dynamic_dag/` |
| Gap repair | `src/open_deep_research/gap_repair/` |
| Full-text ingestion | `src/open_deep_research/ingestion/` |
| SQLite evidence memory | `src/open_deep_research/evidence/` |
| Hybrid retrieval / rerank | `src/open_deep_research/retrieval/` |
| Source policy / source gate | `configs/source_policies/`, `src/open_deep_research/evidence/source_gate.py` |
| Coverage synthesis | `src/open_deep_research/synthesis/` |
| Claim-bound writer | `src/open_deep_research/writer/claim_bound_writer.py` |
| Citation rendering | `src/open_deep_research/writer/citation_renderer.py` |
| Red-Blue verifier | `src/open_deep_research/verifier/` |
| Active search | `src/open_deep_research/verifier/active_search.py` |
| Iterative retrieval | `src/open_deep_research/verifier/iterative_retrieval.py` |
| RAG metrics / ablation | `src/open_deep_research/eval/`, `scripts/` |

核心配置轴是 `rag_profile`：

| Profile | 含义 |
| --- | --- |
| `baseline` | 原始 flat supervisor/researcher 路径 |
| `dag_snippet` | DAG planning，但仍偏 snippet |
| `dag_fulltext` | full-text ingestion、chunk evidence、hybrid retrieval |
| `dag_fulltext_claim_bound` | 增加 claim-evidence outline 和 claim-bound writer |
| `dag_fulltext_claim_bound_verified` | 增加 Red-Blue、active search、iterative retrieval、verified traces |

## 3. 当前接入状态和关键缺口

当前前端不是薄壳，已经接入了主线研究工作台：

- workspace/source/QA 主流程
- URL/text/PDF ingestion
- coverage/DAG review
- research run
- report 展示
- citation/evidence drawer
- verifier lite 展示

但要达到完整 AgentX，需要修这些关键缺口。这里的原则是：新运行使用
AgentX canonical 配置，不为了旧命名做长期双写；旧字段只作为历史读取兼容。

| 缺口 | 影响 | 优先级 |
| --- | --- | --- |
| app settings 仍保留 `research_profile` / `verifier_mode` 旧命名 | 新运行配置语义和 core `rag_profile` / `red_blue_mode` 不一致 | P0 |
| 缺少统一 Depth 配置入口 | Verified 等级可能没有真实驱动 core Red-Blue | P0 |
| research-flow/guided path 硬编码 `deepseek:deepseek-v4-flash` | 模型路由不可控 | P0 |
| 当前 verifier 主要是 app lite/existing audit | 未完整调用 core `run_red_blue_verifier` | P0 |
| `SnapshotHybridRetrievalGateway` 偏轻 | 未完全跑满 retrieval broker/source policy/rerank/trace | P1 |
| Source Scope 只有部分语义 | `Web For Gaps` 需要补齐后端约束 | P1 |
| run/report/verifier 未统一保存 canonical effective config/model matrix | 难以审计和复跑 | P1 |
| Audit 抽屉所需 read model 不完整 | 前端难以展示 traces | P1 |

## 4. 产品控制面

### 4.0 Canonical 配置原则

新运行只以完整 AgentX 后端能力为基准，避免配置层越来越厚：

- 前端保存和提交 `depth`、`review_mode`、`source_scope`、`model_matrix`。
- 后端解析为 core canonical 字段：`rag_profile`、`red_blue_enabled`、`red_blue_mode`、`allow_external_search`、source policy、runtime budgets。
- 不为新运行继续新增或双写 `research_profile`、`verifier_mode` 这类旧字段。
- 历史数据里已有旧字段时，只在 read model / migration adapter 中 best-effort 翻译展示。
- run manifest 只记录 resolved canonical config 和必要的 legacy source metadata，不让旧字段继续成为配置真相来源。

### 4.1 Depth

不单独问用户是否开启 Red-Blue。Red-Blue 由 Depth 自动决定。

| Depth | `rag_profile` | `red_blue_enabled` | `red_blue_mode` | 含义 |
| --- | --- | --- | --- | --- |
| `Deep` | `dag_fulltext_claim_bound` | false | `off` | 深度 RAG + claim-bound writer，不跑验证器 |
| `Verified Lite` | `dag_fulltext_claim_bound_verified` | true | `lite` | claim extraction/binding/Red review，不 active search |
| `Verified Standard` | `dag_fulltext_claim_bound_verified` | true | `standard` | Lite + 一轮 active search |
| `Verified Full` | `dag_fulltext_claim_bound_verified` | true | `full` | Standard + iterative retrieval 多轮补证 |

默认策略：

- 日常默认：`Deep`
- 正式交付默认：`Verified Standard`
- DRB-69 / 验收：`Verified Full`

### 4.2 Review Mode

| Review Mode | 行为 | 适合 |
| --- | --- | --- |
| `Guided` | coverage/DAG 先给用户确认 | 重要题目、需要控制研究范围 |
| `Auto` | 自动确认 coverage/DAG，直接跑到 report/verifier | 端到端验收、自动化运行 |

后端语义：

```text
Guided:
  auto_confirm_coverage_plan = false
  auto_confirm_dag_plan = false

Auto:
  auto_confirm_coverage_plan = true
  auto_confirm_dag_plan = true
  coverage_plan_review_seconds = 0 or 1
  dag_plan_review_seconds = 0 or 1
```

### 4.3 Source Scope

前端不问 `allow_external_search`，只展示 Source Scope。

| Source Scope | 语义 | 后端映射 |
| --- | --- | --- |
| `Workspace Only` | 仅使用当前工作区资料，最可复现 | `allow_external_search=false`，禁止 web |
| `Workspace + Web` | 研究全过程允许外部搜索 | `allow_external_search=true`，research/gap/verifier 都可 web |
| `Web For Gaps` | 优先 workspace，只在证据不足或验证阶段联网补证 | 主研究 workspace-first，gap repair / active search 可 web |

默认策略：

- 普通开放研究：`Web For Gaps`
- 严格闭卷：`Workspace Only`
- 最新信息/市场新闻：`Workspace + Web`
- Verified Full：默认 `Web For Gaps`

注意：完整 AgentX 不等于必须联网。`Verified Full + Workspace Only` 仍然是完整闭卷深度研究，只是证据来源限制在 workspace。

## 5. Source Policy

Source Scope 决定“能不能出 workspace”，Source Policy 决定“哪些来源可信”。

已有 source policies：

| Policy | 允许 | 阻断 | 最低分 |
| --- | --- | --- | --- |
| `academic` | `peer_reviewed_journal`, `academic_preprint`, `official_doc` | `low_quality_web`, `content_farm` | 0.65 |
| `official` | `official_doc`, `company_doc`, `code` | `low_quality_web`, `content_farm`, `unaffiliated_blog` | 0.70 |
| `web_research` | `web`, `official_doc`, `company_doc`, `peer_reviewed_journal`, `academic_preprint` | `low_quality_web`, `content_farm` | 0.45 |
| `code` | `code`, `official_doc`, `company_doc` | `low_quality_web`, `content_farm` | 0.70 |

定为不做 DRB-69 专用 source policy，而是按题型自动选择：

| 题型 | 推荐 policy |
| --- | --- |
| 学术综述 / benchmark | `academic` |
| 标准 / 协议 / 产品技术分析 | `official` + `code` + `academic` |
| 监管 / 法规 / 政策 | `official` |
| 开放市场 / 新闻动态 | `web_research`，关键结论仍优先官方/数据库 |

默认来源优先级：

```text
workspace selected sources
official / regulatory / standards / primary docs
peer-reviewed papers / academic databases
company docs / code repos
reputable web / news
blogs / forums / social / aggregator
low-quality web / content farm
```

博客/论坛默认不能作为关键事实主证据，只能作为低权重背景、用户反馈或社区观点。`low_quality_web` 和 `content_farm` 应直接阻断。

## 6. Model Matrix

### 6.1 原则

前端普通模式简单，专家模式可精确到每一个模型调用点。

普通用户看到：

```text
Model Profile
Base Model
```

高级用户看到：

```text
Model Matrix
Planning / Retrieval / Research / Writer / Red-Blue / QA
每个 route 可 inherit / explicit / disabled
```

### 6.2 粗中有细的粒度

不要把所有模型调用点都做成一组固定字段。长期结构应采用稀疏覆盖：

```text
AgentXModelMatrix:
  base_model
  route_overrides: dict[route_id, ModelRoute]
```

普通模式只显示：

| Group | 覆盖 route |
| --- | --- |
| `Base` | 默认继承模型 |
| `Planning` | brief、coverage、DAG、query generation |
| `Research` | DAG task、compression、synthesis、evidence evaluation |
| `Writer` | claim outline、final writer、citation repair |
| `Verifier` | claim extraction、binder、red、blue、active search、iterative retrieval |
| `QA` | workspace QA、report follow-up QA |
| `Embedding/Rerank` | embedding、reranker，按 provider 能力单独处理 |

专家模式允许展开到具体 route，但仍然只保存用户显式覆盖的 route。没有覆盖的 route 继承 group 或 base model。这样可以精确控制每一个模型调用点，又不会在 settings、DB、API 和前端表单里复制几十个字段。

### 6.3 测试期默认

当前测试期统一使用：

```text
deepseek:deepseek-v4-flash
```

覆盖：

- coverage planner
- DAG planner
- research task
- writer
- verifier
- QA

这样方便 DRB-69 和其他验收复现。

### 6.4 长期模型路由

Schema：

```text
ModelRoute:
  mode: inherit | explicit | disabled
  model: optional string
  max_tokens: optional int
  temperature: optional float
  timeout_seconds: optional int

AgentXModelMatrix:
  base_model
  route_overrides:
    clarification
    research_brief_writer
    app_plan_draft
    coverage_planner
    app_coverage_draft
    dag_planner
    query_generator
    search_summarizer
    llm_reranker
    dag_task_runner
    task_compressor
    coverage_checker
    evidence_evaluator
    synthesis_engine
    insight_cards
    claim_outline_writer
    final_writer
    citation_repair
    claim_extractor
    evidence_binder
    red_agent
    blue_agent
    active_search_query_builder
    iterative_retrieval
    workspace_qa
    report_followup_qa
    embedding
```

上面 route id 是 resolver 支持的 canonical key，不要求每个 workspace 都显式保存。保存时只保留 override；运行时 resolve 成完整 matrix，写入 run manifest。

每次 run 保存 resolved model matrix：

```json
{
  "resolved_model_matrix": {
    "coverage_planner": {
      "model": "deepseek:deepseek-v4-flash",
      "source": "base_model",
      "status": "verified"
    },
    "final_writer": {
      "model": "deepseek:deepseek-v4-flash",
      "source": "base_model",
      "status": "verified"
    }
  }
}
```

### 6.5 Model Registry

前端下拉不应让用户随便手填模型名。后端提供 Model Registry，只展示：

- API key 已配置
- smoke test 通过
- 能力匹配当前 route 的模型

能力测试：

| Test | 用途 |
| --- | --- |
| `chat_ping` | 普通聊天模型可用 |
| `structured_output` | coverage/DAG/verifier schema 输出可用 |
| `long_context` | writer 长上下文可用 |
| `embedding_ping` | embedding API 可用 |
| `reranker_ping` | reranker 可用 |

API 规划：

```text
GET  /api/models/catalog
POST /api/models/test
POST /api/models/test-all
GET  /api/model-routes/defaults
POST /api/model-routes/resolve
GET  /api/model-routes/run/{run_id}
```

## 7. 成本和速度上限

按当前后端默认值，真实上限为：

| 项目 | 默认值 |
| --- | --- |
| 初始 DAG tasks | 8 |
| Dynamic DAG 额外 tasks | 10 |
| 最大总任务近似 | 18 |
| DAG 并发 | 3 |
| task retries | 2 |
| DAG 全局超时 | 600s |
| 每 task 自适应搜索轮数 | 3 |
| Red-Blue 抽取 claims | 50 |
| Red agent 最多验证 claims | 12 |
| Blue 最多修正 claims | 6 |
| Standard active search claims | 3 |
| 每个 active search top_k | 5 |
| active search 单 claim 超时 | 120s |
| Full iterative rounds | 2 |
| Full 每轮 active search claims | 3 |
| active search 总次数预算 | 12 |
| Red-Blue 总 LLM 调用预算 | 30 |
| Red-Blue 总超时 | 600s |

第一版不新增复杂 UI，只在 Run Config / Audit 中展示这些上限。后续可做 preset：

| Preset | DAG tasks | 并发 | Verifier |
| --- | --- | --- | --- |
| `Conservative` | 6 | 2 | Lite/Standard 小预算 |
| `Default` | 8 | 3 | 当前默认 |
| `Evaluation` | 8 + dynamic | 3 | Verified Full |

## 8. 报告输出规则

不新增复杂报告设置，直接按后端能力固定为 AgentX 默认报告契约：

```text
Style: Deep Research Report
Language: Auto, same as user
Citation: evidence-bound factual claims
Unsupported inference: not allowed as fact
Evidence gaps: must be explicit
```

具体规则：

- 报告偏深度研究长文，不是短决策简报。
- 中文提问默认中文报告。
- 关键事实、数据、比较、判断必须绑定 citation。
- 无证据推断不能写成事实，只能写成不确定性、局限或 evidence gap。
- 证据不足时使用明确表述，例如：`当前证据不足以支持确定结论`。
- citation 使用内部 `[[cite:CHUNK_ID]]`，最终渲染为编号引用。

## 9. 失败策略

按当前后端风格，默认是失败安全、记录审计、尽量继续。

| 场景 | 策略 |
| --- | --- |
| 外部搜索失败 | 降级继续，写 evidence gap，不直接失败 |
| Provider rate limit / timeout | retry/fallback，记录 `search_errors` |
| Search auth/config 错误 | 按关键配置错误处理，可使对应阶段失败 |
| Red-Blue 发现高危问题 | 自动修正，生成 Blue actions |
| 修正预算耗尽 | 标 `NEEDS_HUMAN_REVIEW` |
| citation 不足/无效 | 生成带警告报告，写 `citation_render_trace` |
| Red-Blue pipeline 失败 | 保留原报告，verification 标 failed，写 failed audit |

前端状态：

| 状态 | 含义 |
| --- | --- |
| `Completed` | 完成且无严重问题 |
| `Completed with warnings` | 有 evidence gaps、citation warnings、search failure 或低风险 finding |
| `Needs human review` | 有未处理高危 finding、修正预算耗尽、关键 coverage 缺失 |
| `Failed` | 关键链路失败，无法生成可读报告 |

## 10. 前端展示深度

定为：

```text
主页面简洁
+ Audit 抽屉
```

### 10.1 主页面

主页面展示：

- final report
- citation chips
- evidence drawer
- coverage summary
- verifier summary
- report follow-up QA
- 顶部状态摘要

顶部摘要示例：

```text
Verified Standard · Guided · Web For Gaps · 8 DAG tasks · 42 citations · 3 warnings
```

### 10.2 Audit 抽屉

Audit 抽屉用于验收、debug、复跑和可信解释，不叫 Debug。

Tabs:

| Tab | 内容 |
| --- | --- |
| `Run Config` | effective profile、source scope、red_blue_mode、model matrix、预算上限 |
| `Coverage Trace` | coverage items、covered/shallow/missing、gap notes、evidence count |
| `Retrieval Trace` | query、provider、source family、selected chunks、dropped reasons、fallback/errors |
| `Red-Blue Audit` | claims、bindings、verdicts、Blue actions、before/after、human review |
| `Active Search Trace` | claim-level query、provider、new evidence、write-back、errors |

第一版只做摘要 + raw artifact links。第二版再做 task/claim 级展开。

## 11. 验收标准

以通用 AgentX 能力为准，DRB-69 只是代表性测试题。

### L1 跑通验收

通过条件：

- research session created
- coverage generated/confirmed
- DAG generated/confirmed
- run completed
- report generated
- artifacts saved
- frontend 能打开报告

### L2 证据验收

通过条件：

- 有 coverage trace
- 有 retrieval/evidence artifact
- 报告有 citations
- citation 能打开 evidence drawer
- 关键结论尽量绑定 evidence
- evidence gap 明确标注

### L3 验证验收

通过条件：

- `red_blue_audit` 存在
- claims extracted > 0
- claims verified > 0
- claim evidence bindings 存在
- red verdicts 存在
- revision actions 存在
- Standard/Full 有 active search trace
- Full 有 iterative retrieval trace

Red-Blue 有 finding 不代表失败。失败条件是高危 finding 未处理、citation missing 未标记、unsupported claim 被当成事实保留。

### L4 质量验收

通过条件：

- 人工阅读通过
- 无未处理高危 finding
- citation validity rate 达标
- claim support rate 达标
- 高优先 coverage 没有明显缺失
- 报告语言/格式符合要求

Metric gate 作为辅助，不作为唯一标准。

DRB-69 作为：

```text
Verified Full + Auto + Web For Gaps
```

用于证明完整链路可以触发：

- DAG
- full-text RAG
- claim-bound writer
- Red-Blue full
- active search
- iterative retrieval
- Audit artifacts

## 12. 兼容策略

定为：

```text
旧数据兼容展示
新运行走 canonical AgentX profile
```

旧 workspace / old run / old report：

- 继续能打开
- 缺失新 artifact 显示 `Not available`
- Audit 抽屉标记 `Legacy run` 或 `Partial artifacts`
- 不强制补生成 claim outline / red-blue audit / retrieval trace
- 如果旧记录里只有 `research_profile` / `verifier_mode`，read model 可以翻译成展示标签，但不把它们作为新运行配置继续传播

新运行：

- 统一走 Depth/Review/Source Scope/Model Matrix 解析
- 保存 canonical effective config
- 保存 resolved model matrix
- 保存 source scope/source policy
- 保存 budget trace
- 保存 writer/citation/verifier/audit artifacts
- 不双写旧配置字段；必要时只记录 `legacy_config_source` 便于排查历史来源

新增：

```text
agentx_capability_version = "agentx_full_v1"
```

旧数据不做重迁移，只做 nullable 字段和兼容 read model。兼容的目标是“能看”，不是让旧配置模型继续参与新链路。

## 13. 最小运行契约

完整接入不靠暴露大量底层字段，而靠每次新运行都形成一份 canonical contract。

### 13.1 前端提交

新 run 只需要提交这些产品级字段：

```text
depth
review_mode
source_scope
model_matrix.base_model
model_matrix.route_overrides
selected_workspace_source_ids
question
```

说明：

- `selected_workspace_source_ids` 只在用户选择特定资料范围时使用。
- `route_overrides` 是稀疏 map，可以为空。
- 不提交 `research_profile` / `verifier_mode`。

### 13.2 后端解析

后端必须解析出：

```text
rag_profile
red_blue_enabled
red_blue_mode
allow_external_search
source_policy
auto_confirm_coverage_plan
auto_confirm_dag_plan
runtime_budgets
resolved_model_matrix
```

解析后的对象是新运行的唯一配置真相。旧字段只允许在历史 read model 中翻译展示，不进入新 run command。

### 13.3 必存产物

每次新 run 至少保存：

```text
run_manifest.json
canonical_effective_config.json
resolved_model_matrix.json
artifact_manifest.json
```

按 Depth 条件保存：

| Depth | 必存 artifact |
| --- | --- |
| `Deep` | coverage trace、DAG trace、retrieval/evidence trace、writer trace、citation trace |
| `Verified Lite` | Deep artifacts + claims、bindings、red/blue audit |
| `Verified Standard` | Lite artifacts + active search trace |
| `Verified Full` | Standard artifacts + iterative retrieval trace |

### 13.4 Read Model 责任

Read model 只做聚合和降级展示：

- 有新 artifact 就展示摘要和 raw artifact link。
- 缺 artifact 就显示 `Not available`。
- legacy run 标记 `Legacy run` 或 `Partial artifacts`。
- 不根据旧字段反向构造新配置。

## 14. 后端实现方案

### Phase 0: 配置贯通

目标：让前端选择真实驱动 core AgentX，并清理配置真相来源。

任务：

1. 新增 `AgentXEffectiveConfigBuilder`，输出 canonical AgentX config。
2. Workspace settings 新增/改用 `depth`、`review_mode`、`source_scope`、`model_matrix`。
3. 新运行不再依赖 `research_profile` / `verifier_mode`。
4. Depth -> `rag_profile` + `red_blue_enabled` + `red_blue_mode`。
5. Source Scope -> `allow_external_search` + source policy semantics。
6. 保存 canonical effective config 到 run manifest。
7. 对旧 settings/run/report 做 read-only translation，保证历史页面可展示。

重点文件：

- `src/open_deep_research_app/research_runs/infrastructure/settings_config_builder.py`
- `src/open_deep_research_app/workspace/domain/settings.py`
- `src/open_deep_research/configuration.py`
- `src/open_deep_research/manifest.py`

### Phase 1: Research Flow 模式接入

任务：

1. Research session 增加 Depth、Review Mode、Source Scope。
2. Guided 保留人工确认。
3. Auto 自动确认 coverage/DAG。
4. 修掉 coverage/DAG 生成的硬编码模型。
5. 让 coverage/DAG generation 使用 Model Matrix route。

重点文件：

- `src/open_deep_research_app/research_flow/application/research_flow_orchestrator.py`
- `src/open_deep_research_app/guided_research/application/orchestrator.py`
- `src/open_deep_research_app/research_control/infrastructure/llm_gateway.py`

### Phase 2: Model Matrix 和 Model Registry

任务：

1. 增加 compact `WorkspaceModelMatrix` schema：`base_model + route_overrides`。
2. 增加 model registry。
3. 增加 smoke test endpoints。
4. 增加 route resolver。
5. 替换硬编码 `deepseek:deepseek-v4-flash`。
6. run manifest 保存 resolved matrix。
7. 不为每个 route 增加独立 DB column 或前端表单字段。

测试期默认所有 chat route 使用 `deepseek:deepseek-v4-flash`。

### Phase 3: RAG / Retrieval 完整化

任务：

1. 增强或替换 `SnapshotHybridRetrievalGateway`。
2. 接入 retrieval broker/source policy/source gate。
3. 接入 full-text chunk retrieval、dense/hybrid/rerank。
4. 保存 retrieval trace、source routing trace、provider health/error/fallback trace。
5. 补齐 `Web For Gaps` 语义。

重点文件：

- `src/open_deep_research_app/research_runs/infrastructure/retrieval_gateway.py`
- `src/open_deep_research/retrieval/`
- `src/open_deep_research/evidence/`

### Phase 4: Writer 链路完整化

任务：

1. 确保 final writer 使用 coverage evidence pack。
2. 确保 claim-evidence outline 进入 writer context。
3. 确保 citation render trace 写入 artifacts。
4. report materializer 使用完整 writer input，不只拼轻量文本。
5. 保存 writer input、claim outline、citation trace、evidence index。

重点文件：

- `src/open_deep_research/deep_researcher.py`
- `src/open_deep_research/writer/`
- `src/open_deep_research_app/report_review/application/report_generation_service.py`

### Phase 5: Full Red-Blue 接入

任务：

1. Verified modes 自动调用 core `run_red_blue_verifier`。
2. Report review verifier lite 只作为历史/人工 review 入口兼容，新 verified run 走 core Red-Blue。
3. 保存 red_blue_audit、claims、bindings、verdicts、revision actions。
4. Standard 保存 active_search_trace。
5. Full 保存 iterative_retrieval_trace。
6. Report 页面读取 before/after 和 audit summary。

重点文件：

- `src/open_deep_research/verifier/`
- `src/open_deep_research/deep_researcher.py`
- `src/open_deep_research_app/report_review/`
- `src/open_deep_research_app/ui_read_models/application/verification_view_service.py`

### Phase 6: Audit 抽屉和 Read Models

任务：

1. Report header 展示 mode/status/citation/warnings。
2. Audit drawer 读取 canonical effective config、coverage trace、retrieval trace、red-blue audit、active search trace。
3. 老数据缺失 artifact 时显示 `Not available`。
4. 增加 raw artifact links。

重点前端区域：

- report detail page
- research run detail page
- verification detail page
- shared Audit drawer

### Phase 7: 验收和通用测试

测试集：

1. DRB-69: `Verified Full + Auto + Web For Gaps`
2. Workspace-only 内部资料题
3. Academic / benchmark 题
4. Official / policy 题
5. Code / repo 题
6. Open web 最新信息题

验收按 L1/L2/L3/L4 分层记录。

必须保留的验收证据：

| 验收项 | 证据 |
| --- | --- |
| 配置贯通 | `canonical_effective_config.json` 中有 Depth/Source/Review 解析结果 |
| 模型路由 | `resolved_model_matrix.json` 中每个触发 route 有 model/source/status |
| Deep 链路 | coverage/DAG/retrieval/writer/citation artifacts 存在 |
| Verified Lite | claims/bindings/red-blue audit 存在 |
| Verified Standard | active search trace 存在 |
| Verified Full | iterative retrieval trace 存在 |
| 旧数据兼容 | legacy report 可打开，缺失 artifact 显示 `Not available` |
| DRB-69 | 使用 `Verified Full + Auto + Web For Gaps` 跑通并产生完整 audit artifacts |

## 15. 非目标

本阶段不做：

- 不把 200+ AgentX 底层字段全部做成普通 UI。
- 不为 DRB-69 写死专用逻辑。
- 不强迫旧数据补齐新 artifacts。
- 不为旧配置字段保留新运行双写链路。
- 不让普通用户手填未测试模型。
- 不把 Source Scope 和 Model Matrix 混成一个概念。
- 不把 Audit 抽屉做成默认主页面。

## 16. 最终落地定义

完成后，前端一次研究运行应满足：

```text
用户选择:
  Depth
  Review Mode
  Source Scope
  Model Matrix/Profile

后端解析:
  rag_profile
  red_blue_enabled
  red_blue_mode
  source policy
  canonical effective config
  resolved model matrix
  runtime budgets

执行:
  coverage
  DAG
  RAG
  writer
  citation rendering
  optional Red-Blue
  optional active search
  optional iterative retrieval

产物:
  report
  citation map
  evidence index
  coverage trace
  retrieval trace
  writer trace
  red-blue audit
  active search trace
  run manifest

前端展示:
  简洁报告页
  evidence drawer
  verifier summary
  Audit drawer
```

一句话：完整接入不是展示全部字段，而是让少量产品选择真实驱动完整 AgentX v2 后端链路，并且每次运行都可审计、可复跑、可验收。
