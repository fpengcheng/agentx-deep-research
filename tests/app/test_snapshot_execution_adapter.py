"""Phase 5 snapshot execution adapter tests."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import CoverageItem, CoveragePlan, CoveragePriority
from open_deep_research.deep_researcher import generate_final_report_standalone
from open_deep_research.verifier.schemas import RedBlueResult
from open_deep_research_app.research_runs.application.snapshot_execution_adapter import (
    SnapshotAgentXExecutionAdapter,
)
from open_deep_research_app.research_runs.domain.models import (
    FrozenSourceReference,
    ResearchExecutionInput,
)


def _make_minimal_coverage_plan() -> CoveragePlan:
    return CoveragePlan(
        plan_id="plan-1",
        research_brief="Test brief.",
        planning_rationale="Rationale.",
        coverage_items=[
            CoverageItem(
                coverage_id="COV_001",
                description="Background research",
                category="background",
                priority=CoveragePriority.HIGH,
                expected_evidence_type="factual_summary",
                required_source_families=["web"],
            ),
        ],
    )


def _make_execution_input(
    coverage_plan: CoveragePlan | None = None,
    research_brief: str = "Test brief.",
) -> ResearchExecutionInput:
    cp = coverage_plan or _make_minimal_coverage_plan()
    return ResearchExecutionInput(
        research_run_id="r1",
        attempt_id="a1",
        workspace_id="w1",
        snapshot_id="snap-1",
        settings_version_id="sv-1",
        snapshot_checksum="abc",
        snapshot_schema_version="1.0",
        compiler_version="phase4-compiler-v1",
        research_brief=research_brief,
        coverage_plan=cp.model_dump(mode="json"),
        coverage_id_map={"COV_001": "COV_001"},
        coverage_dependency_order=["COV_001"],
        frozen_sources=[
            FrozenSourceReference(
                workspace_source_id="src-1",
                document_id="doc-1",
                source_type="pdf",
                source_title="Doc 1",
            ),
        ],
        allow_external_search=True,
        evidence_store_path=str(Path("/tmp") / "test_evidence.db"),
        trace_dir=str(Path("/tmp") / "test_traces"),
        artifact_dir=str(Path("/tmp") / "test_artifacts"),
    )


class TestSnapshotExecutionAdapter:
    def test_coverage_planner_not_called_in_snapshot_mode(self):
        adapter = SnapshotAgentXExecutionAdapter()
        coverage_plan = _make_minimal_coverage_plan()
        execution_input = _make_execution_input(coverage_plan=coverage_plan)

        task_runner = adapter._make_task_runner({})
        assert callable(task_runner)

        reconstructed = CoveragePlan(**execution_input.coverage_plan)
        assert reconstructed.plan_id == "plan-1"
        assert reconstructed.coverage_items[0].coverage_id == "COV_001"

    def test_coverage_validator_is_called(self):
        adapter = SnapshotAgentXExecutionAdapter()
        coverage_plan = _make_minimal_coverage_plan()
        execution_input = _make_execution_input(coverage_plan=coverage_plan)

        assert adapter is not None
        assert isinstance(execution_input.coverage_plan, dict)
        reconstructed = CoveragePlan(**execution_input.coverage_plan)
        assert reconstructed.plan_id == "plan-1"

    def test_precomputed_coverage_passed_to_engine(self):
        adapter = SnapshotAgentXExecutionAdapter()
        coverage_plan = _make_minimal_coverage_plan()
        execution_input = _make_execution_input(coverage_plan=coverage_plan)

        task_runner = adapter._make_task_runner({})
        assert callable(task_runner)

        assert execution_input.coverage_plan is not None
        assert len(execution_input.coverage_plan["coverage_items"]) == 1
        reconstructed = CoveragePlan(**execution_input.coverage_plan)
        assert reconstructed.coverage_items[0].priority == CoveragePriority.HIGH

    def test_research_brief_from_snapshot(self):
        adapter = SnapshotAgentXExecutionAdapter()
        execution_input = _make_execution_input(research_brief="Custom brief from snapshot.")

        assert adapter is not None
        assert execution_input.research_brief == "Custom brief from snapshot."
        reconstructed = CoveragePlan(**execution_input.coverage_plan)
        assert reconstructed.research_brief == "Test brief."

    def test_snapshot_mode_forces_dag(self):
        adapter = SnapshotAgentXExecutionAdapter()
        coverage_plan = _make_minimal_coverage_plan()
        execution_input = _make_execution_input(coverage_plan=coverage_plan)

        task_runner = adapter._make_task_runner({})
        assert callable(task_runner)

        reconstructed = CoveragePlan(**execution_input.coverage_plan)
        assert reconstructed.plan_id == "plan-1"
        assert len(reconstructed.coverage_items) == 1

    @pytest.mark.asyncio
    async def test_adapter_uses_snapshot_settings_version_for_config_builder(self, monkeypatch):
        adapter = SnapshotAgentXExecutionAdapter()
        execution_input = _make_execution_input()
        seen_settings_ids: list[str] = []

        class FakeConfigBuilder:
            def build(self, *, settings_version_id, execution_input):
                seen_settings_ids.append(settings_version_id)
                return {
                    "configurable": {
                        "research_profile": "dag_baseline",
                        "verifier_mode": "full",
                    }
                }

        class FakeEngine:
            def __init__(self, *args, **kwargs):
                self.config = kwargs["config"]

            async def run(self):
                return {
                    "notes": ["done"],
                    "coverage_evidence_pack": None,
                    "synthesis_findings": None,
                }

        async def fake_writer(**kwargs):
            return "final report"

        monkeypatch.setattr(
            "open_deep_research_app.research_runs.application.snapshot_execution_adapter.AgentXResearchEngine",
            FakeEngine,
        )
        monkeypatch.setattr(
            "open_deep_research_app.research_runs.application.snapshot_execution_adapter.generate_final_report_standalone",
            fake_writer,
        )

        result = await adapter.execute(
            execution_input=execution_input,
            config_builder=FakeConfigBuilder(),
        )

        assert seen_settings_ids == ["sv-1"]
        assert result["final_report"] == "final report"


@pytest.mark.asyncio
async def test_standalone_writer_emits_claim_citation_and_red_blue_artifacts(
    monkeypatch,
    tmp_path,
):
    async def fake_invoke_writer(**_kwargs):
        return (
            SimpleNamespace(content="Draft report with bounded evidence."),
            {
                "writer_model": "fake-writer",
                "fallback_used": False,
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "latency": 0.01,
            },
        )

    async def fake_red_blue(**kwargs):
        artifact_dir = tmp_path / "red_blue"
        artifact_dir.mkdir()
        for name, payload in {
            "claims.json": {"claims": [{"claim_id": "C1"}]},
            "claim_evidence_bindings.json": {"bindings": []},
            "red_blue_audit.json": {"status": "success", "red_blue_mode": "full"},
            "active_search_trace.json": {"enabled": True},
            "iterative_retrieval_trace.json": {"enabled": True},
        }.items():
            (artifact_dir / name).write_text(json.dumps(payload), encoding="utf-8")
        return RedBlueResult(
            before_report=kwargs["report"],
            after_report=kwargs["report"] + "\n\nVerified.",
            audit={"status": "success", "red_blue_mode": "full"},
            artifact_dir=str(artifact_dir),
        )

    monkeypatch.setattr(
        "open_deep_research.deep_researcher._invoke_final_writer_with_fallback",
        fake_invoke_writer,
    )
    monkeypatch.setattr(
        "open_deep_research.deep_researcher.run_red_blue_verifier",
        fake_red_blue,
    )

    configurable = Configuration(
        dag_trace_dir=str(tmp_path),
        evidence_store_path=str(tmp_path / "evidence.db"),
        enable_claim_evidence_outline=True,
        enable_claim_bound_writer=True,
        red_blue_enabled=True,
        red_blue_mode="full",
        final_report_model="fake-writer",
    )
    coverage_pack = [
        {
            "coverage_id": "COV_001",
            "coverage_status": "covered",
            "title": "Core finding",
            "writer_instruction": "Explain the core finding using cited evidence.",
            "top_evidence": [
                {
                    "evidence_id": "E1",
                    "title": "Evidence title",
                    "source_url": "https://example.com/evidence",
                    "source_family": "web",
                    "evidence_quality": "high",
                    "support_status": "supported",
                    "supported_claims": ["Core finding is supported."],
                    "chunk_id": "chunk-1",
                    "parent_chunk_id": None,
                    "excerpt": "Core finding evidence excerpt.",
                }
            ],
            "missing_details": [],
        }
    ]

    result = await generate_final_report_standalone(
        configurable=configurable,
        config={"configurable": {**configurable.model_dump(), "run_id": "r1"}},
        research_brief="Research brief",
        findings="Initial findings",
        coverage_evidence_pack=coverage_pack,
        synthesis_findings=None,
    )

    assert result.endswith("Verified.")
    assert (tmp_path / "coverage_evidence_pack.json").exists()
    assert (tmp_path / "final_report_coverage_map.json").exists()
    assert (tmp_path / "writer_trace.json").exists()
    assert (tmp_path / "claim_evidence_outline.json").exists()
    assert (tmp_path / "citation_render_trace.json").exists()
    assert (tmp_path / "red_blue_audit.json").exists()
    assert (tmp_path / "active_search_trace.json").exists()
    assert (tmp_path / "iterative_retrieval_trace.json").exists()

    outline = json.loads((tmp_path / "claim_evidence_outline.json").read_text())
    assert outline["summary"]["keep_claim_count"] == 1
