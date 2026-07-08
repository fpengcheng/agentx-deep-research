from open_deep_research.evidence.document_models import EvidenceChunkRecord
from open_deep_research_app.ui_read_models.application.chunk_inspector_service import (
    ChunkInspectorService,
)


def test_chunk_inspector_exposes_flat_table_metadata_as_structured_payload():
    chunk = EvidenceChunkRecord(
        chunk_id="chunk-table",
        document_id="doc-table",
        text="<tr><td>SSSD</td><td>0.748</td></tr>",
        token_count=12,
        chunk_hash="hash",
        created_at="2026-07-07T00:00:00Z",
        metadata={
            "table_count": 1,
            "table_columns": [["Model", "NorPool", "Caiso"]],
            "table_rows": [[["SSSD", "0.748", "0.208"], ["D'VAE", "0.765", "0.238"]]],
            "table_id": "doc-table_Tabc123",
            "table_part_index": 1,
            "table_part_count": 4,
            "table_row_range": [2, 4],
            "table_full_row_count": 12,
            "table_full_column_count": 3,
            "media_split_part_index": 1,
            "media_split_part_count": 4,
        },
    )

    payload = ChunkInspectorService._structured_payload(chunk)
    markdown = ChunkInspectorService._markdown_payload(chunk)

    assert payload["table"]["source"] == "metadata_table_fields"
    assert payload["table"]["columns"] == ["Model", "NorPool", "Caiso"]
    assert payload["table"]["rows"] == [["SSSD", "0.748", "0.208"], ["D'VAE", "0.765", "0.238"]]
    assert payload["table"]["table_id"] == "doc-table_Tabc123"
    assert payload["table"]["part_index"] == 1
    assert payload["table"]["part_count"] == 4
    assert payload["table"]["row_range"] == [2, 4]
    assert payload["table"]["full_row_count"] == 12
    assert payload["table"]["split_part_index"] == 1
    assert "| Model | NorPool | Caiso |" in markdown
    assert "| SSSD | 0.748 | 0.208 |" in markdown
