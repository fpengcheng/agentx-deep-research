"""Resolve storage paths for research run artifacts."""

from __future__ import annotations

from pathlib import Path


class RunPathResolver:
    def __init__(self, workspace_root: Path):
        self.workspace_root = workspace_root

    def attempt_dir(
        self, workspace_id: str, run_id: str, attempt_number: int
    ) -> Path:
        return (
            self.workspace_root
            / workspace_id
            / "runs"
            / run_id
            / f"attempt-{attempt_number}"
        )

    def evidence_store_path(
        self, workspace_id: str, run_id: str, attempt_number: int
    ) -> str:
        return str(self.attempt_dir(workspace_id, run_id, attempt_number) / "evidence.db")

    def trace_dir(
        self, workspace_id: str, run_id: str, attempt_number: int
    ) -> str:
        return str(self.attempt_dir(workspace_id, run_id, attempt_number) / "traces")

    def artifact_dir(
        self, workspace_id: str, run_id: str, attempt_number: int
    ) -> str:
        return str(self.attempt_dir(workspace_id, run_id, attempt_number) / "artifacts")
