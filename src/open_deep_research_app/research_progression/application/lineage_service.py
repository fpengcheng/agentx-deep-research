"""Research run lineage service for tracing parent/child relationships."""

from __future__ import annotations

import logging

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.research_progression.domain.errors import (
    RESEARCH_RUN_LINEAGE_NOT_FOUND,
    RESEARCH_RUN_NOT_FOUND,
)
from open_deep_research_app.research_progression.domain.models import (
    ResearchRunLineage,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    ResearchRunRelationRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchRunRepository,
)

logger = logging.getLogger(__name__)


class LineageService:
    def __init__(
        self,
        relation_repo: ResearchRunRelationRepository,
        run_repo: ResearchRunRepository,
    ):
        self._relation_repo = relation_repo
        self._run_repo = run_repo

    def get_lineage(self, run_id: str) -> ResearchRunLineage:
        run = self._run_repo.get(run_id)
        if run is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Research run not found.",
                status_code=404,
            )

        parent_rel = self._relation_repo.get_parent(run_id)
        if parent_rel is None:
            raise AppError(
                code=RESEARCH_RUN_LINEAGE_NOT_FOUND,
                message="Run lineage not found.",
                status_code=404,
            )

        root_id = parent_rel.root_run_id
        parent_id = parent_rel.parent_run_id

        all_relations = self._relation_repo.get_by_root(root_id)

        family = {parent_id}
        parent_map: dict[str, str] = {}
        for rel in all_relations:
            parent_map[rel.child_run_id] = rel.parent_run_id
            family.add(rel.child_run_id)

        from collections import deque

        child_run_ids: list[str] = []
        queue = deque([run_id])
        while queue:
            current = queue.popleft()
            for rel in all_relations:
                if rel.parent_run_id == current and rel.child_run_id not in child_run_ids:
                    child_run_ids.append(rel.child_run_id)
                    queue.append(rel.child_run_id)

        depth = 0
        current = parent_id
        while current != root_id and current in parent_map:
            depth += 1
            current = parent_map[current]

        return ResearchRunLineage(
            root_run_id=root_id,
            parent_run_id=parent_id,
            child_run_ids=child_run_ids,
            lineage_depth=depth,
        )

    def get_children(self, run_id: str) -> list[str]:
        children = self._relation_repo.get_children(run_id)
        return [r.child_run_id for r in children]
