import json

from open_deep_research.eval import (
    build_rag_ablation_report,
    normalize_rag_metric_payload,
    render_rag_ablation_markdown,
    write_rag_ablation_report,
)


def test_rag_ablation_report_classifies_quality_and_cost_deltas(tmp_path):
    report = build_rag_ablation_report(
        baseline_name="baseline",
        candidate_name="agentx",
        baseline_metrics={
            "run_id": "run-base",
            "claim_support_rate": 0.5,
            "unsupported_claim_rate": 0.4,
            "citation_validity_rate": 0.6,
            "source_compliance_rate": 0.8,
            "eligible_candidate_count": 4,
            "embedding_call_count": 2,
            "llm_call_count": 8,
        },
        candidate_metrics={
            "run_id": "run-agentx",
            "claim_support_rate": 0.8,
            "unsupported_claim_rate": 0.2,
            "citation_validity_rate": 0.9,
            "source_compliance_rate": 0.7,
            "eligible_candidate_count": 8,
            "embedding_call_count": 1,
            "llm_call_count": 11,
        },
        regression_threshold=0.05,
        improvement_threshold=0.05,
    )

    payload = report.to_dict()
    markdown = render_rag_ablation_markdown(report)
    output_path = write_rag_ablation_report(
        report=report,
        output_path=tmp_path / "rag_ablation.json",
    )
    written = json.loads(output_path.read_text())

    statuses = {delta["metric"]: delta["status"] for delta in payload["deltas"]}
    assert payload["baseline_run_id"] == "run-base"
    assert payload["candidate_run_id"] == "run-agentx"
    assert statuses["claim_support_rate"] == "improvement"
    assert statuses["unsupported_claim_rate"] == "improvement"
    assert statuses["citation_validity_rate"] == "improvement"
    assert statuses["eligible_candidate_count"] == "improvement"
    assert statuses["embedding_call_count"] == "improvement"
    assert statuses["source_compliance_rate"] == "regression"
    assert statuses["llm_call_count"] == "regression"
    assert payload["group_summary"]["claim_support"]["improvement"] == 2
    assert payload["group_summary"]["citation"]["regression"] == 1
    assert any(item["metric"] == "source_compliance_rate" for item in payload["regressions"])
    assert "# RAG Ablation: baseline -> agentx" in markdown
    assert "| claim_support_rate | claim_support | 0.5 | 0.8 | +0.3 | improvement |" in markdown
    assert written["candidate_name"] == "agentx"


def test_rag_ablation_normalizes_eval_summary_macro_metrics():
    normalized = normalize_rag_metric_payload(
        {
            "experiment_name": "agentx-summary",
            "rag_macro_metrics": {
                "rag_claim_support_rate": 0.8,
                "rag_source_compliance_rate": 0.9,
            },
        }
    )

    assert normalized == {
        "claim_support_rate": 0.8,
        "source_compliance_rate": 0.9,
        "run_id": "agentx-summary",
    }
