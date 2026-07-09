"""Coverage-aware writer inputs and trace artifacts."""

from open_deep_research.writer.citation_renderer import (
    CitationReference,
    CitationRenderer,
    CitationRenderResult,
    InvalidCitationMarker,
    extract_chunk_citation_markers,
    format_references,
    render_chunk_citations,
)
from open_deep_research.writer.claim_bound_writer import (
    ClaimEvidenceOutline,
    ClaimEvidenceOutlineItem,
    build_claim_evidence_outline,
    render_claim_bound_writer_context,
)
from open_deep_research.writer.claim_support_set_builder import (
    ClaimSupportEvidenceRef,
    ClaimSupportSet,
    ClaimSupportSetCollection,
    build_claim_support_sets,
    enrich_citation_render_trace_with_support_sets,
    render_claim_support_set_writer_context,
    write_claim_support_sets,
)
from open_deep_research.writer.coverage_aware_writer import (
    build_coverage_aware_writer_inputs,
    render_coverage_aware_findings,
)
from open_deep_research.writer.insight_preflight import (
    assess_insight_preflight,
    write_insight_preflight,
)
from open_deep_research.writer.writer_argument_input_builder import (
    build_writer_argument_input,
)
from open_deep_research.writer.writer_trace_writer import (
    write_final_report_coverage_map,
    write_writer_trace,
)

__all__ = [
    "assess_insight_preflight",
    "build_coverage_aware_writer_inputs",
    "build_writer_argument_input",
    "CitationReference",
    "CitationRenderResult",
    "InvalidCitationMarker",
    "ClaimEvidenceOutline",
    "ClaimEvidenceOutlineItem",
    "ClaimSupportEvidenceRef",
    "ClaimSupportSet",
    "ClaimSupportSetCollection",
    "build_claim_evidence_outline",
    "build_claim_support_sets",
    "enrich_citation_render_trace_with_support_sets",
    "extract_chunk_citation_markers",
    "CitationRenderer",
    "format_references",
    "render_claim_bound_writer_context",
    "render_claim_support_set_writer_context",
    "render_coverage_aware_findings",
    "render_chunk_citations",
    "write_claim_support_sets",
    "write_final_report_coverage_map",
    "write_insight_preflight",
    "write_writer_trace",
]
