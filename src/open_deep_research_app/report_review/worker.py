"""Report review worker entry point.

Watches for queued report versions and verification runs, executing them.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.report_review.application.report_generation_service import (
    ReportGenerationService,
)
from open_deep_research_app.report_review.application.verifier_lite_service import (
    VerifierLiteService,
)
from open_deep_research_app.report_review.domain.enums import (
    ReportVersionStatus,
    VerificationRunStatus,
)
from open_deep_research_app.report_review.infrastructure.composite_report_writer_adapter import (
    CompositeReportWriterAdapter,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository,
    VerificationFindingRepository,
    VerificationRunRepository,
)
from open_deep_research_app.report_review.infrastructure.verifier_gateway import (
    VerifierGateway,
)
from open_deep_research_app.storage.paths import get_workspace_root

logger = logging.getLogger(__name__)


def _worker_id() -> str:
    return os.environ.get("AGENTX_REPORT_WORKER_ID", f"report-worker-{os.getpid()}")


def _polling_interval() -> int:
    return int(os.environ.get("AGENTX_REPORT_WORKER_POLL_INTERVAL", "3"))


async def main_loop() -> None:
    worker_id = _worker_id()
    polling_interval = _polling_interval()

    rv_repo = ReportVersionRepository()
    vr_repo = VerificationRunRepository()
    finding_repo = VerificationFindingRepository()
    writer_adapter = CompositeReportWriterAdapter()
    verifier_gateway = VerifierGateway()

    generation_service = ReportGenerationService(
        rv_repo=rv_repo,
        writer_adapter=writer_adapter,
    )

    verifier_service = VerifierLiteService(
        vr_repo=vr_repo,
        finding_repo=finding_repo,
        rv_repo=rv_repo,
        verifier_gateway=verifier_gateway,
    )

    shutdown_requested = False

    def _on_shutdown(signum: int, frame: object) -> None:
        nonlocal shutdown_requested
        logger.info(
            "Report review worker %s received signal %s, draining and shutting down...",
            worker_id,
            signum,
        )
        shutdown_requested = True

    signal.signal(signal.SIGTERM, _on_shutdown)
    signal.signal(signal.SIGINT, _on_shutdown)

    logger.info(
        "Report review worker %s starting, poll interval %ds, workspace root %s",
        worker_id,
        polling_interval,
        get_workspace_root(),
    )

    while not shutdown_requested:
        try:
            processed = False

            rv = _claim_queued_report_version(rv_repo)
            if rv is not None:
                logger.info(
                    "Report worker %s generating report for version %s",
                    worker_id,
                    rv.report_version_id,
                )
                await generation_service.generate_report(rv.report_version_id)
                processed = True

            vr = _claim_queued_verification(vr_repo, verifier_service)
            if vr is not None:
                logger.info(
                    "Report worker %s executing verification %s",
                    worker_id,
                    vr.verification_run_id,
                )
                await asyncio.to_thread(
                    verifier_service.execute_verification,
                    vr.verification_run_id,
                )
                processed = True

            if not processed:
                await asyncio.sleep(polling_interval)

        except asyncio.CancelledError:
            logger.info("Report review worker %s main loop cancelled", worker_id)
            break
        except Exception as exc:
            logger.error(
                "Report review worker %s error: %s",
                worker_id,
                exc,
                exc_info=True,
            )
            await asyncio.sleep(polling_interval)

    logger.info("Report review worker %s shut down", worker_id)


def _claim_queued_report_version(
    rv_repo: ReportVersionRepository,
):
    conn = get_connection()
    row = conn.execute(
        """SELECT report_version_id
           FROM report_versions
           WHERE status = ?
           ORDER BY created_at ASC
           LIMIT 1""",
        (ReportVersionStatus.queued.value,),
    ).fetchone()
    conn.close()

    if row is None:
        return None

    report_version_id = row["report_version_id"]

    updated = rv_repo.transition_status(
        report_version_id=report_version_id,
        from_status=ReportVersionStatus.queued,
        to_status=ReportVersionStatus.running,
    )

    return updated


def _claim_queued_verification(
    vr_repo: VerificationRunRepository,
    verifier_service: VerifierLiteService,
):
    conn = get_connection()
    row = conn.execute(
        """SELECT verification_run_id
           FROM verification_runs
           WHERE status = ?
           ORDER BY created_at ASC
           LIMIT 1""",
        (VerificationRunStatus.queued.value,),
    ).fetchone()
    conn.close()

    if row is None:
        return None

    verification_run_id = row["verification_run_id"]

    updated = vr_repo.transition_status(
        verification_run_id=verification_run_id,
        from_status=VerificationRunStatus.queued,
        to_status=VerificationRunStatus.running,
    )

    return updated


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )
    try:
        asyncio.run(main_loop())
    except KeyboardInterrupt:
        logger.info("Report review worker interrupted by keyboard, exiting")


if __name__ == "__main__":
    main()
