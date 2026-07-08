"""ConversationLinkService — link research run results to conversations."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.research_runs.domain.errors import (
    RESEARCH_CONVERSATION_NOT_FOUND,
    RESEARCH_TRIGGER_MESSAGE_INVALID,
)
from open_deep_research_app.research_runs.domain.models import ResearchRun
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchRunRepository,
)
from open_deep_research_app.workspace.domain.errors import (
    CROSS_WORKSPACE_RESOURCE_ACCESS,
    MESSAGE_NOT_FOUND,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str
from open_deep_research_app.workspace.infrastructure.repositories import (
    ConversationRepository,
    MessageRepository,
)

logger = logging.getLogger(__name__)


class ConversationLinkService:
    def __init__(
        self,
        *,
        conversation_repo: ConversationRepository,
        message_repo: MessageRepository,
        run_repo: ResearchRunRepository,
    ) -> None:
        self._conversation_repo = conversation_repo
        self._message_repo = message_repo
        self._run_repo = run_repo

    def link_result(
        self,
        *,
        run: ResearchRun,
        conversation_id: str,
        trigger_message_id: str,
        result_artifact_id: str,
        workspace_id: str,
    ) -> dict[str, Any]:
        conversation = self._conversation_repo.get_by_id(conversation_id)
        if conversation is None:
            raise AppError(
                code=RESEARCH_CONVERSATION_NOT_FOUND,
                message=f"Conversation {conversation_id} not found.",
                status_code=404,
            )
        if conversation["workspace_id"] != workspace_id:
            raise AppError(
                code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                message="Conversation does not belong to the specified workspace.",
                status_code=404,
            )

        trigger_message = self._message_repo.get_by_id(trigger_message_id)
        if trigger_message is None:
            raise AppError(
                code=RESEARCH_TRIGGER_MESSAGE_INVALID,
                message=f"Trigger message {trigger_message_id} not found.",
                status_code=404,
            )
        if trigger_message["conversation_id"] != conversation_id:
            raise AppError(
                code=MESSAGE_NOT_FOUND,
                message="Trigger message does not belong to the specified conversation.",
                status_code=404,
            )

        now = datetime.now(UTC)
        now_iso = now.isoformat()

        assistant_message = self._message_repo.create(
            message_id=uuid7_str(),
            conversation_id=conversation_id,
            role="assistant",
            content="Research run completed. Results are now available.",
            citations=[],
            context_refs=[
                {
                    "resource_type": "research_run",
                    "resource_id": run.research_run_id,
                    "label": f"Research run {run.research_run_id}",
                },
                {
                    "resource_type": "research_artifact",
                    "resource_id": result_artifact_id,
                    "label": "Final report",
                },
            ],
            model_metadata={
                "source": "research_run",
                "run_id": run.research_run_id,
                "attempt_id": run.current_attempt_id,
            },
            created_at=now_iso,
            updated_at=now_iso,
        )

        self._conversation_repo.update_fields(
            conversation_id,
            fields={
                "run_id": run.research_run_id,
                "report_id": result_artifact_id,
                "updated_at": now_iso,
            },
        )

        self._run_repo.update_after_completion(
            research_run_id=run.research_run_id,
            outcome=run.outcome.value if run.outcome else "complete",
            completed_at=now_iso,
            final_report_artifact_id=result_artifact_id,
            result_message_id=assistant_message["message_id"],
        )

        logger.info(
            "conversation_result_linked",
            extra={
                "workspace_id": workspace_id,
                "conversation_id": conversation_id,
                "research_run_id": run.research_run_id,
                "result_artifact_id": result_artifact_id,
                "message_id": assistant_message["message_id"],
            },
        )

        return {
            "message": assistant_message,
            "conversation_id": conversation_id,
            "research_run_id": run.research_run_id,
            "result_artifact_id": result_artifact_id,
        }
