import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from open_deep_research.eval.retrieval_metrics import (
    compute_candidate_contribution,
    compute_ranking_delta_summary,
    compute_retrieval_metrics,
    flatten_retrieval_metrics,
    load_beir_jsonl,
    load_beir_qrels,
    load_rankings,
)


def test_compute_retrieval_metrics_matches_hand_checked_values():
    qrels = {
        "q1": {"d1": 1, "d2": 1},
        "q2": {"d3": 1},
    }
    rankings = {
        "q1": ["d1", "d9", "d2"],
        "q2": ["d8", "d3", "d7"],
    }

    metrics = compute_retrieval_metrics(qrels=qrels, rankings=rankings, k_values=[1, 3])
    flat = flatten_retrieval_metrics(metrics)

    assert metrics.num_queries == 2
    assert metrics.num_ranked_queries == 2
    assert metrics.num_relevant_judgements == 3
    assert flat["precision_at_1"] == pytest.approx(0.5)
    assert flat["recall_at_1"] == pytest.approx(0.25)
    assert flat["mrr_at_1"] == pytest.approx(0.5)
    assert flat["precision_at_3"] == pytest.approx((2 / 3 + 1 / 3) / 2)
    assert flat["recall_at_3"] == pytest.approx(1.0)
    assert flat["map_at_3"] == pytest.approx(((1 + 2 / 3) / 2 + 1 / 2) / 2)

    q1_ndcg = (1 + 1 / math.log2(4)) / (1 + 1 / math.log2(3))
    q2_ndcg = (1 / math.log2(3)) / 1
    assert flat["ndcg_at_3"] == pytest.approx((q1_ndcg + q2_ndcg) / 2)
    assert flat["mrr_at_3"] == pytest.approx((1 + 1 / 2) / 2)


def test_compute_ranking_delta_summary_counts_fts_and_hybrid_differences():
    qrels = {
        "q1": {"d1": 1},
        "q2": {"d2": 1},
        "q3": {"d3": 1},
        "q4": {"d4": 1},
    }
    fts_rankings = {
        "q1": ["d1"],
        "q2": ["x"],
        "q3": ["d3"],
        "q4": ["x", "d4"],
    }
    hybrid_rankings = {
        "q1": ["x"],
        "q2": ["d2"],
        "q3": ["x", "d3"],
        "q4": ["d4"],
    }

    summary = compute_ranking_delta_summary(
        qrels=qrels,
        baseline_rankings=fts_rankings,
        candidate_rankings=hybrid_rankings,
        k=2,
    )

    assert summary["fts_hit_hybrid_miss_count"] == 1
    assert summary["hybrid_hit_fts_miss_count"] == 1
    assert summary["candidate_better_rank_count"] == 1
    assert summary["candidate_worse_rank_count"] == 1
    assert summary["avg_rank_delta_when_both_hit"] == pytest.approx(0.0)


def test_compute_candidate_contribution_counts_sparse_dense_unique_gold():
    qrels = {
        "q1": {"d1": 1, "d2": 1},
        "q2": {"d3": 1},
        "q3": {"d4": 1},
    }
    bm25_rankings = {
        "q1": ["d1", "x"],
        "q2": ["x"],
        "q3": ["d4"],
    }
    dense_rankings = {
        "q1": ["d2", "x"],
        "q2": ["d3"],
        "q3": ["x"],
    }
    rrf_rankings = {
        "q1": ["d1", "d2"],
        "q2": ["x"],
        "q3": ["x"],
    }

    contribution = compute_candidate_contribution(
        qrels=qrels,
        bm25_rankings=bm25_rankings,
        dense_rankings=dense_rankings,
        hybrid_rankings_by_profile={"hybrid_rrf_equal": rrf_rankings},
        k_values=[2],
    )
    stats = contribution["by_k"]["2"]

    assert stats["query_count"] == 3
    assert stats["bm25_gold_hit_queries"] == 2
    assert stats["dense_gold_hit_queries"] == 2
    assert stats["both_gold_hit_queries"] == 1
    assert stats["bm25_unique_gold_queries"] == 2
    assert stats["dense_unique_gold_queries"] == 2
    assert stats["bm25_unique_gold_doc_count"] == 2
    assert stats["dense_unique_gold_doc_count"] == 2
    assert stats["dense_unique_recall_gain"] == pytest.approx(2 / 3)
    assert stats["hybrid_profiles"]["hybrid_rrf_equal"]["hybrid_gold_hit_queries"] == 1
    assert stats["hybrid_profiles"]["hybrid_rrf_equal"]["hybrid_lost_union_gold_queries"] == 2
    assert stats["examples"][0]["dense_unique_gold"]


def test_load_beir_qrels_jsonl_and_rankings(tmp_path):
    qrels_path = tmp_path / "test.tsv"
    qrels_path.write_text(
        "query-id\tcorpus-id\tscore\n"
        "q1\td1\t1\n"
        "q1\td2\t0\n"
        "q2\td3\t2\n",
        encoding="utf-8",
    )
    jsonl_path = tmp_path / "queries.jsonl"
    jsonl_path.write_text(
        '{"_id":"q1","text":"alpha"}\n{"_id":"q2","text":"beta"}\n',
        encoding="utf-8",
    )
    run_path = tmp_path / "run.txt"
    run_path.write_text(
        "q1 Q0 d9 2 0.4 test\n"
        "q1 Q0 d1 1 0.9 test\n"
        "q2 Q0 d3 1 0.8 test\n",
        encoding="utf-8",
    )

    assert load_beir_qrels(qrels_path) == {"q1": {"d1": 1.0}, "q2": {"d3": 2.0}}
    assert load_beir_jsonl(jsonl_path)["q1"]["text"] == "alpha"
    assert load_rankings(run_path) == {"q1": ["d1", "d9"], "q2": ["d3"]}


def test_eval_beir_scifact_script_runs_project_retrieval_on_local_dataset(tmp_path):
    dataset_dir = tmp_path / "scifact"
    (dataset_dir / "qrels").mkdir(parents=True)
    (dataset_dir / "corpus.jsonl").write_text(
        json.dumps(
            {
                "_id": "d1",
                "title": "Alpha Therapy",
                "text": "Alpha therapy improves survival in controlled clinical trials.",
                "metadata": {},
            }
        )
        + "\n"
        + json.dumps(
            {
                "_id": "d2",
                "title": "Gamma Model",
                "text": "Gamma models describe unrelated astronomical observations.",
                "metadata": {},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (dataset_dir / "queries.jsonl").write_text(
        json.dumps(
            {
                "_id": "q1",
                "text": "Alpha therapy improves survival.",
                "metadata": {},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (dataset_dir / "qrels" / "test.tsv").write_text(
        "query-id\tcorpus-id\tscore\nq1\td1\t1\n",
        encoding="utf-8",
    )
    metrics_path = tmp_path / "metrics.json"
    rankings_path = tmp_path / "rankings.json"
    env = {
        **os.environ,
        "PYTHONPATH": "src",
        "EMBEDDING_PROVIDER": "mock",
        "EMBEDDING_MODE": "mock",
    }

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/eval_beir_scifact_retrieval.py",
            "--dataset-dir",
            str(dataset_dir),
            "--split",
            "test",
            "--ks",
            "1,3",
            "--ranking-limit",
            "3",
            "--output",
            str(metrics_path),
            "--rankings-output",
            str(rankings_path),
        ],
        cwd=Path(__file__).parents[1],
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    stdout_payload = json.loads(completed.stdout)
    metrics_payload = json.loads(metrics_path.read_text(encoding="utf-8"))
    rankings_payload = json.loads(rankings_path.read_text(encoding="utf-8"))
    assert stdout_payload["dataset"] == "beir/scifact"
    assert metrics_payload["retrieval_mode"] == "project_fts"
    assert metrics_payload["metrics"]["recall_at_1"] == 1.0
    assert metrics_payload["metrics"]["ndcg_at_1"] == 1.0
    assert rankings_payload["rankings"]["q1"][0] == "d1"


def test_scifact_delta_and_ablation_scripts_run_on_local_dataset(tmp_path):
    dataset_dir = tmp_path / "scifact"
    (dataset_dir / "qrels").mkdir(parents=True)
    (dataset_dir / "corpus.jsonl").write_text(
        json.dumps(
            {
                "_id": "d1",
                "title": "Alpha Therapy",
                "text": "Alpha therapy improves survival in controlled clinical trials.",
                "metadata": {},
            }
        )
        + "\n"
        + json.dumps(
            {
                "_id": "d2",
                "title": "Gamma Model",
                "text": "Gamma models describe unrelated astronomical observations.",
                "metadata": {},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (dataset_dir / "queries.jsonl").write_text(
        json.dumps(
            {
                "_id": "q1",
                "text": "Alpha therapy improves survival.",
                "metadata": {},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (dataset_dir / "qrels" / "test.tsv").write_text(
        "query-id\tcorpus-id\tscore\nq1\td1\t1\n",
        encoding="utf-8",
    )
    fts_rankings = tmp_path / "fts_rankings.json"
    hybrid_rankings = tmp_path / "hybrid_rankings.json"
    env = {**os.environ, "PYTHONPATH": "src"}
    repo_root = Path(__file__).parents[1]
    for profile, output in [
        ("fts_only", fts_rankings),
        ("hybrid_static_academic", hybrid_rankings),
    ]:
        command = [
            sys.executable,
            "scripts/eval_beir_scifact_retrieval.py",
            "--dataset-dir",
            str(dataset_dir),
            "--split",
            "test",
            "--ranking-profile",
            profile,
            "--ranking-limit",
            "3",
            "--rankings-output",
            str(output),
        ]
        if profile != "fts_only":
            command.append("--enable-hybrid")
        subprocess.run(
            command,
            cwd=repo_root,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )

    delta_dir = tmp_path / "delta"
    subprocess.run(
        [
            sys.executable,
            "scripts/analyze_scifact_ranking_delta.py",
            "--dataset-dir",
            str(dataset_dir),
            "--fts-rankings",
            str(fts_rankings),
            "--candidate-rankings",
            str(hybrid_rankings),
            "--output-dir",
            str(delta_dir),
        ],
        cwd=repo_root,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )
    assert (delta_dir / "rank_delta_summary.json").exists()
    assert (delta_dir / "failure_analysis.md").exists()

    ablation_dir = tmp_path / "ablation"
    subprocess.run(
        [
            sys.executable,
            "scripts/run_scifact_retrieval_ablation.py",
            "--dataset-dir",
            str(dataset_dir),
            "--output-dir",
            str(ablation_dir),
            "--profiles",
            "fts_only,dense_only,hybrid_static_academic",
            "--ranking-limit",
            "3",
            "--max-queries",
            "1",
        ],
        cwd=repo_root,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )
    summary = json.loads((ablation_dir / "summary.json").read_text(encoding="utf-8"))
    assert [item["profile"] for item in summary["profiles"]] == [
        "fts_only",
        "dense_only",
        "hybrid_static_academic",
    ]
    assert summary["baseline_profile"] == "fts_only"
    assert summary["acceptance_thresholds"]["recall_at_20"] == 0.8191
    assert summary["profiles_meeting_acceptance"] == [
        "fts_only",
        "dense_only",
        "hybrid_static_academic",
    ]
    assert summary["recommended_default_profile"] in {
        "fts_only",
        "dense_only",
        "hybrid_static_academic",
    }
    assert summary["max_queries"] == 1
    assert "limited qrels subset" in summary["comparison_note"]
    assert summary["candidate_contribution"]["by_k"]["10"]["query_count"] == 1
    assert summary["candidate_contribution"]["by_k"]["10"]["dense_gold_hit_queries"] == 1
    assert summary["profile_comparisons"][0]["candidate_profile"] == "dense_only"
    assert summary["profile_comparisons"][0]["ranking_delta"]["query_count"] == 1
    assert "fts_hit_hybrid_miss_count" in summary["profile_comparisons"][0]["ranking_delta"]
    assert summary["interpretation"]
    assert "acceptance pass" in (ablation_dir / "summary.md").read_text(encoding="utf-8")
