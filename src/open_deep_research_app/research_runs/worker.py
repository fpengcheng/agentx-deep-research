"""Research run worker entry point.

Watches for queued attempts and executes research runs with cancel awareness.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys

from dotenv import load_dotenv

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_runs.application.execution_service import (
    ResearchExecutionService,
)
from open_deep_research_app.research_runs.domain.enums import (
    ResearchAttemptStatus,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)
from open_deep_research_app.storage.paths import get_workspace_root
from open_deep_research_app.workspace.infrastructure.repositories import (
    ConversationRepository,
    MessageRepository,
    WorkspaceSettingsVersionRepository,
)

logger = logging.getLogger(__name__)


def _worker_id() -> str:
    return os.environ.get("AGENTX_WORKER_ID", f"worker-{os.getpid()}")


def _polling_interval() -> int:
    return int(os.environ.get("AGENTX_WORKER_POLL_INTERVAL", "2"))


async def main_loop() -> None:
    worker_id = _worker_id()
    polling_interval = _polling_interval()

    run_repo = ResearchRunRepository()
    attempt_repo = ResearchAttemptRepository()
    event_repo = ResearchEventRepository()
    artifact_repo = ResearchArtifactRepository()
    snapshot_repo = SnapshotRepository()
    settings_repo = WorkspaceSettingsVersionRepository()
    conversation_repo = ConversationRepository()
    message_repo = MessageRepository()

    executor = ResearchExecutionService(
        run_repo=run_repo,
        attempt_repo=attempt_repo,
        event_repo=event_repo,
        artifact_repo=artifact_repo,
        snapshot_repo=snapshot_repo,
        settings_repo=settings_repo,
        conversation_repo=conversation_repo,
        message_repo=message_repo,
    )

    shutdown_requested = False

    def _on_shutdown(signum: int, frame: object) -> None:
        nonlocal shutdown_requested
        logger.info(
            "Worker %s received signal %s, draining and shutting down...",
            worker_id,
            signum,
        )
        shutdown_requested = True

    signal.signal(signal.SIGTERM, _on_shutdown)
    signal.signal(signal.SIGINT, _on_shutdown)

    logger.info(
        "Worker %s starting, poll interval %ds, workspace root %s",
        worker_id,
        polling_interval,
        get_workspace_root(),
    )

    while not shutdown_requested:
        try:
            conn = get_connection()
            row = conn.execute(
                """SELECT a.attempt_id
                   FROM research_attempts a
                   JOIN research_runs r
                     ON r.research_run_id = a.research_run_id
                   WHERE a.status = ?
                     AND r.status IN (?, ?)
                   ORDER BY a.created_at ASC
                   LIMIT 1""",
                (
                    ResearchAttemptStatus.queued.value,
                    ResearchRunStatus.queued.value,
                    ResearchRunStatus.running.value,
                ),
            ).fetchone()
            conn.close()

            if row is None:
                await asyncio.sleep(polling_interval)
                continue

            attempt_id = row["attempt_id"]

            attempt = attempt_repo.claim_queued(
                attempt_id=attempt_id,
                worker_id=worker_id,
                run_repo=run_repo,
            )

            if attempt is None:
                continue

            run = run_repo.get(attempt.research_run_id)
            if run is None:
                logger.warning(
                    "Run %s not found for claimed attempt %s, marking failed",
                    attempt.research_run_id,
                    attempt.attempt_id,
                )
                attempt_repo.mark_failed(
                    attempt.attempt_id,
                    error_code="RESEARCH_RUN_NOT_FOUND",
                    error_message="Parent research run not found.",
                )
                continue

            if run.status == ResearchRunStatus.cancel_requested:
                attempt_repo.mark_interrupted(
                    attempt.attempt_id,
                    error_code="RESEARCH_RUN_CANCELED",
                    error_message="Run was canceled during polling.",
                )
                run_repo.transition_status(
                    research_run_id=run.research_run_id,
                    from_status=ResearchRunStatus.cancel_requested,
                    to_status=ResearchRunStatus.canceled,
                )
                logger.info(
                    "Canceled run %s during claim phase",
                    run.research_run_id,
                )
                continue

            logger.info(
                "Worker %s executing attempt %s for run %s (workspace %s)",
                worker_id,
                attempt.attempt_id,
                attempt.research_run_id,
                run.workspace_id,
            )

            await executor.execute_attempt(
                run_id=attempt.research_run_id,
                attempt_id=attempt.attempt_id,
            )

        except asyncio.CancelledError:
            logger.info("Worker %s main loop cancelled", worker_id)
            break
        except Exception as exc:
            logger.error(
                "Worker %s error: %s",
                worker_id,
                exc,
                exc_info=True,
            )
            await asyncio.sleep(polling_interval)

    logger.info("Worker %s shut down", worker_id)


def main() -> None:
    load_dotenv()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )
    try:
        asyncio.run(main_loop())
    except KeyboardInterrupt:
        logger.info("Worker interrupted by keyboard, exiting")


if __name__ == "__main__":
    main()
