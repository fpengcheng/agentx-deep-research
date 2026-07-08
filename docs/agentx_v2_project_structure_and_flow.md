# AgentX v2 项目结构与 Agent 全流程

日期：2026-06-06 Asia/Shanghai

本文用于交接当前 `open_deep_research` 项目的完整结构、AgentX v2 改造后的核心模块边界，以及一次 Deep Research Agent 运行从用户输入到最终报告、审计和评测产物的全链路。

当前结论先写清楚：AgentX v2 的本地实现、受控运行、产物追踪、预检门禁和评测工具链已经完成；官方 RACE/FACT 分数已经通过 DeepSeek Pro scorer 重跑产出，但没有证明通过 metric gate。strict-isolated candidate 的 RACE overall 为 `0.4530`，低于 baseline `0.4776`；FACT valid_rate 为 `0.6783`，高于 baseline `0.2222`。当前状态是 `LOCAL-COMPLETE / OFFICIAL-SCORED / METRIC-GATE-FAILED`。

## 一、项目总结构

仓库根目录负责项目配置、运行入口和文档：

| 路径 | 作用 |
| --- | --- |
| `README.md` | 原项目说明、快速开始和配置说明。 |
| `pyproject.toml` | Python 包配置、依赖、ruff 配置和开发依赖。 |
| `langgraph.json` | LangGraph 部署入口，当前图入口为 `./src/open_deep_research/deep_researcher.py:deep_researcher`。 |
| `uv.lock` | `uv` 锁定依赖版本。 |
| `.env.example` | 环境变量模板。 |
| `docs/` | AgentX v2 架构、验收、阶段性评测记录。 |
| `examples/` | 示例研究报告。 |
| `src/` | 主代码。 |
| `tests/` | 单元测试、集成测试、DRB mini-eval、官方 RACE/FACT 适配工具。 |
| `data/` | 运行生成的 trace、evidence、report、eval result 等本地产物目录。 |

## 二、主代码结构

`src/open_deep_research/` 是当前 Agent 主体。它保留原 Open Deep Research 的 LangGraph 外壳，并在研究执行阶段接入 AgentX v2 的分层研究引擎。

| 模块 | 核心职责 |
| --- | --- |
| `deep_researcher.py` | LangGraph 主入口；负责澄清、研究简报、Supervisor、Researcher 子图、DAG 任务执行、最终报告生成、Red-Blue 调用。 |
| `configuration.py` | 所有运行配置；包括模型、搜索、DAG、Coverage、Memory、Gap Repair、Red-Blue、trace、manifest、评测预算等开关。 |
| `state.py` | LangGraph state、structured output schema、Supervisor/Researcher 状态定义。 |
| `prompts.py` | 澄清、研究简报、Supervisor、Researcher、压缩、最终报告等提示词。 |
| `utils.py` | 模型构造、工具构造、token limit、结果保存、模型 usage trace 提取等通用工具。 |
| `manifest.py` | 统一 run manifest 生成，记录配置快照和关键 artifact 是否存在。 |
| `engine/research_engine.py` | AgentX v2 研究引擎编排层；把 Coverage、DAG、Retrieval、Memory、Gap Repair、Synthesis、Writer、Reliability、Manifest 串成一个完整阶段。 |

AgentX v2 新增或强化的核心能力分布如下：

| 目录 | 作用 |
| --- | --- |
| `coverage/` | Coverage Planner、Coverage Checker、Coverage Trace、Coverage Validator。先定义“这次研究必须覆盖什么”，再检查任务输出是否满足。 |
| `dag/` | DAG 任务规划、依赖构图、异步执行、结果聚合、任务 trace。把原来偏平行的研究拆成有依赖关系的研究任务图。 |
| `retrieval/` | Retrieval Broker、source family 路由、source constraint 策略、MCP/web/academic/code/official-doc/memory provider 适配。 |
| `evidence/` | EvidenceStore、搜索 ProviderRouter、搜索结果 chunk、证据质量、压缩、MMR、embedding、retrieval/compression trace。 |
| `memory/` | Evidence Memory recall、canonicalization、cross-run memory、contradiction memory、memory trace。 |
| `gap_repair/` | 高优先级覆盖缺口的 bounded repair；补检索、写回证据、重算 coverage。 |
| `synthesis/` | 把任务输出和 coverage trace 汇总成面向写作的 synthesis findings。 |
| `writer/` | Coverage-aware writer input、最终报告 coverage map、writer trace。 |
| `verifier/` | Red-Blue 审计；claim extraction、rule scan、evidence binding、red verification、blue revision、active search、iterative retrieval。 |
| `reliability/` | Provider health/error/fallback trace，把检索失败、fallback、重试等运行健康信息显式化。 |

## 三、测试与评测结构

`tests/` 分成两类：模块级质量测试和 DRB mini-eval / 官方测评适配。

| 路径 | 作用 |
| --- | --- |
| `tests/test_coverage_core.py` | Coverage plan/check/trace 基础测试。 |
| `tests/test_dag.py` | DAG planner、builder、executor、legacy tool-call stability。 |
| `tests/test_dag_state_propagation.py` | DAG 父子任务上下文传播。 |
| `tests/test_retrieval_broker.py` | Source-aware retrieval broker 和 provider 路由。 |
| `tests/test_query_constraints.py` | journal-only / peer-reviewed source constraint 识别、query augmentation、非合规来源过滤。 |
| `tests/test_memory_recall.py` | Evidence Memory recall、cross-run/stale/canonicalization/contradiction trace。 |
| `tests/test_gap_repair.py` | Gap repair 查询生成、检索、证据写回和 coverage 重算。 |
| `tests/test_synthesis_writer.py` | Synthesis findings、coverage-aware writer、coverage map。 |
| `tests/test_red_blue_*.py` | Red-Blue lite、standard、full、targeted paths、coverage audit、active search。 |
| `tests/test_provider_reliability.py` | Provider timeout、retry、fallback、错误隔离。 |
| `tests/test_reliability_manifest.py` | run manifest artifact presence/missing 记录。 |
| `tests/test_eval_v2.py` | mini-eval summary、runtime health、source constraint gate、metric acceptance gate。 |
| `tests/test_final_report_input_trace.py` | 最终报告输入 trace 和模型 usage trace。 |
| `tests/drb_mini_eval/` | 固定 DRB 3Q 子集、agent runner、ablation、official raw-data export、RACE/FACT wrapper、acceptance gate。 |

`tests/drb_mini_eval/` 的关键脚本：

| 脚本 | 作用 |
| --- | --- |
| `run_agent.py` | 跑 baseline 或 AgentX v2，并输出 `runs/results.jsonl`、trace、summary、report。 |
| `run_metric_gate_pair.py` | baseline + AgentX v2 成对运行，并在预检通过后调用官方测评。 |
| `run_official_eval.py` | 对已有 raw data 单独重跑官方 RACE/FACT。 |
| `run_acceptance_gate.py` | 根据 baseline/candidate `eval_summary.json` 生成 `metric_acceptance_report.json`。 |
| `export_official_raw_data.py` | 把本地结果导出为官方 deepresearch bench raw-data 格式。 |
| `ablation.py` / `run_ablation.py` | 多配置对比、badcase、coverage/retrieval failure analysis。 |
| `configs/baseline_controlled.json` | 受控 baseline 配置。 |
| `configs/agentx_v2_controlled.json` | 受控 AgentX v2 配置。 |

## 四、Agent 总体控制流

LangGraph 主图在 `deep_researcher.py` 中构建。外层节点很少，复杂度主要被压到 Supervisor 子图和 AgentXResearchEngine 中。

```mermaid
flowchart TD
    A["用户输入 messages"] --> B["clarify_with_user"]
    B -->|无需澄清| C["write_research_brief"]
    B -->|需要澄清| Z["END: 返回澄清问题"]
    C --> D["research_supervisor 子图"]
    D --> E["final_report_generation"]
    E --> F{"red_blue_enabled?"}
    F -->|yes| G["run_red_blue_verifier"]
    F -->|no| H["保存/返回最终报告"]
    G --> H
    H --> I["END"]
```

主图节点职责：

| 节点 | 代码位置 | 职责 |
| --- | --- | --- |
| `clarify_with_user` | `deep_researcher.py` | 根据用户消息判断是否需要追问；如果 `allow_clarification=false` 则直接进入研究简报。 |
| `write_research_brief` | `deep_researcher.py` | 把用户对话转成结构化 `ResearchQuestion` / `research_brief`，作为后续研究任务输入。 |
| `research_supervisor` | `deep_researcher.py` | 研究执行阶段；如果启用 DAG 研究规划，优先走 AgentX v2 引擎，否则回退原 Supervisor 工具调用流程。 |
| `final_report_generation` | `deep_researcher.py` | 汇总研究 notes、DAG context、coverage-aware findings，生成最终报告，并写入 final report 输入、coverage map、usage trace 等产物。 |

## 五、Supervisor 层流程

Supervisor 子图有两条路径：AgentX v2 DAG 路径和原始 flat supervisor 路径。

```mermaid
flowchart TD
    A["research_supervisor"] --> B{"enable_dag_research_planning?"}
    B -->|yes| C["run_dag_research_supervisor"]
    C --> D{"AgentXResearchEngine 成功?"}
    D -->|yes| E["返回 DAG aggregated context"]
    D -->|no| F["回退原 supervisor"]
    B -->|no| F
    F --> G["supervisor LLM 决定 ConductResearch 或 ResearchComplete"]
    G --> H["supervisor_tools 并发调用 researcher_subgraph"]
    H --> G
    G -->|ResearchComplete| I["返回 notes"]
```

AgentX v2 路径不是替换整个 LangGraph，而是在 `research_supervisor` 阶段替换“如何做研究”。这样保留了原项目可配置、可部署、可回退的外壳。

原始路径仍然保留：

| 组件 | 作用 |
| --- | --- |
| `supervisor` | 使用 `lead_researcher_prompt` 决定要不要创建 `ConductResearch` 任务或结束。 |
| `supervisor_tools` | 执行 Supervisor 发出的 research tool calls，并行调用 `researcher_subgraph`。 |
| `researcher` | 单个 researcher ReAct 循环，调用搜索/MCP/think 等工具。 |
| `researcher_tools` | 安全执行 researcher 工具调用。 |
| `compress_research` | 把单个 researcher 的原始消息压缩成 Supervisor 可消费 notes。 |

## 六、AgentX v2 引擎全流程

AgentX v2 的主编排在 `engine/research_engine.py:AgentXResearchEngine.run()`。一次完整运行如下：

```mermaid
flowchart TD
    A["Research Brief"] --> B["Coverage Planner"]
    B --> C["DAG Planner"]
    C --> D["DAG Builder"]
    D --> E["Async DAG Executor"]
    E --> F["每个 DAG Task: Retrieval Broker / ProviderRouter"]
    F --> G["EvidenceStore 写入 raw evidence"]
    G --> H["Evidence Compression + MMR"]
    H --> I["Task-level synthesis"]
    I --> J["DAG Result Aggregator"]
    J --> K["Coverage Checker"]
    K --> L{"高优先级 gaps?"}
    L -->|yes| M["Gap Repair"]
    M --> K
    L -->|no| N["Synthesis Engine"]
    N --> O["Coverage-aware Writer Inputs"]
    O --> P["DAG aggregated context"]
    P --> Q["Execution / Retrieval / Memory / Reliability Traces"]
    Q --> R["Run Manifest"]
    R --> S["Final Report Generation"]
    S --> T["Optional Red-Blue Verifier"]
```

每个阶段更具体地说：

| 阶段 | 输入 | 输出 | 关键代码 |
| --- | --- | --- | --- |
| Coverage Planner | `research_brief` | `coverage_plan.json` | `coverage/generate_coverage_plan` |
| DAG Planner | `research_brief` + coverage plan | `dag_plan.json` / `task_plan.json` | `dag/generate_dag_plan` |
| DAG Builder | DAG plan | runtime tasks with dependencies | `dag/DAGBuilder` |
| Async Executor | runtime tasks | executed `ResearchTask` / `TaskOutput` | `dag/AsyncDAGExecutor` |
| Retrieval Broker | task query、coverage IDs、source family preference | retrieval result + broker trace | `retrieval/RetrievalBroker` |
| Source Constraint | task text / prompt source rule | augmented query + filtered results | `retrieval/query_constraints.py` |
| Evidence Store | retrieved chunks | SQLite evidence rows | `evidence/EvidenceStore` |
| Evidence Compression | task evidence rows | selected writer evidence | `evidence/compressor.py` |
| Task Synthesis | selected evidence context | task summary + key findings | `_synthesize_task_summary` |
| Result Aggregation | all task outputs | `dag_final_context.md` | `dag/aggregate_dag_results` |
| Coverage Checker | coverage plan + task outputs + evidence | `coverage_trace.json` | `coverage/build_coverage_trace` |
| Gap Repair | high-priority gaps | `gap_retrieval_trace.json` / `gap_repair_summary.json` | `gap_repair/run_gap_repair` |
| Synthesis Engine | coverage trace + task outputs | `synthesis_findings.json` / `synthesis_trace.json` | `synthesis/build_synthesis_result` |
| Writer Preparation | coverage trace + synthesis findings | `final_report_coverage_map.json` / `writer_trace.json` | `writer/build_coverage_aware_writer_inputs` |
| Reliability Trace | retrieval broker trace | provider health/error/fallback trace | `reliability/build_reliability_traces` |
| Manifest | trace dir + config snapshot | `run_manifest.json` | `manifest/build_run_manifest` |

## 七、单个 DAG 任务内部流程

单个 DAG task 的执行入口是 `deep_researcher.py:_run_dag_research_task()`。

```mermaid
flowchart TD
    A["ResearchTask"] --> B["识别 source constraint"]
    B --> C["augment retrieval query"]
    C --> D{"enable_retrieval_broker?"}
    D -->|yes| E["RetrievalBroker.retrieve"]
    D -->|no| F["ProviderRouter.retrieve"]
    E --> G["filter_results_for_source_constraints"]
    F --> G
    G --> H["chunk_search_results"]
    H --> I["EvidenceStore.add_evidence"]
    I --> J["compress_evidence"]
    J --> K["update evidence quality / selected_for_writer"]
    K --> L["build evidence context"]
    L --> M{"selected evidence exists?"}
    M -->|yes| N["LLM task synthesis"]
    M -->|no| O["low-confidence no-evidence summary"]
    N --> P["TaskOutput"]
    O --> P
```

这个设计解决了三个关键问题：

| 问题 | 当前处理方式 |
| --- | --- |
| 检索来源不稳定 | ProviderRouter 有 retry、timeout、fallback；Retrieval Broker 记录 source family 和 trace。 |
| benchmark 中 source rule 容易被写作阶段破坏 | task 层识别 hard source constraint，query 增强，结果过滤，writer context 明确禁止放松来源规则。 |
| 最终报告容易引用弱证据 | EvidenceStore 记录 evidence quality，compression 选择 writer evidence，coverage-aware writer 只拿绑定后的 evidence context。 |

## 八、最终报告与 Red-Blue 流程

`final_report_generation` 负责把研究阶段产出的 notes 转成最终报告。AgentX v2 路径下，它会优先消费 DAG aggregated context、coverage-aware findings、final report coverage map 和 writer trace。

最终报告阶段会生成或更新这些信息：

| 产物 | 作用 |
| --- | --- |
| `final_report.md` 或最终 `AIMessage` | 用户看到的最终研究报告。 |
| `final_report_input_trace.json` | 最终报告模型输入追踪，用于排查报告是否真正消费 DAG/coverage/evidence。 |
| `final_report_coverage_map.json` | coverage item 到最终报告内容/限制说明/证据状态的映射。 |
| `writer_trace.json` | writer 使用了哪些 synthesis findings、coverage gaps、limitations。 |
| `model_usage_trace.json` | 从 provider metadata 中提取 token usage；有 metadata 时记录 prompt/completion/total tokens。 |

如果 `red_blue_enabled=true`，最终报告之后进入 Red-Blue 审计：

```mermaid
flowchart TD
    A["Final Report"] --> B["Claim Extractor"]
    B --> C["Rule Scanner"]
    C --> D["Evidence Binder"]
    D --> E["Red Agent Verification"]
    E --> F{"mode"}
    F -->|lite| G["Blue Agent Revision"]
    F -->|standard| H["Active Search"]
    H --> I["write back evidence"]
    I --> G
    F -->|full| J["Iterative Retrieval"]
    J --> G
    G --> K["red_blue_audit.json"]
```

Red-Blue 模式：

| 模式 | 定位 |
| --- | --- |
| `lite` | 轻量 claim verification，不主动补检索。 |
| `standard` | 默认稳定模式；对有限 risky claims 做一轮 active search，并可写回 Evidence Memory。 |
| `full` | 实验模式；多轮 iterative retrieval，有更高成本和延迟风险。 |

## 九、关键运行产物

一次 AgentX v2 运行通常在 `dag_trace_dir` 下产生以下文件，默认目录是 `data/traces`，mini-eval 会按问题隔离为 `runs/traces/<question_id>/`。

| 产物 | 说明 |
| --- | --- |
| `coverage_plan.json` | 研究必须覆盖的 coverage items。 |
| `dag_plan.json` | DAG plan，包括任务、依赖、coverage linkage。 |
| `task_plan.json` | 任务计划视图。 |
| `dag_task_trace.json` | 每个 DAG task 的状态、重试、耗时、输出。 |
| `dag_execution_summary.json` | DAG 总任务数、成功/降级/跳过/forced synthesis 等。 |
| `budget_trace.json` | max task、并发、retry、timeout 等预算和实际使用。 |
| `dag_final_context.md` | 供最终报告消费的聚合上下文。 |
| `retrieval_trace.json` | provider retrieval 原始轨迹。 |
| `retrieval_broker_trace.json` | broker source family、memory/external routing、actual families。 |
| `source_routing_trace.json` | source family 路由视图。 |
| `memory_recall_trace.json` | Evidence Memory recall 命中情况。 |
| `evidence.db` | SQLite 证据库；mini-eval 下每个问题默认独立。 |
| `compression_trace.json` | raw chunks、selected chunks、压缩比例、embedding mode。 |
| `evidence_summary.json` | task evidence 质量和选中情况汇总。 |
| `evidence_canonicalization_trace.json` | evidence canonicalization 结果。 |
| `contradiction_memory_trace.json` | contradiction / conflict 记忆视图。 |
| `coverage_trace.json` | coverage item 的 covered/weak/missing/contradicted 状态。 |
| `gap_retrieval_trace.json` | gap repair 补检索记录。 |
| `gap_repair_summary.json` | gap repair 尝试数、成功数、新证据数。 |
| `synthesis_findings.json` | coverage-level synthesis findings。 |
| `synthesis_trace.json` | synthesis 构建过程。 |
| `final_report_coverage_map.json` | coverage 与最终报告映射。 |
| `writer_trace.json` | writer 输入和决策 trace。 |
| `provider_health_trace.json` | provider 成功/失败健康摘要。 |
| `provider_error_trace.json` | provider 错误明细。 |
| `fallback_trace.json` | fallback 使用明细。 |
| `run_manifest.json` | 统一 manifest，记录配置快照和 artifact presence/missing。 |
| `red_blue_audit.json` | Red-Blue 开启时的 claim verification / revision 审计结果。 |
| `model_usage_trace.json` | 最终报告模型 token usage metadata。 |

## 十、配置开关心智模型

AgentX v2 的行为主要由 `Configuration` 控制。核心开关可以按层理解：

| 配置 | 默认 | 作用 |
| --- | --- | --- |
| `enable_dag_research_planning` | `False` | 是否启用 AgentX v2 DAG 研究路径。受控 eval 配置会打开。 |
| `enable_coverage_planner` | `True` | 是否先生成 coverage plan。 |
| `enable_coverage_checker` | `True` | 是否在写作前计算 coverage trace。 |
| `enable_retrieval_broker` | `True` | 是否使用 source-aware Retrieval Broker。 |
| `enable_memory_recall` | `True` | 是否在外部检索前召回 Evidence Memory。 |
| `enable_cross_run_memory` | `False` | 是否允许跨 run 使用历史 evidence。mini-eval 默认隔离，避免污染。 |
| `enable_gap_repair` | `True` | 是否对高优先级 gaps 做 bounded repair。 |
| `enable_synthesis_engine` | `True` | 是否生成 synthesis findings。 |
| `enable_coverage_aware_writer` | `True` | 是否让最终 writer 消费 coverage-aware inputs。 |
| `enable_provider_reliability_policy` | `True` | 是否写 provider health/error/fallback traces。 |
| `enable_run_manifest` | `True` | 是否写统一 run manifest。 |
| `red_blue_enabled` | `False` | 是否在最终报告后运行 Red-Blue verifier。 |
| `red_blue_mode` | `standard` | Red-Blue 模式，支持 `off`、`lite`、`standard`、`full`。 |

## 十一、评测与验收现状

当前验收边界分三层：

| 层级 | 当前状态 |
| --- | --- |
| 本地代码质量 | 已完成；核心模块有单元/集成覆盖，近期针对 eval v2 和 official wrapper 做过轻量验证。 |
| 受控 DRB 3Q AgentX v2 输出 | 已完成；strict isolated candidate `agentx-v2-strict-isolated-v1-agentx-v2` 为 `3/3` success、无 mock provider、无 retrieval failures、无 source constraint violations、manifest 完整。 |
| 官方 RACE/FACT 分数 | 已通过 DeepSeek Pro scorer 重跑产出；RACE overall `0.4530` 低于 baseline `0.4776`，FACT valid_rate `0.6783` 高于 baseline `0.2222`，metric gate 仍失败。 |

相关验收记录：

| 文档 | 作用 |
| --- | --- |
| `docs/acceptance/agentx_v2_acceptance_audit.md` | 总体验收审计。 |
| `docs/acceptance/agentx_v2_eval_gate.md` | DRB mini-eval、RACE/FACT、metric gate 历史和最终状态。 |
| `docs/acceptance/README.md` | 验收文档索引。 |

## 十二、如何读这个项目

如果要从代码理解一次完整 Agent 运行，建议按这个顺序读：

1. `langgraph.json`：确认部署入口是 `deep_researcher`。
2. `src/open_deep_research/deep_researcher.py`：先看外层图，再看 `run_dag_research_supervisor`、`_run_dag_research_task`、`final_report_generation`。
3. `src/open_deep_research/engine/research_engine.py`：看 AgentX v2 主流程如何串联各模块。
4. `src/open_deep_research/configuration.py`：看每个能力如何通过配置打开、关闭和限流。
5. `src/open_deep_research/retrieval/` 与 `src/open_deep_research/evidence/`：理解证据如何进库、筛选、压缩、绑定。
6. `src/open_deep_research/coverage/`、`gap_repair/`、`synthesis/`、`writer/`：理解报告质量如何从 coverage 控制。
7. `src/open_deep_research/verifier/`：理解最终报告后的 Red-Blue 审计。
8. `tests/drb_mini_eval/`：理解受控 benchmark、official raw-data export 和 metric gate。

这个项目目前最重要的工程形态是：保留原 LangGraph 产品入口，用 AgentX v2 研究引擎替换研究执行内核，把“计划、检索、证据、覆盖、修补、写作、审计、评测”全部变成可追踪、可门禁、可回放的阶段。
