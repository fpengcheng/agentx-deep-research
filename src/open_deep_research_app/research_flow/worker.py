"""Research Flow auto-advance worker."""

import asyncio
import logging
import os
import signal

from dotenv import load_dotenv

from open_deep_research_app.research_flow.application.research_flow_orchestrator import (
    ResearchFlowOrchestrator,
)
from open_deep_research_app.storage.paths import get_app_db_path

logger = logging.getLogger(__name__)

shutdown_requested = False


def _setup_signals() -> None:
    global shutdown_requested

    def handler(signum, frame):
        global shutdown_requested
        shutdown_requested = True
        logger.info("Shutdown requested (signal %s)", signum)

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)


def run_once(orch: ResearchFlowOrchestrator) -> dict[str, int]:
    """Run one worker tick and return counts for each auto-advance lane."""

    counts = {
        "coverage_reviews": orch.process_expired_coverage_reviews(),
        "dag_reviews": orch.process_expired_dag_reviews(),
        "completed_runs": orch.process_completed_runs(),
        "completed_reports": orch.process_completed_reports(),
    }
    return counts


async def main_loop() -> None:
    poll_interval = int(os.environ.get("RESEARCH_FLOW_WORKER_POLL_INTERVAL", "3"))
    worker_id = f"rf-worker-{os.getpid()}"
    logger.info("Research Flow worker %s starting (poll=%ds)", worker_id, poll_interval)

    orch = ResearchFlowOrchestrator(get_app_db_path())

    while not shutdown_requested:
        try:
            counts = run_once(orch)
            n1 = counts["coverage_reviews"]
            if n1:
                logger.info("Auto-confirmed %d coverage plan reviews", n1)

            n2 = counts["dag_reviews"]
            if n2:
                logger.info("Auto-confirmed %d DAG plan reviews", n2)

            n3 = counts["completed_runs"]
            if n3:
                logger.info("Triggered report generation for %d completed runs", n3)

            n4 = counts["completed_reports"]
            if n4:
                logger.info("Entered report_processing for %d completed reports", n4)

        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Worker tick error: %s", exc)

        await asyncio.sleep(poll_interval)

    logger.info("Research Flow worker %s shutting down", worker_id)


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    _setup_signals()
    asyncio.run(main_loop())


if __name__ == "__main__":
    main()
