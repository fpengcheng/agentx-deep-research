from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord
from open_deep_research.writer.citation_renderer import (
    CitationReference,
    CitationRenderer,
    format_references,
)


def _reference(
    chunk_id: str,
    *,
    page_num: int | None = None,
    section_path: list[str] | None = None,
) -> CitationReference:
    return CitationReference(
        number=0,
        chunk_id=chunk_id,
        document_id=f"DOC_{chunk_id}",
        title=f"{chunk_id}.pdf",
        url=f"https://example.com/{chunk_id}",
        source_family="official_doc",
        page_num=page_num,
        section_title=(section_path or [None])[-1],
        section_path=section_path or [],
        content=f"{chunk_id} content",
        similarity=0.9,
    )


def test_render_enhanced_with_page_and_section():
    refs = [
        _reference("abc", page_num=3, section_path=["Intro", "Results"]),
        _reference("def", page_num=7, section_path=["Appendix"]),
    ]
    renderer = CitationRenderer()

    rendered, rich_refs = renderer.render_enhanced(
        "Some text [[cite:abc]] and more [[cite:def]]",
        refs,
    )

    assert "Some text [1] and more [2]" in rendered
    assert "**References:**" in rendered
    assert "[1] abc.pdf, p.3, Intro > Results" in rendered
    assert rich_refs[0]["page"] == 3
    assert rich_refs[0]["section_path"] == ["Intro", "Results"]
    assert rich_refs[1]["citation_text"] == "[2] def.pdf, p.7, Appendix"


def test_render_enhanced_keeps_missing_marker_unchanged():
    refs = [_reference("abc", page_num=3)]
    renderer = CitationRenderer()

    rendered, rich_refs = renderer.render_enhanced(
        "[[cite:abc]] and [[cite:MISSING]]",
        refs,
        append_references=False,
    )

    assert rendered == "[1] and [[cite:MISSING]]"
    assert len(rich_refs) == 1


def test_build_references_from_context_accepts_chunk_retrieval_matches():
    document = DocumentRecord(
        document_id="DOC_MATCH",
        canonical_url="https://example.com/doc",
        original_url="https://example.com/doc",
        title="doc.pdf",
        domain="example.com",
        source_family="official_doc",
        fetched_at="2026-06-08T00:00:00+00:00",
        content_type="text/plain",
        content_hash="hash-doc",
        parser_version="test",
    )
    chunk = EvidenceChunkRecord(
        chunk_id="CHUNK_MATCH",
        document_id="DOC_MATCH",
        text="Match content for citation preview.",
        section_title="Results",
        page_num=4,
        token_count=5,
        chunk_hash="hash-chunk",
        created_at="2026-06-08T00:00:00+00:00",
        metadata={
            "bbox": [1.0, 2.0, 3.0, 4.0],
            "positions": [[4, 1.0, 2.0, 3.0, 4.0]],
            "section_path": ["Intro", "Results"],
        },
    )

    class Match:
        def __init__(self) -> None:
            self.chunk = chunk
            self.document = document
            self.final_score = 0.87

    references = CitationRenderer.build_references_from_context([Match()])

    assert len(references) == 1
    assert references[0].document_name == "doc.pdf"
    assert references[0].bbox == [1.0, 2.0, 3.0, 4.0]
    assert references[0].positions == [[4, 1.0, 2.0, 3.0, 4.0]]
    assert references[0].section_path == ["Intro", "Results"]
    assert references[0].similarity == 0.87


def test_format_references_can_include_section_and_bbox():
    reference = _reference("abc", page_num=3, section_path=["Intro", "Results"])
    reference.bbox = [1.0, 2.0, 3.0, 4.0]

    formatted = format_references(
        [reference],
        include_page=True,
        include_section=True,
        include_bbox=True,
    )

    assert "p. 3" in formatted
    assert "Intro > Results" in formatted
    assert "bbox [1.0, 2.0, 3.0, 4.0]" in formatted
