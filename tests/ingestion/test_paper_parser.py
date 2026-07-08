import fitz

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    LayoutType,
    Position,
)
from open_deep_research.ingestion.html_parser import ParsedDocument
from open_deep_research.ingestion.paper_parser import (
    PAPER_STRUCTURE_VERSION,
    PaperStructureExtractor,
)
from open_deep_research.ingestion.pdf_parser import _likely_scientific_paper
from open_deep_research.ingestion.unified_parser import UnifiedDocumentParser


class FakeDeepDocParser:
    parser_version = "fake-deepdoc"

    def __init__(self):
        self.parser_modes = []

    def availability_status(self):
        return {"available": True}

    def parse_file(self, path, *, content_type=None, parser_mode=None):
        del path
        self.parser_modes.append(parser_mode)
        blocks = [
            DocumentBlock(
                block_id="b0",
                block_type=BlockType.TITLE,
                layout_type=LayoutType.TITLE,
                text="A Robust Method for Evidence-Aware Deep Research",
            ),
            DocumentBlock(block_id="b1", block_type=BlockType.TEXT, text="Alice Researcher"),
            DocumentBlock(block_id="b2", block_type=BlockType.TEXT, text="Abstract"),
            DocumentBlock(
                block_id="b3",
                block_type=BlockType.TEXT,
                text=(
                    "This paper studies evidence-aware deep research systems with document "
                    "parsing, retrieval, verification, and long-form synthesis. The method "
                    "improves robustness on scientific reports and academic PDFs."
                ),
            ),
            DocumentBlock(block_id="b4", block_type=BlockType.TEXT, text="References"),
            DocumentBlock(block_id="b5", block_type=BlockType.TEXT, text="[1] Example paper."),
        ]
        return ParsedDocument(
            title=None,
            clean_text="\n\n".join(block.text for block in blocks),
            content_type=content_type or "application/pdf",
            blocks=blocks,
            metadata={
                "pdf_parse_trace": {
                    "selected_parser": "fake-deepdoc",
                    "parser_mode": parser_mode,
                }
            },
        )


def test_paper_structure_extractor_marks_title_authors_abstract_and_references():
    blocks = [
        DocumentBlock(
            block_id="b0",
            block_type=BlockType.TITLE,
            layout_type=LayoutType.TITLE,
            text="A Robust Method for Evidence-Aware Deep Research",
        ),
        DocumentBlock(
            block_id="b1",
            block_type=BlockType.TEXT,
            text="Alice Researcher, Bob Scientist",
        ),
        DocumentBlock(block_id="b2", block_type=BlockType.TEXT, text="Abstract"),
        DocumentBlock(
            block_id="b3",
            block_type=BlockType.TEXT,
            text=(
                "This paper studies evidence-aware deep research systems with document "
                "parsing, retrieval, verification, and long-form synthesis. The method "
                "improves robustness on scientific reports and academic PDFs."
            ),
        ),
        DocumentBlock(block_id="b4", block_type=BlockType.TEXT, text="1 Introduction"),
        DocumentBlock(
            block_id="b5",
            block_type=BlockType.TEXT,
            text="Document layout and citation structure are central to research quality.",
        ),
        DocumentBlock(block_id="b6", block_type=BlockType.TEXT, text="References"),
        DocumentBlock(block_id="b7", block_type=BlockType.TEXT, text="[1] Example paper."),
    ]
    parsed = ParsedDocument(
        title=None,
        clean_text="\n\n".join(block.text for block in blocks),
        content_type="application/pdf",
        blocks=blocks,
        metadata={"pdf_parse_trace": {"inspection": {"likely_scientific_paper": True}}},
    )

    result = PaperStructureExtractor().apply(parsed)

    assert result.metadata["paper_structure"]["is_paper"] is True
    assert result.metadata["paper_structure"]["title"] == (
        "A Robust Method for Evidence-Aware Deep Research"
    )
    assert result.metadata["paper_structure"]["authors"] == ["Alice Researcher, Bob Scientist"]
    assert result.blocks[3].block_type == BlockType.ABSTRACT
    assert result.blocks[3].section_path == ["Abstract"]
    assert result.blocks[3].metadata["important_kwd"] == [
        "abstract",
        "summary",
        "summarize",
        "总结",
        "概括",
    ]
    assert result.blocks[4].block_type == BlockType.HEADING
    assert result.blocks[5].section_path == ["Introduction"]
    assert result.blocks[6].metadata["paper.role"] == "references_heading"
    assert result.blocks[7].block_type == BlockType.REFERENCE
    assert result.parse_quality.parser == PAPER_STRUCTURE_VERSION


def test_paper_structure_extractor_accepts_chinese_abstract_without_references():
    blocks = [
        DocumentBlock(
            block_id="b0",
            block_type=BlockType.TITLE,
            layout_type=LayoutType.TITLE,
            text="从隐私伦理视角看Clearview AI 人脸数据库事件",
        ),
        DocumentBlock(block_id="b1", block_type=BlockType.TEXT, text="摘要"),
        DocumentBlock(
            block_id="b2",
            block_type=BlockType.TEXT,
            text=(
                "本文围绕人工智能治理中的人脸识别数据库展开分析，讨论公开照片抓取、"
                "生物识别模板生成、执法使用边界、隐私控制权和技术治理责任。文章进一步"
                "比较企业创新、公共安全和个人权利之间的冲突，并提出制度化治理路径。"
            ),
        ),
        DocumentBlock(block_id="b3", block_type=BlockType.TEXT, text="关键词：人工智能治理；隐私伦理"),
        DocumentBlock(block_id="b4", block_type=BlockType.TEXT, text="1. 引言"),
    ]
    parsed = ParsedDocument(
        title=None,
        clean_text="\n\n".join(block.text for block in blocks),
        content_type="application/pdf",
        blocks=blocks,
        metadata={"pdf_parse_trace": {"inspection": {"likely_scientific_paper": True}}},
    )

    result = PaperStructureExtractor().apply(parsed)

    assert result.metadata["paper_structure"]["is_paper"] is True
    assert result.blocks[2].block_type == BlockType.ABSTRACT
    assert result.blocks[2].section_path == ["Abstract"]
    assert result.blocks[4].metadata["paper.role"] == "section_heading"


def test_paper_structure_recovers_two_column_abstract_body_from_positions():
    blocks = [
        DocumentBlock(
            block_id="b0",
            block_type=BlockType.TITLE,
            layout_type=LayoutType.TITLE,
            text="从隐私伦理视角看Clearview AI 人脸数据库事件",
            positions=[Position(page_num=1, x0=120, x1=460, top=110, bottom=150)],
        ),
        DocumentBlock(
            block_id="b1",
            block_type=BlockType.TEXT,
            layout_type=LayoutType.TITLE,
            text="摘要",
            positions=[Position(page_num=1, x0=155, x1=181, top=217, bottom=229)],
        ),
        DocumentBlock(
            block_id="b2",
            block_type=BlockType.TEXT,
            layout_type=LayoutType.TITLE,
            text="1. 引言",
            positions=[Position(page_num=1, x0=308, x1=545, top=217, bottom=247)],
        ),
        DocumentBlock(
            block_id="b3",
            block_type=BlockType.TEXT,
            text="本文围绕人工智能治理中的人脸识别数据库展开分析，讨论公开照片抓取。",
            positions=[Position(page_num=1, x0=72, x1=287, top=246, bottom=257)],
        ),
        DocumentBlock(
            block_id="b4",
            block_type=BlockType.TEXT,
            text="右栏引言内容不应进入摘要。",
            positions=[Position(page_num=1, x0=328, x1=545, top=259, bottom=270)],
        ),
        DocumentBlock(
            block_id="b5",
            block_type=BlockType.TEXT,
            text="文章比较企业创新、公共安全和个人权利之间的冲突，并提出制度化治理路径。",
            positions=[Position(page_num=1, x0=72, x1=287, top=295, bottom=306)],
        ),
    ]
    parsed = ParsedDocument(
        title=None,
        clean_text="\n\n".join(block.text for block in blocks),
        content_type="application/pdf",
        blocks=blocks,
        metadata={"pdf_parse_trace": {"inspection": {"likely_scientific_paper": True}}},
    )

    result = PaperStructureExtractor().apply(parsed)

    assert result.metadata["paper_structure"]["is_paper"] is True
    assert result.blocks[1].block_type == BlockType.ABSTRACT
    assert "人脸识别数据库" in result.blocks[1].text
    assert "右栏引言" not in result.blocks[1].text
    assert result.blocks[1].metadata["paper.abstract_heading_text"] == "摘要"


def test_pdf_inspection_detects_chinese_paper_signals():
    text = "摘要 本文讨论人工智能治理。关键词 隐私伦理。1 引言 背景。2 结果与讨论。"

    assert _likely_scientific_paper(text) is True


def test_unified_parser_applies_paper_structure_to_pdf_fallback(tmp_path):
    pdf_path = tmp_path / "paper.pdf"
    document = fitz.open()
    page = document.new_page(width=620, height=820)
    page.insert_text((72, 72), "A Robust Method for Evidence-Aware Deep Research")
    page.insert_text((72, 104), "Alice Researcher, Bob Scientist")
    page.insert_text((72, 150), "Abstract")
    page.insert_text(
        (72, 180),
        (
            "This paper studies evidence-aware deep research systems with document "
            "parsing, retrieval, verification, and long-form synthesis. The method "
            "improves robustness on scientific reports and academic PDFs. "
        )
        * 2,
    )
    page.insert_text((72, 280), "1 Introduction")
    page.insert_text(
        (72, 310),
        "Methods, results, DOI signals, journal evidence, and references indicate a scientific paper.",
    )
    page.insert_text((72, 390), "References")
    page.insert_text((72, 420), "[1] Example paper. doi:10.1234/example.paper")
    document.save(pdf_path)
    document.close()

    parsed = UnifiedDocumentParser(enable_deepdoc_pdf=False).parse_file(
        pdf_path,
        content_type="application/pdf",
    )

    assert parsed.metadata["paper_structure"]["is_paper"] is True
    assert parsed.metadata["paper_structure"]["abstract"]
    assert any(block.block_type == BlockType.ABSTRACT for block in parsed.blocks)
    assert any(block.block_type == BlockType.REFERENCE for block in parsed.blocks)
    assert parsed.metadata["pdf_parse_trace"]["inspection"]["likely_scientific_paper"] is True


def test_unified_parser_uses_deepdoc_paper_mode_for_likely_paper_pdf(tmp_path):
    pdf_path = tmp_path / "paper-deepdoc-mode.pdf"
    document = fitz.open()
    page = document.new_page(width=620, height=820)
    page.insert_text((72, 72), "A Robust Method for Evidence-Aware Deep Research")
    page.insert_text((72, 104), "Alice Researcher, Bob Scientist")
    page.insert_text((72, 150), "Abstract")
    page.insert_text(
        (72, 180),
        (
            "This paper studies evidence-aware deep research systems with document "
            "parsing, retrieval, verification, and long-form synthesis. The method "
            "improves robustness on scientific reports and academic PDFs. "
        )
        * 2,
    )
    page.insert_text((72, 300), "References")
    page.insert_text((72, 330), "[1] Example paper. doi:10.1234/example.paper")
    document.save(pdf_path)
    document.close()

    fake_deepdoc = FakeDeepDocParser()
    parsed = UnifiedDocumentParser(deepdoc_parser=fake_deepdoc).parse_file(
        pdf_path,
        content_type="application/pdf",
    )

    assert fake_deepdoc.parser_modes == ["paper"]
    assert parsed.metadata["pdf_parse_trace"]["parser_attempts"][0]["parser_mode"] == "paper"
    assert parsed.metadata["paper_structure"]["is_paper"] is True
