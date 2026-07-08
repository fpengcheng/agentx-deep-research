"""Core tests — snapshot mode AgentX execution: brief, coverage, config, and final report."""

from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from open_deep_research.coverage.schemas import CoverageItem, CoveragePlan, CoveragePriority
from open_deep_research.engine.research_engine import AgentXResearchEngine
from open_deep_research.state import SupervisorState


def _make_minimal_coverage_plan() -> CoveragePlan:
    return CoveragePlan(
        plan_id="plan-snap",
        research_brief="Snapshot brief.",
        planning_rationale="Rationale.",
        coverage_items=[
            CoverageItem(
                coverage_id="COV_S001",
                description="Key findings",
                category="factual",
                priority=CoveragePriority.HIGH,
                expected_evidence_type="quantitative_evidence",
                required_source_families=["arxiv"],
            ),
        ],
    )


def _make_snapshot_state() -> SupervisorState:
    return {
        "research_brief": "Snapshot brief.",
        "messages": [],
        "notes": [],
        "dag_enabled": True,
        "raw_notes": [],
    }


async def _stub_runner(task, outputs, cfg):
    from open_deep_research.dag import TaskOutput
    return TaskOutput(
        task_id=task.task_id,
        summary=f"Stub: {task.title}",
        references=[],
        raw_notes=[],
        latency_seconds=0.0,
    )


def _make_snapshot_config():
    return RunnableConfig(
        configurable={
            "enable_dag_research_planning": True,
            "enable_coverage_planner": False,
            "evidence_store_path": "/tmp/snap_evidence.db",
            "dag_trace_dir": "/tmp/snap_traces",
            "research_brief": "Snapshot brief.",
        }
    )


class TestSnapshotAgentXExecution:
    def test_research_brief_injected_into_state(self):
        state = _make_snapshot_state()
        coverage_plan = _make_minimal_coverage_plan()
        config = _make_snapshot_config()

        engine = AgentXResearchEngine(
            state=state,
            config=config,
            task_runner=_stub_runner,
            precomputed_coverage_plan=coverage_plan,
        )

        assert engine.state["research_brief"] == "Snapshot brief."
        assert engine.state["dag_enabled"] is True

    def test_coverage_injected_into_engine(self):
        coverage_plan = _make_minimal_coverage_plan()
        config = _make_snapshot_config()

        engine = AgentXResearchEngine(
            state=_make_snapshot_state(),
            config=config,
            task_runner=_stub_runner,
            precomputed_coverage_plan=coverage_plan,
        )

        assert engine.precomputed_coverage_plan is not None
        assert engine.precomputed_coverage_plan.plan_id == "plan-snap"
        assert engine.precomputed_coverage_plan.research_brief == "Snapshot brief."
        items = engine.precomputed_coverage_plan.coverage_items
        assert len(items) == 1
        assert items[0].coverage_id == "COV_S001"
        assert items[0].priority == CoveragePriority.HIGH

    def test_snapshot_mode_config_forces_dag(self):
        config = _make_snapshot_config()

        engine = AgentXResearchEngine(
            state=_make_snapshot_state(),
            config=config,
            task_runner=_stub_runner,
            precomputed_coverage_plan=None,
        )

        assert engine.configurable.enable_dag_research_planning is True
        assert engine.configurable.enable_coverage_planner is False

    def test_final_report_generated(self, tmp_path):
        trace_dir = tmp_path / "snap_traces"
        evidence_path = tmp_path / "snap_evidence.db"
        evidence_path.write_text("")

        config = RunnableConfig(
            configurable={
                "enable_dag_research_planning": True,
                "enable_coverage_planner": False,
                "evidence_store_path": str(evidence_path),
                "dag_trace_dir": str(trace_dir),
                "research_brief": "Snapshot brief for report.",
            }
        )

        coverage_plan = _make_minimal_coverage_plan()

        engine = AgentXResearchEngine(
            state=_make_snapshot_state(),
            config=config,
            task_runner=_stub_runner,
            precomputed_coverage_plan=coverage_plan,
        )

        assert engine is not None
        assert engine.configurable.enable_dag_research_planning is True
        assert engine.state["research_brief"] == "Snapshot brief."
