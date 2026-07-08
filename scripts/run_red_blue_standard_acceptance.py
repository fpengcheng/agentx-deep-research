#!/usr/bin/env python
"""Run targeted acceptance or smoke coverage for Red-Blue standard mode."""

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

DEFAULT_ACCEPTANCE_REPORT = "This module always eliminates every factual error in every report."
DEFAULT_SMOKE_REPORT = (
    "The Model Context Protocol standardizes tool and context access for AI applications."
)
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
            reason="Active search found supporting evidence for this claim.",
            suggested_action="VERIFY",
            confidence=0.84,
        )


def _copy_artifacts(source_dir: str, destination_dir: Path) -> None:
    source_path = Path(source_dir)
    if destination_dir.exists():
        shutil.rmtree(destination_dir)
    shutil.copytree(source_path, destination_dir)


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        choices=["acceptance", "smoke"],
        default=None,
        help="Use acceptance for strict local_mock assertions, or smoke for real-provider validation.",
    )
    parser.add_argument(
        "--output-dir",
        default="data/audits/red_blue_standard_acceptance",
        help="Directory where the artifacts and summary are written.",
    )
    parser.add_argument(
        "--search-provider",
        "--provider",
        default="local_mock",
        help="Primary search provider for standard-mode active search.",
    )
    parser.add_argument(
        "--fallback-provider",
        action="append",
        default=[],
        help="Optional fallback provider(s). Repeat the flag to add multiple fallbacks.",
    )
    parser.add_argument(
        "--report-text",
        default=None,
        help="Optional custom report text to validate.",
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


def _build_config(args: argparse.Namespace) -> dict:
    return {
        "configurable": {
            "red_blue_enabled": True,
            "red_blue_mode": "standard",
            "red_blue_max_claims": 20,
            "red_blue_max_claims_to_verify": 6,
            "red_blue_max_claims_to_revise": 3,
            "red_blue_verify_only_risky_claims": True,
            "red_blue_max_active_search_claims": 3,
            "red_blue_active_search_top_k": 3,
            "red_blue_active_search_timeout": 30,
            "red_blue_active_search_write_back": True,
            "red_blue_active_search_source_stage": "red_blue_active_search",
            "embedding_provider": "mock",
            "embedding_model": "text-embedding-v4",
            "embedding_fallback_provider": "mock",
            "search_provider": args.search_provider,
            "search_provider_fallbacks": args.fallback_provider,
            "final_report_model": args.model,
            "final_report_model_max_tokens": 1000,
        }
    }


def _build_summary(
    *,
    case_dir: Path,
    evidence_db_path: Path,
    scenario: str,
    requested_provider: str,
) -> dict:
    audit = _read_json(case_dir / "red_blue_audit.json")
    trace = _read_json(case_dir / "active_search_trace.json")
    claim_audit = audit["claim_audits"][0]
    bindings = _read_json(case_dir / "claim_evidence_bindings.json")
    claim_binding = bindings[0]
    trace_record = trace["records"][0] if trace["records"] else {}
    new_evidence_ids = trace_record.get("new_evidence_ids", [])
    bound_evidence_ids = [
        evidence["evidence_id"] for evidence in claim_binding.get("bound_evidence", [])
    ]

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
        "scenario": scenario,
        "status": audit["status"],
        "requested_search_provider": requested_provider,
        "observed_search_provider": trace_record.get("search_provider"),
        "retrieval_status": trace_record.get("retrieval_status"),
        "active_search_trace_exists": (case_dir / "active_search_trace.json").exists(),
        "searched_claims": trace["searched_claims"],
        "new_evidence_ids": new_evidence_ids,
        "active_search_evidence_rows": len(active_rows),
        "metadata_ok": metadata_ok,
        "claim_scoped_rebind_includes_new_evidence": bool(
            set(new_evidence_ids) & set(bound_evidence_ids)
        ),
        "verdict_before_search": (
            claim_audit["verdict_before_search"]["verdict"]
            if claim_audit.get("verdict_before_search")
            else None
        ),
        "verdict_after_search": (
            claim_audit["verdict_after_search"]["verdict"]
            if claim_audit.get("verdict_after_search")
            else None
        ),
        "action_before_search": (
            claim_audit["action_before_search"]["action"]
            if claim_audit.get("action_before_search")
            else None
        ),
        "action_after_search": (
            claim_audit["action_after_search"]["action"]
            if claim_audit.get("action_after_search")
            else None
        ),
    }


def _assert_acceptance(summary: dict) -> None:
    assert summary["status"] == "success"
    assert summary["active_search_trace_exists"] is True
    assert summary["searched_claims"] > 0
    assert summary["new_evidence_ids"]
    assert summary["metadata_ok"] is True
    assert summary["claim_scoped_rebind_includes_new_evidence"] is True
    assert summary["verdict_before_search"] == "unsupported"
    assert summary["verdict_after_search"] == "supported"
    assert summary["action_after_search"] == "VERIFY"


def _assert_smoke(summary: dict) -> None:
    assert summary["status"] == "success"
    assert summary["active_search_trace_exists"] is True
    assert summary["searched_claims"] > 0
    assert summary["observed_search_provider"] == summary["requested_search_provider"]
    assert summary["retrieval_status"] in {"success", "partial", "partial_success"}
    assert summary["new_evidence_ids"]
    assert summary["active_search_evidence_rows"] > 0
    assert summary["metadata_ok"] is True
    assert summary["claim_scoped_rebind_includes_new_evidence"] is True
    assert summary["verdict_before_search"] is not None
    assert summary["verdict_after_search"] is not None
    assert summary["action_before_search"] is not None
    assert summary["action_after_search"] is not None


async def main() -> None:
    load_dotenv(".env")
    args = _parse_args()
    if args.scenario is None:
        args.scenario = "acceptance" if args.search_provider == "local_mock" else "smoke"

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    report = args.report_text or (
        DEFAULT_ACCEPTANCE_REPORT if args.scenario == "acceptance" else DEFAULT_SMOKE_REPORT
    )
    evidence_db_path = output_dir / f"standard_{args.scenario}.db"
    if evidence_db_path.exists():
        evidence_db_path.unlink()
    config = _build_config(args)

    if args.mock_red_model:
        with patch(
            "open_deep_research.verifier.red_agent.build_chat_model",
            return_value=_FakeStructuredModel(),
        ), patch(
            "open_deep_research.verifier.red_agent.get_api_key_for_model",
            return_value="test-key",
        ):
            result = await run_red_blue_verifier(
                report=report,
                evidence_db_path=str(evidence_db_path),
                final_report_input_findings=None,
                config=config,
            )
    else:
        result = await run_red_blue_verifier(
            report=report,
            evidence_db_path=str(evidence_db_path),
            final_report_input_findings=None,
            config=config,
        )

    case_dir = output_dir / (
        "standard_active_search"
        if args.scenario == "acceptance"
        else f"standard_{args.search_provider}_smoke"
    )
    _copy_artifacts(result.artifact_dir, case_dir)
    summary = _build_summary(
        case_dir=case_dir,
        evidence_db_path=evidence_db_path,
        scenario=args.scenario,
        requested_provider=args.search_provider,
    )
    summary["model"] = args.model
    summary["mock_red_model"] = args.mock_red_model

    if args.scenario == "acceptance":
        _assert_acceptance(summary)
    else:
        _assert_smoke(summary)

    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
