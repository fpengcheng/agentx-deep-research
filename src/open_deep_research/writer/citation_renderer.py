"""Render chunk-level citation markers into numbered references."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord, EvidenceStore
from open_deep_research.evidence.source_gate import explain_chunk_writer_eligibility

CHUNK_CITATION_PATTERN = re.compile(r"\[\[cite:([A-Za-z0-9_:\-.]+)\]\]")
POTENTIAL_CITATION_PATTERN = re.compile(r"\[\[cite(?::[^\]]*)?\]\]")


@dataclass
class InvalidCitationMarker:
    """One citation marker that could not be resolved into writer-safe evidence."""

    marker: str
    reason: str
    raw_marker: str | None = None
    chunk_id: str | None = None
    start: int | None = None
    end: int | None = None
    details: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CitationReference:
    """One rendered citation reference backed by a real evidence chunk."""

    number: int
    chunk_id: str
    document_id: str
    title: str | None
    url: str | None
    source_family: str
    page_num: int | None = None
    page_range: list[int] | None = None
    char_start: int | None = None
    char_end: int | None = None
    section_title: str | None = None
    content: str = ""
    bbox: list[float] | None = None
    positions: list[list] | None = None
    section_path: list[str] = field(default_factory=list)
    similarity: float = 0.0
    source_gate_passed: bool = True

    @property
    def document_name(self) -> str:
        return self.title or self.document_id

    @property
    def source_url(self) -> str | None:
        return self.url

    def to_citation_text(
        self,
        index: int | None = None,
        *,
        include_page: bool = True,
        include_section: bool = True,
    ) -> str:
        reference_index = index or self.number
        parts = [self.document_name]
        if include_page and self.page_num is not None:
            parts.append(f"p.{self.page_num}")
        elif include_page and self.page_range:
            page_start = self.page_range[0]
            page_end = self.page_range[-1]
            parts.append(
                f"pp.{page_start}-{page_end}"
                if page_start != page_end
                else f"p.{page_start}"
            )
        if include_section and self.section_path:
            parts.append(" > ".join(self.section_path))
        elif include_section and self.section_title:
            parts.append(f"§{self.section_title}")
        return f"[{reference_index}] {', '.join(parts)}"

    def to_rich_reference(
        self,
        index: int | None = None,
        *,
        include_page: bool = True,
        include_section: bool = True,
        include_bbox: bool = False,
    ) -> dict:
        reference_index = index or self.number
        rich_reference = {
            "index": reference_index,
            "id": self.chunk_id,
            "document_name": self.document_name,
            "document_id": self.document_id,
            "url": self.source_url,
            "page": self.page_num,
            "section_path": list(self.section_path),
            "section_title": self.section_title,
            "similarity": round(self.similarity, 4),
            "source_gate_passed": self.source_gate_passed,
            "citation_text": self.to_citation_text(
                reference_index,
                include_page=include_page,
                include_section=include_section,
            ),
            "content_preview": (
                self.content[:200] + "..."
                if self.content and len(self.content) > 200
                else self.content
            ),
        }
        if include_page:
            rich_reference["page_range"] = self.page_range
        if include_bbox:
            rich_reference["bbox"] = self.bbox
            rich_reference["positions"] = self.positions
        return rich_reference

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CitationRenderResult:
    """Rendered report text plus citation resolution metadata."""

    rendered_text: str
    references: list[CitationReference] = field(default_factory=list)
    missing_chunk_ids: list[str] = field(default_factory=list)
    invalid_chunk_ids: list[str] = field(default_factory=list)
    invalid_markers: list[InvalidCitationMarker] = field(default_factory=list)
    cited_chunk_ids: list[str] = field(default_factory=list)
    cited_document_ids: list[str] = field(default_factory=list)
    cited_domain_count: int = 0
    marker_count: int = 0
    valid_marker_count: int = 0

    @property
    def invalid_marker_count(self) -> int:
        return len(self.invalid_markers)

    @property
    def citation_validity_rate(self) -> float | None:
        if self.marker_count == 0:
            return None
        return self.valid_marker_count / self.marker_count

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["citation_marker_count"] = self.marker_count
        payload["valid_citation_marker_count"] = self.valid_marker_count
        payload["invalid_citation_marker_count"] = self.invalid_marker_count
        payload["citation_validity_rate"] = self.citation_validity_rate
        return payload


def extract_chunk_citation_markers(text: str) -> list[str]:
    """Extract chunk ids from internal citation markers."""

    return CHUNK_CITATION_PATTERN.findall(text or "")


class CitationRenderer:
    """Render citation markers into compact text plus rich reference payloads."""

    def __init__(
        self,
        *,
        include_page_numbers: bool = True,
        include_section_path: bool = True,
        include_bbox: bool = False,
    ) -> None:
        self.include_page_numbers = include_page_numbers
        self.include_section_path = include_section_path
        self.include_bbox = include_bbox

    def render(
        self,
        text: str,
        *,
        store: EvidenceStore,
        invalid_replacement: str = "[citation missing]",
    ) -> CitationRenderResult:
        return render_chunk_citations(
            text,
            store=store,
            invalid_replacement=invalid_replacement,
        )

    def render_enhanced(
        self,
        text: str,
        references: list[CitationReference],
        *,
        include_page: bool | None = None,
        include_section: bool | None = None,
        include_bbox: bool | None = None,
        append_references: bool = True,
    ) -> tuple[str, list[dict]]:
        """Replace citation markers with numbered references and append footnotes."""

        include_page = (
            self.include_page_numbers if include_page is None else include_page
        )
        include_section = (
            self.include_section_path if include_section is None else include_section
        )
        include_bbox = self.include_bbox if include_bbox is None else include_bbox
        if not references:
            return text, []

        ordered_references: list[CitationReference] = []
        reference_by_chunk_id: dict[str, CitationReference] = {}
        for reference in references:
            if reference.chunk_id in reference_by_chunk_id:
                continue
            normalized_reference = reference
            if normalized_reference.number <= 0:
                normalized_reference.number = len(ordered_references) + 1
            reference_by_chunk_id[normalized_reference.chunk_id] = normalized_reference
            ordered_references.append(normalized_reference)

        id_to_index = {
            reference.chunk_id: index
            for index, reference in enumerate(ordered_references, start=1)
        }

        def replace_cite(match: re.Match[str]) -> str:
            chunk_id = match.group(1)
            index = id_to_index.get(chunk_id)
            if index is None:
                return match.group(0)
            return f"[{index}]"

        rendered = CHUNK_CITATION_PATTERN.sub(replace_cite, text or "")
        rich_refs = [
            reference.to_rich_reference(
                index,
                include_page=include_page,
                include_section=include_section,
                include_bbox=include_bbox,
            )
            for index, reference in enumerate(ordered_references, start=1)
        ]

        if append_references and rich_refs:
            footnotes = ["", "", "---", "**References:**"]
            footnotes.extend(
                reference["citation_text"]
                for reference in rich_refs
            )
            rendered = rendered + "\n".join(footnotes)
        return rendered, rich_refs

    @staticmethod
    def build_references_from_context(ctx: object) -> list[CitationReference]:
        """Best-effort adapter from retrieval context or retrieval matches."""

        reference_items = getattr(ctx, "references", None)
        if reference_items is None:
            reference_items = getattr(ctx, "results", None)
        if reference_items is None and isinstance(ctx, list | tuple):
            reference_items = ctx
        if reference_items is None:
            return []

        references: list[CitationReference] = []
        for index, item in enumerate(reference_items, start=1):
            chunk = getattr(item, "chunk", None)
            document = getattr(item, "document", None)
            similarity = float(getattr(item, "final_score", 0.0) or 0.0)
            if chunk is None and isinstance(item, dict):
                chunk = item.get("chunk") or item
                document = item.get("document")
                similarity = float(item.get("similarity") or item.get("final_score") or 0.0)
            if chunk is None:
                continue
            metadata = getattr(chunk, "metadata", {}) or {}
            bbox = metadata.get("bbox") if isinstance(metadata.get("bbox"), list) else None
            positions = (
                metadata.get("positions")
                if isinstance(metadata.get("positions"), list)
                else None
            )
            section_path = (
                list(metadata.get("section_path") or [])
                if isinstance(metadata.get("section_path"), list)
                else []
            )
            page_range = (
                list(metadata.get("page_range") or [])
                if isinstance(metadata.get("page_range"), list)
                else None
            )
            references.append(
                CitationReference(
                    number=index,
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    title=(
                        getattr(document, "title", None)
                        if document is not None
                        else getattr(item, "document_name", None)
                    ),
                    url=(
                        (
                            getattr(document, "canonical_url", None)
                            or getattr(document, "original_url", None)
                        )
                        if document is not None
                        else getattr(item, "source_url", None)
                    ),
                    source_family=(
                        getattr(document, "source_family", "unknown")
                        if document is not None
                        else "unknown"
                    ),
                    page_num=getattr(chunk, "page_num", None),
                    page_range=page_range,
                    char_start=getattr(chunk, "char_start", None),
                    char_end=getattr(chunk, "char_end", None),
                    section_title=getattr(chunk, "section_title", None),
                    content=getattr(chunk, "text", "") or "",
                    bbox=bbox,
                    positions=positions,
                    section_path=section_path,
                    similarity=similarity,
                    source_gate_passed=metadata.get("should_cite", True) is not False,
                )
            )
        return references


def render_chunk_citations(
    text: str,
    *,
    store: EvidenceStore,
    invalid_replacement: str = "[citation missing]",
) -> CitationRenderResult:
    """Replace ``[[cite:CHUNK_ID]]`` markers with numbered references."""

    references: list[CitationReference] = []
    reference_by_chunk_id: dict[str, CitationReference] = {}
    missing_chunk_ids: list[str] = []
    invalid_chunk_ids: list[str] = []
    invalid_markers: list[InvalidCitationMarker] = []
    cited_chunk_ids: list[str] = []
    cited_document_ids: list[str] = []
    cited_domains: set[str] = set()
    seen_invalid_keys: set[tuple[str, str, int | None]] = set()
    marker_count = 0
    valid_marker_count = 0

    def add_invalid_marker(
        *,
        marker: str,
        reason: str,
        raw_marker: str | None = None,
        chunk_id: str | None = None,
        start: int | None = None,
        end: int | None = None,
        details: dict | None = None,
    ) -> None:
        key = (marker, reason, start)
        if key in seen_invalid_keys:
            return
        seen_invalid_keys.add(key)
        invalid_markers.append(
            InvalidCitationMarker(
                marker=marker,
                reason=reason,
                raw_marker=raw_marker,
                chunk_id=chunk_id,
                start=start,
                end=end,
                details=details,
            )
        )

    valid_spans: set[tuple[int, int]] = set()

    def replace(match: re.Match[str]) -> str:
        nonlocal marker_count, valid_marker_count
        valid_spans.add(match.span())
        marker_count += 1
        chunk_id = match.group(1)
        chunk = store.get_chunk(chunk_id)
        if chunk is None:
            if chunk_id not in missing_chunk_ids:
                missing_chunk_ids.append(chunk_id)
            add_invalid_marker(
                marker=chunk_id,
                reason="chunk_not_found",
                raw_marker=match.group(0),
                chunk_id=chunk_id,
                start=match.start(),
                end=match.end(),
            )
            return invalid_replacement
        document = store.get_document(chunk.document_id)
        if document is None:
            if chunk_id not in invalid_chunk_ids:
                invalid_chunk_ids.append(chunk_id)
            add_invalid_marker(
                marker=chunk_id,
                reason="document_not_found",
                raw_marker=match.group(0),
                chunk_id=chunk_id,
                start=match.start(),
                end=match.end(),
                details={"document_id": chunk.document_id},
            )
            return invalid_replacement
        gate_decision = explain_chunk_writer_eligibility(chunk=chunk, document=document)
        if not gate_decision.eligible:
            if chunk_id not in invalid_chunk_ids:
                invalid_chunk_ids.append(chunk_id)
            add_invalid_marker(
                marker=chunk_id,
                reason="source_gate_rejected",
                raw_marker=match.group(0),
                chunk_id=chunk_id,
                start=match.start(),
                end=match.end(),
                details=gate_decision.to_dict(),
            )
            return invalid_replacement
        if not _is_citable_chunk(chunk):
            resolved = _resolve_citable_child(
                chunk=chunk,
                store=store,
                original_document=document,
            )
            if resolved is None:
                if chunk_id not in invalid_chunk_ids:
                    invalid_chunk_ids.append(chunk_id)
                add_invalid_marker(
                    marker=chunk_id,
                    reason="non_citable_chunk",
                    raw_marker=match.group(0),
                    chunk_id=chunk_id,
                    start=match.start(),
                    end=match.end(),
                    details={
                        "chunk_level": chunk.metadata.get("chunk_level"),
                        "should_cite": chunk.metadata.get("should_cite"),
                    },
                )
                return invalid_replacement
            chunk, document = resolved
            chunk_id = chunk.chunk_id
        if chunk_id not in reference_by_chunk_id:
            reference = _build_reference(
                number=len(references) + 1,
                chunk=chunk,
                document=document,
            )
            reference_by_chunk_id[chunk_id] = reference
            references.append(reference)
        if chunk_id not in cited_chunk_ids:
            cited_chunk_ids.append(chunk_id)
        if document.document_id not in cited_document_ids:
            cited_document_ids.append(document.document_id)
        if document.domain:
            cited_domains.add(document.domain)
        valid_marker_count += 1
        return f"[{reference_by_chunk_id[chunk_id].number}]"

    rendered_text = CHUNK_CITATION_PATTERN.sub(replace, text or "")
    for malformed in POTENTIAL_CITATION_PATTERN.finditer(text or ""):
        if malformed.span() in valid_spans:
            continue
        marker_text = malformed.group(0)
        marker_value = marker_text.removeprefix("[[cite:").removeprefix("[[cite").removesuffix("]]")
        malformed_parts = [
            part.strip()
            for part in marker_value.split(",")
            if part.strip()
        ]
        reason = (
            "duplicate_marker"
            if len(malformed_parts) > 1
            and len(set(malformed_parts)) < len(malformed_parts)
            else "malformed_marker"
        )
        marker_count += 1
        add_invalid_marker(
            marker=marker_value,
            reason=reason,
            raw_marker=marker_text,
            start=malformed.start(),
            end=malformed.end(),
        )
        rendered_text = rendered_text.replace(marker_text, invalid_replacement, 1)
    return CitationRenderResult(
        rendered_text=rendered_text,
        references=references,
        missing_chunk_ids=missing_chunk_ids,
        invalid_chunk_ids=invalid_chunk_ids,
        invalid_markers=invalid_markers,
        cited_chunk_ids=cited_chunk_ids,
        cited_document_ids=cited_document_ids,
        cited_domain_count=len(cited_domains),
        marker_count=marker_count,
        valid_marker_count=valid_marker_count,
    )


def format_references(
    references: list[CitationReference],
    *,
    include_page: bool = True,
    include_section: bool = False,
    include_bbox: bool = False,
) -> str:
    """Format citation references as a compact markdown source list."""

    lines: list[str] = []
    for reference in references:
        locator = []
        if include_page and reference.page_num is not None:
            locator.append(f"p. {reference.page_num}")
        elif include_page and reference.page_range:
            page_start = reference.page_range[0]
            page_end = reference.page_range[-1]
            locator.append(
                f"pp. {page_start}-{page_end}"
                if page_start != page_end
                else f"p. {page_start}"
            )
        if reference.char_start is not None and reference.char_end is not None:
            locator.append(f"chars {reference.char_start}-{reference.char_end}")
        if include_section and reference.section_path:
            locator.append(" > ".join(reference.section_path))
        elif include_section and reference.section_title:
            locator.append(reference.section_title)
        if include_bbox and reference.bbox:
            locator.append(f"bbox {reference.bbox}")
        locator_text = f" ({', '.join(locator)})" if locator else ""
        url_text = f" {reference.url}" if reference.url else ""
        title = reference.title or reference.document_id
        lines.append(f"[{reference.number}] {title}{locator_text}.{url_text}".strip())
    return "\n".join(lines)


def _build_reference(
    *,
    number: int,
    chunk: EvidenceChunkRecord,
    document: DocumentRecord,
) -> CitationReference:
    return CitationReference(
        number=number,
        chunk_id=chunk.chunk_id,
        document_id=document.document_id,
        title=document.title,
        url=document.canonical_url or document.original_url,
        source_family=document.source_family,
        page_num=chunk.page_num,
        page_range=_page_range(chunk),
        char_start=chunk.char_start,
        char_end=chunk.char_end,
        section_title=chunk.section_title,
        content=chunk.text,
        bbox=chunk.metadata.get("bbox") if isinstance(chunk.metadata.get("bbox"), list) else None,
        positions=chunk.metadata.get("positions") if isinstance(chunk.metadata.get("positions"), list) else None,
        section_path=list(chunk.metadata.get("section_path") or [])
        if isinstance(chunk.metadata.get("section_path"), list)
        else [],
    )


def _is_citable_chunk(chunk: EvidenceChunkRecord) -> bool:
    if chunk.metadata.get("should_cite") is False:
        return False
    return chunk.metadata.get("chunk_level") != "parent"


def _resolve_citable_child(
    *,
    chunk: EvidenceChunkRecord,
    store: EvidenceStore,
    original_document: DocumentRecord,
) -> tuple[EvidenceChunkRecord, DocumentRecord] | None:
    """Resolve a parent/context marker to a writer-safe child citation anchor."""

    child_ids = [
        str(child_id)
        for child_id in chunk.metadata.get("child_chunk_ids", [])
        if child_id
    ]
    for child in store.get_chunks(child_ids):
        if not _is_citable_chunk(child):
            continue
        document = (
            original_document
            if child.document_id == original_document.document_id
            else store.get_document(child.document_id)
        )
        if document is None:
            continue
        decision = explain_chunk_writer_eligibility(chunk=child, document=document)
        if decision.eligible:
            return child, document
    return None


def _page_range(chunk: EvidenceChunkRecord) -> list[int] | None:
    raw_page_range = chunk.metadata.get("page_range")
    if (
        isinstance(raw_page_range, list)
        and raw_page_range
        and all(isinstance(page, int) for page in raw_page_range)
    ):
        return raw_page_range
    return None
