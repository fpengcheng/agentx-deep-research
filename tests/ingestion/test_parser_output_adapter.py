from open_deep_research.ingestion import (
    BlockType,
    DocumentBlock,
    GenericParserOutput,
    LayoutType,
    ParserOutputAdapter,
)


def test_parser_output_adapter_from_dict_list():
    adapter = ParserOutputAdapter()
    blocks = adapter.adapt(
        [
            {
                "text": "Figure content",
                "doc_type_kwd": "image",
                "layout_type": "figure",
                "page_number": 3,
                "x0": 1,
                "x1": 2,
                "top": 3,
                "bottom": 4,
                "positions": [[3, 1, 2, 3, 4]],
            }
        ],
        document_id="DOC1",
        parser_name_override="deepdoc_pdf",
    )

    assert len(blocks) == 1
    assert blocks[0].document_id == "DOC1"
    assert blocks[0].block_type == BlockType.IMAGE
    assert blocks[0].layout_type == LayoutType.FIGURE
    assert blocks[0].page_num == 3
    assert blocks[0].positions[0].to_list() == [3, 1.0, 2.0, 3.0, 4.0]


def test_parser_output_adapter_normalizes_existing_blocks():
    adapter = ParserOutputAdapter()
    blocks = [
        DocumentBlock(
            block_id="B1",
            block_type=BlockType.TEXT,
            text="",
            image_ref="IMG_1",
            layout_type=LayoutType.FIGURE,
        )
    ]

    normalized = adapter.adapt(
        blocks,
        document_id="DOC2",
        source_url="https://example.com",
    )

    assert normalized[0].document_id == "DOC2"
    assert normalized[0].source_url == "https://example.com"
    assert normalized[0].block_type == BlockType.IMAGE


def test_extract_from_position_tagged_text():
    blocks = ParserOutputAdapter.extract_from_position_tagged_text(
        "@@1\t10\t20\t30\t40##Hello world",
        "DOC3",
        parser_name="pdf_parser",
    )

    assert len(blocks) == 1
    assert blocks[0].document_id == "DOC3"
    assert blocks[0].page_num == 1
    assert blocks[0].positions[0].to_list() == [1, 10.0, 20.0, 30.0, 40.0]


def test_adapter_accepts_protocol_style_output():
    adapter = ParserOutputAdapter()
    output = GenericParserOutput(
        blocks=[
            DocumentBlock(
                block_id="B2",
                block_type=BlockType.PARAGRAPH,
                text="Paragraph",
            )
        ],
        parser_name="html_parser",
    )

    blocks = adapter.adapt(output, document_id="DOC4")

    assert len(blocks) == 1
    assert blocks[0].document_id == "DOC4"
    assert blocks[0].parser_name == "html_parser"
