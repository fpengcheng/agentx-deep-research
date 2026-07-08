from open_deep_research.ingestion import BlockType, HTMLParser


def test_html_parser_preserves_tables_and_filters_boilerplate():
    parsed = HTMLParser().parse(
        """
        <html>
          <head><title>RAG Metrics</title></head>
          <body>
            <header>Global header should be removed</header>
            <nav>Navigation should be removed</nav>
            <main>
              <h1>RAG Evaluation</h1>
              <p>Structured blocks preserve section-aware evidence.</p>
              <table>
                <thead><tr><th>Metric</th><th>Value</th></tr></thead>
                <tbody><tr><td>Recall@10</td><td>0.78</td></tr></tbody>
              </table>
            </main>
            <footer>Copyright boilerplate should be removed</footer>
            <script>console.log("drop me")</script>
          </body>
        </html>
        """
    )

    block_types = [block.block_type for block in parsed.blocks]

    assert parsed.title == "RAG Metrics"
    assert BlockType.HEADING in block_types
    assert BlockType.PARAGRAPH in block_types
    assert BlockType.TABLE in block_types
    assert "Recall@10" in parsed.clean_text
    assert "Global header should be removed" not in parsed.clean_text
    assert "Navigation should be removed" not in parsed.clean_text
    assert "Copyright boilerplate should be removed" not in parsed.clean_text
    assert parsed.parse_quality is not None
    assert parsed.parse_quality.table_block_count == 1
    assert parsed.metadata["structured_blocks"]
    assert parsed.metadata["parse_quality"]["table_block_count"] == 1
