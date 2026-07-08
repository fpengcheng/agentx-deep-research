import json

from open_deep_research.ingestion.media_enhancer import VISUAL_FIGURE_PARSE_PROFILE
from open_deep_research.ingestion.normalization.schemas import NormalizedVisualPayload


def test_normalized_visual_payload_parses_fenced_json():
    raw = "```json\n" + json.dumps(
        {
            "visual_kind": "chart",
            "transcribed_text": "Revenue increased.",
            "visible_text": "Revenue",
            "data_points": ["2024=10", "2025=20"],
            "confidence": "high",
        }
    ) + "\n```"

    payload = NormalizedVisualPayload.from_model_output(
        raw,
        provider="qwen",
        model="qwen3-vl-flash",
        prompt_profile=VISUAL_FIGURE_PARSE_PROFILE,
    )

    assert payload.visual_kind == "chart"
    assert payload.visible_text == ["Revenue"]
    assert payload.data_points == ["2024=10", "2025=20"]
    assert payload.confidence == "high"
    assert payload.provider == "qwen"
    assert payload.to_metadata()["media.visual_kind"] == "chart"


def test_normalized_visual_payload_falls_back_for_non_json():
    payload = NormalizedVisualPayload.from_model_output("plain OCR text")

    assert payload.visual_kind == "unknown"
    assert payload.transcribed_text == "plain OCR text"
    assert payload.confidence == "low"


def test_normalized_visual_payload_clamps_unknown_values():
    payload = NormalizedVisualPayload.from_model_output(
        json.dumps({"visual_kind": "diagram", "confidence": "certain"})
    )

    assert payload.visual_kind == "unknown"
    assert payload.confidence == "low"
