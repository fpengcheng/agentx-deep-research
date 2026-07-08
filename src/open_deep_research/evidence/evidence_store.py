"""SQLite-backed evidence memory store."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from open_deep_research.evidence.document_models import (
    ChunkEmbeddingRecord,
    ChunkScoreRecord,
    ClaimRecord,
    ClaimSupportRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    RetrievalEventRecord,
)
from open_deep_research.retrieval_text_fields import (
    fts_text_for_chunk,
    retrieval_text_from_chunk,
)

_SOURCE_FAMILIES = {
    "web",
    "news",
    "academic_preprint",
    "peer_reviewed_journal",
    "official_doc",
    "company_doc",
    "code",
    "local",
    "local_file",
    "unknown",
}


def _stable_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _domain_from_url(url: str) -> str | None:
    if not url:
        return None
    parsed = urlparse(url)
    return parsed.netloc or None


def _document_id_from_chunk_id(chunk_id: str) -> str | None:
    if "_C" in chunk_id:
        return chunk_id.split("_C", 1)[0]
    if "_P" in chunk_id:
        return chunk_id.split("_P", 1)[0]
    return None


def _normalized_source_family(value: Any) -> str:
    normalized = str(value or "unknown").strip()
    if normalized == "local_file":
        normalized = "local"
    return normalized if normalized in _SOURCE_FAMILIES else "unknown"


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class EvidenceStore:
    """Persistence layer for evidence, retrieval, and compression records."""

    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _serialize_metadata(metadata: dict[str, Any] | None) -> str | None:
        if not metadata:
            return None
        return json.dumps(metadata, ensure_ascii=False, sort_keys=True)

    @staticmethod
    def _serialize_json(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    @staticmethod
    def _default_query_constraint_trace(event: RetrievalEventRecord) -> dict[str, Any]:
        return {
            "query": event.query,
            "constraints": {},
            "selected_providers": [event.provider] if event.provider else [],
            "blocked_providers": [],
            "source_policy": None,
            "source_family_requested": list(event.source_family_requested),
            "source_family_allowed": list(event.source_family_allowed),
            "rationale": "No explicit query constraints recorded for this retrieval event.",
        }

    @classmethod
    def _retrieval_event_metadata(cls, event: RetrievalEventRecord) -> dict[str, Any]:
        metadata = dict(event.metadata or {})
        if isinstance(metadata.get("query_constraint_trace"), dict):
            return metadata
        retrieval_trace = metadata.get("retrieval_trace")
        if isinstance(retrieval_trace, dict) and isinstance(
            retrieval_trace.get("query_constraint_trace"),
            dict,
        ):
            metadata["query_constraint_trace"] = retrieval_trace[
                "query_constraint_trace"
            ]
            return metadata
        metadata["query_constraint_trace"] = cls._default_query_constraint_trace(event)
        return metadata

    @staticmethod
    def _deserialize_json(value: str | None, fallback: Any) -> Any:
        if not value:
            return fallback
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return fallback

    @staticmethod
    def _deserialize_row(row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        raw_metadata = payload.get("metadata")
        if raw_metadata:
            try:
                payload["metadata"] = json.loads(raw_metadata)
            except json.JSONDecodeError:
                payload["metadata"] = {}
        else:
            payload["metadata"] = {}
        return payload

    def _initialize(self) -> None:
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT,
                    query TEXT,
                    source_url TEXT,
                    title TEXT,
                    chunk_text TEXT,
                    summary TEXT,
                    search_provider TEXT,
                    retrieval_status TEXT,
                    evidence_quality TEXT,
                    evidence_quality_reason TEXT,
                    is_external_source INTEGER DEFAULT 1,
                    selected_stage TEXT,
                    selected_for_writer INTEGER DEFAULT 0,
                    relevance_score REAL,
                    mmr_score REAL,
                    embedding_path TEXT,
                    score REAL,
                    used_count INTEGER DEFAULT 0,
                    created_at TEXT,
                    metadata TEXT
                )
                """
            )
            self._ensure_evidence_columns(cursor)
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS retrieval_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT,
                    query TEXT,
                    provider TEXT,
                    retrieval_status TEXT,
                    fallback_used INTEGER DEFAULT 0,
                    source_count INTEGER DEFAULT 0,
                    effective_source_count INTEGER DEFAULT 0,
                    search_errors TEXT,
                    created_at TEXT
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS compression_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT,
                    query TEXT,
                    raw_tokens INTEGER,
                    compressed_tokens INTEGER,
                    compression_ratio REAL,
                    raw_chunks INTEGER,
                    selected_chunks INTEGER,
                    strategy TEXT,
                    created_at TEXT
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    canonical_url TEXT,
                    original_url TEXT,
                    title TEXT,
                    domain TEXT,
                    source_family TEXT,
                    source_subtype TEXT,
                    publisher TEXT,
                    authors_json TEXT,
                    published_at TEXT,
                    fetched_at TEXT NOT NULL,
                    content_type TEXT,
                    content_hash TEXT NOT NULL,
                    parser_version TEXT NOT NULL,
                    raw_path TEXT,
                    clean_text_path TEXT,
                    credibility_score REAL DEFAULT 0.0,
                    freshness_score REAL DEFAULT 0.0,
                    source_constraint_score REAL DEFAULT 0.0,
                    citation_safe INTEGER DEFAULT 0,
                    source_quality_tier TEXT,
                    language TEXT,
                    classification_confidence REAL DEFAULT 0.0,
                    classification_reason TEXT,
                    metadata_warnings_json TEXT,
                    metadata_json TEXT
                )
                """
            )
            self._ensure_document_columns(cursor)
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS evidence_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    text TEXT NOT NULL,
                    section_title TEXT,
                    page_num INTEGER,
                    char_start INTEGER,
                    char_end INTEGER,
                    token_count INTEGER NOT NULL,
                    chunk_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    metadata_json TEXT,
                    FOREIGN KEY(document_id) REFERENCES documents(document_id)
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS chunk_embeddings (
                    chunk_id TEXT NOT NULL,
                    embedding_provider TEXT NOT NULL,
                    embedding_model TEXT NOT NULL,
                    embedding_dimension INTEGER NOT NULL,
                    vector_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    embedding_text_hash TEXT,
                    PRIMARY KEY (chunk_id, embedding_provider, embedding_model),
                    FOREIGN KEY(chunk_id) REFERENCES evidence_chunks(chunk_id)
                )
                """
            )
            self._ensure_chunk_embedding_columns(cursor)
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS retrieval_events (
                    event_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    task_id TEXT,
                    query TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    source_family_requested_json TEXT,
                    source_family_allowed_json TEXT,
                    timestamp TEXT NOT NULL,
                    num_candidates INTEGER DEFAULT 0,
                    num_fetched INTEGER DEFAULT 0,
                    num_documents_written INTEGER DEFAULT 0,
                    num_chunks_written INTEGER DEFAULT 0,
                    failure_reason TEXT,
                    metadata_json TEXT
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS chunk_scores (
                    score_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    chunk_id TEXT NOT NULL,
                    event_id TEXT,
                    task_id TEXT,
                    relevance_score REAL DEFAULT 0.0,
                    bm25_score REAL DEFAULT 0.0,
                    bm25_raw REAL,
                    bm25_norm REAL,
                    embedding_score REAL DEFAULT 0.0,
                    embedding_provider TEXT,
                    embedding_is_mock INTEGER,
                    mmr_score REAL DEFAULT 0.0,
                    source_quality_score REAL DEFAULT 0.0,
                    freshness_score REAL DEFAULT 0.0,
                    support_potential_score REAL DEFAULT 0.0,
                    source_constraint_score REAL DEFAULT 0.0,
                    final_score REAL DEFAULT 0.0,
                    final_rank INTEGER,
                    selected_stage TEXT,
                    selected_for_writer INTEGER DEFAULT 0,
                    rationale TEXT,
                    ranking_profile TEXT,
                    score_components_json TEXT,
                    normalization_method TEXT,
                    FOREIGN KEY(chunk_id) REFERENCES evidence_chunks(chunk_id)
                )
                """
            )
            self._ensure_chunk_score_columns(cursor)
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS claims (
                    claim_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    report_id TEXT,
                    section_id TEXT,
                    claim_text TEXT NOT NULL,
                    claim_type TEXT,
                    risk_level TEXT,
                    requires_citation INTEGER DEFAULT 1,
                    required_evidence_count INTEGER DEFAULT 1,
                    created_at TEXT NOT NULL,
                    metadata_json TEXT
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS claim_support (
                    claim_id TEXT NOT NULL,
                    chunk_id TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    support_label TEXT NOT NULL,
                    support_score REAL DEFAULT 0.0,
                    rationale TEXT,
                    verifier_model TEXT,
                    verified_at TEXT NOT NULL,
                    binding_method TEXT,
                    evidence_context_window TEXT,
                    repair_round INTEGER,
                    pre_repair_label TEXT,
                    post_repair_label TEXT,
                    metadata_json TEXT,
                    PRIMARY KEY (claim_id, chunk_id),
                    FOREIGN KEY(claim_id) REFERENCES claims(claim_id),
                    FOREIGN KEY(chunk_id) REFERENCES evidence_chunks(chunk_id)
                )
                """
            )
            self._ensure_claim_support_columns(cursor)
            cursor.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS evidence_chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    document_id UNINDEXED,
                    title,
                    text
                )
                """
            )
            cursor.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS evidence_chunks_fts_v2 USING fts5(
                    chunk_id UNINDEXED,
                    document_id UNINDEXED,
                    title,
                    section,
                    important,
                    caption,
                    table_fields,
                    visual,
                    content,
                    fine_tokens
                )
                """
            )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_url ON documents(canonical_url)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_hash ON documents(content_hash)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_source_family ON documents(source_family)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_citation_safe ON documents(citation_safe)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_language ON documents(language)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_chunks_document_id ON evidence_chunks(document_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_scores_run_task ON chunk_scores(run_id, task_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_scores_chunk_id ON chunk_scores(chunk_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_claims_run_id ON claims(run_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_claim_support_run_claim ON claim_support(run_id, claim_id)")
            cursor.execute(
                "UPDATE documents SET source_family = 'local' WHERE source_family = 'local_file'"
            )
            connection.commit()

    def _ensure_evidence_columns(self, cursor: sqlite3.Cursor) -> None:
        """Backfill newly introduced evidence columns for existing local databases."""

        columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(evidence)").fetchall()
        }
        required_columns = {
            "evidence_quality_reason": "TEXT",
            "selected_stage": "TEXT DEFAULT 'raw'",
            "selected_for_writer": "INTEGER DEFAULT 0",
            "relevance_score": "REAL",
            "mmr_score": "REAL",
            "metadata": "TEXT",
        }
        for column_name, column_type in required_columns.items():
            if column_name not in columns:
                cursor.execute(
                    f"ALTER TABLE evidence ADD COLUMN {column_name} {column_type}"
                )

    def _ensure_document_columns(self, cursor: sqlite3.Cursor) -> None:
        """Backfill source-compliance columns added for citation-safe retrieval."""

        columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(documents)").fetchall()
        }
        required_columns = {
            "citation_safe": "INTEGER DEFAULT 0",
            "source_quality_tier": "TEXT",
            "language": "TEXT",
            "classification_confidence": "REAL DEFAULT 0.0",
            "classification_reason": "TEXT",
            "metadata_warnings_json": "TEXT",
        }
        for column_name, column_type in required_columns.items():
            if column_name not in columns:
                cursor.execute(
                    f"ALTER TABLE documents ADD COLUMN {column_name} {column_type}"
                )

    def _ensure_claim_support_columns(self, cursor: sqlite3.Cursor) -> None:
        """Backfill claim-support columns added after the initial RAG schema."""

        columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(claim_support)").fetchall()
        }
        required_columns = {
            "binding_method": "TEXT",
            "evidence_context_window": "TEXT",
            "repair_round": "INTEGER",
            "pre_repair_label": "TEXT",
            "post_repair_label": "TEXT",
            "metadata_json": "TEXT",
        }
        for column_name, column_type in required_columns.items():
            if column_name not in columns:
                cursor.execute(
                    f"ALTER TABLE claim_support ADD COLUMN {column_name} {column_type}"
                )

    def _ensure_chunk_score_columns(self, cursor: sqlite3.Cursor) -> None:
        """Backfill retrieval-score columns added for ranking ablation traces."""

        columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(chunk_scores)").fetchall()
        }
        required_columns = {
            "bm25_raw": "REAL",
            "bm25_norm": "REAL",
            "embedding_provider": "TEXT",
            "embedding_is_mock": "INTEGER",
            "ranking_profile": "TEXT",
            "score_components_json": "TEXT",
            "normalization_method": "TEXT",
        }
        for column_name, column_type in required_columns.items():
            if column_name not in columns:
                cursor.execute(
                    f"ALTER TABLE chunk_scores ADD COLUMN {column_name} {column_type}"
                )

    def _ensure_chunk_embedding_columns(self, cursor: sqlite3.Cursor) -> None:
        """Ensure chunk embedding cache tracks retrieval text versions."""

        columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(chunk_embeddings)").fetchall()
        }
        required_columns = {
            "embedding_text_hash": "TEXT",
        }
        for column_name, column_type in required_columns.items():
            if column_name not in columns:
                cursor.execute(
                    f"ALTER TABLE chunk_embeddings ADD COLUMN {column_name} {column_type}"
                )

    @staticmethod
    def _document_from_row(row: sqlite3.Row | dict[str, Any]) -> DocumentRecord:
        payload = dict(row)
        payload["authors"] = EvidenceStore._deserialize_json(
            payload.pop("authors_json", None),
            [],
        )
        payload["citation_safe"] = bool(payload.get("citation_safe"))
        payload["metadata_warnings"] = EvidenceStore._deserialize_json(
            payload.pop("metadata_warnings_json", None),
            [],
        )
        payload["metadata"] = EvidenceStore._deserialize_json(
            payload.pop("metadata_json", None),
            {},
        )
        return DocumentRecord.model_validate(payload)

    @staticmethod
    def _chunk_from_row(row: sqlite3.Row | dict[str, Any]) -> EvidenceChunkRecord:
        payload = dict(row)
        payload["metadata"] = EvidenceStore._deserialize_json(
            payload.pop("metadata_json", None),
            {},
        )
        return EvidenceChunkRecord.model_validate(payload)

    @staticmethod
    def _chunk_score_from_row(row: sqlite3.Row | dict[str, Any]) -> ChunkScoreRecord:
        payload = dict(row)
        payload["selected_for_writer"] = bool(payload.get("selected_for_writer"))
        if payload.get("embedding_is_mock") is not None:
            payload["embedding_is_mock"] = bool(payload.get("embedding_is_mock"))
        payload["score_components"] = EvidenceStore._deserialize_json(
            payload.pop("score_components_json", None),
            {},
        )
        return ChunkScoreRecord.model_validate(payload)

    @staticmethod
    def _claim_from_row(row: sqlite3.Row | dict[str, Any]) -> ClaimRecord:
        payload = dict(row)
        payload["requires_citation"] = bool(payload.get("requires_citation"))
        payload["metadata"] = EvidenceStore._deserialize_json(
            payload.pop("metadata_json", None),
            {},
        )
        return ClaimRecord.model_validate(payload)

    @staticmethod
    def _claim_support_from_row(row: sqlite3.Row | dict[str, Any]) -> ClaimSupportRecord:
        payload = dict(row)
        payload["metadata"] = EvidenceStore._deserialize_json(
            payload.pop("metadata_json", None),
            {},
        )
        return ClaimSupportRecord.model_validate(payload)

    def write_document(self, document: DocumentRecord) -> None:
        """Insert or update a full-text source document."""

        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO documents (
                    document_id, canonical_url, original_url, title, domain,
                    source_family, source_subtype, publisher, authors_json,
                    published_at, fetched_at, content_type, content_hash,
                    parser_version, raw_path, clean_text_path, credibility_score,
                    freshness_score, source_constraint_score, citation_safe,
                    source_quality_tier, language, classification_confidence,
                    classification_reason, metadata_warnings_json, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document.document_id,
                    document.canonical_url,
                    document.original_url,
                    document.title,
                    document.domain,
                    document.source_family,
                    document.source_subtype,
                    document.publisher,
                    self._serialize_json(document.authors),
                    document.published_at,
                    document.fetched_at,
                    document.content_type,
                    document.content_hash,
                    document.parser_version,
                    document.raw_path,
                    document.clean_text_path,
                    document.credibility_score,
                    document.freshness_score,
                    document.source_constraint_score,
                    1 if document.citation_safe else 0,
                    document.source_quality_tier,
                    document.language,
                    document.classification_confidence,
                    document.classification_reason,
                    self._serialize_json(document.metadata_warnings),
                    self._serialize_json(document.metadata),
                ),
            )
            connection.commit()

    def get_document(self, document_id: str) -> DocumentRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
        return self._document_from_row(row) if row else None

    def get_document_by_url(self, canonical_url: str) -> DocumentRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE canonical_url = ? ORDER BY fetched_at DESC LIMIT 1",
                (canonical_url,),
            ).fetchone()
        return self._document_from_row(row) if row else None

    def get_document_by_hash(self, content_hash: str) -> DocumentRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE content_hash = ? ORDER BY fetched_at DESC LIMIT 1",
                (content_hash,),
            ).fetchone()
        return self._document_from_row(row) if row else None

    def list_documents(self) -> list[DocumentRecord]:
        """Return all persisted source documents."""

        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM documents ORDER BY fetched_at ASC, document_id ASC"
            ).fetchall()
        return [self._document_from_row(row) for row in rows]

    def write_chunks(self, chunks: list[EvidenceChunkRecord]) -> None:
        """Insert or update document-backed evidence chunks and their FTS rows."""

        if not chunks:
            return
        with self._connect() as connection:
            for chunk in chunks:
                connection.execute(
                    """
                    INSERT OR REPLACE INTO evidence_chunks (
                        chunk_id, document_id, text, section_title, page_num,
                        char_start, char_end, token_count, chunk_hash,
                        created_at, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk.chunk_id,
                        chunk.document_id,
                        chunk.text,
                        chunk.section_title,
                        chunk.page_num,
                        chunk.char_start,
                        chunk.char_end,
                        chunk.token_count,
                        chunk.chunk_hash,
                        chunk.created_at,
                        self._serialize_json(chunk.metadata),
                    ),
                )
                title_row = connection.execute(
                    "SELECT title FROM documents WHERE document_id = ?",
                    (chunk.document_id,),
                ).fetchone()
                title = title_row["title"] if title_row else ""
                connection.execute(
                    "DELETE FROM evidence_chunks_fts WHERE chunk_id = ?",
                    (chunk.chunk_id,),
                )
                connection.execute(
                    """
                    INSERT INTO evidence_chunks_fts (chunk_id, document_id, title, text)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        chunk.chunk_id,
                        chunk.document_id,
                        self._normalize_fts_text(title or ""),
                        self._normalize_fts_text(fts_text_for_chunk(chunk)),
                    ),
                )
                fts_v2_fields = self._fts_v2_fields_for_chunk(
                    chunk=chunk,
                    title=title or "",
                )
                connection.execute(
                    "DELETE FROM evidence_chunks_fts_v2 WHERE chunk_id = ?",
                    (chunk.chunk_id,),
                )
                connection.execute(
                    """
                    INSERT INTO evidence_chunks_fts_v2 (
                        chunk_id, document_id, title, section, important, caption,
                        table_fields, visual, content, fine_tokens
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk.chunk_id,
                        chunk.document_id,
                        fts_v2_fields["title"],
                        fts_v2_fields["section"],
                        fts_v2_fields["important"],
                        fts_v2_fields["caption"],
                        fts_v2_fields["table_fields"],
                        fts_v2_fields["visual"],
                        fts_v2_fields["content"],
                        fts_v2_fields["fine_tokens"],
                    ),
                )
            connection.commit()

    def rebuild_chunk_fts(self) -> int:
        """Rebuild chunk FTS tables from persisted chunk metadata."""

        chunks = self.list_chunks()
        with self._connect() as connection:
            connection.execute("DELETE FROM evidence_chunks_fts")
            connection.execute("DELETE FROM evidence_chunks_fts_v2")
            connection.commit()
        self.write_chunks(chunks)
        return len(chunks)

    def _fts_v2_fields_for_chunk(
        self,
        *,
        chunk: EvidenceChunkRecord,
        title: str,
    ) -> dict[str, str]:
        payload = retrieval_text_from_chunk(chunk)
        token_features = payload.get("token_features")
        token_features = token_features if isinstance(token_features, dict) else {}
        metadata = chunk.metadata or {}
        section_path = metadata.get("section_path")
        if isinstance(section_path, list):
            section = " / ".join(str(item) for item in section_path if item)
        else:
            section = str(chunk.section_title or "")

        def values_from_metadata(*keys: str) -> list[str]:
            values: list[str] = []
            for key in keys:
                raw = metadata.get(key)
                candidates = raw if isinstance(raw, list) else [raw]
                for candidate in candidates:
                    if isinstance(candidate, list):
                        values.extend(str(item) for item in candidate if item)
                    elif isinstance(candidate, dict):
                        values.append(json.dumps(candidate, ensure_ascii=False, sort_keys=True))
                    elif candidate:
                        values.append(str(candidate))
            return values

        def values_from_features(*keys: str) -> list[str]:
            values: list[str] = []
            for key in keys:
                raw = token_features.get(key)
                if isinstance(raw, list):
                    values.extend(str(item) for item in raw if item)
            return values

        important_terms = payload.get("important_terms")
        important: list[str] = []
        if isinstance(important_terms, list):
            important.extend(str(item) for item in important_terms if item)
        important.extend(values_from_metadata("important_kwd"))
        important.extend(values_from_features("important_kwd", "important_tks", "entity_tks"))
        caption = values_from_metadata("caption_texts", "table_sources")
        table_fields = [
            *values_from_metadata("table_columns"),
            *values_from_features("table_tks", "numeric_tks"),
        ]
        visual = [
            *values_from_metadata(
                "media_descriptions",
                "visual_kinds",
                "visible_text",
                "visual_data_points",
                "visual_axes_labels",
                "visual_legend_labels",
                "visual_units",
            ),
            *values_from_features("visual_tks"),
        ]
        fine_tokens = values_from_features(
            "title_sm_tks",
            "content_sm_ltks",
            "section_tks",
        )
        return {
            "title": self._normalize_fts_text(title),
            "section": self._normalize_fts_text(section),
            "important": self._normalize_fts_text(" ".join(important)),
            "caption": self._normalize_fts_text(" ".join(caption)),
            "table_fields": self._normalize_fts_text(" ".join(table_fields)),
            "visual": self._normalize_fts_text(" ".join(visual)),
            "content": self._normalize_fts_text(fts_text_for_chunk(chunk)),
            "fine_tokens": self._normalize_fts_text(" ".join(fine_tokens)),
        }

    def get_chunks_by_document(self, document_id: str) -> list[EvidenceChunkRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM evidence_chunks WHERE document_id = ? ORDER BY chunk_id ASC",
                (document_id,),
            ).fetchall()
        return [self._chunk_from_row(row) for row in rows]

    def get_chunk(self, chunk_id: str) -> EvidenceChunkRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM evidence_chunks WHERE chunk_id = ?",
                (chunk_id,),
            ).fetchone()
        return self._chunk_from_row(row) if row else None

    def get_parent_chunk(self, chunk: EvidenceChunkRecord) -> EvidenceChunkRecord | None:
        """Return the parent chunk referenced by a child chunk, when present."""

        parent_chunk_id = chunk.metadata.get("parent_chunk_id")
        if not parent_chunk_id:
            return None
        return self.get_chunk(str(parent_chunk_id))

    def get_sibling_chunks(self, chunk: EvidenceChunkRecord) -> list[EvidenceChunkRecord]:
        """Return chunks that share the same parent as the given child chunk."""

        parent_chunk_id = chunk.metadata.get("parent_chunk_id")
        if not parent_chunk_id:
            return []
        parent = self.get_chunk(str(parent_chunk_id))
        if parent is None:
            return []
        child_ids = [
            str(child_id)
            for child_id in parent.metadata.get("child_chunk_ids", [])
            if child_id and str(child_id) != chunk.chunk_id
        ]
        return self.get_chunks(child_ids)

    def get_chunks(self, chunk_ids: list[str]) -> list[EvidenceChunkRecord]:
        if not chunk_ids:
            return []
        placeholders = ",".join("?" for _ in chunk_ids)
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM evidence_chunks WHERE chunk_id IN ({placeholders})",
                tuple(chunk_ids),
            ).fetchall()
        by_id = {row["chunk_id"]: self._chunk_from_row(row) for row in rows}
        return [by_id[chunk_id] for chunk_id in chunk_ids if chunk_id in by_id]

    def list_chunks(self) -> list[EvidenceChunkRecord]:
        """Return all persisted evidence chunks."""

        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM evidence_chunks ORDER BY created_at ASC, chunk_id ASC"
            ).fetchall()
        return [self._chunk_from_row(row) for row in rows]

    @staticmethod
    def _build_fts_query(query: str) -> str:
        tokens = EvidenceStore._fts_tokens(query or "")
        if not tokens:
            return ""
        return " OR ".join(f'"{token.replace(chr(34), chr(34) + chr(34))}"' for token in tokens[:20])

    @staticmethod
    def _normalize_fts_text(text: str) -> str:
        tokens = EvidenceStore._fts_tokens(text)
        if not tokens:
            return text or ""
        return f"{text or ''}\n{' '.join(tokens)}"

    @staticmethod
    def _fts_tokens(text: str) -> list[str]:
        raw = (text or "").lower()
        tokens: list[str] = []
        seen: set[str] = set()

        def add(token: str) -> None:
            token = token.strip("._-")
            if not token or token in seen:
                return
            seen.add(token)
            tokens.append(token)

        for match in re.finditer(r"[\u4e00-\u9fff]+|[A-Za-z0-9][A-Za-z0-9_-]*", raw):
            token = match.group(0)
            if re.search(r"[\u4e00-\u9fff]", token):
                if len(token) == 1:
                    add(token)
                else:
                    for index in range(len(token) - 1):
                        add(token[index : index + 2])
            else:
                add(token)
        return tokens

    def search_chunks_fts(
        self,
        query: str,
        *,
        limit: int = 20,
        source_families: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Search document-backed chunks with SQLite FTS5 and return chunk/document pairs."""

        return self.search_chunks_fts_v2(
            query,
            limit=limit,
            source_families=source_families,
        )

    def search_chunks_fts_legacy(
        self,
        query: str,
        *,
        limit: int = 20,
        source_families: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Search the legacy two-column FTS table."""

        fts_query = self._build_fts_query(query)
        if not fts_query:
            return []
        params: list[Any] = [fts_query]
        source_filter = ""
        if source_families:
            placeholders = ",".join("?" for _ in source_families)
            source_filter = f" AND d.source_family IN ({placeholders})"
            params.extend(source_families)
        params.append(max(1, limit))
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT c.*, bm25(evidence_chunks_fts) AS bm25_score
                FROM evidence_chunks_fts
                JOIN evidence_chunks c ON c.chunk_id = evidence_chunks_fts.chunk_id
                JOIN documents d ON d.document_id = c.document_id
                WHERE evidence_chunks_fts MATCH ?
                {source_filter}
                ORDER BY bm25_score ASC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()

        matches: list[dict[str, Any]] = []
        for row in rows:
            chunk = self._chunk_from_row(row)
            document = self.get_document(chunk.document_id)
            if document:
                matches.append(
                    {
                        "chunk": chunk,
                        "document": document,
                        "bm25_score": float(row["bm25_score"]),
                    }
                )
        return matches

    def search_chunks_fts_v2(
        self,
        query: str,
        *,
        limit: int = 20,
        source_families: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Search field-aware FTS rows with weighted BM25 over retrieval text."""

        fts_query = self._build_fts_query(query)
        if not fts_query:
            return []
        params: list[Any] = [fts_query]
        source_filter = ""
        if source_families:
            placeholders = ",".join("?" for _ in source_families)
            source_filter = f" AND d.source_family IN ({placeholders})"
            params.extend(source_families)
        params.append(max(1, limit))
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT c.*,
                       bm25(
                           evidence_chunks_fts_v2,
                           0.0, 0.0, 8.0, 5.0, 10.0,
                           4.0, 4.0, 3.0, 1.0, 0.8
                       ) AS bm25_score
                FROM evidence_chunks_fts_v2
                JOIN evidence_chunks c ON c.chunk_id = evidence_chunks_fts_v2.chunk_id
                JOIN documents d ON d.document_id = c.document_id
                WHERE evidence_chunks_fts_v2 MATCH ?
                {source_filter}
                ORDER BY bm25_score ASC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()

        matches: list[dict[str, Any]] = []
        for row in rows:
            chunk = self._chunk_from_row(row)
            document = self.get_document(chunk.document_id)
            if document:
                matches.append(
                    {
                        "chunk": chunk,
                        "document": document,
                        "bm25_score": float(row["bm25_score"]),
                    }
                )
        return matches

    def write_chunk_embeddings(self, embeddings: list[ChunkEmbeddingRecord]) -> None:
        if not embeddings:
            return
        with self._connect() as connection:
            connection.executemany(
                """
                INSERT OR REPLACE INTO chunk_embeddings (
                    chunk_id, embedding_provider, embedding_model,
                    embedding_dimension, vector_json, created_at, embedding_text_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        embedding.chunk_id,
                        embedding.embedding_provider,
                        embedding.embedding_model,
                        embedding.embedding_dimension,
                        self._serialize_json(embedding.vector),
                        embedding.created_at,
                        embedding.embedding_text_hash,
                    )
                    for embedding in embeddings
                ],
            )
            connection.commit()

    def get_chunk_embeddings(
        self,
        chunk_ids: list[str],
        provider: str,
        model: str,
        embedding_text_hashes: dict[str, str] | None = None,
    ) -> dict[str, list[float]]:
        if not chunk_ids:
            return {}
        placeholders = ",".join("?" for _ in chunk_ids)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT chunk_id, vector_json, embedding_text_hash FROM chunk_embeddings
                WHERE chunk_id IN ({placeholders})
                AND embedding_provider = ?
                AND embedding_model = ?
                """,
                (*chunk_ids, provider, model),
            ).fetchall()
        result: dict[str, list[float]] = {}
        for row in rows:
            chunk_id = str(row["chunk_id"])
            expected_hash = (
                embedding_text_hashes.get(chunk_id)
                if embedding_text_hashes is not None
                else None
            )
            if expected_hash and row["embedding_text_hash"] != expected_hash:
                continue
            result[chunk_id] = self._deserialize_json(row["vector_json"], [])
        return result

    def write_retrieval_event(self, event: RetrievalEventRecord) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO retrieval_events (
                    event_id, run_id, task_id, query, provider,
                    source_family_requested_json, source_family_allowed_json,
                    timestamp, num_candidates, num_fetched, num_documents_written,
                    num_chunks_written, failure_reason, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.run_id,
                    event.task_id,
                    event.query,
                    event.provider,
                    self._serialize_json(event.source_family_requested),
                    self._serialize_json(event.source_family_allowed),
                    event.timestamp,
                    event.num_candidates,
                    event.num_fetched,
                    event.num_documents_written,
                    event.num_chunks_written,
                    event.failure_reason,
                    self._serialize_json(self._retrieval_event_metadata(event)),
                ),
            )
            connection.commit()

    def write_chunk_scores(self, scores: list[ChunkScoreRecord]) -> None:
        if not scores:
            return
        with self._connect() as connection:
            connection.executemany(
                """
                INSERT OR REPLACE INTO chunk_scores (
                    score_id, run_id, chunk_id, event_id, task_id,
                    relevance_score, bm25_score, bm25_raw, bm25_norm,
                    embedding_score, embedding_provider, embedding_is_mock, mmr_score,
                    source_quality_score, freshness_score, support_potential_score,
                    source_constraint_score, final_score, final_rank,
                    selected_stage, selected_for_writer, rationale, ranking_profile,
                    score_components_json, normalization_method
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        score.score_id,
                        score.run_id,
                        score.chunk_id,
                        score.event_id,
                        score.task_id,
                        score.relevance_score,
                        score.bm25_score,
                        score.bm25_raw,
                        score.bm25_norm,
                        score.embedding_score,
                        score.embedding_provider,
                        None
                        if score.embedding_is_mock is None
                        else 1 if score.embedding_is_mock else 0,
                        score.mmr_score,
                        score.source_quality_score,
                        score.freshness_score,
                        score.support_potential_score,
                        score.source_constraint_score,
                        score.final_score,
                        score.final_rank,
                        score.selected_stage,
                        1 if score.selected_for_writer else 0,
                        score.rationale,
                        score.ranking_profile,
                        self._serialize_json(score.score_components),
                        score.normalization_method,
                    )
                    for score in scores
                ],
            )
            connection.commit()

    def get_chunk_scores_for_run(self, run_id: str) -> list[ChunkScoreRecord]:
        """Return retrieval score rows for a run."""

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM chunk_scores
                WHERE run_id = ?
                ORDER BY CASE WHEN final_rank IS NULL THEN 1 ELSE 0 END,
                         final_rank ASC,
                         final_score DESC,
                         chunk_id ASC
                """,
                (run_id,),
            ).fetchall()
        return [self._chunk_score_from_row(row) for row in rows]

    def get_top_chunks_for_task(
        self,
        run_id: str,
        task_id: str,
        limit: int = 20,
        min_final_score: float = 0.0,
    ) -> list[EvidenceChunkRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT c.* FROM chunk_scores s
                JOIN evidence_chunks c ON c.chunk_id = s.chunk_id
                WHERE s.run_id = ?
                AND s.task_id = ?
                AND s.final_score >= ?
                ORDER BY s.selected_for_writer DESC,
                         CASE WHEN s.final_rank IS NULL THEN 1 ELSE 0 END,
                         s.final_rank ASC,
                         s.final_score DESC
                LIMIT ?
                """,
                (run_id, task_id, min_final_score, limit),
            ).fetchall()
        return [self._chunk_from_row(row) for row in rows]

    def list_writer_selected_chunks_for_run(self, run_id: str) -> list[dict[str, Any]]:
        """Return distinct writer-selected chunk/document pairs for a run."""

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT c.*, d.document_id AS document_document_id
                FROM chunk_scores s
                JOIN evidence_chunks c ON c.chunk_id = s.chunk_id
                JOIN documents d ON d.document_id = c.document_id
                WHERE s.run_id = ? AND s.selected_for_writer = 1
                GROUP BY c.chunk_id
                ORDER BY MIN(CASE WHEN s.final_rank IS NULL THEN 999999 ELSE s.final_rank END),
                         MAX(s.final_score) DESC
                """,
                (run_id,),
            ).fetchall()
        selected: list[dict[str, Any]] = []
        for row in rows:
            chunk = self._chunk_from_row(row)
            document = self.get_document(chunk.document_id)
            if document:
                selected.append({"chunk": chunk, "document": document})
        return selected

    def mark_chunks_selected_for_writer(
        self,
        run_id: str,
        task_id: str,
        chunk_ids: list[str],
        stage: str,
    ) -> None:
        if not chunk_ids:
            return
        placeholders = ",".join("?" for _ in chunk_ids)
        with self._connect() as connection:
            connection.execute(
                f"""
                UPDATE chunk_scores
                SET selected_for_writer = 1, selected_stage = ?
                WHERE run_id = ? AND task_id = ? AND chunk_id IN ({placeholders})
                """,
                (stage, run_id, task_id, *chunk_ids),
            )
            connection.commit()

    def materialize_writer_selected_evidence_chunks(self, run_id: str) -> dict[str, int]:
        """Materialize selected legacy evidence rows into document-backed chunks.

        Older or fallback retrieval paths may mark rows in the legacy `evidence`
        table as writer-selected while only storing `document_id`/`chunk_id` in
        metadata. Verified chunk-level traces require those ids to exist in the
        document/chunk tables and to have selected chunk score rows.
        """

        selected_rows = self.list_evidence(selected_for_writer_only=True)
        documents_created = 0
        chunks_created = 0
        chunk_scores_created = 0
        skipped_without_chunk_id = 0
        now = datetime.now(UTC).isoformat()

        for row in selected_rows:
            metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
            chunk_id = str(metadata.get("chunk_id") or row.get("chunk_id") or "").strip()
            if not chunk_id:
                skipped_without_chunk_id += 1
                continue
            document_id = str(
                metadata.get("document_id")
                or row.get("document_id")
                or _document_id_from_chunk_id(chunk_id)
            ).strip()
            if not document_id:
                skipped_without_chunk_id += 1
                continue
            text = str(row.get("chunk_text") or row.get("summary") or "").strip()
            if not text:
                skipped_without_chunk_id += 1
                continue

            if self.get_document(document_id) is None:
                source_url = str(
                    metadata.get("source_url") or row.get("source_url") or ""
                ).strip()
                source_family = _normalized_source_family(
                    metadata.get("source_family") or row.get("source_family")
                )
                self.write_document(
                    DocumentRecord(
                        document_id=document_id,
                        canonical_url=source_url or None,
                        original_url=source_url or None,
                        title=str(row.get("title") or metadata.get("title") or "Source"),
                        domain=_domain_from_url(source_url),
                        source_family=source_family,
                        fetched_at=str(metadata.get("fetched_at") or now),
                        content_type=str(metadata.get("content_type") or "text/plain"),
                        content_hash=_stable_hash(
                            str(metadata.get("document_text") or text)
                        ),
                        parser_version=str(
                            metadata.get("parser_version")
                            or "legacy_evidence_materializer_v1"
                        ),
                        citation_safe=bool(metadata.get("citation_safe", True)),
                        source_quality_tier=(
                            str(metadata.get("source_quality_tier"))
                            if metadata.get("source_quality_tier")
                            else None
                        ),
                        metadata_warnings=["materialized_from_writer_selected_evidence"],
                        metadata={
                            "materialized_from_evidence_id": row.get("id"),
                            "materialization_source": "writer_selected_evidence",
                        },
                    )
                )
                documents_created += 1

            if self.get_chunk(chunk_id) is None:
                self.write_chunks(
                    [
                        EvidenceChunkRecord(
                            chunk_id=chunk_id,
                            document_id=document_id,
                            text=text,
                            section_title=(
                                str(metadata.get("section"))
                                if metadata.get("section")
                                else None
                            ),
                            page_num=_optional_int(metadata.get("page")),
                            token_count=max(1, len(text.split())),
                            chunk_hash=_stable_hash(text),
                            created_at=now,
                            metadata={
                                "materialized_from_evidence_id": row.get("id"),
                                "materialization_source": "writer_selected_evidence",
                                "citation_safe": bool(metadata.get("citation_safe", True)),
                            },
                        )
                    ]
                )
                chunks_created += 1

            if not self._writer_selected_chunk_score_exists(run_id, chunk_id):
                self.write_chunk_scores(
                    [
                        ChunkScoreRecord(
                            score_id=f"MATERIALIZED_WRITER_{run_id}_{row.get('id')}",
                            run_id=run_id,
                            chunk_id=chunk_id,
                            task_id=str(row.get("task_id") or "") or None,
                            relevance_score=float(row.get("relevance_score") or 0.0),
                            mmr_score=float(row.get("mmr_score") or 0.0),
                            final_score=float(
                                row.get("score") or row.get("relevance_score") or 0.0
                            ),
                            selected_stage=str(row.get("selected_stage") or "writer"),
                            selected_for_writer=True,
                            rationale=(
                                "Materialized from writer-selected legacy evidence row."
                            ),
                            ranking_profile="legacy_evidence_materialized",
                        )
                    ]
                )
                chunk_scores_created += 1

        return {
            "selected_evidence_count": len(selected_rows),
            "documents_created": documents_created,
            "chunks_created": chunks_created,
            "chunk_scores_created": chunk_scores_created,
            "skipped_without_chunk_id": skipped_without_chunk_id,
        }

    def _writer_selected_chunk_score_exists(self, run_id: str, chunk_id: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT 1 FROM chunk_scores
                WHERE run_id = ? AND chunk_id = ? AND selected_for_writer = 1
                LIMIT 1
                """,
                (run_id, chunk_id),
            ).fetchone()
        return row is not None

    def write_claims(self, claims: list[ClaimRecord]) -> None:
        if not claims:
            return
        with self._connect() as connection:
            connection.executemany(
                """
                INSERT OR REPLACE INTO claims (
                    claim_id, run_id, report_id, section_id, claim_text,
                    claim_type, risk_level, requires_citation,
                    required_evidence_count, created_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        claim.claim_id,
                        claim.run_id,
                        claim.report_id,
                        claim.section_id,
                        claim.claim_text,
                        claim.claim_type,
                        claim.risk_level,
                        1 if claim.requires_citation else 0,
                        claim.required_evidence_count,
                        claim.created_at,
                        self._serialize_json(claim.metadata),
                    )
                    for claim in claims
                ],
            )
            connection.commit()

    def write_claim_supports(self, supports: list[ClaimSupportRecord]) -> None:
        if not supports:
            return
        with self._connect() as connection:
            connection.executemany(
                """
                INSERT OR REPLACE INTO claim_support (
                    claim_id, chunk_id, run_id, support_label, support_score,
                    rationale, verifier_model, verified_at, binding_method,
                    evidence_context_window, repair_round, pre_repair_label,
                    post_repair_label,
                    metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        support.claim_id,
                        support.chunk_id,
                        support.run_id,
                        support.support_label,
                        support.support_score,
                        support.rationale,
                        support.verifier_model,
                        support.verified_at,
                        support.binding_method,
                        support.evidence_context_window,
                        support.repair_round,
                        support.pre_repair_label,
                        support.post_repair_label,
                        self._serialize_json(support.metadata),
                    )
                    for support in supports
                ],
            )
            connection.commit()

    def get_claim_supports(
        self,
        run_id: str,
        claim_id: str,
    ) -> list[ClaimSupportRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM claim_support
                WHERE run_id = ? AND claim_id = ?
                ORDER BY support_score DESC
                """,
                (run_id, claim_id),
            ).fetchall()
        return [self._claim_support_from_row(row) for row in rows]

    def get_claims(self, run_id: str) -> list[ClaimRecord]:
        """Return claims for a run, ordered by creation time."""

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM claims
                WHERE run_id = ?
                ORDER BY created_at ASC, claim_id ASC
                """,
                (run_id,),
            ).fetchall()
        return [self._claim_from_row(row) for row in rows]

    def get_claim_supports_for_run(self, run_id: str) -> list[ClaimSupportRecord]:
        """Return all claim support judgements for a run."""

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM claim_support
                WHERE run_id = ?
                ORDER BY claim_id ASC, support_score DESC
                """,
                (run_id,),
            ).fetchall()
        return [self._claim_support_from_row(row) for row in rows]

    def export_rag_trace(self, run_id: str) -> dict[str, Any]:
        """Export a compact run-scoped RAG trace snapshot."""

        with self._connect() as connection:
            counts = {
                "documents": connection.execute(
                    "SELECT COUNT(*) AS count FROM documents"
                ).fetchone()["count"],
                "chunks": connection.execute(
                    "SELECT COUNT(*) AS count FROM evidence_chunks"
                ).fetchone()["count"],
                "retrieval_events": connection.execute(
                    "SELECT COUNT(*) AS count FROM retrieval_events WHERE run_id = ?",
                    (run_id,),
                ).fetchone()["count"],
                "chunk_scores": connection.execute(
                    "SELECT COUNT(*) AS count FROM chunk_scores WHERE run_id = ?",
                    (run_id,),
                ).fetchone()["count"],
                "writer_selected_chunks": connection.execute(
                    """
                    SELECT COUNT(DISTINCT chunk_id) AS count FROM chunk_scores
                    WHERE run_id = ? AND selected_for_writer = 1
                    """,
                    (run_id,),
                ).fetchone()["count"],
                "claims": connection.execute(
                    "SELECT COUNT(*) AS count FROM claims WHERE run_id = ?",
                    (run_id,),
                ).fetchone()["count"],
                "claim_supports": connection.execute(
                    "SELECT COUNT(*) AS count FROM claim_support WHERE run_id = ?",
                    (run_id,),
                ).fetchone()["count"],
            }
            events = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT * FROM retrieval_events
                    WHERE run_id = ?
                    ORDER BY timestamp ASC
                    """,
                    (run_id,),
                ).fetchall()
            ]
        for event in events:
            event["source_family_requested"] = self._deserialize_json(
                event.pop("source_family_requested_json", None),
                [],
            )
            event["source_family_allowed"] = self._deserialize_json(
                event.pop("source_family_allowed_json", None),
                [],
            )
            event["metadata"] = self._deserialize_json(
                event.pop("metadata_json", None),
                {},
            )
        return {"run_id": run_id, "counts": counts, "retrieval_events": events}

    def add_evidence(
        self,
        *,
        task_id: str,
        query: str,
        source_url: str,
        title: str,
        chunk_text: str,
        summary: str,
        search_provider: str | None = None,
        search_provider_chain: list[str] | None = None,
        retrieval_status: str = "success",
        evidence_quality: str = "unknown",
        evidence_quality_reason: str | None = None,
        is_external_source: bool = False,
        selected_stage: str = "raw",
        selected_for_writer: bool = False,
        relevance_score: float | None = None,
        mmr_score: float | None = None,
        embedding_path: str | None = None,
        score: float = 0.0,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        provider_name = search_provider or ",".join(search_provider_chain or []) or "unknown"
        created_at = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO evidence (
                    task_id, query, source_url, title, chunk_text, summary,
                    search_provider, retrieval_status, evidence_quality,
                    evidence_quality_reason, is_external_source, selected_stage,
                    selected_for_writer, relevance_score, mmr_score,
                    embedding_path, score, created_at, metadata
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    query,
                    source_url,
                    title,
                    chunk_text,
                    summary,
                    provider_name,
                    retrieval_status,
                    evidence_quality,
                    evidence_quality_reason,
                    1 if is_external_source else 0,
                    selected_stage,
                    1 if selected_for_writer else 0,
                    relevance_score,
                    mmr_score,
                    embedding_path,
                    score,
                    created_at,
                    self._serialize_metadata(metadata),
                ),
            )
            connection.commit()
            return int(cursor.lastrowid)

    def search_by_task(self, task_id: str) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM evidence WHERE task_id = ? ORDER BY id ASC",
                (task_id,),
            ).fetchall()
        return [self._deserialize_row(row) for row in rows]

    def list_evidence(self, *, selected_for_writer_only: bool = False) -> list[dict[str, Any]]:
        """List persisted evidence rows, optionally restricted to writer-selected entries."""

        query = "SELECT * FROM evidence"
        params: tuple[Any, ...] = ()
        if selected_for_writer_only:
            query += " WHERE selected_for_writer = ?"
            params = (1,)
        query += " ORDER BY selected_for_writer DESC, used_count DESC, id ASC"
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._deserialize_row(row) for row in rows]

    def search_by_query(self, query: str, top_k: int = 10) -> list[dict[str, Any]]:
        like_query = f"%{query}%"
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM evidence
                WHERE query LIKE ? OR title LIKE ? OR summary LIKE ? OR chunk_text LIKE ?
                ORDER BY used_count DESC, id DESC
                LIMIT ?
                """,
                (like_query, like_query, like_query, like_query, top_k),
            ).fetchall()
        return [self._deserialize_row(row) for row in rows]

    def get_by_ids(self, evidence_ids: list[int]) -> list[dict[str, Any]]:
        if not evidence_ids:
            return []
        placeholders = ",".join("?" for _ in evidence_ids)
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM evidence WHERE id IN ({placeholders})",
                tuple(evidence_ids),
            ).fetchall()
        rows_by_id = {
            int(row["id"]): self._deserialize_row(row)
            for row in rows
        }
        return [rows_by_id[evidence_id] for evidence_id in evidence_ids if evidence_id in rows_by_id]

    def list_claim_active_search_evidence(
        self,
        *,
        claim_id: str,
        source_stage: str = "red_blue_active_search",
    ) -> list[dict[str, Any]]:
        rows = self.list_evidence(selected_for_writer_only=False)
        matched: list[dict[str, Any]] = []
        for row in rows:
            metadata = row.get("metadata") or {}
            if (
                metadata.get("claim_id") == claim_id
                and metadata.get("source_stage") == source_stage
            ):
                matched.append(row)
        return matched

    def mark_used(self, evidence_id: int) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE evidence SET used_count = used_count + 1 WHERE id = ?",
                (evidence_id,),
            )
            connection.commit()

    def update_task_evidence_quality(self, task_id: str, evidence_quality: str) -> None:
        """Update evidence quality for all rows belonging to one task."""

        with self._connect() as connection:
            connection.execute(
                "UPDATE evidence SET evidence_quality = ? WHERE task_id = ?",
                (evidence_quality, task_id),
            )
            connection.commit()

    def update_evidence_quality(
        self,
        *,
        evidence_id: int,
        evidence_quality: str | None = None,
        evidence_quality_reason: str | None = None,
        selected_stage: str | None = None,
        selected_for_writer: bool | None = None,
        relevance_score: float | None = None,
        mmr_score: float | None = None,
    ) -> None:
        """Update non-null quality metadata for a single evidence row."""

        updates: list[str] = []
        params: list[Any] = []

        if evidence_quality is not None:
            updates.append("evidence_quality = ?")
            params.append(evidence_quality)
        if evidence_quality_reason is not None:
            updates.append("evidence_quality_reason = ?")
            params.append(evidence_quality_reason)
        if selected_stage is not None:
            updates.append("selected_stage = ?")
            params.append(selected_stage)
        if selected_for_writer is not None:
            updates.append("selected_for_writer = ?")
            params.append(1 if selected_for_writer else 0)
        if relevance_score is not None:
            updates.append("relevance_score = ?")
            params.append(relevance_score)
        if mmr_score is not None:
            updates.append("mmr_score = ?")
            params.append(mmr_score)

        if not updates:
            return

        params.append(evidence_id)
        with self._connect() as connection:
            connection.execute(
                f"UPDATE evidence SET {', '.join(updates)} WHERE id = ?",
                params,
            )
            connection.commit()

    def update_evidence_metadata(
        self,
        evidence_id: int,
        metadata_updates: dict[str, Any],
    ) -> None:
        """Merge metadata updates into an existing evidence row."""

        current_rows = self.get_by_ids([evidence_id])
        if not current_rows:
            return
        metadata = dict(current_rows[0].get("metadata") or {})
        metadata.update(metadata_updates)
        with self._connect() as connection:
            connection.execute(
                "UPDATE evidence SET metadata = ? WHERE id = ?",
                (self._serialize_metadata(metadata), evidence_id),
            )
            connection.commit()

    def add_retrieval_run(
        self,
        *,
        task_id: str,
        query: str,
        provider: str,
        retrieval_status: str,
        fallback_used: bool,
        source_count: int,
        effective_source_count: int,
        search_errors: list[str],
    ) -> int:
        created_at = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO retrieval_runs (
                    task_id, query, provider, retrieval_status, fallback_used,
                    source_count, effective_source_count, search_errors, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    query,
                    provider,
                    retrieval_status,
                    1 if fallback_used else 0,
                    source_count,
                    effective_source_count,
                    json.dumps(search_errors, ensure_ascii=False),
                    created_at,
                ),
            )
            connection.commit()
            return int(cursor.lastrowid)

    def add_compression_run(
        self,
        *,
        task_id: str,
        query: str,
        raw_tokens: int,
        compressed_tokens: int,
        compression_ratio: float,
        raw_chunks: int,
        selected_chunks: int,
        strategy: str,
    ) -> int:
        created_at = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO compression_runs (
                    task_id, query, raw_tokens, compressed_tokens, compression_ratio,
                    raw_chunks, selected_chunks, strategy, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    query,
                    raw_tokens,
                    compressed_tokens,
                    compression_ratio,
                    raw_chunks,
                    selected_chunks,
                    strategy,
                    created_at,
                ),
            )
            connection.commit()
            return int(cursor.lastrowid)
