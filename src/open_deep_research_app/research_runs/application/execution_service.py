"""ResearchExecutionService — coordinate full research run execution."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research_app.core.errors import AppError
from open_deep_research_app.deep_research_contracts.application.artifact_contract_service import (
    ArtifactContractService,
)
from open_deep_research_app.deep_research_contracts.application.repair_merge_service import (
    RepairMergeService,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_runs.application.artifact_service import (
    ResearchArtifactService,
)
from open_deep_research_app.research_runs.application.conversation_link_service import (
    ConversationLinkService,
)
from open_deep_research_app.research_runs.application.snapshot_execution_adapter import (
    SnapshotAgentXExecutionAdapter,
)
from open_deep_research_app.research_runs.domain.enums import (
    ResearchRunEventType,
    ResearchRunOutcome,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.domain.errors import (
    RESEARCH_ENGINE_FAILED,
    RESEARCH_RUN_CANCELED,
    RESEARCH_WORKER_INTERRUPTED,
)
from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
    ResearchRunAttempt,
    ResearchRunEvent,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)
from open_deep_research_app.research_runs.infrastructure.retrieval_gateway import (
    SnapshotHybridRetrievalGateway,
)
from open_deep_research_app.research_runs.infrastructure.run_path_resolver import (
    RunPathResolver,
)
from open_deep_research_app.research_runs.infrastructure.settings_config_builder import (
    AgentXRunConfigBuilder,
)
from open_deep_research_app.research_runs.infrastructure.snapshot_loader import (
    SnapshotLoader,
)
from open_deep_research_app.storage.paths import get_workspace_root
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str
from open_deep_research_app.workspace.infrastructure.repositories import (
    ConversationRepository,
    MessageRepository,
    WorkspaceSettingsVersionRepository,
)

logger = logging.getLogger(__name__)

TRANSIENT_ERROR_PATTERNS = (
    "temporarily unavailable",
    "rate limit",
    "timeout",
    "connection reset",
    "connection refused",
    "too many requests",
    "service unavailable",
    "try again",
)


def _is_transient(error: BaseException) -> bool:
    message = str(error).lower()
    return any(pattern in message for pattern in TRANSIENT_ERROR_PATTERNS)


def _read_json_file(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception:
        logger.warning("Failed to read JSON artifact %s", path, exc_info=True)
        return None


class ResearchExecutionService:
    def __init__(
        self,
        *,
        run_repo: ResearchRunRepository,
        attempt_repo: ResearchAttemptRepository,
        event_repo: ResearchEventRepository,
        artifact_repo: ResearchArtifactRepository,
        snapshot_repo: SnapshotRepository | None = None,
        settings_repo: WorkspaceSettingsVersionRepository | None = None,
        conversation_repo: ConversationRepository | None = None,
        message_repo: MessageRepository | None = None,
    ) -> None:
        self._run_repo = run_repo
        self._attempt_repo = attempt_repo
        self._event_repo = event_repo
        self._artifact_repo = artifact_repo
        self._snapshot_repo = snapshot_repo or SnapshotRepository()
        self._settings_repo = settings_repo or WorkspaceSettingsVersionRepository()
        self._conversation_repo = conversation_repo
        self._message_repo = message_repo
        self._path_resolver = RunPathResolver(get_workspace_root())

        self._artifact_service = ResearchArtifactService(
            artifact_repo=self._artifact_repo,
        )
        self._artifact_contract_service = ArtifactContractService(
            getattr(self._run_repo, "_db_path", None)
        )
        self._repair_merge_service = RepairMergeService(
            getattr(self._run_repo, "_db_path", None)
        )

    async def execute_attempt(
        self, *, run_id: str, attempt_id: str
    ) -> None:
        run = self._run_repo.get(run_id)
        if run is None:
            logger.error("Run %s not found, cannot execute attempt %s", run_id, attempt_id)
            return

        if run.status == ResearchRunStatus.cancel_requested:
            self._cancel_attempt(run, attempt_id)
            return

        attempt = self._attempt_repo.get(attempt_id)
        if attempt is None:
            logger.error("Attempt %s not found", attempt_id)
            return

        workspace_id = run.workspace_id

        try:
            logger.info(
                "Starting execution for attempt %s of run %s (workspace %s)",
                attempt_id,
                run_id,
                workspace_id,
            )
            await self._execute_core(
                run_id=run_id,
                attempt_id=attempt_id,
                workspace_id=workspace_id,
                run=run,
                attempt=attempt,
            )
        except asyncio.CancelledError:
            self._handle_cancellation(run, attempt)
        except AppError as exc:
            self._handle_failure(
                run=run,
                attempt=attempt,
                error_code=exc.code,
                error_message=exc.message,
                failure_phase="execution",
                is_transient=False,
            )
        except Exception as exc:
            transient = _is_transient(exc)
            self._handle_failure(
                run=run,
                attempt=attempt,
                error_code=RESEARCH_WORKER_INTERRUPTED,
                error_message=str(exc),
                failure_phase="execution",
                is_transient=transient,
            )
            if not transient:
                raise

    async def _execute_core(
        self,
        *,
        run_id: str,
        attempt_id: str,
        workspace_id: str,
        run: ResearchRun,
        attempt: ResearchRunAttempt,
    ) -> None:
        now = datetime.now(UTC)
        now_iso = now.isoformat()

        artifact_dir = attempt.artifact_dir or str(
            self._path_resolver.artifact_dir(
                workspace_id, run_id, attempt.attempt_number
            )
        )
        trace_dir = attempt.trace_dir or str(
            self._path_resolver.trace_dir(
                workspace_id, run_id, attempt.attempt_number
            )
        )
        evidence_store_path = attempt.evidence_store_path or str(
            self._path_resolver.evidence_store_path(
                workspace_id, run_id, attempt.attempt_number
            )
        )

        Path(artifact_dir).mkdir(parents=True, exist_ok=True)
        Path(trace_dir).mkdir(parents=True, exist_ok=True)

        self._append_event(
            run_id=run_id,
            attempt_id=attempt_id,
            event_type=ResearchRunEventType.attempt_started,
            phase="execution",
            payload={
                "artifact_dir": artifact_dir,
                "trace_dir": trace_dir,
                "evidence_store_path": evidence_store_path,
            },
        )

        snapshot_loader = SnapshotLoader(snapshot_repo=self._snapshot_repo)
        execution_input = snapshot_loader.load_for_execution(
            workspace_id=workspace_id,
            snapshot_id=run.snapshot_id,
            research_run_id=run_id,
            attempt_id=attempt_id,
            evidence_store_path=evidence_store_path,
            trace_dir=trace_dir,
            artifact_dir=artifact_dir,
        )

        EvidenceStore(evidence_store_path)

        self._append_event(
            run_id=run_id,
            attempt_id=attempt_id,
            event_type=ResearchRunEventType.snapshot_validated,
            phase="execution",
        )

        config_builder = AgentXRunConfigBuilder(settings_repo=self._settings_repo)

        workspace_evidence_store_path = str(
            Path(get_workspace_root()) / workspace_id / "evidence.db"
        )
        evidence_store = EvidenceStore(workspace_evidence_store_path)
        _gateway = SnapshotHybridRetrievalGateway(
            workspace_id=workspace_id,
            evidence_store=evidence_store,
            allowed_document_ids=[
                src.document_id
                for src in execution_input.frozen_sources
                if src.document_id
            ],
            allow_external_search=execution_input.allow_external_search,
            frozen_document_ids=execution_input.frozen_document_ids,
            source_mode=getattr(execution_input.source_policy, "retrieval_mode", None),
            source_policy=execution_input.source_policy,
        )

        self._append_event(
            run_id=run_id,
            attempt_id=attempt_id,
            event_type=ResearchRunEventType.settings_loaded,
            phase="execution",
        )

        adapter = SnapshotAgentXExecutionAdapter(
            workspace_root=str(get_workspace_root()),
        )

        started_at = time.perf_counter()
        try:
            result = await adapter.execute(
                execution_input=execution_input,
                config_builder=config_builder,
                event_sink=None,
                cancellation_token=None,
                retrieval_gateway=_gateway,
            )
        except Exception as exc:
            traceback_str = traceback.format_exc()
            logger.error(
                "Engine execution failed for attempt %s: %s",
                attempt_id,
                exc,
            )
            raise AppError(
                code=RESEARCH_ENGINE_FAILED,
                message=f"Research engine execution failed: {exc}",
                status_code=500,
                details={"traceback": traceback_str[:4000]},
            ) from exc

        elapsed = round(time.perf_counter() - started_at, 3)
        engine_result = result.get("engine_result", {})
        final_report = result.get("final_report", "")

        self._append_event(
            run_id=run_id,
            attempt_id=attempt_id,
            event_type=ResearchRunEventType.run_completed,
            phase="execution",
            payload={"elapsed_seconds": elapsed},
        )

        dag_plan = engine_result.get("dag_plan") if isinstance(engine_result, dict) else None
        coverage_trace = engine_result.get("coverage_trace") if isinstance(engine_result, dict) else None
        dag_execution_trace = engine_result.get("dag_execution_trace") if isinstance(engine_result, dict) else None

        if dag_plan:
            self._artifact_service.save_dag_plan(
                run_id=run_id,
                attempt_id=attempt_id,
                dag_plan=dag_plan,
                artifact_dir=artifact_dir,
            )
        if coverage_trace:
            self._artifact_service.save_coverage_trace(
                run_id=run_id,
                attempt_id=attempt_id,
                coverage_trace=coverage_trace,
                artifact_dir=artifact_dir,
            )
        if dag_execution_trace:
            self._artifact_service.save_dag_execution_trace(
                run_id=run_id,
                attempt_id=attempt_id,
                execution_trace=dag_execution_trace,
                artifact_dir=artifact_dir,
            )

        engine_result_artifact = self._artifact_service.save_engine_result(
            run_id=run_id,
            attempt_id=attempt_id,
            engine_result=engine_result,
            artifact_dir=artifact_dir,
        )

        final_report_artifact = self._artifact_service.save_final_report(
            run_id=run_id,
            attempt_id=attempt_id,
            report_text=final_report,
            artifact_dir=artifact_dir,
        )

        canonical_effective_config = _read_json_file(
            Path(trace_dir) / "canonical_effective_config.json"
        )
        resolved_model_matrix = _read_json_file(
            Path(trace_dir) / "resolved_model_matrix.json"
        )
        artifact_manifest = {
            "schema_version": "artifact_manifest_v1",
            "run_id": run_id,
            "attempt_id": attempt_id,
            "artifact_dir": artifact_dir,
            "trace_dir": trace_dir,
            "artifacts": [
                {
                    "name": artifact_path.name,
                    "path": str(artifact_path),
                    "status": "present",
                    "bytes": artifact_path.stat().st_size,
                }
                for artifact_path in sorted(Path(artifact_dir).glob("*"))
                if artifact_path.is_file()
            ],
            "trace_artifacts": [
                {
                    "name": trace_path.name,
                    "path": str(trace_path),
                    "status": "present",
                    "bytes": trace_path.stat().st_size,
                }
                for trace_path in sorted(Path(trace_dir).glob("*"))
                if trace_path.is_file()
            ],
        }
        artifact_manifest_path = Path(artifact_dir) / "artifact_manifest.json"
        artifact_manifest_path.write_text(
            json.dumps(artifact_manifest, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

        manifest = {
            "run_id": run_id,
            "attempt_id": attempt_id,
            "workspace_id": workspace_id,
            "snapshot_id": run.snapshot_id,
            "canonical_effective_config": canonical_effective_config,
            "resolved_model_matrix": (
                resolved_model_matrix.get("resolved_model_matrix")
                if resolved_model_matrix
                else None
            ),
            "artifact_manifest_path": str(artifact_manifest_path),
            "engine_elapsed_seconds": elapsed,
            "artifact_ids": [
                engine_result_artifact.artifact_id,
                final_report_artifact.artifact_id,
            ],
            "completed_at": now_iso,
        }
        self._artifact_service.save_run_manifest(
            run_id=run_id,
            attempt_id=attempt_id,
            manifest=manifest,
            artifact_dir=artifact_dir,
        )

        self._attempt_repo.mark_completed(
            attempt_id=attempt_id,
            metrics_json=json.dumps(
                {"elapsed_seconds": elapsed}, ensure_ascii=False, sort_keys=True
            ),
        )

        updated_run = self._run_repo.get(run_id)
        if updated_run is None:
            logger.error("Run %s vanished during execution", run_id)
            return

        if updated_run.conversation_id and updated_run.trigger_message_id and self._conversation_repo and self._message_repo:
            try:
                link_service = ConversationLinkService(
                    conversation_repo=self._conversation_repo,
                    message_repo=self._message_repo,
                    run_repo=self._run_repo,
                )
                link_service.link_result(
                    run=updated_run,
                    conversation_id=updated_run.conversation_id,
                    trigger_message_id=updated_run.trigger_message_id,
                    result_artifact_id=final_report_artifact.artifact_id,
                    workspace_id=workspace_id,
                )
            except AppError as exc:
                logger.warning(
                    "Conversation link failed for run %s: %s",
                    run_id,
                    exc.message,
                )
        else:
            self._run_repo.update_after_completion(
                research_run_id=run_id,
                outcome=ResearchRunOutcome.complete.value,
                completed_at=now_iso,
                final_report_artifact_id=final_report_artifact.artifact_id,
            )

        self._attempt_repo.update_fields(
            attempt_id=attempt_id,
            fields={
                "artifact_dir": artifact_dir,
                "trace_dir": trace_dir,
                "evidence_store_path": evidence_store_path,
            },
        )

        try:
            contract = self._artifact_contract_service.build_for_run(
                workspace_id=workspace_id,
                research_run_id=run_id,
                attempt_id=attempt_id,
                trace_dir=trace_dir,
                artifact_dir=artifact_dir,
            )
            self._append_event(
                run_id=run_id,
                attempt_id=attempt_id,
                event_type=ResearchRunEventType.run_completed,
                phase="contract",
                payload={
                    "artifact_contract_id": contract.artifact_contract_id,
                    "status": contract.status.value,
                    "warnings": contract.warnings,
                    "failures": contract.failures,
                },
            )
        except Exception:
            logger.warning(
                "Failed to build artifact contract for run %s", run_id, exc_info=True
            )

        try:
            repair_summary = self._repair_merge_service.rebuild_for_child_run(
                workspace_id=workspace_id,
                child_run_id=run_id,
            )
            if repair_summary is not None:
                self._append_event(
                    run_id=run_id,
                    attempt_id=attempt_id,
                    event_type=ResearchRunEventType.run_completed,
                    phase="repair_merge",
                    payload={
                        "repair_summary_id": repair_summary.repair_summary_id,
                        "parent_run_id": repair_summary.parent_run_id,
                        "relation_type": repair_summary.relation_type,
                        "report_staleness_status": (
                            repair_summary.report_staleness_status
                        ),
                        "verifier_rerun_recommended": (
                            repair_summary.verifier_rerun_recommended
                        ),
                    },
                )
        except Exception:
            logger.warning(
                "Failed to rebuild repair summary for child run %s",
                run_id,
                exc_info=True,
            )

        logger.info(
            "Execution completed for attempt %s of run %s in %.3fs",
            attempt_id,
            run_id,
            elapsed,
        )

    def _handle_cancellation(
        self,
        run: ResearchRun,
        attempt: ResearchRunAttempt,
    ) -> None:
        self._attempt_repo.mark_interrupted(
            attempt.attempt_id,
            error_code=RESEARCH_RUN_CANCELED,
            error_message="Research run was canceled.",
        )
        self._run_repo.transition_status(
            research_run_id=run.research_run_id,
            from_status=run.status,
            to_status=ResearchRunStatus.canceled,
        )
        logger.info("Run %s canceled", run.research_run_id)

    def _handle_failure(
        self,
        *,
        run: ResearchRun,
        attempt: ResearchRunAttempt,
        error_code: str,
        error_message: str,
        failure_phase: str,
        is_transient: bool,
    ) -> None:
        now_iso = datetime.now(UTC).isoformat()

        self._attempt_repo.mark_failed(
            attempt.attempt_id,
            error_code=error_code,
            error_message=error_message,
            failure_phase=failure_phase,
        )

        if is_transient:
            logger.warning(
                "Transient failure for attempt %s: %s (will be retried)",
                attempt.attempt_id,
                error_message,
            )
        else:
            self._run_repo.transition_status(
                research_run_id=run.research_run_id,
                from_status=run.status,
                to_status=ResearchRunStatus.failed,
            )
            logger.error(
                "Run %s failed permanently: %s",
                run.research_run_id,
                error_message,
            )

        if attempt.artifact_dir:
            try:
                artifact_dir = Path(attempt.artifact_dir)
                diagnostic_path = artifact_dir / "failure_diagnostic.json"
                diagnostic = {
                    "error_code": error_code,
                    "error_message": error_message,
                    "failure_phase": failure_phase,
                    "attempt_id": attempt.attempt_id,
                    "run_id": run.research_run_id,
                    "failed_at": now_iso,
                }
                artifact_dir.mkdir(parents=True, exist_ok=True)
                diagnostic_path.write_text(
                    json.dumps(diagnostic, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass

    def _cancel_attempt(
        self,
        run: ResearchRun,
        attempt_id: str,
    ) -> None:
        self._attempt_repo.mark_interrupted(
            attempt_id,
            error_code=RESEARCH_RUN_CANCELED,
            error_message="Run was canceled before execution started.",
        )
        self._run_repo.transition_status(
            research_run_id=run.research_run_id,
            from_status=ResearchRunStatus.cancel_requested,
            to_status=ResearchRunStatus.canceled,
        )
        logger.info("Canceled run %s before attempt %s started", run.research_run_id, attempt_id)

    def _append_event(
        self,
        *,
        run_id: str,
        attempt_id: str,
        event_type: ResearchRunEventType,
        phase: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(UTC)
        event = ResearchRunEvent(
            event_id=uuid7_str(),
            research_run_id=run_id,
            attempt_id=attempt_id,
            sequence_number=0,
            event_type=event_type,
            phase=phase,
            payload_json=json.dumps(payload, ensure_ascii=False, sort_keys=True) if payload else None,
            created_at=now,
        )
        self._event_repo.append(event)
