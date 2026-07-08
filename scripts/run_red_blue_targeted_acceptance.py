#!/usr/bin/env python
"""Run targeted acceptance coverage for the Red-Blue lite verifier."""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
from pathlib import Path
from typing import Any
from unittest.mock import patch

from dotenv import load_dotenv

from open_deep_research.evidence import EvidenceStore
from open_deep_research.verifier import run_red_blue_verifier
from open_deep_research.verifier.schemas import RedVerdict

DEFAULT_EVIDENCE_DB = "data/evidence/evidence_acceptance_tavily_drb069.db"
DEFAULT_MODEL = "deepseek:deepseek-v4-flash"


class _DeterministicStructuredRedModel:
    """Deterministic structured-output stand-in for Red-side review coverage."""

    def __init__(self) -> None:
        self.calls = 0

    def with_structured_output(self, *_args: Any, **_kwargs: Any) -> _DeterministicStructuredRedModel:
        return self

    def with_retry(self, **_kwargs: Any) -> _DeterministicStructuredRedModel:
        return self

    async def ainvoke(self, messages: list[Any]) -> RedVerdict:
        self.calls += 1
        prompt = "\n".join(str(message.content) for message in messages)
        claim_id = "unknown"
        for line in prompt.splitlines():
            if line.startswith("Claim ID: "):
                claim_id = line.split(": ", 1)[1].strip()
                break
        return RedVerdict(
            claim_id=claim_id,
            verdict="weakly_supported",
            issue_type="overclaim",
            severity="medium",
            reason="The claim overstates what the cited evidence can support.",
            suggested_action="MODIFY",
            confidence=0.74,
        )


def _build_config(**overrides: Any) -> dict[str, Any]:
    configurable = {
        "red_blue_enabled": True,
        "red_blue_mode": "lite",
        "red_blue_verify_only_risky_claims": True,
        "red_blue_max_claims": 50,
        "red_blue_max_claims_to_verify": 12,
        "red_blue_max_claims_to_revise": 6,
        "embedding_provider": "mock",
        "embedding_model": "text-embedding-v4",
        "embedding_fallback_provider": "mock",
        "final_report_model": DEFAULT_MODEL,
        "final_report_model_max_tokens": 1000,
    }
    configurable.update(overrides)
    return {"configurable": configurable}


def _copy_artifacts(source_dir: str, destination_dir: Path) -> None:
    source_path = Path(source_dir)
    if destination_dir.exists():
        shutil.rmtree(destination_dir)
    shutil.copytree(source_path, destination_dir)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _case_counts(bindings: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for binding in bindings:
        method = str(binding.get("binding_method") or "none")
        counts[method] = counts.get(method, 0) + 1
    return counts


def _rule_flag_counts(rule_flags: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in rule_flags:
        for flag in item.get("flags", []):
            counts[flag] = counts.get(flag, 0) + 1
    return counts


def _summarize_case(case_dir: Path) -> dict[str, Any]:
    audit = _load_json(case_dir / "red_blue_audit.json")
    summary: dict[str, Any] = {
        "status": audit.get("status"),
        "summary": audit.get("summary"),
        "before_report_exists": (case_dir / "before_report.md").exists(),
        "after_report_exists": (case_dir / "after_report.md").exists(),
    }
    if (case_dir / "claims.json").exists():
        claims = _load_json(case_dir / "claims.json")
        summary["claims_count"] = len(claims)
    if (case_dir / "claim_evidence_bindings.json").exists():
        bindings = _load_json(case_dir / "claim_evidence_bindings.json")
        summary["binding_method_counts"] = _case_counts(bindings)
        summary["missing_citations"] = sum(len(item.get("missing_citations", [])) for item in bindings)
        summary["empty_bindings"] = sum(1 for item in bindings if not item.get("bound_evidence"))
    if (case_dir / "rule_flags.json").exists():
        rules = _load_json(case_dir / "rule_flags.json")
        summary["rule_flag_counts"] = _rule_flag_counts(rules)
        summary["need_llm_review"] = sum(1 for item in rules if item.get("need_llm_review"))
    if (case_dir / "red_verdicts.json").exists():
        verdicts = _load_json(case_dir / "red_verdicts.json")
        summary["verdict_counts"] = {
            verdict: sum(1 for item in verdicts if item.get("verdict") == verdict)
            for verdict in sorted({str(item.get("verdict")) for item in verdicts})
        }
    if (case_dir / "revision_actions.json").exists():
        actions = _load_json(case_dir / "revision_actions.json")
        summary["revision_action_counts"] = {
            action: sum(1 for item in actions if item.get("action") == action)
            for action in sorted({str(item.get("action")) for item in actions})
        }
    if (case_dir / "after_report.md").exists():
        after_report = (case_dir / "after_report.md").read_text(encoding="utf-8")
        summary["after_report_contains_human_review_text"] = "NEEDS_HUMAN_REVIEW" in after_report
    return summary


def _validate_citation_marker(summary: dict[str, Any]) -> None:
    audit_summary = summary["summary"]
    assert summary["status"] == "success"
    assert summary["claims_count"] > 0
    assert audit_summary["claims_with_citation"] > 0
    assert summary["binding_method_counts"].get("citation_marker", 0) > 0
    assert summary["missing_citations"] == 0
    assert not summary["after_report_contains_human_review_text"]


def _validate_risky_claim_review(summary: dict[str, Any]) -> None:
    assert summary["status"] == "success"
    assert summary["rule_flag_counts"].get("overclaim_risk", 0) > 0
    assert summary["need_llm_review"] > 0
    assert any(
        verdict != "supported" and count > 0
        for verdict, count in summary["verdict_counts"].items()
    )
    assert any(
        action != "VERIFY" and count > 0
        for action, count in summary["revision_action_counts"].items()
    )
    assert not summary["after_report_contains_human_review_text"]


def _validate_no_evidence(summary: dict[str, Any]) -> None:
    assert summary["status"] == "success"
    assert summary["rule_flag_counts"].get("no_evidence", 0) > 0
    assert summary["empty_bindings"] > 0
    assert summary["verdict_counts"].get("unsupported", 0) > 0
    assert any(
        action != "VERIFY" and count > 0
        for action, count in summary["revision_action_counts"].items()
    )


def _validate_failure_fallback(summary: dict[str, Any], case_dir: Path) -> None:
    audit = _load_json(case_dir / "red_blue_audit.json")
    assert summary["status"] == "failed"
    assert audit.get("error")
    assert audit.get("pipeline_version")
    assert audit.get("schema_version")
    assert audit.get("config_snapshot")
    assert Path(audit["before_report_path"]).exists()


async def _run_case(
    *,
    report: str,
    evidence_db_path: str,
    config: dict[str, Any],
    case_dir: Path,
    patch_red_model: bool = False,
) -> dict[str, Any]:
    if patch_red_model:
        fake_model = _DeterministicStructuredRedModel()
        with patch(
            "open_deep_research.verifier.red_agent.build_chat_model",
            return_value=fake_model,
        ), patch(
            "open_deep_research.verifier.red_agent.get_api_key_for_model",
            return_value="test-key",
        ):
            result = await run_red_blue_verifier(
                report=report,
                evidence_db_path=evidence_db_path,
                final_report_input_findings=None,
                config=config,
            )
        _copy_artifacts(result.artifact_dir, case_dir)
        summary = _summarize_case(case_dir)
        summary["red_model_calls"] = fake_model.calls
        return summary

    result = await run_red_blue_verifier(
        report=report,
        evidence_db_path=evidence_db_path,
        final_report_input_findings=None,
        config=config,
    )
    _copy_artifacts(result.artifact_dir, case_dir)
    return _summarize_case(case_dir)


async def main() -> None:
    load_dotenv(".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evidence-db",
        default=DEFAULT_EVIDENCE_DB,
        help="Path to an existing evidence SQLite database.",
    )
    parser.add_argument(
        "--mode",
        default="lite",
        choices=["lite"],
        help="Red-Blue mode to validate.",
    )
    parser.add_argument(
        "--output-dir",
        default="data/audits/red_blue_targeted",
        help="Directory where per-case artifacts and summaries are written.",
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
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    store = EvidenceStore(args.evidence_db)
    candidate_rows = store.list_evidence(selected_for_writer_only=True) or store.list_evidence()
    if len(candidate_rows) < 2:
        raise ValueError("Targeted acceptance requires at least two evidence rows.")
    first_row = candidate_rows[0]
    second_row = candidate_rows[1]

    citation_report = "\n\n".join(
        [
            "# Targeted Citation Marker Test",
            f"This sentence confirms direct citation-marker binding for a stored evidence row.[E{first_row['id']}]",
            f"This second sentence confirms the verifier can resolve another explicit citation marker.[E{second_row['id']}]",
        ]
    )
    citation_dir = output_dir / "citation_marker"
    citation_summary = await _run_case(
        report=citation_report,
        evidence_db_path=args.evidence_db,
        config=_build_config(red_blue_mode=args.mode, final_report_model=args.model),
        case_dir=citation_dir,
        patch_red_model=args.mock_red_model,
    )
    _validate_citation_marker(citation_summary)

    risky_report = "\n\n".join(
        [
            "# Targeted Risky Claim Review Test",
            f"Based on this cited source, the verifier proves the system always delivers perfect citation accuracy across every report.[E{first_row['id']}]",
        ]
    )
    risky_dir = output_dir / "risky_claim_review"
    risky_summary = await _run_case(
        report=risky_report,
        evidence_db_path=args.evidence_db,
        config=_build_config(red_blue_mode=args.mode, final_report_model=args.model),
        case_dir=risky_dir,
        patch_red_model=args.mock_red_model,
    )
    _validate_risky_claim_review(risky_summary)

    no_evidence_db = output_dir / "no_evidence.db"
    if no_evidence_db.exists():
        no_evidence_db.unlink()
    no_evidence_report = "\n\n".join(
        [
            "# Targeted No Evidence Test",
            "This module always eliminates every factual error in every report.",
        ]
    )
    no_evidence_dir = output_dir / "no_evidence"
    no_evidence_summary = await _run_case(
        report=no_evidence_report,
        evidence_db_path=str(no_evidence_db),
        config=_build_config(red_blue_mode=args.mode, final_report_model=args.model),
        case_dir=no_evidence_dir,
        patch_red_model=args.mock_red_model,
    )
    _validate_no_evidence(no_evidence_summary)

    invalid_db_path = output_dir / "invalid_db_dir"
    invalid_db_path.mkdir(parents=True, exist_ok=True)
    failure_report = "\n\n".join(
        [
            "# Targeted Failure Fallback Test",
            "This report is used to confirm failed verifier runs still emit a minimal audit.",
        ]
    )
    failure_dir = output_dir / "failure_fallback"
    failure_summary = await _run_case(
        report=failure_report,
        evidence_db_path=str(invalid_db_path),
        config=_build_config(red_blue_mode=args.mode, final_report_model=args.model),
        case_dir=failure_dir,
        patch_red_model=args.mock_red_model,
    )
    _validate_failure_fallback(failure_summary, failure_dir)

    overall_summary = {
        "mode": args.mode,
        "model": args.model,
        "mock_red_model": args.mock_red_model,
        "evidence_db": args.evidence_db,
        "output_dir": str(output_dir),
        "cases": {
            "citation_marker": citation_summary,
            "risky_claim_review": risky_summary,
            "no_evidence": no_evidence_summary,
            "failure_fallback": failure_summary,
        },
    }
    (output_dir / "summary.json").write_text(
        json.dumps(overall_summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(overall_summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
