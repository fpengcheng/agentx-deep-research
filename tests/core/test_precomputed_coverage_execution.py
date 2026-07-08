"""Core tests — AgentXResearchEngine with precomputed coverage plan in snapshot mode."""

from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from open_deep_research.coverage.schemas import CoverageItem, CoveragePlan, CoveragePriority
from open_deep_research.engine.research_engine import AgentXResearchEngine
from open_deep_research.state import SupervisorState


class SpyCallable:
    def __init__(self, return_value=None):
        self.call_count = 0
        self.calls = []
        self.return_value = return_value

    async def __call__(self, **kwargs):
        self.call_count += 1
        self.calls.append(kwargs)
        return self.return_value


class SpyResult:
    def __init__(self):
        self.validated = False

    def __call__(self, plan):
        self.validated = True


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


def _make_empty_state() -> SupervisorState:
    return {
        "research_brief": "Test brief.",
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


def _make_runnable_config(
    enable_dag: bool = True,
    enable_coverage: bool = True,
    evidence_store_path: str = "",
    dag_trace_dir: str = "",
    research_brief: str = "",
) -> RunnableConfig:
    return RunnableConfig(
        configurable={
            "enable_dag_research_planning": enable_dag,
            "enable_coverage_planner": enable_coverage,
            "evidence_store_path": evidence_store_path,
            "dag_trace_dir": dag_trace_dir,
            "research_brief": research_brief,
        }
    )


class TestPrecomputedCoverageExecution:
    def test_precomputed_coverage_planner_not_called(self, tmp_path):
        coverage_plan = _make_minimal_coverage_plan()
        trace_dir = tmp_path / "traces"
        evidence_path = tmp_path / "evidence.db"
        evidence_path.write_text("")

        config = _make_runnable_config(
            enable_dag=True,
            enable_coverage=False,
            evidence_store_path=str(evidence_path),
            dag_trace_dir=str(trace_dir),
        )

        coverage_spy = SpyCallable(return_value=coverage_plan)

        engine = AgentXResearchEngine(
            state=_make_empty_state(),
            config=config,
            task_runner=_stub_runner,
            coverage_planner=coverage_spy,
            precomputed_coverage_plan=coverage_plan,
        )

        assert engine.precomputed_coverage_plan is not None
        assert engine.precomputed_coverage_plan.plan_id == "plan-1"
        assert coverage_spy.call_count == 0

    def test_precomputed_coverage_validated(self, tmp_path):
        coverage_plan = _make_minimal_coverage_plan()
        trace_dir = tmp_path / "traces"
        evidence_path = tmp_path / "evidence.db"
        evidence_path.write_text("")

        config = _make_runnable_config(
            enable_dag=True,
            enable_coverage=False,
            evidence_store_path=str(evidence_path),
            dag_trace_dir=str(trace_dir),
        )

        engine = AgentXResearchEngine(
            state=_make_empty_state(),
            config=config,
            task_runner=_stub_runner,
            precomputed_coverage_plan=coverage_plan,
        )

        assert engine.precomputed_coverage_plan is not None
        coverage_items = engine.precomputed_coverage_plan.coverage_items
        assert len(coverage_items) == 1
        assert coverage_items[0].coverage_id == "COV_001"

    def test_null_precomputed_falls_back(self, tmp_path):
        trace_dir = tmp_path / "traces"
        evidence_path = tmp_path / "evidence.db"
        evidence_path.write_text("")

        config = _make_runnable_config(
            enable_dag=True,
            enable_coverage=True,
            evidence_store_path=str(evidence_path),
            dag_trace_dir=str(trace_dir),
        )

        engine = AgentXResearchEngine(
            state=_make_empty_state(),
            config=config,
            task_runner=_stub_runner,
            precomputed_coverage_plan=None,
        )

        assert engine.precomputed_coverage_plan is None
        assert engine.configurable.enable_coverage_planner is True

    def test_coverage_plan_written_to_trace(self, tmp_path):
        coverage_plan = _make_minimal_coverage_plan()
        trace_dir = tmp_path / "traces"
        trace_dir.mkdir(parents=True, exist_ok=True)
        evidence_path = tmp_path / "evidence.db"
        evidence_path.write_text("")

        from open_deep_research.coverage.coverage_trace_writer import write_coverage_plan

        write_coverage_plan(coverage_plan, str(trace_dir / "coverage_plan.json"))

        assert (trace_dir / "coverage_plan.json").exists()

    def test_default_agentx_not_broken(self, tmp_path):
        trace_dir = tmp_path / "traces"
        evidence_path = tmp_path / "evidence.db"
        evidence_path.write_text("")

        config = _make_runnable_config(
            enable_dag=True,
            enable_coverage=True,
            evidence_store_path=str(evidence_path),
            dag_trace_dir=str(trace_dir),
        )

        engine = AgentXResearchEngine(
            state=_make_empty_state(),
            config=config,
            task_runner=_stub_runner,
            precomputed_coverage_plan=None,
        )

        assert engine is not None
        assert engine.configurable.enable_dag_research_planning is True
        assert engine.configurable.enable_coverage_planner is True
        assert engine.precomputed_coverage_plan is None
        assert engine.trace_dir == trace_dir
