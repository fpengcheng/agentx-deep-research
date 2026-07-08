# DRB 69 Dynamic DAG / AgentX 全流程与 Insight 提升改造分析

本文用于分析 `drb_069` 在 Dynamic DAG / AgentX 路径下的完整执行链路，以及为什么 RACE 的 `Insight = 0.4221` 偏低。重点不是复盘“是否跑通”，而是定位“为什么 coverage 已经 covered，但评测仍认为洞察不足”，并给出可执行改造方案。

## 1. 当前运行结论

本次标准 Pro 运行：

- Experiment: `drb069-standard-pro-dynamic-agentx`
- Question: `drb_069`
- Agent status: success
- Pipeline: `agentx_v2_dag`
- Dynamic DAG: enabled
- Final writer: `deepseek:deepseek-v4-pro`
- Final writer fallback: `null`
- `fallback_used=false`
- Final report length: `11136` chars
- Coverage: `10/10 covered`
- High-priority gaps: `0`
- Dynamic event count file: `6`
- Dynamic repair revision: `0`
- RACE Overall: `0.4593`
- RACE Insight: `0.4221`
- FACT valid rate: `0.55`

Key artifacts:

- Agent result: `data/eval_results/drb_mini_eval/drb069-standard-pro-dynamic-agentx/runs/results.jsonl`
- Trace dir: `data/eval_results/drb_mini_eval/drb069-standard-pro-dynamic-agentx/runs/traces/drb_069`
- RACE result: `data/eval_results/drb_mini_eval/drb069-standard-pro-dynamic-agentx/official_workspace/results/race/drb069-standard-pro-dynamic-agentx/race_result.txt`
- FACT result: `data/eval_results/drb_mini_eval/drb069-standard-pro-dynamic-agentx/official_workspace/results/fact/drb069-standard-pro-dynamic-agentx/fact_result.txt`

## 2. DRB 69 题目与 Insight 评测目标

题目：

> Please provide a detailed explanation of the differences and connections between Google's recently released A2A protocol and the MCP protocol. Furthermore, elaborate on the innovative aspects of the A2A protocol and the specific problems it is designed to address.

DRB 69 的 RACE Insight 维度权重是 `0.35`，是四个维度中最高的单项之一。Insight 评分关注四类能力：

1. 深入比较 A2A 与 MCP 的架构、哲学、功能权衡，而不是只列差异。
2. 说明 A2A 创新点为什么是创新，以及这些创新的真实影响。
3. 建立 A2A feature 与具体 problem 的逻辑映射。
4. 给出原创综合判断，例如战略意义、未来演进、生态影响、风险边界。

因此，这类题目不是普通事实综述题。它要求的是“协议分析文章”，不是“协议资料汇编”。

## 3. 从命令到报告的全流程

### 3.1 Agent 运行入口

命令：

```bash
uv run python tests/drb_mini_eval/run_agent.py \
  --experiment-name drb069-standard-pro-dynamic-agentx \
  --config-file tests/drb_mini_eval/configs/agentx_v2_full_pro_drb069.json \
  --question-id drb_069 \
  --agent-timeout-seconds 3600
```

入口文件：

- `tests/drb_mini_eval/run_agent.py`
- `tests/drb_mini_eval/common.py`

核心步骤：

1. 读取固定 DRB mini-eval 三题子集。
2. 通过 `--question-id drb_069` 只过滤出官方 id 69。
3. 读取配置文件 `agentx_v2_full_pro_drb069.json`。
4. 注入 `thread_id`、`dag_trace_dir`、`evidence_store_path`。
5. 调用 LangGraph agent。
6. 将结果写入 `runs/results.jsonl`。
7. 生成 eval summary 与 badcase / coverage / retrieval 分析报告。

### 3.2 当前标准 Pro 配置

关键配置：

```json
{
  "enable_dag_research_planning": true,
  "enable_dynamic_research_dag": true,
  "max_dynamic_revisions": 3,
  "max_total_dynamic_tasks": 8,
  "max_total_tasks": 36,
  "research_model": "deepseek:deepseek-v4-pro",
  "task_search_model": "deepseek:deepseek-v4-pro",
  "compression_model": "deepseek:deepseek-v4-pro",
  "summarization_model": "deepseek:deepseek-v4-pro",
  "enable_pro_final_writer": true,
  "final_report_model": "deepseek:deepseek-v4-pro",
  "final_writer_fallback_model": null,
  "final_report_max_tokens": 24000,
  "final_report_context_budget": 240000,
  "red_blue_enabled": true,
  "red_blue_mode": "standard"
}
```

这说明本次报告不是 flash writer 产物，也没有 silent fallback。

## 4. AgentX v2 DAG 内部流程

简化流程如下：

```mermaid
flowchart TD
    A["DRB prompt: A2A vs MCP"] --> B["Coverage Planner"]
    B --> C["DAG Planner"]
    C --> D["DAGBuilder: runtime tasks"]
    D --> E["AsyncDAGExecutor"]
    E --> F["Task Runner"]
    F --> G["Retrieval Broker / Search / MCP / Memory"]
    G --> H["EvidenceStore: evidence.db"]
    F --> I["TaskOutput: compressed notes + metadata"]
    I --> J["aggregate_dag_results"]
    J --> K["DynamicResearchDAG loop"]
    K --> L["Coverage Trace / Depth Trace / Events"]
    L --> M["Repair Policy"]
    M -->|gap exists and budget ok| N["T_GAP repair tasks"]
    M -->|no actionable coverage gap| O["No revision"]
    N --> E
    O --> P["Synthesis Engine"]
    P --> Q["Coverage-aware writer input"]
    Q --> R["Final Writer: DeepSeek Pro"]
    R --> S["Red-Blue verifier"]
    S --> T["Final report"]
```

### 4.1 Coverage Planner

产物：

- `coverage_plan.json`

作用：

- 把用户问题拆成需要覆盖的维度。
- 本题最终 coverage trace 显示 `10/10 covered`。

当前问题：

- Coverage 更偏“有没有覆盖事实维度”。
- 对 Insight 需要的“分析深度”“创新证明”“问题-方案映射”“trade-off”没有硬约束。

### 4.2 DAG Planner 与 DAG Executor

产物：

- `dag_plan.json`
- `task_plan.json`
- `dag_task_trace.json`
- `dag_execution_summary.json`
- `dag_final_context.md`

作用：

- 规划多任务 DAG。
- 并发执行检索、整理、压缩。
- 将任务输出聚合成 writer 的上下文。

当前观察：

- Evidence 非常多，说明检索量不是主要瓶颈。
- 本次 evidence: `936`
- Retrieval runs: `44`
- Compression runs: `16`

当前问题：

- 任务更像“收集 A2A/MCP 信息”，不一定包含专门的“洞察型任务”。
- DAG task output 经过 compression 后容易保留事实点，弱化“机制推理”和“评判性结论”。

### 4.3 DynamicResearchDAG

核心文件：

- `src/open_deep_research/dynamic_dag/orchestrator.py`
- `event_detector.py`
- `repair_policy.py`
- `dynamic_dag_planner.py`
- `revision_validator.py`

产物：

- `dynamic_events.json`
- `repair_policy_trace.json`
- `dynamic_scheduler_trace.json`
- `dag_revision_history.json`
- `dynamic_task_plan.json`
- `coverage_depth_trace.json`
- `coverage_recheck_trace.json`
- `evidence_gap_notes.json`

当前运行状态：

- `dynamic_events.json` 有 `6` 个 provider-unavailable 事件。
- `coverage_trace.json` 显示 high-priority gaps 为 `[]`。
- 因为没有 high-priority coverage gap，所以没有新增 `T_GAP` repair revision。

当前问题：

- Dynamic DAG 的触发逻辑主要看 coverage missing / weak / shallow / contradicted / retrieval empty / provider unavailable / task degraded。
- 它没有检测“分析深度不足”这类 RACE Insight gap。
- 所以当前系统可以做到事实 coverage 全 covered，但不会因为“缺少原创分析、缺少 problem-solution mapping、缺少 trade-off”而触发动态补任务。

这就是 `10/10 covered` 与 `Insight 0.4221` 并存的关键原因。

## 5. Writer 与 Red-Blue 流程

### 5.1 Coverage-aware writer input

核心文件：

- `src/open_deep_research/writer/coverage_aware_writer.py`
- `src/open_deep_research/deep_researcher.py`

产物：

- `final_report_input_findings.md`
- `final_report_coverage_map.json`
- `coverage_evidence_pack.json`
- `writer_trace.json`
- `model_usage_trace.json`

当前 writer trace：

```json
{
  "writer_model": "deepseek:deepseek-v4-pro",
  "fallback_used": false,
  "input_tokens": 62013,
  "output_tokens": 5358,
  "input_chars": 249510,
  "findings_input_chars": 240000
}
```

重要细节：

- `final_report_input_findings.md` 大约 `352KB`。
- `final_report_context_budget=240000`。
- 实际 writer 只吃了前 `240000` 字符的 findings。

这可能造成两类损失：

1. 后半段证据或分析被截掉。
2. 大量 token 用在 evidence snippets 上，导致 writer 更倾向写“覆盖型报告”，不是“分析型报告”。

### 5.2 Red-Blue verifier

作用：

- 抽取 claims。
- 验证事实。
- 修订不稳 claim。

当前问题：

- Red-Blue 更关注事实正确性、引用支持、claim 可信度。
- 它不负责提升 Insight。
- 它不会主动要求加入“更强的机制解释”“更深的战略判断”“更清晰的问题-方案映射”。

因此 Red-Blue 可以提升 factuality，但未必提升 RACE Insight。

## 6. RACE / FACT 评估流程

### 6.1 RACE

命令：

```bash
LLM_BACKEND=deepseek \
RACE_MODEL=deepseek-v4-pro \
FACT_MODEL=deepseek-v4-pro \
LLM_HTTP_TIMEOUT=900 \
MAX_OUTPUT_TOKENS=64000 \
uv run python tests/drb_mini_eval/run_official_eval.py \
  --experiment-name drb069-standard-pro-dynamic-agentx \
  --mode race \
  --max-workers 1
```

入口：

- `tests/drb_mini_eval/run_official_eval.py`
- `tests/drb_mini_eval/common.py`
- official vendor: `deepresearch_bench_race.py`

RACE 输出：

```text
Comprehensiveness:      0.4724
Insight:                0.4221
Instruction Following:  0.4791
Readability:            0.4842
Overall Score:          0.4593
```

RACE raw result 只给分数，不给低分解释。因此低 Insight 的原因需要结合 criteria 和报告内容反推。

### 6.2 FACT

命令：

```bash
LLM_BACKEND=deepseek \
RACE_MODEL=deepseek-v4-pro \
FACT_MODEL=deepseek-v4-pro \
LLM_HTTP_TIMEOUT=900 \
MAX_OUTPUT_TOKENS=64000 \
uv run python tests/drb_mini_eval/run_official_eval.py \
  --experiment-name drb069-standard-pro-dynamic-agentx \
  --mode fact \
  --max-workers 1
```

FACT 输出：

```text
total_citations: 80
total_valid_citations: 44
valid_rate: 0.55
```

FACT 说明：

- 引用有效率一般。
- 这会间接影响 Insight，因为分析如果依赖弱引用或不可验证引用，评审模型会降低可信度。
- 但 Insight 低的主因仍是“分析框架不足”，不是单纯 citation 数量不足。

## 7. Insight 偏低的直接原因

### 7.1 报告像详尽介绍，不像协议分析

当前报告覆盖了：

- A2A 概述
- MCP 概述
- 对比表
- 架构、通信、用例、安全、互操作性
- A2A 创新点
- A2A 解决的问题
- 局限与挑战

这些能支撑 Comprehensiveness，但对 Insight 来说还不够。Insight 需要更多“为什么”和“所以什么”。

### 7.2 创新点没有被充分证明

报告列出 Agent Card、任务生命周期、P2P、上下文共享、安全分析，但缺少：

- 与 OpenAPI / service registry / workflow engine / multi-agent frameworks 的对比。
- 为什么 Agent Card 不只是“服务描述文件”。
- 为什么 task lifecycle 是 agent protocol 的关键抽象。
- 为什么 A2A 的创新是 accountability / delegation / capability discovery，而不只是通信。

### 7.3 问题-方案映射不足

RACE criteria 明确要求 problem-solution mapping。当前报告有“问题列表”，但逻辑链不够硬。

更强写法应该是：

| Problem | Why MCP or old integration is insufficient | A2A feature | Remaining limitation |
|---|---|---|---|
| Agent discovery fragmentation | Tools can be listed, but autonomous agent capability and policy are not modeled | Agent Card | Capability claims can be stale or dishonest |
| Long-running delegation lacks accountability | Tool calls are short-lived and host-centric | Task lifecycle + status updates | Failure semantics remain implementation-dependent |
| Cross-agent context loss | Tool resources do not define peer task continuity | contextId + artifacts | Context propagation can leak sensitive data |
| Enterprise trust boundary | Custom integrations duplicate auth logic | OIDC/security schemes | Cross-org authorization still hard |

### 7.4 Trade-off 分析不足

高 Insight 需要批判性。当前报告主要是正向解释，弱化了代价：

- Agent Card 可能引入 capability poisoning。
- 多代理委派会放大 prompt injection 和 authority confusion。
- A2A 的互操作性会把安全问题从单工具授权扩展到跨组织代理信任。
- A2A 与 MCP 分层虽然清晰，但在实际产品中边界会模糊，例如一个 remote MCP server 也可以像 agent。
- 任务生命周期提高可观察性，但也引入状态一致性、取消语义、幂等性和审计复杂度。

### 7.5 Coverage checker 没有 Insight 目标

当前 coverage status 是 covered，但 covered 的定义偏向：

- 是否有证据
- 是否覆盖该维度
- 是否存在 high-priority gap

它不检查：

- 是否存在显式 thesis
- 是否有 trade-off
- 是否有 mechanism analysis
- 是否有 problem-solution matrix
- 是否有 implications / future trajectory
- 是否有 caveat and boundary condition

所以系统认为“无需 dynamic repair”，但 RACE 认为“洞察不够”。

### 7.6 Synthesis 与 writer 缺少 Insight-first 中间层

当前 synthesis 更像 evidence-to-findings：

- statement
- evidence ids
- confidence
- limitations
- recommended section

它不是 insight synthesis：

- thesis
- causal mechanism
- contrast with prior art
- problem-solution mapping
- trade-off
- strategic implication
- unresolved tension

Writer 如果没有这些中间结构，就容易写出“正确但普通”的报告。

## 8. 应该如何改造以提升 Insight

### P0: 不改架构，先改 prompt 与 writer input

目标：低成本快速提升 Insight。

#### 8.1 在 coverage-aware writer rules 中加入 Insight 强约束

文件：

- `src/open_deep_research/writer/coverage_aware_writer.py`

新增 writer rules：

```text
- For protocol comparison tasks, every major comparison section must include:
  1. mechanism-level explanation,
  2. problem-solution mapping,
  3. trade-off or limitation,
  4. implication for adoption or future protocol design.
- Do not merely list features. For each claimed innovation, explain:
  why it is novel,
  what prior integration pattern it improves over,
  what new risk or cost it introduces.
- Include an explicit "Insight Synthesis" section with 3-5 non-obvious conclusions.
```

#### 8.2 在 final report prompt 中加入 RACE Insight rubric

文件：

- `src/open_deep_research/prompts.py`
- 或 `src/open_deep_research/deep_researcher.py` 的 final prompt 构造处

建议加入：

```text
The report will be judged on insight. Insight means:
- deep comparative reasoning,
- innovation significance,
- problem-solution mapping,
- original synthesis of implications,
- critical trade-off analysis.
Avoid encyclopedia-style listing.
```

#### 8.3 增加固定报告结构

对协议比较题，writer 应强制输出：

1. Executive thesis
2. Protocol layer model: MCP as context/tool layer, A2A as delegation/accountability layer
3. Difference matrix
4. Mechanism-level comparison
5. A2A innovation analysis: feature -> why novel -> impact -> limitation
6. Problem-solution map
7. Trade-offs and failure modes
8. Strategic implications
9. Conclusion

这比当前“概述 + 对比 + 创新 + 问题”更符合 Insight rubric。

### P1: 增加 Insight Coverage Plan

目标：让 coverage planner 不只覆盖事实维度，也覆盖分析维度。

新增 coverage item 类型：

- `comparative_mechanism`
- `innovation_significance`
- `problem_solution_mapping`
- `tradeoff_analysis`
- `strategic_implication`
- `failure_mode_analysis`

对 DRB 69，coverage plan 应至少包含：

```json
[
  {
    "coverage_id": "C_INSIGHT_MECHANISM",
    "question": "What are the mechanism-level architectural differences between A2A and MCP?",
    "success_criteria": "Must explain task delegation, state/lifecycle, discovery, auth boundary, and context flow."
  },
  {
    "coverage_id": "C_INSIGHT_INNOVATION",
    "question": "Which A2A features are genuinely innovative and why?",
    "success_criteria": "Must contrast each feature with prior approaches and MCP limitations."
  },
  {
    "coverage_id": "C_INSIGHT_PROBLEM_MAP",
    "question": "Which specific problems does A2A solve, and through which protocol mechanisms?",
    "success_criteria": "Must provide feature -> problem -> residual limitation mapping."
  },
  {
    "coverage_id": "C_INSIGHT_TRADEOFFS",
    "question": "What new risks, costs, or boundary ambiguities does A2A introduce?",
    "success_criteria": "Must discuss security, governance, observability, trust, and adoption complexity."
  }
]
```

### P2: 增加 Insight Gap Detector

目标：让 Dynamic DAG 能因“洞察不足”触发补任务。

新增事件类型：

- `INSIGHT_SHALLOW`
- `INNOVATION_UNSUBSTANTIATED`
- `PROBLEM_SOLUTION_MAPPING_WEAK`
- `TRADEOFF_MISSING`
- `SYNTHESIS_GENERIC`

触发逻辑：

- final or pre-writer synthesis 中没有 “why novel / impact / limitation”。
- coverage item 是 comparison，但没有 explicit trade-off。
- A2A feature 出现，但没有 mapped problem。
- 结论段没有 non-obvious implications。

生成动态任务：

- `T_GAP_INSIGHT_MECHANISM_xxx`
- `T_GAP_INNOVATION_SIGNIFICANCE_xxx`
- `T_GAP_PROBLEM_MAP_xxx`
- `T_GAP_TRADEOFF_xxx`

这些任务不是简单检索，而是分析型任务：

```json
{
  "task_type": "gap_repair",
  "query": "Analyze A2A Agent Card as a capability discovery mechanism: prior art, novelty, limitations, and implications compared with MCP tools/resources.",
  "coverage_ids": ["C_INSIGHT_INNOVATION"],
  "metadata": {
    "repair_reason": "innovation significance missing",
    "expected_output": "mechanism -> prior art -> novelty -> impact -> limitation"
  }
}
```

### P3: 增加 Insight Synthesis Engine

目标：在 writer 前生成专门的洞察结构，而不是让 writer 从海量 evidence 自己归纳。

新增 artifact：

- `insight_synthesis.json`
- `insight_gap_trace.json`
- `problem_solution_map.json`
- `innovation_assessment.json`
- `tradeoff_matrix.json`

建议 schema：

```json
{
  "thesis": "...",
  "mechanisms": [
    {
      "claim": "...",
      "evidence_ids": [1, 2],
      "implication": "...",
      "limitation": "..."
    }
  ],
  "innovations": [
    {
      "feature": "Agent Card",
      "prior_art": "service registry / MCP tool list",
      "why_novel": "...",
      "problem_solved": "...",
      "residual_risk": "..."
    }
  ],
  "problem_solution_map": [],
  "tradeoffs": [],
  "non_obvious_conclusions": []
}
```

Writer 直接消费该结构，Insight 会更稳定。

### P4: 增加 RACE-aware Preflight Critic

目标：在 final report 输出前，用本地 rubric 自检 Insight。

流程：

1. Draft final report。
2. Insight critic 根据 DRB criteria 打分并给修改清单。
3. 如果 Insight 低于阈值，触发一次 revision writer。
4. 再进入 Red-Blue factual verifier。

新增 artifact：

- `race_insight_preflight.json`
- `writer_revision_trace.json`

Critic prompt 应避免请求“更长”，而是请求“更有分析链”：

```text
Evaluate whether this draft contains:
- mechanism-level comparison,
- substantiated innovation claims,
- feature-to-problem mapping,
- trade-offs and limitations,
- original implications.
Return missing insight gaps and concrete edits.
```

### P5: 优化 evidence 与 citation 质量

FACT valid rate 为 `0.55`，也会拖累报告可信度。

改造方向：

- 提高 official / primary sources 排名。
- 对 Medium/Substack/blog 类证据降权。
- 对协议规格、官方博客、GitHub spec、Linux Foundation / Google / Anthropic / Auth0 等来源升权。
- Writer 引用时优先使用 validated or high-confidence evidence。
- 在 Red-Blue 之后增加 citation replacement：低可信 citation 替换成 evidence pack 中更高质量来源。

## 9. 建议实施顺序

### Step 1: Prompt-only 快速提升

改：

- `coverage_aware_writer.py`
- `prompts.py`

目标：

- 强制 Insight Synthesis section。
- 强制 feature -> problem -> impact -> limitation。
- 强制 trade-off analysis。

预计成本低，风险低。

### Step 2: Coverage planner 加 Insight coverage

改：

- coverage planner prompt/schema
- DAG planner task generation prompt

目标：

- 从计划阶段就把 insight 当作 coverage。

### Step 3: Dynamic DAG 增加 insight event

改：

- `dynamic_dag/schemas.py`
- `dynamic_dag/event_detector.py`
- `dynamic_dag/repair_policy.py`
- `dynamic_dag/dynamic_dag_planner.py`

目标：

- `10/10 covered` 但 insight shallow 时也能触发补任务。

### Step 4: Insight synthesis 中间层

改：

- 新增 `src/open_deep_research/insight/`
- 接入 `AgentXResearchEngine.run()`
- writer input 增加 `insight_synthesis`

目标：

- 把洞察从 final writer 的隐式能力变成显式 artifact。

### Step 5: RACE-aware preflight

改：

- writer 后、Red-Blue 前增加 critic。

目标：

- 自动防止“报告事实正确但普通”。

## 10. 针对 DRB 69 的理想报告骨架

下一版报告应采用如下骨架：

```markdown
# A2A vs MCP: From Tool Context to Agent Delegation

## 1. Thesis
A2A is not merely another transport protocol. Its core contribution is turning agent delegation into an auditable protocol object, while MCP standardizes tool/context access for a single agent host.

## 2. Layer Model
- MCP: context/tool layer
- A2A: delegation/accountability layer
- Why the distinction matters

## 3. Mechanism-level Comparison
| Dimension | MCP | A2A | Why it matters |

## 4. Innovation Assessment
| A2A feature | Prior pattern | Why novel | Problem solved | Residual risk |

## 5. Problem-Solution Mapping
| Problem | A2A mechanism | Why MCP does not solve it alone | Remaining limitation |

## 6. Trade-offs
- Trust and Agent Card poisoning
- Cross-agent authority confusion
- State lifecycle complexity
- Observability and audit burden
- Protocol boundary ambiguity

## 7. Strategic Implications
- Agent ecosystems move from API integration to capability markets.
- Governance and trust become protocol-level concerns.
- MCP and A2A will likely converge through gateway patterns, not by replacing each other.

## 8. Conclusion
```

## 11. 最重要的诊断

当前系统已经能做到：

- 检索充分。
- coverage covered。
- Pro writer 成功。
- RACE / FACT 可跑。
- Dynamic DAG artifacts 可审计。

但当前系统还没有做到：

- 将 Insight 显式建模。
- 因 Insight shallow 触发 dynamic repair。
- 在 writer 前提供结构化洞察。
- 用 RACE rubric 自动批判草稿。

所以 Insight 低不是单纯模型能力问题，也不是只靠加 token 能解决。它是流程目标函数的问题：当前目标函数主要优化 coverage 和 factuality，而 RACE Insight 需要优化 analysis depth、novelty substantiation、problem-solution mapping 和 strategic synthesis。

最短路径是先改 writer prompt 和 coverage-aware writer rules；中期应把 Insight 变成 coverage / dynamic event / synthesis artifact 的一等对象。
