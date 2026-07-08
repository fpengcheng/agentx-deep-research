import asyncio
import csv
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest


def _load_ablation_module():
    module_path = Path(__file__).resolve().parents[1] / "scripts" / "run_red_blue_ablation.py"
    spec = importlib.util.spec_from_file_location("run_red_blue_ablation", module_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ablation = _load_ablation_module()


def _write_case(
    case_dir: Path,
    *,
    case_id: str,
    report: str,
    search_provider: str | None = None,
    search_provider_chain: list[str] | None = None,
) -> None:
    providers = search_provider_chain or [search_provider or "local_mock"]
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "before_report.md").write_text(report, encoding="utf-8")
    (case_dir / "final_report_input_findings.md").write_text(
        "fixture findings",
        encoding="utf-8",
    )
    (case_dir / "case_config.json").write_text(
        json.dumps(
            {
                "case_id": case_id,
                "description": f"fixture for {case_id}",
                "expected_active_search": True,
                "expected_action_change": True,
                "search_provider_chain": providers,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    sqlite3.connect(case_dir / "evidence.db").close()


def test_compute_change_counts_detects_verdict_and_action_changes():
    lite_audit = {
        "claim_audits": [
            {
                "claim": {"claim_id": "C1"},
                "verdict_after_search": {"verdict": "unsupported"},
                "action_after_search": {"action": "DELETE"},
            },
            {
                "claim": {"claim_id": "C2"},
                "verdict_after_search": {"verdict": "supported"},
                "action_after_search": {"action": "VERIFY"},
            },
        ]
    }
    standard_audit = {
        "claim_audits": [
            {
                "claim": {"claim_id": "C1"},
                "verdict_after_search": {"verdict": "supported"},
                "action_after_search": {"action": "VERIFY"},
            },
            {
                "claim": {"claim_id": "C2"},
                "verdict_after_search": {"verdict": "supported"},
                "action_after_search": {"action": "VERIFY"},
            },
        ]
    }

    verdict_changed, action_changed = ablation.compute_change_counts(
        lite_audit,
        standard_audit,
    )

    assert verdict_changed == 1
    assert action_changed == 1


def test_missing_audit_returns_failed_row(tmp_path: Path):
    row = ablation.summarize_verifier_artifacts(
        "case_missing",
        "lite",
        tmp_path / "missing_artifacts",
    )

    assert row["status"] == "failed"
    assert row["case_id"] == "case_missing"
    assert row["mode"] == "lite"


@pytest.mark.asyncio
async def test_no_red_blue_row_generation(tmp_path: Path):
    case_dir = tmp_path / "cases" / "case_001"
    _write_case(
        case_dir,
        case_id="case_001",
        report="This is the original report.",
        search_provider_chain=["local_mock"],
    )
    case_data = ablation.load_case(case_dir)

    row = await ablation.run_case_mode(
        case_data=case_data,
        mode="no_red_blue",
        run_dir=tmp_path / "runs" / "case_001" / "no_red_blue",
    )

    assert row["status"] == "success"
    assert row["total_claims"] is None
    assert row["active_search_count"] == 0
    assert (tmp_path / "runs" / "case_001" / "no_red_blue" / "after_report.md").exists()


@pytest.mark.asyncio
async def test_standard_tavily_skips_non_tavily_case(tmp_path: Path):
    case_dir = tmp_path / "cases" / "case_001"
    _write_case(
        case_dir,
        case_id="case_001",
        report="This is the original report.",
        search_provider_chain=["local_mock"],
    )
    case_data = ablation.load_case(case_dir)

    row = await ablation.run_case_mode(
        case_data=case_data,
        mode="standard_tavily",
        run_dir=tmp_path / "runs" / "case_001" / "standard_tavily",
    )

    assert row["status"] == "skipped"
    assert (tmp_path / "runs" / "case_001" / "standard_tavily" / "skip_reason.txt").exists()


def test_csv_ready_row_uses_expected_schema():
    row = ablation.default_row(
        "case_001",
        "no_red_blue",
        "success",
        Path("data/eval_results/red_blue_ablation/runs/case_001/no_red_blue"),
    )
    csv_row = ablation.csv_ready_row(row)

    assert list(csv_row.keys()) == ablation.RESULT_FIELDS


def test_results_json_and_csv_generated_for_minimal_run(tmp_path: Path):
    cases_dir = tmp_path / "cases"
    _write_case(
        cases_dir / "case_002_no_evidence",
        case_id="case_002_no_evidence",
        report="This module always eliminates every factual error in every report.",
        search_provider_chain=["local_mock"],
    )
    output_dir = tmp_path / "results"

    payload = asyncio.run(
        ablation.run_ablation(
            cases_dir=cases_dir,
            output_dir=output_dir,
            modes=["no_red_blue", "lite", "standard"],
            search_provider_override="local_mock",
        )
    )

    assert Path(payload["results_csv"]).exists()
    assert Path(payload["results_json"]).exists()
    assert Path(payload["eval_summary"]).exists()

    with Path(payload["results_csv"]).open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
    assert header == ablation.RESULT_FIELDS

    results_json = json.loads(Path(payload["results_json"]).read_text(encoding="utf-8"))
    assert "run_info" in results_json
    assert "results" in results_json
    assert results_json["results"]
    assert set(results_json["results"][0].keys()) == set(ablation.RESULT_FIELDS)
