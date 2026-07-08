#!/usr/bin/env bash
set -euo pipefail

uv run python -m compileall src tests scripts
uv run pytest \
  tests/test_run_evidence_acceptance.py \
  tests/test_configuration_priority.py \
  tests/test_evidence_quality.py \
  tests/test_evidence_memory.py \
  tests/test_structured_output_compat.py \
  tests/test_provider_reliability.py \
  tests/test_coverage_core.py \
  tests/test_retrieval_broker.py \
  tests/test_memory_recall.py \
  tests/test_gap_repair.py \
  tests/test_synthesis_writer.py \
  tests/test_reliability_manifest.py \
  tests/test_eval_v2.py \
  tests/test_dag.py \
  tests/test_dag_state_propagation.py \
  tests/test_final_report_input_trace.py \
  tests/test_red_blue_ablation.py \
  tests/test_red_blue_active_search.py \
  tests/test_red_blue_full_iterative.py \
  tests/test_red_blue_verifier.py \
  tests/test_red_blue_coverage_audit.py \
  tests/test_red_blue_targeted_paths.py \
  -q
uv run ruff check src tests scripts
