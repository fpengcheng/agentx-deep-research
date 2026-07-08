#!/usr/bin/env python
"""Run a targeted smoke test for experimental Red-Blue full iterative retrieval."""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
from pathlib import Path
from unittest.mock import patch

from dotenv import load_dotenv

from open_deep_research.evidence import EvidenceStore
from open_deep_research.verifier.pipeline import run_red_blue_verifier
from open_deep_research.verifier.schemas import RedVerdict

DEFAULT_REPORT = "This module always eliminates every factual error in every report."
DEFAULT_MODEL = "deepseek:deepseek-v4-flash"


class _FakeStructuredModel:
    def with_structured_output(self, *_args, **_kwargs):
        return self

    def with_retry(self, **_kwargs):
        return self

    async def ainvoke(self, messages):
        claim_id = "C1"
        for message in messages:
            for line in str(message.content).splitlines():
                if line.startswith("Claim ID: "):
                    claim_id = line.split(": ", 1)[1].strip()
                    break
        return RedVerdict(
            claim_id=claim_id,
            verdict="supported",
            issue_type="resolved_with_search",
            severity="low",
            reason="Iterative retrieval found supporting evidence.",
            suggested_action="VERIFY",
            confidence=0.86,
        )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        default="data/audits/red_blue_full_smoke",
        help="Directory where the copied artifacts and summary are written.",
    )
    parser.add_argument(
        "--report-text",
        default=DEFAULT_REPORT,
        help="Custom report text for the full-mode smoke test.",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help="Structured-output model used for real Red-side review.",
    )
    parser.add_argument(
        "--mock-red-model",
        action="store_true",
        help="Use the deterministic fake Red-side model instead of a real API call.",
    )
    return parser.parse_args()


def _build_config(model_name: str) -> dict:
    return {
        "configurable": {
            "red_blue_enabled": True,
            "red_blue_mode": "full",
            "red_blue_max_claims": 20,
            "red_blue_max_claims_to_verify": 6,
            "red_blue_max_claims_to_revise": 3,
            "red_blue_verify_only_risky_claims": True,
            "red_blue_max_active_search_claims": 3,
            "red_blue_active_search_top_k": 3,
            "red_blue_active_search_timeout": 30,
            "red_blue_active_search_write_back": True,
            "red_blue_active_search_source_stage": "red_blue_active_search",
            "red_blue_max_full_claims": 1,
            "red_blue_max_retrieval_rounds": 3,
            "red_blue_min_confidence_to_stop": 0.8,
            "red_blue_max_total_llm_calls": 30,
            "red_blue_timeout_seconds": 120,
            "embedding_provider": "mock",
            "embedding_model": "text-embedding-v4",
            "embedding_fallback_provider": "mock",
            "search_provider": "local_mock",
            "search_provider_fallbacks": [],
            "final_report_model": model_name,
            "final_report_model_max_tokens": 1000,
        }
    }


def _copy_artifacts(source_dir: str, destination_dir: Path) -> None:
    source_path = Path(source_dir)
    if destination_dir.exists():
        shutil.rmtree(destination_dir)
    shutil.copytree(source_path, destination_dir)


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _build_summary(*, case_dir: Path, evidence_db_path: Path) -> dict:
    audit = _read_json(case_dir / "red_blue_audit.json")
    trace = _read_json(case_dir / "iterative_retrieval_trace.json")
    claim_audit = audit["claim_audits"][0]
    first_round = trace["rounds"][0]
    first_record = first_round["claim_records"][0]

    store = EvidenceStore(str(evidence_db_path))
    active_rows = store.list_claim_active_search_evidence(claim_id=claim_audit["claim"]["claim_id"])
    metadata_ok = all(
        row.get("metadata", {}).get("source_stage") == "red_blue_active_search"
        and row.get("metadata", {}).get("claim_id") == claim_audit["claim"]["claim_id"]
        and row.get("metadata", {}).get("fact_check_query")
        and row.get("metadata", {}).get("active_search_run_id") == audit["run_id"]
        for row in active_rows
    )

    return {
        "artifact_dir": str(case_dir),
        "run_id": audit["run_id"],
        "status": audit["status"],
        "iterative_trace_exists": (case_dir / "iterative_retrieval_trace.json").exists(),
        "total_rounds": trace["total_rounds"],
        "stop_reason": trace.get("stop_reason"),
        "searched_claims": trace["total_searched_claims"],
        "new_evidence_ids": first_record.get("new_evidence_ids", []),
        "active_search_evidence_rows": len(active_rows),
        "metadata_ok": metadata_ok,
        "verdict_before_search": first_record.get("verdict_before_search"),
        "verdict_after_search": first_record.get("verdict_after_search"),
        "action_before_search": first_record.get("action_before_search"),
        "action_after_search": first_record.get("action_after_search"),
    }


def _assert_smoke(summary: dict) -> None:
    assert summary["status"] == "success"
    assert summary["iterative_trace_exists"] is True
    assert summary["total_rounds"] >= 1
    assert summary["searched_claims"] > 0
    assert summary["new_evidence_ids"]
    assert summary["active_search_evidence_rows"] > 0
    assert summary["metadata_ok"] is True
    assert summary["verdict_before_search"] is not None
    assert summary["verdict_after_search"] is not None
    assert summary["action_before_search"] is not None
    assert summary["action_after_search"] is not None


async def main() -> None:
    load_dotenv(".env")
    args = _parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    evidence_db_path = output_dir / "full_smoke.db"
    if evidence_db_path.exists():
        evidence_db_path.unlink()

    if args.mock_red_model:
        with patch(
            "open_deep_research.verifier.red_agent.build_chat_model",
            return_value=_FakeStructuredModel(),
        ), patch(
            "open_deep_research.verifier.red_agent.get_api_key_for_model",
            return_value="test-key",
        ):
            result = await run_red_blue_verifier(
                report=args.report_text,
                evidence_db_path=str(evidence_db_path),
                final_report_input_findings=None,
                config=_build_config(args.model),
            )
    else:
        result = await run_red_blue_verifier(
            report=args.report_text,
            evidence_db_path=str(evidence_db_path),
            final_report_input_findings=None,
            config=_build_config(args.model),
        )

    case_dir = output_dir / "full_iterative_smoke"
    _copy_artifacts(result.artifact_dir, case_dir)
    summary = _build_summary(case_dir=case_dir, evidence_db_path=evidence_db_path)
    summary["model"] = args.model
    summary["mock_red_model"] = args.mock_red_model
    _assert_smoke(summary)
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
