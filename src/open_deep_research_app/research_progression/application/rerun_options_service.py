"""Rerun options service - determines what targets are available for rerun."""

from __future__ import annotations

import json
import logging
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.research_progression.domain.errors import (
    RESEARCH_RUN_NOT_FOUND,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    ResearchRunRelationRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchRunRepository,
)

logger = logging.getLogger(__name__)


class RerunOptionsService:
    def __init__(
        self,
        run_repo: ResearchRunRepository,
        relation_repo: ResearchRunRelationRepository,
    ):
        self._run_repo = run_repo
        self._relation_repo = relation_repo

    def get_rerun_options(self, run_id: str) -> dict[str, Any]:
        run = self._run_repo.get(run_id)
        if run is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Research run not found.",
                status_code=404,
            )

        parent_rel = self._relation_repo.get_parent(run_id)

        options: dict[str, Any] = {
            "research_run_id": run_id,
            "is_root": parent_rel is None,
            "can_coverage_rerun": False,
            "can_task_rerun": False,
            "available_coverage_ids": [],
            "available_task_ids": [],
        }

        if parent_rel is not None:
            target_coverage_ids = json.loads(parent_rel.target_coverage_ids_json)
            source_task_ids = json.loads(parent_rel.source_task_ids_json)
            if target_coverage_ids:
                options["can_coverage_rerun"] = True
                options["available_coverage_ids"] = target_coverage_ids
            if source_task_ids:
                options["can_task_rerun"] = True
                options["available_task_ids"] = source_task_ids
        else:
            options["can_coverage_rerun"] = True
            options["can_task_rerun"] = True

        children = self._relation_repo.get_children(run_id)
        options["child_count"] = len(children)
        options["child_run_ids"] = [r.child_run_id for r in children]

        return options
