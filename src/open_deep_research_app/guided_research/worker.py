"""Guided Research auto-confirm worker — scans for expired reviews."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys

from dotenv import load_dotenv

logger = logging.getLogger(__name__)


async def main_loop() -> None:
    worker_id = f"gr-worker-{os.getpid()}"
    polling_interval = int(os.environ.get("GUIDED_RESEARCH_WORKER_POLL_INTERVAL", "3"))

    load_dotenv()

    from open_deep_research_app.guided_research.application.orchestrator import (
        GuidedResearchOrchestrator,
    )

    orchestrator = GuidedResearchOrchestrator()

    shutdown_requested = False

    def _on_shutdown(signum: int, frame: object) -> None:
        nonlocal shutdown_requested
        logger.info("GR worker %s shutting down...", worker_id)
        shutdown_requested = True

    signal.signal(signal.SIGTERM, _on_shutdown)
    signal.signal(signal.SIGINT, _on_shutdown)

    logger.info("GR worker %s starting, poll interval %ds", worker_id, polling_interval)

    while not shutdown_requested:
        try:
            count = orchestrator.process_expired_reviews()
            if count > 0:
                logger.info("GR worker %s auto-confirmed %d expired reviews", worker_id, count)
            reports = orchestrator.process_completed_runs()
            if reports > 0:
                logger.info("GR worker %s auto-generated %d reports", worker_id, reports)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error("GR worker %s error: %s", worker_id, exc, exc_info=True)
        await asyncio.sleep(polling_interval)

    logger.info("GR worker %s shut down", worker_id)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s", stream=sys.stdout)
    try:
        asyncio.run(main_loop())
    except KeyboardInterrupt:
        logger.info("GR worker interrupted")


if __name__ == "__main__":
    main()
