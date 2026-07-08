"""Research run application service."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.core.request_context import request_log_extra
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_runs.domain.enums import (
    ResearchAttemptStatus,
    ResearchRunEventType,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.domain.errors import (
    RESEARCH_RUN_ALREADY_COMPLETED,
    RESEARCH_RUN_NOT_CANCELABLE,
    RESEARCH_RUN_NOT_FOUND,
    RESEARCH_RUN_NOT_RETRYABLE,
    RESEARCH_SNAPSHOT_NOT_FOUND,
)
from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
    ResearchRunArtifact,
    ResearchRunAttempt,
    ResearchRunEvent,
)
from open_deep_research_app.research_runs.domain.transitions import (
    is_cancelable,
    is_retryable,
    is_terminal_run,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)
from open_deep_research_app.research_runs.infrastructure.run_path_resolver import (
    RunPathResolver,
)
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


class ResearchRunService:
    def __init__(
        self,
        run_repo: ResearchRunRepository,
        attempt_repo: ResearchAttemptRepository,
        event_repo: ResearchEventRepository,
        artifact_repo: ResearchArtifactRepository,
        snapshot_repo: SnapshotRepository,
        path_resolver: RunPathResolver,
        access_guard: WorkspaceAccessGuard,
    ):
        self._run_repo = run_repo
        self._attempt_repo = attempt_repo
        self._event_repo = event_repo
        self._artifact_repo = artifact_repo
        self._snapshot_repo = snapshot_repo
        self._path_resolver = path_resolver
        self._access_guard = access_guard

    def create_run(
        self,
        workspace_id: str,
        snapshot_id: str,
        conversation_id: str | None = None,
        trigger_message_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> ResearchRun:
        self._access_guard.require_mutable_workspace(workspace_id)

        snapshot = self._snapshot_repo.get(workspace_id, snapshot_id)
        if snapshot is None:
            raise AppError(
                code=RESEARCH_SNAPSHOT_NOT_FOUND,
                message="Research input snapshot not found.",
                status_code=404,
            )

        now = _utc_now()
        run_id = uuid7_str()
        attempt_id = uuid7_str()
        attempt_number = 1

        run = ResearchRun(
            research_run_id=run_id,
            workspace_id=workspace_id,
            snapshot_id=snapshot_id,
            conversation_id=conversation_id,
            trigger_message_id=trigger_message_id,
            status=ResearchRunStatus.queued,
            current_attempt_id=attempt_id,
            current_attempt_number=attempt_number,
            idempotency_key=idempotency_key,
            created_at=now,
            updated_at=now,
        )

        attempt = ResearchRunAttempt(
            attempt_id=attempt_id,
            research_run_id=run_id,
            attempt_number=attempt_number,
            status=ResearchAttemptStatus.queued,
            snapshot_checksum=snapshot.checksum,
            snapshot_schema_version=snapshot.schema_version,
            evidence_store_path=self._path_resolver.evidence_store_path(
                workspace_id, run_id, attempt_number
            ),
            trace_dir=self._path_resolver.trace_dir(
                workspace_id, run_id, attempt_number
            ),
            artifact_dir=self._path_resolver.artifact_dir(
                workspace_id, run_id, attempt_number
            ),
            created_at=now,
        )

        event = ResearchRunEvent(
            event_id=uuid7_str(),
            research_run_id=run_id,
            attempt_id=attempt_id,
            sequence_number=0,
            event_type=ResearchRunEventType.run_queued,
            created_at=now,
        )

        saved_run = self._run_repo.create(run)
        self._attempt_repo.create(attempt)
        self._event_repo.append(event)

        logger.info(
            "research_run_created",
            extra=request_log_extra(
                workspace_id=workspace_id,
                research_run_id=run_id,
                attempt_id=attempt_id,
            ),
        )
        return saved_run

    def get_run(self, run_id: str) -> ResearchRun | None:
        return self._run_repo.get(run_id)

    def list_runs(self, workspace_id: str) -> list[ResearchRun]:
        return self._run_repo.list_by_workspace(workspace_id)

    def get_attempts(self, run_id: str) -> list[ResearchRunAttempt]:
        return self._attempt_repo.list_by_run(run_id)

    def get_events(self, run_id: str) -> list[ResearchRunEvent]:
        return self._event_repo.list_by_run(run_id)

    def get_artifacts(self, run_id: str) -> list[ResearchRunArtifact]:
        return self._artifact_repo.list_by_run(run_id)

    def get_artifact(self, artifact_id: str) -> ResearchRunArtifact | None:
        return self._artifact_repo.get(artifact_id)

    def retry_run(self, run_id: str) -> ResearchRun:
        run = self._run_repo.get(run_id)
        if run is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Research run not found.",
                status_code=404,
            )
        if not is_retryable(run.status):
            raise AppError(
                code=RESEARCH_RUN_NOT_RETRYABLE,
                message=f"Run with status '{run.status.value}' cannot be retried.",
                status_code=409,
            )

        now = _utc_now()
        new_attempt_number = run.current_attempt_number + 1
        new_attempt_id = uuid7_str()

        new_attempt = ResearchRunAttempt(
            attempt_id=new_attempt_id,
            research_run_id=run_id,
            attempt_number=new_attempt_number,
            status=ResearchAttemptStatus.queued,
            evidence_store_path=self._path_resolver.evidence_store_path(
                run.workspace_id, run_id, new_attempt_number
            ),
            trace_dir=self._path_resolver.trace_dir(
                run.workspace_id, run_id, new_attempt_number
            ),
            artifact_dir=self._path_resolver.artifact_dir(
                run.workspace_id, run_id, new_attempt_number
            ),
            created_at=now,
        )

        event = ResearchRunEvent(
            event_id=uuid7_str(),
            research_run_id=run_id,
            attempt_id=new_attempt_id,
            sequence_number=0,
            event_type=ResearchRunEventType.run_queued,
            created_at=now,
        )

        updated_run = self._run_repo.mark_retry(
            run_id, new_attempt_id, new_attempt_number
        )
        self._attempt_repo.create(new_attempt)
        self._event_repo.append(event)

        logger.info(
            "research_run_retried",
            extra=request_log_extra(
                workspace_id=run.workspace_id,
                research_run_id=run_id,
                attempt_id=new_attempt_id,
                attempt_number=new_attempt_number,
            ),
        )
        return updated_run

    def cancel_run(self, run_id: str) -> ResearchRun:
        run = self._run_repo.get(run_id)
        if run is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Research run not found.",
                status_code=404,
            )
        if is_terminal_run(run.status):
            raise AppError(
                code=RESEARCH_RUN_ALREADY_COMPLETED,
                message=f"Run is already in terminal status '{run.status.value}'.",
                status_code=409,
            )
        if not is_cancelable(run.status):
            raise AppError(
                code=RESEARCH_RUN_NOT_CANCELABLE,
                message=f"Run with status '{run.status.value}' cannot be canceled.",
                status_code=409,
            )

        now = _utc_now()

        event = ResearchRunEvent(
            event_id=uuid7_str(),
            research_run_id=run_id,
            attempt_id=run.current_attempt_id or "",
            sequence_number=0,
            event_type=ResearchRunEventType.cancel_requested,
            created_at=now,
        )

        updated_run = self._run_repo.mark_cancel(run_id)
        if updated_run is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Research run not found.",
                status_code=404,
            )
        self._event_repo.append(event)

        logger.info(
            "research_run_canceled",
            extra=request_log_extra(
                workspace_id=run.workspace_id,
                research_run_id=run_id,
            ),
        )
        return updated_run
