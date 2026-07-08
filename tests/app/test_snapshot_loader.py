"""Phase 5 snapshot loader tests — load and validate snapshots for execution."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from open_deep_research.coverage.schemas import CoverageItem, CoveragePlan, CoveragePriority
from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_control.domain.canonical import canonical_json
from open_deep_research_app.research_control.domain.models import (
    ResearchInputSnapshot,
    SourceScopeItem,
    SourceScopeSnapshot,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_runs.infrastructure.snapshot_loader import (
    SnapshotLoader,
)


def _utc_now():
    return datetime.now(UTC)


def _make_full_snapshot(db_path: Path, snapshot_repo: SnapshotRepository, **overrides) -> str:
    """Create a valid snapshot with matching checksum and return the snapshot_id."""
    coverage_plan = CoveragePlan(
        plan_id="cp-1",
        research_brief="Test brief.",
        planning_rationale="Rationale.",
        coverage_items=[
            CoverageItem(
                coverage_id="COV_001",
                description="Background",
                category="background",
                priority=CoveragePriority.HIGH,
                expected_evidence_type="factual_summary",
                required_source_families=["web"],
            ),
        ],
    )
    coverage_id_map = {"COV_001": "COV_001"}
    coverage_override = coverage_plan.model_dump(mode="json")
    coverage_override["coverage_id_map"] = coverage_id_map
    dependency_order = ["COV_001"]

    source_scope = SourceScopeSnapshot(
        mode="all_ready",
        sources=[
            SourceScopeItem(
                workspace_source_id="src-1",
                document_id="doc-1",
                source_type="pdf",
                source_title="Report 1",
            )
        ],
    ) if overrides.get("include_sources", True) else SourceScopeSnapshot(mode="all_ready", sources=[])

    checksum_payload = {
        "schema_version": overrides.get("schema_version", "1.0"),
        "compiler_version": overrides.get("compiler_version", "phase4-compiler-v1"),
        "workspace_id": "w1",
        "plan_version_id": "pv-1",
        "plan_content_hash": "abc",
        "coverage_version_id": "cv-1",
        "coverage_content_hash": "def",
        "settings_version_id": "sv-1",
        "source_scope": source_scope.model_dump(mode="json"),
        "research_brief_override": "Test brief.",
        "coverage_plan_override": coverage_override,
        "coverage_dependency_order": dependency_order,
        "coverage_id_map": coverage_id_map,
    }
    checksum = hashlib.sha256(canonical_json(checksum_payload).encode("utf-8")).hexdigest()

    snapshot = ResearchInputSnapshot(
        snapshot_id=overrides.get("snapshot_id", "snap-1"),
        schema_version=overrides.get("schema_version", "1.0"),
        compiler_version=overrides.get("compiler_version", "phase4-compiler-v1"),
        workspace_id="w1",
        research_plan_id="rp-1",
        plan_version_id="pv-1",
        plan_content_hash="abc",
        coverage_plan_id="cp-1",
        coverage_version_id="cv-1",
        coverage_content_hash="def",
        settings_version_id="sv-1",
        source_scope=source_scope,
        research_brief_override="Test brief.",
        coverage_plan_override=coverage_override,
        coverage_dependency_order=dependency_order,
        compile_diagnostics=[],
        checksum=checksum,
        created_at=_utc_now(),
    )
    snapshot_repo.create(snapshot)
    return overrides.get("snapshot_id", "snap-1")


def _setup_db(tmp_path: Path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Test WS', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) "
            "VALUES ('rp-1', 'w1', 'Plan', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plan_versions "
            "(plan_version_id, research_plan_id, workspace_id, version_number, status, "
            "content_json, content_hash, generation_method, created_at, updated_at) "
            "VALUES ('pv-1', 'rp-1', 'w1', 1, 'confirmed', "
            "'{\"title\":\"P\",\"research_question\":\"Q?\",\"objective\":\"O\","
            "\"scope\":{\"depth\":\"standard\"},\"key_questions\":[{\"key\":\"k1\","
            "\"question\":\"Q1?\",\"priority\":\"required\"}],"
            "\"constraints\":{},\"source_policy\":{},\"output_requirements\":{},"
            "\"assumptions\":[],\"clarifications\":[]}', "
            "'abc', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
            "VALUES ('cp-1', 'w1', 'rp-1', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plan_versions "
            "(coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, "
            "plan_version_id, version_number, status, content_hash, generation_method, "
            "created_at, updated_at) "
            "VALUES ('cv-1', 'cp-1', 'w1', 'rp-1', 'pv-1', 1, 'confirmed', "
            "'def', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()

    snapshot_repo = SnapshotRepository(db_path)
    return db_path, snapshot_repo


class TestSnapshotLoaderValid:
    def test_load_valid_snapshot(self, tmp_path):
        db_path, snapshot_repo = _setup_db(tmp_path)
        _make_full_snapshot(db_path, snapshot_repo)
        loader = SnapshotLoader(snapshot_repo=snapshot_repo)

        result = loader.load_for_execution(
            workspace_id="w1",
            snapshot_id="snap-1",
            research_run_id="r1",
            attempt_id="a1",
            evidence_store_path="/tmp/evidence.db",
            trace_dir="/tmp/traces",
            artifact_dir="/tmp/artifacts",
        )

        assert result.research_run_id == "r1"
        assert result.attempt_id == "a1"
        assert result.workspace_id == "w1"
        assert result.snapshot_id == "snap-1"
        assert result.settings_version_id == "sv-1"
        assert result.research_brief == "Test brief."
        assert len(result.coverage_plan["coverage_items"]) == 1
        assert result.coverage_plan["coverage_items"][0]["coverage_id"] == "COV_001"
        assert result.evidence_store_path == "/tmp/evidence.db"
        assert result.trace_dir == "/tmp/traces"
        assert result.artifact_dir == "/tmp/artifacts"

    def test_loads_frozen_sources(self, tmp_path):
        db_path, snapshot_repo = _setup_db(tmp_path)
        _make_full_snapshot(db_path, snapshot_repo, include_sources=True)
        loader = SnapshotLoader(snapshot_repo=snapshot_repo)

        result = loader.load_for_execution(
            workspace_id="w1",
            snapshot_id="snap-1",
            research_run_id="r1",
            attempt_id="a1",
        )

        assert len(result.frozen_sources) == 1
        assert result.frozen_sources[0].workspace_source_id == "src-1"
        assert result.frozen_sources[0].document_id == "doc-1"
        assert result.frozen_sources[0].source_type == "pdf"

    def test_loads_coverage_id_map(self, tmp_path):
        db_path, snapshot_repo = _setup_db(tmp_path)
        _make_full_snapshot(db_path, snapshot_repo)
        loader = SnapshotLoader(snapshot_repo=snapshot_repo)

        result = loader.load_for_execution(
            workspace_id="w1",
            snapshot_id="snap-1",
            research_run_id="r1",
            attempt_id="a1",
        )

        assert result.coverage_id_map == {"COV_001": "COV_001"}


class TestSnapshotLoaderRejects:
    def test_rejects_wrong_schema_version(self, tmp_path):
        db_path, snapshot_repo = _setup_db(tmp_path)
        snapshot_id = _make_full_snapshot(db_path, snapshot_repo, schema_version="1.0", snapshot_id="snap-v1")
        loader = SnapshotLoader(snapshot_repo=snapshot_repo)

        with get_connection(db_path) as conn:
            conn.execute(
                "UPDATE research_input_snapshots SET schema_version = '2.0' WHERE snapshot_id = ?",
                (snapshot_id,),
            )
            conn.commit()

        with pytest.raises(
            Exception,
            match=r"schema_version|1\.0|2\.0",
        ):
            loader.load_for_execution(
                workspace_id="w1",
                snapshot_id=snapshot_id,
                research_run_id="r1",
                attempt_id="a1",
            )

    def test_rejects_checksum_mismatch(self, tmp_path):
        db_path, snapshot_repo = _setup_db(tmp_path)
        _make_full_snapshot(db_path, snapshot_repo)
        with get_connection(db_path) as conn:
            conn.execute(
                "UPDATE research_input_snapshots SET checksum = 'tampered' WHERE snapshot_id = 'snap-1'"
            )
            conn.commit()

        loader = SnapshotLoader(snapshot_repo=snapshot_repo)
        with pytest.raises(AppError, match="checksum"):
            loader.load_for_execution(
                workspace_id="w1",
                snapshot_id="snap-1",
                research_run_id="r1",
                attempt_id="a1",
            )

    def test_rejects_cross_workspace_snapshot(self, tmp_path):
        db_path, snapshot_repo = _setup_db(tmp_path)
        _make_full_snapshot(db_path, snapshot_repo, snapshot_id="snap-w1only")
        loader = SnapshotLoader(snapshot_repo=snapshot_repo)

        with pytest.raises(AppError, match="not found"):
            loader.load_for_execution(
                workspace_id="w2",
                snapshot_id="snap-w1only",
                research_run_id="r1",
                attempt_id="a1",
            )
