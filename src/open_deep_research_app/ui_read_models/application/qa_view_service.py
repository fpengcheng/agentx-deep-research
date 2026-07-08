"""QA view service — aggregate conversation detail for frontend."""

from __future__ import annotations

from datetime import datetime

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.ui_read_models.domain.errors import cross_workspace_rejected
from open_deep_research_app.ui_read_models.domain.models import (
    ConversationDetailView,
    ConversationSummaryView,
    MessageCitationView,
    MessageView,
    QARunSummaryView,
)


class QAViewService:
    def __init__(self, db_path: str | None = None):
        self._db_path = db_path

    def build_conversation_detail(
        self, workspace_id: str, conversation_id: str
    ) -> ConversationDetailView:
        with get_connection(self._db_path) as conn:
            c_row = conn.execute(
                "SELECT conversation_id, workspace_id, title, status, created_at, updated_at "
                "FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            if c_row is None:
                from open_deep_research_app.core.errors import AppError
                raise AppError(
                    code="UI_CONVERSATION_NOT_FOUND", message="Conversation not found.", status_code=404
                )
            if c_row[1] != workspace_id:
                raise cross_workspace_rejected()

            conv = ConversationSummaryView(
                conversation_id=str(c_row[0]),
                workspace_id=str(c_row[1]),
                title=str(c_row[2]) if c_row[2] else None,
                status=str(c_row[3]),
                created_at=datetime.fromisoformat(c_row[4]) if c_row[4] else datetime.now(),
                updated_at=datetime.fromisoformat(c_row[5]) if c_row[5] else None,
            )

            messages = self._get_messages(conversation_id, conn)
            qa_runs = self._get_qa_runs(conversation_id, conn)

        return ConversationDetailView(
            conversation=conv,
            messages=messages,
            qa_runs=qa_runs,
            latest_qa_run=qa_runs[0] if qa_runs else None,
        )

    def _get_messages(self, conversation_id: str, conn) -> list[MessageView]:
        m_rows = conn.execute(
            "SELECT message_id, conversation_id, role, content, created_at, "
            "COALESCE((SELECT qa_run_id FROM qa_runs qr WHERE qr.assistant_message_id = m.message_id OR qr.user_message_id = m.message_id LIMIT 1), NULL) AS qa_run_id "
            "FROM messages m WHERE conversation_id = ? ORDER BY created_at ASC LIMIT 200",
            (conversation_id,),
        ).fetchall()

        messages: list[MessageView] = []
        for mr in m_rows:
            msg_id = str(mr[0])
            citations = self._get_message_citations(msg_id, conn)
            messages.append(MessageView(
                message_id=msg_id,
                conversation_id=str(mr[1]),
                role=str(mr[2]),
                content=str(mr[3] or ""),
                created_at=datetime.fromisoformat(mr[4]) if mr[4] else datetime.now(),
                citations=citations,
                qa_run_id=str(mr[5]) if mr[5] else None,
                metadata={},
            ))
        return messages

    @staticmethod
    def _get_message_citations(message_id: str, conn) -> list[MessageCitationView]:
        c_rows = conn.execute(
            "SELECT citation_id, assistant_message_id AS message_id, citation_index, chunk_id, "
            "document_id, workspace_source_id, source_title, source_type, "
            "source_url, page_num, section_title, text_snapshot, parent_chunk_id, "
            "global_evidence_ref "
            "FROM message_citations WHERE assistant_message_id = ? ORDER BY citation_index LIMIT 100",
            (message_id,),
        ).fetchall()
        citations: list[MessageCitationView] = []
        for cr in c_rows:
            citations.append(MessageCitationView(
                citation_id=str(cr[0]),
                message_id=str(cr[1]),
                chunk_id=str(cr[3]) if cr[3] else None,
                source_title=str(cr[6]) if len(cr) > 6 and cr[6] else None,
                global_evidence_ref=str(cr[13]) if len(cr) > 13 and cr[13] else None,
                metadata={"citation_index": int(cr[2]) if cr[2] is not None else None},
            ))
        return citations

    @staticmethod
    def _get_qa_runs(conversation_id: str, conn) -> list[QARunSummaryView]:
        q_rows = conn.execute(
            "SELECT qa_run_id, conversation_id, status, user_message_id, assistant_message_id, "
            "insufficient_evidence, error_code, error_message, created_at, updated_at "
            "FROM qa_runs WHERE conversation_id = ? ORDER BY created_at DESC LIMIT 20",
            (conversation_id,),
        ).fetchall()
        runs: list[QARunSummaryView] = []
        for qr in q_rows:
            runs.append(QARunSummaryView(
                qa_run_id=str(qr[0]),
                conversation_id=str(qr[1]),
                status=str(qr[2]),
                user_message_id=str(qr[3]) if qr[3] else None,
                assistant_message_id=str(qr[4]) if qr[4] else None,
                citation_count=0,
                insufficient_evidence=bool(qr[5]),
                error_code=str(qr[6]) if qr[6] else None,
                error_message=str(qr[7]) if qr[7] else None,
                created_at=datetime.fromisoformat(qr[8]) if qr[8] else datetime.now(),
                updated_at=datetime.fromisoformat(qr[9]) if qr[9] else None,
            ))
        return runs
