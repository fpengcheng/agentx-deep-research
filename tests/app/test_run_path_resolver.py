"""Phase 5 run path resolver tests."""

from __future__ import annotations

from pathlib import Path

from open_deep_research_app.research_runs.infrastructure.run_path_resolver import (
    RunPathResolver,
)


class TestRunPathResolver:
    def test_attempt_dir_generates_correct_path(self):
        resolver = RunPathResolver(Path("/data/workspaces"))
        result = resolver.attempt_dir("ws-1", "run-1", 2)
        assert result == Path("/data/workspaces/ws-1/runs/run-1/attempt-2")

    def test_evidence_store_ends_with_evidence_db(self):
        resolver = RunPathResolver(Path("/data/workspaces"))
        result = resolver.evidence_store_path("ws-2", "run-x", 1)
        assert result.endswith("/evidence.db")
        assert "/ws-2/runs/run-x/attempt-1/evidence.db" in result

    def test_different_runs_different_paths(self):
        resolver = RunPathResolver(Path("/data/workspaces"))
        path_a = resolver.attempt_dir("ws-1", "run-a", 1)
        path_b = resolver.attempt_dir("ws-1", "run-b", 1)
        assert path_a != path_b

    def test_retry_uses_new_attempt_dir(self):
        resolver = RunPathResolver(Path("/data/workspaces"))
        first = resolver.attempt_dir("ws-1", "run-1", 1)
        second = resolver.attempt_dir("ws-1", "run-1", 2)
        assert first != second
        assert str(first).endswith("/attempt-1")
        assert str(second).endswith("/attempt-2")
