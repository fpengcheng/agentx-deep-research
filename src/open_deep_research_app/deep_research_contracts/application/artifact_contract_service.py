"""Build and persist AgentX artifact contracts."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research.verified_profile_contract import (
    infer_verified_requirement_level,
    required_app_contract_artifacts,
    requires_verified_level,
)
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.deep_research_contracts.domain.enums import (
    ArtifactContractStatus,
    ArtifactRequirementStatus,
)
from open_deep_research_app.deep_research_contracts.domain.models import (
    ResearchArtifactContract,
)
from open_deep_research_app.deep_research_contracts.infrastructure.artifact_reader import (
    list_file_names,
    read_first_json,
)
from open_deep_research_app.deep_research_contracts.infrastructure.repositories import (
    ResearchArtifactContractRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

RUN_ARTIFACT_REQUIRED = ("final_report", "engine_result")


def _json_load(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        loaded = json.loads(value)
        return loaded if isinstance(loaded, dict) else {}
    except json.JSONDecodeError:
        return {}


def _config_value(config: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in config and config[key] is not None:
            return config[key]
    return None


def _infer_depth(*, depth: str, rag_profile: str) -> str:
    if depth and depth != "unknown":
        return depth
    profile = rag_profile.lower()
    if profile == "dag_fulltext_claim_bound_verified":
        return "verified_full"
    if "verified_standard" in profile:
        return "verified_standard"
    if "verified_lite" in profile:
        return "verified_lite"
    if profile.startswith("dag_") or "deep" in profile:
        return "deep"
    return depth or "unknown"


class ArtifactContractService:
    def __init__(self, db_path=None) -> None:
        self._db_path = db_path
        self._repo = ResearchArtifactContractRepository(db_path)

    def build_for_run(
        self,
        *,
        workspace_id: str,
        research_run_id: str,
        attempt_id: str | None,
        trace_dir: str | Path | None,
        artifact_dir: str | Path | None,
        report_version_id: str | None = None,
    ) -> ResearchArtifactContract:
        file_names = list_file_names(trace_dir, artifact_dir)
        run_artifact_types = self._run_artifact_types(research_run_id, attempt_id)
        report_artifact_types = (
            self._report_artifact_types(report_version_id)
            if report_version_id
            else set()
        )
        canonical_config = self._canonical_config(
            trace_dir=trace_dir,
            artifact_dir=artifact_dir,
        )
        rag_profile = str(
            _config_value(canonical_config, "rag_profile")
            or _config_value(canonical_config, "resolved_rag_profile")
            or "unknown"
        )
        depth = _infer_depth(
            depth=str(_config_value(canonical_config, "depth") or "unknown"),
            rag_profile=rag_profile,
        )
        red_blue_mode = str(
            _config_value(canonical_config, "red_blue_mode")
            or _config_value(canonical_config, "verifier_mode")
            or "off"
        )
        verified_requirement_level = infer_verified_requirement_level(
            depth=depth,
            rag_profile=rag_profile,
            red_blue_mode=red_blue_mode,
            red_blue_enabled=_config_value(canonical_config, "red_blue_enabled"),
            active_search_enabled=_config_value(
                canonical_config, "red_blue_enable_active_search"
            ),
            iterative_retrieval_enabled=_config_value(
                canonical_config, "red_blue_enable_iterative_retrieval"
            ),
        )

        required = required_app_contract_artifacts(verified_requirement_level)

        artifact_results: dict[str, dict[str, Any]] = {}
        warnings: list[str] = []
        failures: list[str] = []
        required_results = []

        for artifact_name in required:
            present = artifact_name in file_names
            status = (
                ArtifactRequirementStatus.present
                if present
                else ArtifactRequirementStatus.missing
            )
            result = {
                "name": artifact_name,
                "status": status.value,
                "source": "file",
            }
            required_results.append(result)
            artifact_results[artifact_name] = result
            if not present:
                warnings.append(f"missing:{artifact_name}")

        for artifact_type in RUN_ARTIFACT_REQUIRED:
            present = artifact_type in run_artifact_types or artifact_type in report_artifact_types
            result = {
                "name": artifact_type,
                "status": (
                    ArtifactRequirementStatus.present.value
                    if present
                    else ArtifactRequirementStatus.missing.value
                ),
                "source": "app_db",
            }
            required_results.append(result)
            artifact_results[artifact_type] = result
            if not present:
                warnings.append(f"missing:{artifact_type}")

        status = ArtifactContractStatus.pass_
        if warnings:
            status = ArtifactContractStatus.warning
        if self._strict_missing_failure(verified_requirement_level, warnings):
            status = ArtifactContractStatus.fail
            failures = list(warnings)

        now = datetime.now(UTC)
        contract = ResearchArtifactContract(
            artifact_contract_id=uuid7_str(),
            workspace_id=workspace_id,
            research_run_id=research_run_id,
            attempt_id=attempt_id,
            report_version_id=report_version_id,
            depth=depth,
            rag_profile=rag_profile,
            red_blue_mode=red_blue_mode,
            contract_version="1.0",
            status=status,
            required_artifacts=required_results,
            optional_artifacts=[],
            artifact_results=artifact_results,
            warnings=warnings,
            failures=failures,
            created_at=now,
            updated_at=now,
        )
        return self._repo.upsert(contract)

    def build_latest_for_run(
        self, *, workspace_id: str, research_run_id: str
    ) -> ResearchArtifactContract | None:
        attempt = self._latest_attempt(research_run_id)
        if not attempt:
            return None
        return self.build_for_run(
            workspace_id=workspace_id,
            research_run_id=research_run_id,
            attempt_id=attempt.get("attempt_id"),
            trace_dir=attempt.get("trace_dir"),
            artifact_dir=attempt.get("artifact_dir"),
        )

    def _canonical_config(
        self,
        *,
        trace_dir: str | Path | None,
        artifact_dir: str | Path | None,
    ) -> dict[str, Any]:
        direct = read_first_json(
            filename="canonical_effective_config.json",
            trace_dir=trace_dir,
            artifact_dir=artifact_dir,
        )
        if direct:
            return direct
        manifest = read_first_json(
            filename="run_manifest.json",
            trace_dir=trace_dir,
            artifact_dir=artifact_dir,
        ) or {}
        embedded = manifest.get("canonical_effective_config")
        if isinstance(embedded, dict):
            return embedded
        snapshot = manifest.get("config_snapshot")
        return snapshot if isinstance(snapshot, dict) else {}

    def _run_artifact_types(
        self, research_run_id: str, attempt_id: str | None
    ) -> set[str]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT artifact_type FROM research_run_artifacts
                   WHERE research_run_id = ?
                     AND COALESCE(attempt_id, '') = COALESCE(?, '')""",
                (research_run_id, attempt_id),
            ).fetchall()
        return {str(row[0]) for row in rows}

    def _report_artifact_types(self, report_version_id: str | None) -> set[str]:
        if not report_version_id:
            return set()
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT artifact_type FROM report_version_artifacts
                   WHERE report_version_id = ?""",
                (report_version_id,),
            ).fetchall()
        return {str(row[0]) for row in rows}

    def _latest_attempt(self, research_run_id: str) -> dict[str, Any] | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_attempts
                   WHERE research_run_id = ?
                   ORDER BY attempt_number DESC LIMIT 1""",
                (research_run_id,),
            ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _strict_missing_failure(
        verified_requirement_level: str, warnings: list[str]
    ) -> bool:
        if not warnings:
            return False
        return requires_verified_level(verified_requirement_level, "full")
