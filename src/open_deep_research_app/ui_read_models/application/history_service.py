"""History service — aggregate workspace history timeline."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.ui_read_models.domain.errors import cross_workspace_rejected
from open_deep_research_app.ui_read_models.domain.models import HistoryTimelineItem


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _parse_json(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _confirmation_mode(
    *,
    confirmed_at: str | None,
    deadline_at: str | None,
    auto_confirm: bool,
) -> str:
    if not confirmed_at:
        return "unknown"
    if not auto_confirm or not deadline_at:
        return "manual"
    confirmed_dt = _parse_dt(confirmed_at)
    deadline_dt = _parse_dt(deadline_at)
    if confirmed_dt is None or deadline_dt is None:
        return "unknown"
    if confirmed_dt.tzinfo is None and deadline_dt.tzinfo is not None:
        confirmed_dt = confirmed_dt.replace(tzinfo=deadline_dt.tzinfo)
    if deadline_dt.tzinfo is None and confirmed_dt.tzinfo is not None:
        deadline_dt = deadline_dt.replace(tzinfo=confirmed_dt.tzinfo)
    return "auto" if confirmed_dt >= deadline_dt else "manual"


def _table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _row_item(
    *,
    item_id: str,
    item_type: Any,
    title: str,
    status: str | None,
    created_at: str,
    target_url: str,
    updated_at: str | None = None,
    parent_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> HistoryTimelineItem:
    return HistoryTimelineItem(
        item_id=item_id,
        item_type=item_type,
        title=title,
        status=status,
        created_at=_parse_dt(created_at) or datetime.min,
        updated_at=_parse_dt(updated_at),
        target_url=target_url,
        parent_id=parent_id,
        metadata=metadata or {},
    )


class HistoryService:
    def __init__(self, db_path: str | None = None):
        self._db_path = db_path

    def build_history(self, workspace_id: str, limit: int = 50) -> list[HistoryTimelineItem]:  # noqa: C901, PLR0915
        with get_connection(self._db_path) as conn:
            ws = conn.execute("SELECT status FROM workspaces WHERE workspace_id = ?", (workspace_id,)).fetchone()
            if ws is None or ws[0] in ("deleted", "archived"):
                raise cross_workspace_rejected()
            items: list[HistoryTimelineItem] = []
            ws_prefix = f"/workspaces/{workspace_id}"

            if _table_exists(conn, "workspace_activity_events"):
                for r in conn.execute(
                    """
                    SELECT workspace_activity_event_id, event_type, item_type,
                           item_id, parent_id, title, status, target_url,
                           metadata_json, created_at
                    FROM workspace_activity_events
                    WHERE workspace_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    metadata = _parse_json(r[8])
                    metadata.setdefault("event", r[1])
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type=str(r[2] or "activity"),
                        title=str(r[5] or r[1]),
                        status=str(r[6]) if r[6] else None,
                        created_at=str(r[9]),
                        target_url=str(r[7] or ws_prefix),
                        parent_id=str(r[4]) if r[4] else str(r[3]),
                        metadata={
                            **metadata,
                            "activity_item_id": r[3],
                        },
                    ))

            if _table_exists(conn, "workspace_sources"):
                for r in conn.execute(
                    """
                    SELECT workspace_source_id, title, source_type, ingestion_status,
                           business_status, chunk_count, created_at, updated_at
                    FROM workspace_sources
                    WHERE workspace_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="source",
                        title=str(r[1] or f"Source {str(r[0])[:12]}"),
                        status=str(r[3] or r[4] or "unknown"),
                        created_at=str(r[6]),
                        updated_at=r[7],
                        target_url=f"{ws_prefix}/sources",
                        metadata={
                            "source_type": r[2],
                            "business_status": r[4],
                            "chunk_count": r[5],
                        },
                    ))

            if _table_exists(conn, "ingestion_jobs") and _table_exists(conn, "workspace_sources"):
                for r in conn.execute(
                    """
                    SELECT j.ingestion_job_id, j.status, j.current_stage, j.created_at,
                           j.completed_at, j.workspace_source_id, s.title
                    FROM ingestion_jobs j
                    JOIN workspace_sources s
                      ON s.workspace_source_id = j.workspace_source_id
                    WHERE s.workspace_id = ?
                    ORDER BY j.created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="ingestion_job",
                        title=f"Ingest {str(r[6] or r[5])[:80]}",
                        status=str(r[1] or "unknown"),
                        created_at=str(r[3]),
                        updated_at=r[4],
                        target_url=f"{ws_prefix}/sources",
                        parent_id=str(r[5]),
                        metadata={"current_stage": r[2], "workspace_source_id": r[5]},
                    ))

            if _table_exists(conn, "research_sessions"):
                for r in conn.execute(
                    """
                    SELECT research_session_id, question, status, current_stage,
                           created_at, updated_at, completed_at,
                           plan_id, coverage_plan_id, research_run_id, report_version_id
                    FROM research_sessions
                    WHERE workspace_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="research_session",
                        title=str(r[1] or f"Research {str(r[0])[:12]}")[:120],
                        status=str(r[2] or "unknown"),
                        created_at=str(r[4]),
                        updated_at=r[6] or r[5],
                        target_url=f"{ws_prefix}/research/{r[0]}",
                        metadata={
                            "current_stage": r[3],
                            "plan_id": r[7],
                            "coverage_plan_id": r[8],
                            "research_run_id": r[9],
                            "report_version_id": r[10],
                        },
                    ))

            if _table_exists(conn, "research_plans"):
                for r in conn.execute(
                    """
                    SELECT research_plan_id, title, status, latest_version_number,
                           created_at, updated_at
                    FROM research_plans
                    WHERE workspace_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="research_plan",
                        title=str(r[1] or f"Plan {str(r[0])[:12]}"),
                        status=str(r[2] or "unknown"),
                        created_at=str(r[4]),
                        updated_at=r[5],
                        target_url=f"{ws_prefix}/plans",
                        metadata={"latest_version_number": r[3]},
                    ))

            if _table_exists(conn, "research_plan_versions"):
                for r in conn.execute(
                    """
                    SELECT plan_version_id, research_plan_id, version_number, status,
                           generation_method, created_at, updated_at, confirmed_at
                    FROM research_plan_versions
                    WHERE workspace_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    method = str(r[4] or "generated")
                    title = f"Plan v{r[2]} {method}"
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="research_plan",
                        title=title,
                        status=str(r[3] or "unknown"),
                        created_at=str(r[5]),
                        updated_at=r[6],
                        target_url=f"{ws_prefix}/plans",
                        parent_id=str(r[1]) if r[1] else None,
                        metadata={
                            "event": "plan_generated_or_edited",
                            "version_number": r[2],
                            "generation_method": r[4],
                        },
                    ))
                    if r[7]:
                        items.append(_row_item(
                            item_id=f"{r[0]}:confirmed",
                            item_type="research_plan",
                            title=f"Plan v{r[2]} confirmed",
                            status="confirmed",
                            created_at=str(r[7]),
                            updated_at=r[6],
                            target_url=f"{ws_prefix}/plans",
                            parent_id=str(r[1]) if r[1] else None,
                            metadata={
                                "event": "plan_confirmed",
                                "version_number": r[2],
                                "generation_method": r[4],
                            },
                        ))

            if _table_exists(conn, "coverage_plans"):
                for r in conn.execute(
                    """
                    SELECT coverage_plan_id, research_plan_id, status,
                           latest_version_number, created_at, updated_at
                    FROM coverage_plans
                    WHERE workspace_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="coverage",
                        title=f"Coverage {str(r[0])[:12]}",
                        status=str(r[2] or "unknown"),
                        created_at=str(r[4]),
                        updated_at=r[5],
                        target_url=f"{ws_prefix}/plans",
                        parent_id=str(r[1]) if r[1] else None,
                        metadata={"latest_version_number": r[3]},
                    ))

            if _table_exists(conn, "coverage_plan_versions"):
                for r in conn.execute(
                    """
                    SELECT cv.coverage_version_id, cv.coverage_plan_id, cv.research_plan_id,
                           cv.plan_version_id, cv.version_number, cv.status, cv.generation_method,
                           cv.created_at, cv.updated_at, cv.confirmed_at, cv.based_on_version_id,
                           rs.research_session_id, rs.coverage_plan_review_deadline_at,
                           rs.auto_confirm_coverage_plan
                    FROM coverage_plan_versions cv
                    LEFT JOIN research_sessions rs
                      ON rs.coverage_version_id = cv.coverage_version_id
                     AND rs.workspace_id = cv.workspace_id
                    WHERE cv.workspace_id = ?
                    ORDER BY cv.created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    method = str(r[6] or "generated")
                    coverage_event = (
                        "coverage_plan_edited"
                        if r[10] or (int(r[4] or 0) > 1 and method == "manual")
                        else "coverage_plan_generated"
                    )
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="coverage",
                        title=(
                            f"Coverage v{r[4]} edited"
                            if coverage_event == "coverage_plan_edited"
                            else f"Coverage v{r[4]} generated"
                        ),
                        status=str(r[5] or "unknown"),
                        created_at=str(r[7]),
                        updated_at=r[8],
                        target_url=f"{ws_prefix}/plans",
                        parent_id=str(r[1]) if r[1] else None,
                        metadata={
                            "event": coverage_event,
                            "version_number": r[4],
                            "generation_method": r[6],
                            "based_on_version_id": r[10],
                            "research_plan_id": r[2],
                            "plan_version_id": r[3],
                        },
                    ))
                    if r[9]:
                        mode = _confirmation_mode(
                            confirmed_at=str(r[9]),
                            deadline_at=r[12],
                            auto_confirm=bool(r[13]),
                        )
                        items.append(_row_item(
                            item_id=f"{r[0]}:confirmed",
                            item_type="coverage",
                            title=(
                                f"Coverage v{r[4]} auto-confirmed"
                                if mode == "auto"
                                else f"Coverage v{r[4]} manually confirmed"
                                if mode == "manual"
                                else f"Coverage v{r[4]} confirmed"
                            ),
                            status="confirmed",
                            created_at=str(r[9]),
                            updated_at=r[8],
                            target_url=f"{ws_prefix}/plans",
                            parent_id=str(r[1]) if r[1] else None,
                            metadata={
                                "event": (
                                    "coverage_plan_auto_confirmed"
                                    if mode == "auto"
                                    else "coverage_plan_manually_confirmed"
                                    if mode == "manual"
                                    else "coverage_confirmed"
                                ),
                                "confirmation_mode": mode,
                                "version_number": r[4],
                                "generation_method": r[6],
                                "research_plan_id": r[2],
                                "plan_version_id": r[3],
                                "research_session_id": r[11],
                                "deadline_at": r[12],
                            },
                        ))

            if _table_exists(conn, "research_sessions"):
                for r in conn.execute(
                    """
                    SELECT rs.research_session_id, rs.question, rs.status,
                           rs.dag_plan_review_deadline_at, rs.auto_confirm_dag_plan,
                           rs.research_run_id, rr.created_at AS run_created_at,
                           rs.dag_plan_draft_json, rs.updated_at
                    FROM research_sessions rs
                    LEFT JOIN research_runs rr
                      ON rr.research_run_id = rs.research_run_id
                    WHERE rs.workspace_id = ?
                      AND rs.dag_plan_review_deadline_at IS NOT NULL
                      AND rs.dag_plan_draft_json IS NOT NULL
                    ORDER BY rr.created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    dag_draft = _parse_json(r[7])
                    tasks = dag_draft.get("tasks") if isinstance(dag_draft.get("tasks"), list) else []
                    items.append(_row_item(
                        item_id=f"{r[0]}:dag-generated",
                        item_type="research_session",
                        title="DAG plan generated",
                        status="generated",
                        created_at=str(r[8] or r[6] or r[3]),
                        target_url=f"{ws_prefix}/research/{r[0]}",
                        parent_id=str(r[0]),
                        metadata={
                            "event": "dag_plan_generated",
                            "research_session_id": r[0],
                            "research_run_id": r[5],
                            "dag_plan_id": dag_draft.get("plan_id"),
                            "task_count": len(tasks),
                            "deadline_at": r[3],
                            "question": r[1],
                        },
                    ))
                    if not r[6]:
                        continue
                    mode = _confirmation_mode(
                        confirmed_at=str(r[6]),
                        deadline_at=r[3],
                        auto_confirm=bool(r[4]),
                    )
                    items.append(_row_item(
                        item_id=f"{r[0]}:dag-confirmed",
                        item_type="research_session",
                        title=(
                            "DAG plan auto-confirmed"
                            if mode == "auto"
                            else "DAG plan manually confirmed"
                            if mode == "manual"
                            else "DAG plan confirmed"
                        ),
                        status="confirmed",
                        created_at=str(r[6]),
                        target_url=f"{ws_prefix}/research/{r[0]}",
                        parent_id=str(r[0]),
                        metadata={
                            "event": (
                                "dag_plan_auto_confirmed"
                                if mode == "auto"
                                else "dag_plan_manually_confirmed"
                                if mode == "manual"
                                else "dag_plan_confirmed"
                            ),
                            "confirmation_mode": mode,
                            "research_session_id": r[0],
                            "research_run_id": r[5],
                            "deadline_at": r[3],
                            "question": r[1],
                        },
                    ))

            for r in conn.execute(
                """
                SELECT research_run_id, status, outcome, snapshot_id, created_at,
                       updated_at, completed_at
                FROM research_runs
                WHERE workspace_id=?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall():
                items.append(_row_item(
                    item_id=str(r[0]),
                    item_type="research_run",
                    title=f"Run {str(r[0])[:12]}",
                    status=str(r[1]),
                    created_at=str(r[4]),
                    updated_at=r[6] or r[5],
                    target_url=f"{ws_prefix}/runs/{r[0]}",
                    metadata={"outcome": r[2], "snapshot_id": r[3]},
                ))

            if _table_exists(conn, "research_run_events"):
                for r in conn.execute(
                    """
                    SELECT e.event_id, e.research_run_id, e.event_type, e.phase,
                           e.payload_json, e.created_at, e.sequence_number
                    FROM research_run_events e
                    JOIN research_runs rr
                      ON rr.research_run_id = e.research_run_id
                    WHERE rr.workspace_id = ?
                      AND e.event_type IN (
                          'dag_planned',
                          'task_completed',
                          'task_failed',
                          'report_generated'
                      )
                    ORDER BY e.created_at DESC, e.sequence_number DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    payload = _parse_json(r[4])
                    event_type = str(r[2])
                    task_id = payload.get("task_id") or payload.get("taskId")
                    task_title = payload.get("title") or payload.get("task_title")
                    if event_type == "dag_planned":
                        item_type = "research_run"
                        title = "DAG plan generated"
                        status = "completed"
                    elif event_type == "report_generated":
                        item_type = "report_version"
                        title = "Report generated"
                        status = "completed"
                    else:
                        item_type = "research_task"
                        title = str(task_title or task_id or event_type).strip()
                        title = f"Task {title} {event_type.removeprefix('task_')}"
                        status = "completed" if event_type == "task_completed" else "failed"
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type=item_type,
                        title=title,
                        status=status,
                        created_at=str(r[5]),
                        target_url=f"{ws_prefix}/runs/{r[1]}",
                        parent_id=str(r[1]),
                        metadata={
                            "event": event_type,
                            "phase": r[3],
                            "sequence_number": r[6],
                            "payload": payload,
                        },
                    ))

            if _table_exists(conn, "research_run_relations"):
                for r in conn.execute(
                    """
                    SELECT rel.child_run_id, rel.parent_run_id, rel.root_run_id,
                           rel.relation_type, rel.target_coverage_ids_json,
                           rel.source_task_ids_json, rel.rerun_reason,
                           rel.created_at, child.status
                    FROM research_run_relations rel
                    JOIN research_runs child
                      ON child.research_run_id = rel.child_run_id
                    WHERE child.workspace_id = ?
                    ORDER BY rel.created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    relation_type = str(r[3])
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="rerun",
                        title=(
                            "Targeted coverage rerun started"
                            if relation_type == "coverage_rerun"
                            else "Targeted task rerun started"
                        ),
                        status=str(r[8] or "queued"),
                        created_at=str(r[7]),
                        target_url=f"{ws_prefix}/runs/{r[0]}",
                        parent_id=str(r[1]),
                        metadata={
                            "event": "targeted_rerun_started",
                            "relation_type": relation_type,
                            "root_run_id": r[2],
                            "target_coverage_ids": _parse_json(
                                f'{{"items": {r[4] or "[]"}}}'
                            ).get("items", []),
                            "source_task_ids": _parse_json(
                                f'{{"items": {r[5] or "[]"}}}'
                            ).get("items", []),
                            "rerun_reason": r[6],
                        },
                    ))

            for r in conn.execute(
                """
                SELECT report_version_id, status, version_number, root_run_id,
                       created_at, completed_at
                FROM report_versions
                WHERE workspace_id=?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall():
                items.append(_row_item(
                    item_id=str(r[0]),
                    item_type="report_version",
                    title=f"Report v{r[2]}",
                    status=str(r[1]),
                    created_at=str(r[4]),
                    updated_at=r[5],
                    target_url=f"{ws_prefix}/reports/{r[0]}",
                    parent_id=str(r[3]) if r[3] else None,
                    metadata={"version_number": r[2], "root_run_id": r[3]},
                ))

            for r in conn.execute(
                """
                SELECT verification_run_id, status, report_version_id,
                       verifier_mode, created_at, completed_at
                FROM verification_runs
                WHERE workspace_id=?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall():
                items.append(_row_item(
                    item_id=str(r[0]),
                    item_type="verification_run",
                    title=f"Verification {str(r[0])[:12]}",
                    status=str(r[1]),
                    created_at=str(r[4]),
                    updated_at=r[5],
                    target_url=f"{ws_prefix}/verifications/{r[0]}",
                    parent_id=str(r[2]) if r[2] else None,
                    metadata={"verifier_mode": r[3], "report_version_id": r[2]},
                ))

            if _table_exists(conn, "report_followup_contexts"):
                for r in conn.execute(
                    """
                    SELECT followup_context_id, conversation_id, report_version_id,
                           status, created_at, updated_at
                    FROM report_followup_contexts
                    WHERE workspace_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="followup",
                        title="Report follow-up context created",
                        status=str(r[3] or "active"),
                        created_at=str(r[4]),
                        updated_at=r[5],
                        target_url=f"{ws_prefix}/chat/{r[1]}",
                        parent_id=str(r[2]) if r[2] else None,
                        metadata={
                            "event": "followup_context_created",
                            "conversation_id": r[1],
                            "report_version_id": r[2],
                        },
                    ))

                for r in conn.execute(
                    """
                    SELECT m.message_id, m.content, m.created_at, m.updated_at,
                           c.conversation_id, f.report_version_id
                    FROM messages m
                    JOIN conversations c ON c.conversation_id = m.conversation_id
                    JOIN report_followup_contexts f
                      ON f.conversation_id = c.conversation_id
                    WHERE c.workspace_id = ?
                      AND c.conversation_type = 'report_followup'
                      AND m.role = 'user'
                    ORDER BY m.created_at DESC
                    LIMIT ?
                    """,
                    (workspace_id, limit),
                ).fetchall():
                    content = str(r[1] or "").strip()
                    preview = content[:120]
                    items.append(_row_item(
                        item_id=str(r[0]),
                        item_type="followup",
                        title="Report follow-up asked",
                        status="asked",
                        created_at=str(r[2]),
                        updated_at=r[3],
                        target_url=f"{ws_prefix}/chat/{r[4]}",
                        parent_id=str(r[5]) if r[5] else None,
                        metadata={
                            "event": "followup_asked",
                            "message_id": r[0],
                            "conversation_id": r[4],
                            "report_version_id": r[5],
                            "question_preview": preview,
                        },
                    ))

            for r in conn.execute(
                """
                SELECT conversation_id, title, conversation_type, run_id, report_id,
                       status, created_at, updated_at
                FROM conversations
                WHERE workspace_id=?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall():
                items.append(_row_item(
                    item_id=str(r[0]),
                    item_type="conversation",
                    title=str(r[1] or f"Chat {str(r[0])[:12]}"),
                    status=str(r[5] or "unknown"),
                    created_at=str(r[6]),
                    updated_at=r[7],
                    target_url=f"{ws_prefix}/chat/{r[0]}",
                    parent_id=str(r[3] or r[4]) if (r[3] or r[4]) else None,
                    metadata={
                        "conversation_type": r[2],
                        "run_id": r[3],
                        "report_id": r[4],
                    },
                ))

            items.sort(key=lambda i: i.created_at, reverse=True)
            return items[:limit]
