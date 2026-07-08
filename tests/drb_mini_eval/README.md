# DRB 3-Question Mini-Eval

This directory adds a small official Deep Research Bench evaluation flow for three fixed questions:

- `drb_008`
- `drb_069`
- `drb_072`

The flow reuses the official DRB benchmark scripts and reference data instead of the local `tests/evaluators.py` correctness pipeline.

## Files

- `selected_questions.jsonl`
  - Single source of truth for the 3 selected questions.
- `build_official_subset.py`
  - Downloads official DRB files and creates a 3-question subset workspace.
- `run_agent.py`
  - Runs `open_deep_research` once per question and stores local outputs.
- `export_official_raw_data.py`
  - Converts local run results into official DRB `raw_data` format.
- `run_official_eval.py`
  - Runs official DRB `RACE`, `FACT`, or both against the 3-question subset.
- `run_mini_eval.py`
  - End-to-end wrapper for subset build, agent run, raw export, and official evaluation.
- `run_ablation.py`
  - Optional Evaluation v2 runner for feature/source-family/verifier ablation cells.
- `run_acceptance_gate.py`
  - Compares baseline and AgentX v2 `eval_summary.json` files and writes a pass/fail metric gate report.
- `run_metric_gate_pair.py`
  - Runs controlled baseline and AgentX v2 mini-evals, checks agent-output cleanliness, then runs official scoring and writes `metric_acceptance_report.json`.
- `run_rag_ablation_report.py`
  - Compares two completed `rag_metrics.json` or `eval_summary.json` artifacts and writes RAG-specific delta JSON/Markdown reports.

## Output Layout

All artifacts are written under:

```text
data/eval_results/drb_mini_eval/<experiment_name>/
```

Key subdirectories:

- `subset/`
  - `query.jsonl`
  - `criteria.jsonl`
  - `reference.jsonl`
- `runs/`
  - `results.jsonl`
  - `summary.json`
- `raw_data/`
  - `<model_name>.jsonl`
- `reports/`
  - `summary.json`
  - `eval_summary.json`
  - `eval_summary.md`
  - `ablation_results.csv`
  - `badcase_analysis.md`
  - `coverage_failure_analysis.md`
  - `retrieval_failure_analysis.md`
- `official_workspace/`
  - A local workspace that mirrors the directory structure expected by the official DRB scripts.

## Prerequisites

Required for agent runs:

- `.env` with the model/search keys your `open_deep_research` setup already uses.

Required for official DRB scoring:

- `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, or `DEEPSEEK_API_KEY`
- `JINA_API_KEY` for `FACT`

Supported score backends:

- `LLM_BACKEND=openai` uses `OPENAI_API_KEY` and optional `OPENAI_BASE_URL`
- `LLM_BACKEND=openrouter` uses `OPENROUTER_API_KEY`
- `LLM_BACKEND=deepseek` uses `DEEPSEEK_API_KEY`, optional `DEEPSEEK_BASE_URL`, and defaults both `RACE_MODEL` and `FACT_MODEL` to `deepseek-v4-pro`

If `LLM_BACKEND` is not already set, the scripts now prefer `deepseek` whenever `DEEPSEEK_API_KEY` is present, even if `OPENAI_API_KEY` is also present. This keeps the official RACE article-cleaning and scoring calls away from the OpenAI-compatible account that previously returned `403 billing_error` / insufficient balance. Set `LLM_BACKEND=openai` or `LLM_BACKEND=openrouter` explicitly if you want to override this default.

## Optional Config Overrides

`run_agent.py` and `run_mini_eval.py` accept:

```text
--config-file /path/to/config.json
--agent-timeout-seconds 900
--resume-agent
```

The file must contain a JSON object. Only `configurable` overrides are used. Example:

```json
{
  "configurable": {
    "search_api": "tavily",
    "summarization_model": "openai:gpt-5.4-mini",
    "research_model": "deepseek:deepseek-v4-pro",
    "compression_model": "deepseek:deepseek-v4-pro",
    "final_report_model": "openai:gpt-5.4"
  }
}
```

The mini-eval runner always forces these values per question:

- `thread_id`
- `allow_clarification = false`

Result saving is not disabled by the mini-eval runner. It follows the normal project configuration:

- set `SAVE_RESULTS=true` to enable local report saving
- `RESULTS_OUTPUT_DIR` defaults to `data/reports`
- `configurable.save_results` from `--config-file` is allowed

The agent stage writes `runs/results.jsonl`, `runs/summary.json`, and Evaluation v2 reports after each question. If a question exceeds `--agent-timeout-seconds`, that row is persisted with `success=false`, `timed_out=true`, and an `agent_timeout_after_<seconds>s` error. This keeps partial DRB runs auditable instead of losing all rows on a late timeout.

Use `--resume-agent` after an interrupted run to reuse prior successful `runs/results.jsonl` rows and retry only missing or failed questions. A row is reused only when the question ID, prompt, thread ID, trace directory, resolved config snapshot, and run manifest still match the current run. Failed, timed-out, missing-manifest, or mock-contaminated rows are not treated as acceptable by the metric gate.

Persisted result rows redact sensitive config fields and secret-like strings before writing. The metric gate also requires run manifests for both baseline and AgentX v2 outputs; missing manifests fail preflight instead of being treated as clean retrieval evidence.

## Usage

Build the official 3-question subset:

```bash
./.venv/bin/python tests/drb_mini_eval/build_official_subset.py \
  --experiment-name baseline-3q
```

Run the agent on the 3 questions:

```bash
./.venv/bin/python tests/drb_mini_eval/run_agent.py \
  --experiment-name baseline-3q \
  --config-file /path/to/config.json
```

Export official `raw_data`:

```bash
./.venv/bin/python tests/drb_mini_eval/export_official_raw_data.py \
  --experiment-name baseline-3q \
  --model-name baseline-3q
```

Run only official `RACE`:

```bash
./.venv/bin/python tests/drb_mini_eval/run_official_eval.py \
  --experiment-name baseline-3q \
  --model-name baseline-3q \
  --mode race
```

Run the full end-to-end pipeline:

```bash
./.venv/bin/python tests/drb_mini_eval/run_mini_eval.py \
  --experiment-name baseline-3q \
  --model-name baseline-3q \
  --mode all \
  --agent-timeout-seconds 900 \
  --config-file /path/to/config.json
```

Generate ablation configs without running external evaluation:

```bash
./.venv/bin/python tests/drb_mini_eval/run_ablation.py \
  --experiment-prefix agentx-v2 \
  --features A6 \
  --source-families web_memory \
  --verifiers no_red_blue,lite,standard,full \
  --dry-run
```

Compare RAG metrics after running baseline and candidate experiments:

```bash
./.venv/bin/python tests/drb_mini_eval/run_rag_ablation_report.py \
  --baseline data/eval_results/drb_mini_eval/baseline/reports/eval_summary.json \
  --candidate data/eval_results/drb_mini_eval/agentx/reports/eval_summary.json \
  --baseline-name baseline \
  --candidate-name agentx \
  --output-json data/eval_results/drb_mini_eval/rag_ablation_report.json
```

Run a small verifier ablation:

```bash
./.venv/bin/python tests/drb_mini_eval/run_ablation.py \
  --experiment-prefix agentx-v2 \
  --features A6 \
  --source-families web_memory \
  --verifiers no_red_blue,lite,standard,full \
  --agent-timeout-seconds 900 \
  --mode race
```

Evaluate the final metric gate after baseline and AgentX v2 summaries exist:

```bash
./.venv/bin/python tests/drb_mini_eval/run_acceptance_gate.py \
  --baseline-summary data/eval_results/drb_mini_eval/baseline-3q/reports/eval_summary.json \
  --candidate-summary data/eval_results/drb_mini_eval/agentx-v2-3q/reports/eval_summary.json \
  --output data/eval_results/drb_mini_eval/agentx-v2-3q/reports/metric_acceptance_report.json
```

The gate fails if required DRB questions are missing, AgentX v2 uses `local_mock`, run success rate regresses beyond tolerance, required RACE/FACT metrics are absent, or measured metrics regress.
`run_metric_gate_pair.py` writes `agent_output_gate_report.json` before official scoring and skips official RACE/FACT calls when baseline or AgentX v2 agent outputs are incomplete, unsuccessful, or contaminated by `local_mock`.

Run the controlled baseline and AgentX v2 pair end-to-end:

```bash
./.venv/bin/python tests/drb_mini_eval/run_metric_gate_pair.py \
  --experiment-prefix agentx-v2-final \
  --mode all \
  --agent-timeout-seconds 900 \
  --resume-agent
```

Preview the planned pair without API calls:

```bash
./.venv/bin/python tests/drb_mini_eval/run_metric_gate_pair.py \
  --experiment-prefix agentx-v2-final \
  --dry-run
```

## Notes

- This flow does not modify the existing `tests/run_evaluate.py`.
- It does not run the 100-question benchmark unless you explicitly use the original benchmark scripts yourself.
- The official DRB scoring pipeline is downloaded into `data/eval_results/drb_mini_eval/vendor/` to keep the main project tree clean.
