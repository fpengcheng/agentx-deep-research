"""Phase 3 citation validation and rendering."""

from __future__ import annotations

from open_deep_research.writer.citation_renderer import (
    CitationReference,
    CitationRenderer,
    extract_chunk_citation_markers,
)
from open_deep_research_app.core.errors import AppError
from open_deep_research_app.qa.domain.errors import (
    CITATION_INVALID,
    CITATION_NOT_IN_EVIDENCE_PACK,
    CITATION_UNSAFE,
)
from open_deep_research_app.qa.domain.models import MessageCitationRecord, QAAnswerDraft


class CitationService:
    def __init__(self) -> None:
        self.renderer = CitationRenderer(
            include_page_numbers=True,
            include_section_path=True,
        )

    def validate_and_render(
        self,
        *,
        answer_markdown: str,
        evidence_pack,
        assistant_message_id: str,
        created_at: str,
    ) -> tuple[str, list[dict], list[MessageCitationRecord]]:
        evidence_by_chunk = {
            item.chunk_id: item for item in evidence_pack.selected_chunks
        }
        markers = extract_chunk_citation_markers(answer_markdown)
        if evidence_by_chunk and not markers:
            raise AppError(
                code=CITATION_INVALID,
                message="Answer must cite the current EvidencePack when evidence is available.",
                status_code=500,
            )
        invalid_markers = [marker for marker in markers if marker not in evidence_by_chunk]
        if invalid_markers:
            raise AppError(
                code=CITATION_NOT_IN_EVIDENCE_PACK,
                message="Answer contains citations outside the current EvidencePack.",
                status_code=500,
                details={"invalid_markers": invalid_markers},
            )
        unsafe_markers = [
            marker
            for marker in markers
            if not evidence_by_chunk[marker].citation_safe
        ]
        if unsafe_markers:
            raise AppError(
                code=CITATION_UNSAFE,
                message="Answer cites chunks that are not citation-safe.",
                status_code=500,
                details={"unsafe_markers": unsafe_markers},
            )

        references = [
            CitationReference(
                number=index,
                chunk_id=item.chunk_id,
                document_id=item.document_id,
                title=item.source_title,
                url=item.source_url,
                source_family=item.source_type or "unknown",
                page_num=item.page_num,
                section_title=item.section_title,
                content=item.text,
                similarity=item.score.final or 0.0,
                source_gate_passed=item.citation_safe,
            )
            for index, item in enumerate(evidence_pack.selected_chunks, start=1)
        ]
        rendered_text, rich_refs = self.renderer.render_enhanced(
            answer_markdown,
            references,
            append_references=False,
        )

        citations: list[MessageCitationRecord] = []
        for index, rich_ref in enumerate(rich_refs, start=1):
            item = evidence_by_chunk.get(str(rich_ref["id"]))
            if item is None:
                raise AppError(
                    code=CITATION_INVALID,
                    message="Rendered citation could not be matched back to the EvidencePack.",
                    status_code=500,
                )
            citations.append(
                MessageCitationRecord(
                    citation_id=f"{assistant_message_id}:{index}",
                    assistant_message_id=assistant_message_id,
                    citation_index=index,
                    chunk_id=item.chunk_id,
                    document_id=item.document_id,
                    workspace_source_id=item.workspace_source_id,
                    source_title=item.source_title,
                    source_type=item.source_type,
                    source_url=item.source_url,
                    page_num=item.page_num,
                    section_title=item.section_title,
                    text_snapshot=item.text,
                    parent_chunk_id=item.parent_chunk_id,
                    global_evidence_ref=item.global_evidence_ref,
                    created_at=created_at,
                )
            )
        return rendered_text, rich_refs, citations

    def repair_once(self, *, evidence_pack) -> QAAnswerDraft:
        safe_items = [item for item in evidence_pack.selected_chunks if item.citation_safe]
        report_scoped = str(evidence_pack.retrieval_profile).startswith("report_scoped")
        if not safe_items:
            return QAAnswerDraft(
                answer_markdown=(
                    "当前报告证据不足以支持该结论。"
                    if report_scoped
                    else "当前 Workspace 资料不足以支持该结论。"
                ),
                insufficient_evidence=True,
            )

        lines = [
            "根据当前报告证据，可以确认以下信息："
            if report_scoped
            else "根据当前 Workspace 资料，可以确认以下信息："
        ]
        for item in safe_items[:2]:
            snippet = " ".join(item.text.split())
            if len(snippet) > 180:
                snippet = f"{snippet[:177]}..."
            lines.append(f"- {snippet} [[cite:{item.chunk_id}]]")
        return QAAnswerDraft(
            answer_markdown="\n".join(lines),
            insufficient_evidence=False,
        )
