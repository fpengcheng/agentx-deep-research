"""Heuristic claim extraction for the Red-Blue verifier lite mode."""

from __future__ import annotations

import re
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field

from open_deep_research.configuration import Configuration
from open_deep_research.utils import (
    build_chat_model,
    get_api_key_for_model,
    get_structured_output_kwargs,
    prepare_structured_output_messages,
)
from open_deep_research.verifier.schemas import AtomicClaim

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$", re.MULTILINE)
CITATION_RE = re.compile(r"\[(E\d+(?:\s*,\s*E\d+)*)\]")
CHUNK_CITATION_RE = re.compile(r"\[\[cite:([A-Za-z0-9_:\-.]+)\]\]")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？.!?])\s+|\n+")

TRANSITION_PREFIXES = (
    "summary",
    "in summary",
    "overall",
    "in conclusion",
    "建议",
    "结论",
    "总结",
)
HIGH_RISK_TYPES = {"quantitative", "comparison", "temporal", "causal", "source_sensitive"}
SOURCE_SENSITIVE_TERMS = (
    "benchmark",
    "released",
    "recently",
    "official",
    "policy",
    "regulation",
    "标准",
    "政策",
)
CAUSAL_TERMS = ("because", "therefore", "drives", "causes", "designed to address", "导致", "促进")
DEFINITION_TERMS = (" is ", " are ", "refers to", "defined as", "means", "是指")
REFERENCE_SECTION_TITLES = {
    "references",
    "reference",
    "sources",
    "source",
    "bibliography",
    "citations",
    "来源",
    "资料来源",
}


class LLMExtractedClaim(BaseModel):
    """One claim returned by optional LLM extraction."""

    claim_text: str
    claim_type: str = "factual"
    risk_level: str = "medium"
    requires_citation: bool = True
    section: str | None = None
    source_sentence: str | None = None
    citation_markers: list[str] = Field(default_factory=list)


class LLMClaimExtractionResult(BaseModel):
    """Structured output wrapper for optional LLM claim extraction."""

    claims: list[LLMExtractedClaim] = Field(default_factory=list)


def _clean_claim_text(text: str) -> str:
    return CHUNK_CITATION_RE.sub("", CITATION_RE.sub("", text)).strip(" -\n\t")


def _detect_claim_type(text: str) -> str | None:
    lowered = text.lower()
    if any(
        token in lowered
        for token in ("more than", "less than", "%", "percent", "倍", "超过", "低于")
    ):
        return "quantitative"
    if any(token in lowered for token in ("compared", "versus", " vs ", "difference", "differs", "区别", "相比")):
        return "comparison"
    if re.search(r"\b(19|20)\d{2}\b", text):
        return "temporal"
    if any(token in lowered for token in CAUSAL_TERMS):
        return "causal"
    if any(token in lowered for token in SOURCE_SENSITIVE_TERMS):
        return "source_sensitive"
    if any(token in lowered for token in DEFINITION_TERMS):
        return "definition"
    if re.search(r"\d", text):
        return "quantitative"
    return "factual"


def _detect_risk_level(text: str, claim_type: str | None, markers: list[str]) -> str:
    lowered = text.lower()
    if claim_type in HIGH_RISK_TYPES:
        return "high"
    if not markers and any(token in lowered for token in SOURCE_SENSITIVE_TERMS):
        return "high"
    if not markers:
        return "medium"
    return "low"


def _looks_like_claim(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 20:
        return False
    lowered = stripped.lower()
    if lowered.startswith(TRANSITION_PREFIXES):
        return False
    if stripped.startswith(("#", "|", "```")):
        return False
    if lowered.startswith(("[1]", "[2]", "[3]", "[4]", "[5]")) and "http" in lowered:
        return False
    if "资料来源" in stripped or stripped in {"来源", "资料来源"}:
        return False
    if looks_like_source_style(stripped):
        return False
    return bool(re.search(r"[A-Za-z0-9\u4e00-\u9fff]", stripped))


def _is_reference_section(section_title: str | None) -> bool:
    normalized = str(section_title or "").strip().lower()
    return normalized in REFERENCE_SECTION_TITLES


def looks_like_source_style(text: str) -> bool:
    lowered = text.lower()
    patterns = [
        "available at",
        "retrieved from",
        "doi:",
        "arxiv:",
        "http://",
        "https://",
    ]
    hits = sum(1 for pattern in patterns if pattern in lowered)
    if hits >= 2:
        return True
    if len(text) > 1500 and text.count(";") > 8:
        return True
    return False


def normalize_claim_text_for_verifier(
    text: str,
    *,
    max_chars: int = 2000,
    max_sentences: int = 3,
) -> tuple[str, dict[str, Any]]:
    original = text or ""
    normalized = re.sub(r"\s+", " ", original).strip()
    metadata = {
        "original_length": len(original),
        "was_truncated": False,
        "looks_source_style": looks_like_source_style(normalized),
    }
    if len(normalized) <= max_chars:
        metadata["normalized_length"] = len(normalized)
        return normalized, metadata
    sentences = re.split(r"(?<=[。！？.!?])\s+", normalized)
    sentences = [sentence.strip() for sentence in sentences if sentence.strip()]
    clipped = " ".join(sentences[:max_sentences]).strip() or normalized
    if len(clipped) > max_chars:
        clipped = clipped[:max_chars].rsplit(" ", 1)[0].strip()
    metadata["was_truncated"] = True
    metadata["normalized_length"] = len(clipped)
    metadata["reason"] = "claim_text_too_long"
    return clipped, metadata


def _extract_all_claims(report: str) -> list[AtomicClaim]:
    """Extract all heuristic claims before applying any claim-budget policy."""

    claims: list[AtomicClaim] = []
    current_section = "Introduction"
    paragraph_index = 0
    sentence_index = 0

    for paragraph in report.split("\n\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue

        heading_match = HEADING_RE.match(paragraph)
        if heading_match:
            current_section = heading_match.group(2).strip() or current_section
            continue
        if _is_reference_section(current_section):
            paragraph_index += 1
            continue

        start_in_report = report.find(paragraph)
        if start_in_report < 0:
            continue

        for piece in SENTENCE_SPLIT_RE.split(paragraph):
            sentence = piece.strip()
            if not _looks_like_claim(sentence):
                continue
            start_char = report.find(sentence, start_in_report)
            if start_char < 0:
                continue
            end_char = start_char + len(sentence)
            markers: list[str] = []
            markers.extend(CHUNK_CITATION_RE.findall(sentence))
            for match in CITATION_RE.finditer(sentence):
                markers.extend(
                    token.strip()
                    for token in match.group(1).split(",")
                    if token.strip()
                )
            claim_text = _clean_claim_text(sentence)
            if not claim_text:
                continue
            claims.append(
                AtomicClaim(
                    claim_id=f"C{len(claims) + 1}",
                    claim_text=claim_text,
                    section=current_section,
                    citation_markers=markers,
                    claim_type=_detect_claim_type(claim_text),
                    risk_level=_detect_risk_level(
                        claim_text,
                        _detect_claim_type(claim_text),
                        markers,
                    ),
                    requires_citation=True,
                    source_sentence=sentence,
                    sentence_index=sentence_index,
                    paragraph_index=paragraph_index,
                    start_char=start_char,
                    end_char=end_char,
                )
            )
            sentence_index += 1
        paragraph_index += 1

    return claims


def _claim_priority(claim: AtomicClaim) -> tuple[int, int]:
    risk_priority = {"high": 2, "medium": 1, "low": 0}
    marker_bonus = 1 if claim.citation_markers else 0
    return (risk_priority.get(claim.risk_level, 1), marker_bonus)


def _claim_order_key(claim: AtomicClaim) -> tuple[int, int, int]:
    return (
        claim.start_char if claim.start_char is not None else 10**9,
        claim.paragraph_index if claim.paragraph_index is not None else 10**9,
        claim.sentence_index if claim.sentence_index is not None else 10**9,
    )


def _renumber_claims(claims: list[AtomicClaim]) -> list[AtomicClaim]:
    return [
        claim.model_copy(update={"claim_id": f"C{index}"})
        for index, claim in enumerate(claims, start=1)
    ]


def _sample_evenly_across_document(
    claims: list[AtomicClaim],
    *,
    limit: int,
) -> list[AtomicClaim]:
    if len(claims) <= limit:
        return claims
    if limit <= 1:
        return [claims[0]]
    selected: list[AtomicClaim] = []
    seen_indexes: set[int] = set()
    last_index = len(claims) - 1
    for slot in range(limit):
        index = round(slot * last_index / (limit - 1))
        if index in seen_indexes:
            continue
        selected.append(claims[index])
        seen_indexes.add(index)
    if len(selected) < limit:
        for index, claim in enumerate(claims):
            if index in seen_indexes:
                continue
            selected.append(claim)
            seen_indexes.add(index)
            if len(selected) >= limit:
                break
    return selected


def _downselect_claims_for_coverage(
    claims: list[AtomicClaim],
    *,
    max_claims: int,
) -> list[AtomicClaim]:
    if len(claims) <= max_claims:
        return _renumber_claims(claims)

    selected: list[AtomicClaim] = []
    selected_keys: set[tuple[int, int, int]] = set()
    section_buckets: dict[str, list[AtomicClaim]] = {}
    section_order: list[str] = []
    for claim in claims:
        section = claim.section or "Introduction"
        if section not in section_buckets:
            section_buckets[section] = []
            section_order.append(section)
        section_buckets[section].append(claim)

    def add_claim(claim: AtomicClaim) -> bool:
        key = _claim_order_key(claim)
        if key in selected_keys or len(selected) >= max_claims:
            return False
        selected.append(claim)
        selected_keys.add(key)
        return True

    # Pass 1: preserve section coverage, prioritizing the riskiest representative claim.
    section_representatives: list[AtomicClaim] = []
    for section in section_order:
        section_claims = sorted(
            section_buckets[section],
            key=lambda claim: (_claim_priority(claim), -_claim_order_key(claim)[0]),
            reverse=True,
        )
        for claim in section_claims:
            if claim not in section_representatives:
                section_representatives.append(claim)
                break

    if len(section_representatives) >= max_claims:
        for claim in _sample_evenly_across_document(
            sorted(section_representatives, key=_claim_order_key),
            limit=max_claims,
        ):
            add_claim(claim)
        ordered = sorted(selected, key=_claim_order_key)
        return _renumber_claims(ordered)

    for claim in section_representatives:
        add_claim(claim)

    # Pass 2: spend remaining budget on the riskiest remaining claims globally.
    remaining = [claim for claim in claims if _claim_order_key(claim) not in selected_keys]
    for claim in sorted(
        remaining,
        key=lambda claim: (_claim_priority(claim), -_claim_order_key(claim)[0]),
        reverse=True,
    ):
        if not add_claim(claim):
            break

    ordered = sorted(selected, key=_claim_order_key)
    return _renumber_claims(ordered)


def extract_claims(report: str, *, max_claims: int = 50) -> list[AtomicClaim]:
    """Extract atomic factual claims from a markdown report."""

    claims = _extract_all_claims(report)
    return _downselect_claims_for_coverage(claims, max_claims=max_claims)


async def extract_claims_for_verifier(
    report: str,
    *,
    max_claims: int,
    config: RunnableConfig,
) -> list[AtomicClaim]:
    """Extract claims with deterministic heuristics plus optional LLM fallback."""

    configurable = Configuration.from_runnable_config(config)
    heuristic_claims = extract_claims(report, max_claims=max_claims)
    if not configurable.enable_llm_claim_extractor:
        return _normalize_verifier_claims(
            heuristic_claims,
            max_chars=configurable.red_blue_max_claim_chars,
            max_sentences=configurable.red_blue_max_claim_sentences,
        )
    llm_claims = await extract_claims_llm(
        report=report,
        max_claims=max_claims,
        configurable=configurable,
        config=config,
    )
    return _normalize_verifier_claims(
        _dedupe_claims([*heuristic_claims, *llm_claims], max_claims=max_claims),
        max_chars=configurable.red_blue_max_claim_chars,
        max_sentences=configurable.red_blue_max_claim_sentences,
    )


def _normalize_verifier_claims(
    claims: list[AtomicClaim],
    *,
    max_chars: int,
    max_sentences: int,
) -> list[AtomicClaim]:
    normalized_claims: list[AtomicClaim] = []
    for claim in claims:
        normalized_text, _metadata = normalize_claim_text_for_verifier(
            claim.claim_text,
            max_chars=max_chars,
            max_sentences=max_sentences,
        )
        if not normalized_text:
            continue
        normalized_claims.append(claim.model_copy(update={"claim_text": normalized_text}))
    return normalized_claims


async def extract_claims_llm(
    *,
    report: str,
    max_claims: int,
    configurable: Configuration,
    config: RunnableConfig,
) -> list[AtomicClaim]:
    """Use the final-report model to supplement heuristic claim extraction."""

    prompt = _build_llm_claim_extraction_prompt(report=report, max_claims=max_claims)
    model = (
        build_chat_model(
            configurable.final_report_model,
            configurable.final_report_model_max_tokens,
            get_api_key_for_model(configurable.final_report_model, config),
            tags=["langsmith:nostream"],
        )
        .with_structured_output(
            LLMClaimExtractionResult,
            **get_structured_output_kwargs(configurable.final_report_model),
        )
        .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
    )
    response = await model.ainvoke(
        prepare_structured_output_messages(
            configurable.final_report_model,
            [HumanMessage(content=prompt)],
        )
    )
    result = response if isinstance(response, LLMClaimExtractionResult) else LLMClaimExtractionResult.model_validate(response)
    claims: list[AtomicClaim] = []
    for item in result.claims[:max_claims]:
        claim_text = _clean_claim_text(item.claim_text)
        if not claim_text:
            continue
        claim_type = _normalize_claim_type(item.claim_type, claim_text)
        markers = list(item.citation_markers)
        if not markers and item.source_sentence:
            markers = _extract_markers(item.source_sentence)
        claims.append(
            AtomicClaim(
                claim_id=f"LLM{len(claims) + 1}",
                claim_text=claim_text,
                section=item.section,
                citation_markers=markers,
                claim_type=claim_type,
                risk_level=_normalize_risk_level(
                    item.risk_level,
                    fallback=_detect_risk_level(claim_text, claim_type, markers),
                ),
                requires_citation=bool(item.requires_citation),
                source_sentence=item.source_sentence or claim_text,
            )
        )
    return claims


def _build_llm_claim_extraction_prompt(*, report: str, max_claims: int) -> str:
    return "\n".join(
        [
            "Extract atomic factual claims from the report for RAG verification.",
            f"Return at most {max_claims} claims.",
            "Use only these claim_type values: factual, quantitative, comparison, temporal, causal, definition, source_sensitive.",
            "Set risk_level to high for quantitative, temporal, causal, comparison, or source-sensitive claims.",
            "Preserve any citation markers attached to the source sentence.",
            "Return structured JSON matching the requested schema.",
            "",
            "Report:",
            report,
        ]
    )


def _dedupe_claims(claims: list[AtomicClaim], *, max_claims: int) -> list[AtomicClaim]:
    deduped: list[AtomicClaim] = []
    seen: set[str] = set()
    for claim in claims:
        key = re.sub(r"\W+", " ", claim.claim_text.lower()).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        claim.claim_id = f"C{len(deduped) + 1}"
        deduped.append(claim)
        if len(deduped) >= max_claims:
            break
    return deduped


def _extract_markers(sentence: str) -> list[str]:
    markers = list(CHUNK_CITATION_RE.findall(sentence))
    for match in CITATION_RE.finditer(sentence):
        markers.extend(
            token.strip()
            for token in match.group(1).split(",")
            if token.strip()
        )
    return markers


def _normalize_claim_type(raw_type: Any, text: str) -> str:
    normalized = str(raw_type or "").strip().lower().replace("-", "_")
    aliases = {
        "comparative": "comparison",
        "numeric": "quantitative",
        "number": "quantitative",
    }
    normalized = aliases.get(normalized, normalized)
    allowed = {
        "factual",
        "quantitative",
        "comparison",
        "temporal",
        "causal",
        "definition",
        "source_sensitive",
    }
    if normalized in allowed:
        return normalized
    return _detect_claim_type(text) or "factual"


def _normalize_risk_level(raw_level: Any, *, fallback: str) -> str:
    normalized = str(raw_level or "").strip().lower()
    if normalized in {"low", "medium", "high"}:
        return normalized
    return fallback
