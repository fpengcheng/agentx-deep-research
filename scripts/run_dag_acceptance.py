"""Run the fixed Async DAG acceptance scenario and persist a compact summary."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langgraph.checkpoint.memory import MemorySaver

from open_deep_research.deep_researcher import deep_researcher_builder

QUESTION = (
    "请调研 2025 年 AI 编码代理（AI coding agents）在软件工程团队中的主要落地场景、"
    "常见风险，以及适合个人项目补强的 3 个方向，并给出带来源的中文总结。"
)


async def main() -> None:
    load_dotenv(".env")
    os.environ["ALLOW_CLARIFICATION"] = "false"
    os.environ["ENABLE_DAG_RESEARCH_PLANNING"] = "true"
    os.environ["SEARCH_API"] = "tavily"
    os.environ["MAX_STRUCTURED_OUTPUT_RETRIES"] = "2"
    os.environ["MAX_DAG_TASKS"] = "5"
    os.environ["MAX_TASK_RETRIES"] = "1"
    os.environ["MAX_DAG_CONCURRENCY"] = "3"
    os.environ["MAX_CONCURRENT_RESEARCH_UNITS"] = "3"
    os.environ["MAX_REACT_TOOL_CALLS"] = "1"
    os.environ["RESEARCH_MODEL"] = "deepseek:deepseek-chat"
    os.environ["RESEARCH_MODEL_MAX_TOKENS"] = "4000"
    os.environ["COMPRESSION_MODEL"] = "deepseek:deepseek-chat"
    os.environ["COMPRESSION_MODEL_MAX_TOKENS"] = "4000"
    os.environ["FINAL_REPORT_MODEL"] = "deepseek:deepseek-chat"
    os.environ["FINAL_REPORT_MODEL_MAX_TOKENS"] = "5000"
    os.environ["SUMMARIZATION_MODEL"] = "deepseek:deepseek-chat"
    os.environ["SUMMARIZATION_MODEL_MAX_TOKENS"] = "2000"

    trace_dir = Path("data/traces")
    results_dir = Path("data/reports")
    trace_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)

    graph = deep_researcher_builder.compile(checkpointer=MemorySaver())
    config = {
        "configurable": {
            "thread_id": f"dag-acceptance-{uuid.uuid4()}",
            "allow_clarification": False,
            "enable_dag_research_planning": True,
            "dag_trace_dir": str(trace_dir),
            "results_output_dir": str(results_dir),
            "save_results": True,
            "search_api": "tavily",
            "max_structured_output_retries": 2,
            "max_dag_tasks": 5,
            "max_task_retries": 1,
            "max_dag_concurrency": 3,
            "max_concurrent_research_units": 3,
            "max_react_tool_calls": 1,
            "research_model": "deepseek:deepseek-chat",
            "research_model_max_tokens": 4000,
            "compression_model": "deepseek:deepseek-chat",
            "compression_model_max_tokens": 4000,
            "final_report_model": "deepseek:deepseek-chat",
            "final_report_model_max_tokens": 5000,
        }
    }

    final_state = await graph.ainvoke(
        {"messages": [{"role": "user", "content": QUESTION}]},
        config,
    )

    summary = {
        "question": QUESTION,
        "has_dag_plan": bool(final_state.get("dag_plan")),
        "dag_task_output_keys": list((final_state.get("dag_task_outputs") or {}).keys()),
        "dag_execution_summary_not_null": final_state.get("dag_execution_summary")
        is not None,
        "has_dag_final_context": bool(final_state.get("dag_final_context")),
        "dag_enabled": final_state.get("dag_enabled"),
        "notes_count": len(final_state.get("notes", [])),
        "final_report_used_dag_context": final_state.get(
            "final_report_used_dag_context"
        ),
        "final_report_input_source": final_state.get("final_report_input_source"),
        "has_final_report_input_findings": bool(
            final_state.get("final_report_input_findings")
        ),
        "final_report_length": len(str(final_state.get("final_report", ""))),
        "dag_execution_summary": final_state.get("dag_execution_summary"),
    }

    (trace_dir / "dag_acceptance_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("has_dag_plan =", summary["has_dag_plan"])
    print("dag_task_output_keys =", summary["dag_task_output_keys"])
    print(
        "dag_execution_summary != null =",
        summary["dag_execution_summary_not_null"],
    )
    print("has_dag_final_context =", summary["has_dag_final_context"])
    print("dag_enabled =", summary["dag_enabled"])
    print(
        "final_report_used_dag_context =",
        summary["final_report_used_dag_context"],
    )
    print("final_report_input_source =", summary["final_report_input_source"])
    print(
        "has_final_report_input_findings =",
        summary["has_final_report_input_findings"],
    )
    print("notes_count =", summary["notes_count"])
    print("final_report_length =", summary["final_report_length"])


if __name__ == "__main__":
    asyncio.run(main())
