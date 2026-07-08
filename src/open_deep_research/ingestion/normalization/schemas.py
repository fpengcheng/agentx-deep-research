"""Schemas for normalized parser block payloads."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

VISUAL_KINDS = {"table", "chart", "figure", "page", "screenshot", "equation", "unknown"}
CONFIDENCE_VALUES = {"high", "medium", "low"}


def string_list(value: object) -> list[str]:
    """Normalize model/parser list-like values into `list[str]`."""

    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, tuple):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def normalize_confidence(value: object, *, default: str = "low") -> str:
    confidence = str(value or default).strip().lower()
    return confidence if confidence in CONFIDENCE_VALUES else default


def normalize_visual_kind(value: object) -> str:
    visual_kind = str(value or "unknown").strip().lower()
    return visual_kind if visual_kind in VISUAL_KINDS else "unknown"


@dataclass
class NormalizedVisualPayload:
    """Structured payload extracted from VLM image/table parsing."""

    visual_kind: str = "unknown"
    transcribed_text: str = ""
    latex: str = ""
    markdown_table: str = ""
    visible_text: list[str] = field(default_factory=list)
    data_points: list[str] = field(default_factory=list)
    axes_labels: list[str] = field(default_factory=list)
    legend_labels: list[str] = field(default_factory=list)
    units: list[str] = field(default_factory=list)
    unclear_regions: list[str] = field(default_factory=list)
    confidence: str = "low"
    provider: str | None = None
    model: str | None = None
    prompt_profile: str | None = None
    image_source: str | None = None

    @classmethod
    def from_model_output(
        cls,
        raw_text: str,
        *,
        provider: str | None = None,
        model: str | None = None,
        prompt_profile: str | None = None,
        image_source: str | None = None,
    ) -> NormalizedVisualPayload:
        payload = cls._loads_payload(raw_text)
        if not isinstance(payload, dict):
            return cls(
                transcribed_text=(raw_text or "").strip(),
                provider=provider,
                model=model,
                prompt_profile=prompt_profile,
                image_source=image_source,
            )
        return cls.from_dict(
            payload,
            provider=provider,
            model=model,
            prompt_profile=prompt_profile,
            image_source=image_source,
            fallback_text=raw_text,
        )

    @classmethod
    def from_dict(
        cls,
        payload: dict[str, Any],
        *,
        provider: str | None = None,
        model: str | None = None,
        prompt_profile: str | None = None,
        image_source: str | None = None,
        fallback_text: str = "",
    ) -> NormalizedVisualPayload:
        transcribed = str(payload.get("transcribed_text") or "").strip()
        if not transcribed and fallback_text and not cls._looks_like_json(fallback_text):
            transcribed = fallback_text.strip()
        return cls(
            visual_kind=normalize_visual_kind(payload.get("visual_kind")),
            transcribed_text=transcribed,
            latex=str(
                payload.get("latex")
                or payload.get("latex_equation")
                or payload.get("equation_latex")
                or ""
            ).strip(),
            markdown_table=str(payload.get("markdown_table") or "").strip(),
            visible_text=string_list(payload.get("visible_text")),
            data_points=string_list(payload.get("data_points")),
            axes_labels=string_list(payload.get("axes_labels")),
            legend_labels=string_list(payload.get("legend_labels")),
            units=string_list(payload.get("units")),
            unclear_regions=string_list(payload.get("unclear_regions")),
            confidence=normalize_confidence(payload.get("confidence")),
            provider=provider or _optional_str(payload.get("provider")),
            model=model or _optional_str(payload.get("model")),
            prompt_profile=prompt_profile or _optional_str(payload.get("prompt_profile")),
            image_source=image_source or _optional_str(payload.get("image_source")),
        )

    @classmethod
    def from_metadata(cls, metadata: dict[str, Any]) -> NormalizedVisualPayload | None:
        raw = metadata.get("media.visual_payload")
        if not raw:
            return None
        if isinstance(raw, str):
            return cls.from_model_output(
                raw,
                provider=_optional_str(metadata.get("media_enhancement_provider")),
                model=_optional_str(metadata.get("media_enhancement_model")),
                prompt_profile=_optional_str(metadata.get("media_enhancement_prompt_profile")),
                image_source=_optional_str(metadata.get("media_enhancement_image_source")),
            )
        if isinstance(raw, dict):
            return cls.from_dict(
                raw,
                provider=_optional_str(metadata.get("media_enhancement_provider")),
                model=_optional_str(metadata.get("media_enhancement_model")),
                prompt_profile=_optional_str(metadata.get("media_enhancement_prompt_profile")),
                image_source=_optional_str(metadata.get("media_enhancement_image_source")),
            )
        return None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_metadata(self) -> dict[str, Any]:
        payload = self.to_dict()
        return {
            "media.visual_payload": payload,
            "media.visual_kind": self.visual_kind,
            "media.latex": self.latex,
            "latex": self.latex,
            "equation": self.latex,
            "media.visible_text": list(self.visible_text),
            "media.data_points": list(self.data_points),
            "media.axes_labels": list(self.axes_labels),
            "media.legend_labels": list(self.legend_labels),
            "media.units": list(self.units),
            "media.unclear_regions": list(self.unclear_regions),
            "media.visual_confidence": self.confidence,
            "media.prompt_profile": self.prompt_profile,
        }

    @staticmethod
    def _loads_payload(raw_text: str) -> object:
        text = (raw_text or "").strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _looks_like_json(raw_text: str) -> bool:
        text = (raw_text or "").strip()
        return text.startswith("{") or text.startswith("```")


@dataclass
class NormalizedTablePayload:
    """Structured table payload normalized from parser or VLM table output."""

    html: str | None = None
    markdown: str | None = None
    caption: str | None = None
    columns: list[str] = field(default_factory=list)
    header_rows: list[list[str]] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    row_start: int | None = None
    row_end: int | None = None
    col_start: int | None = None
    col_end: int | None = None
    cell_spans: list[dict[str, Any]] = field(default_factory=list)
    source: str = "unknown"
    confidence: str = "medium"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NormalizedBlockQuality:
    """Block-level quality flags generated before cleaning/chunking."""

    text_quality: str = "medium"
    structure_quality: str = "medium"
    visual_quality: str = "none"
    position_quality: str = "none"
    is_garbled: bool = False
    is_boilerplate: bool = False
    should_index: bool = True
    should_cite: bool = True
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _optional_str(value: object) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None
