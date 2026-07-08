import json

from open_deep_research.ingestion.document_blocks import (
    BlockType,
    DocumentBlock,
    Position,
    TableBlock,
)
from open_deep_research.ingestion.media_enhancer import (
    EQUATION_LATEX_TRANSCRIPTION_PROFILE,
    PAGE_MARKDOWN_TRANSCRIPTION_PROFILE,
    VISUAL_FIGURE_PARSE_PROFILE,
    VISUAL_FIGURE_PARSE_WITH_CONTEXT_PROFILE,
    VlmMediaEnhancer,
)
from open_deep_research.vlm.base import VisionModelResult


class FakeVisionProvider:
    provider_name = "fake_vlm"
    model_name = "fake-vision"

    def __init__(self):
        self.calls = []

    def describe_image(self, *, image, prompt, mime_type="image/png"):
        self.calls.append({"image": image, "prompt": prompt, "mime_type": mime_type})
        return VisionModelResult(
            text=json.dumps(
                {
                    "visual_kind": "chart",
                    "transcribed_text": "Revenue rises from 10 to 20.",
                    "markdown_table": "",
                    "visible_text": ["Figure 1. Revenue trend."],
                    "data_points": ["10", "20"],
                    "axes_labels": [],
                    "legend_labels": [],
                    "units": [],
                    "unclear_regions": [],
                    "confidence": "high",
                }
            ),
            provider=self.provider_name,
            model=self.model_name,
            total_tokens=42,
        )


def test_vlm_media_enhancer_calls_provider_and_updates_block():
    provider = FakeVisionProvider()
    enhancer = VlmMediaEnhancer(provider=provider)
    blocks = [
        DocumentBlock(
            block_id="img1",
            block_type=BlockType.IMAGE,
            text="Figure 1. Revenue trend.",
            image_ref="data:image/png;base64,AAAA",
        )
    ]

    enhanced, trace = enhancer.enhance(blocks)

    assert len(provider.calls) == 1
    assert "Revenue trend" in provider.calls[0]["prompt"]
    assert "Revenue rises from 10 to 20." in enhanced[0].image_description
    assert "Data points: 10; 20" in enhanced[0].text
    assert enhanced[0].metadata["media.visual_payload"]["visual_kind"] == "chart"
    assert enhanced[0].metadata["media.visual_kind"] == "chart"
    assert enhanced[0].metadata["media_enhancement_prompt_profile"] == VISUAL_FIGURE_PARSE_PROFILE
    assert enhanced[0].metadata["media.visual_payload"]["prompt_profile"] == VISUAL_FIGURE_PARSE_PROFILE
    assert trace["events"][0]["prompt_profile"] == VISUAL_FIGURE_PARSE_PROFILE
    assert enhanced[0].metadata["media_enhancement_provider"] == "fake_vlm"
    assert enhanced[0].metadata["media_enhancement_model"] == "fake-vision"
    assert enhanced[0].metadata["media_enhancement_total_tokens"] == 42
    assert trace["mocked"] is False
    assert trace["success_count"] == 1


def test_vlm_media_enhancer_skips_media_without_image_input():
    provider = FakeVisionProvider()
    enhancer = VlmMediaEnhancer(provider=provider)
    blocks = [
        DocumentBlock(
            block_id="table1",
            block_type=BlockType.TABLE,
            text="Metric | Value",
        )
    ]

    enhanced, trace = enhancer.enhance(blocks)

    assert provider.calls == []
    assert enhanced[0].image_description is None
    assert trace["success_count"] == 0
    assert trace["events"][0]["status"] == "skipped"
    assert trace["events"][0]["reason"] == "missing_image_input"


def test_vlm_media_enhancer_reconstructs_table_markdown():
    class TableVisionProvider(FakeVisionProvider):
        def describe_image(self, *, image, prompt, mime_type="image/png"):
            self.calls.append({"image": image, "prompt": prompt, "mime_type": mime_type})
            return VisionModelResult(
                text=json.dumps(
                    {
                        "visual_kind": "table",
                        "transcribed_text": "Metric Value Revenue 20",
                        "markdown_table": "| Metric | Value |\n| --- | --- |\n| Revenue | 20 |",
                        "visible_text": ["Metric", "Value", "Revenue", "20"],
                        "data_points": ["Revenue=20"],
                        "axes_labels": [],
                        "legend_labels": [],
                        "units": [],
                        "unclear_regions": [],
                        "confidence": "high",
                    }
                ),
                provider=self.provider_name,
                model=self.model_name,
                total_tokens=12,
            )

    provider = TableVisionProvider()
    enhancer = VlmMediaEnhancer(provider=provider)
    blocks = [
        DocumentBlock(
            block_id="table1",
            block_type=BlockType.TABLE,
            text="Metric | Value",
            image_ref="data:image/png;base64,AAAA",
            table=TableBlock(markdown="Metric | Value"),
        )
    ]

    enhanced, trace = enhancer.enhance(blocks)

    assert trace["success_count"] == 1
    assert enhanced[0].table.markdown == "| Metric | Value |\n| --- | --- |\n| Revenue | 20 |"
    assert "Revenue=20" in enhanced[0].text
    assert enhanced[0].metadata["media.visual_kind"] == "table"


def test_vlm_media_enhancer_transcribes_equation_to_latex():
    class EquationVisionProvider(FakeVisionProvider):
        def describe_image(self, *, image, prompt, mime_type="image/png"):
            self.calls.append({"image": image, "prompt": prompt, "mime_type": mime_type})
            return VisionModelResult(
                text=json.dumps(
                    {
                        "visual_kind": "equation",
                        "latex": r"(11)\quad r_t = \sqrt{1-\beta_t}\,r_{t-1} + \sqrt{\beta_t}\,\epsilon_t",
                        "transcribed_text": r"r_t = sqrt(1-beta_t) r_{t-1} + sqrt(beta_t) epsilon_t",
                        "visible_text": ["(11)", "r_t", "beta_t", "epsilon_t"],
                        "unclear_regions": [],
                        "confidence": "high",
                    }
                ),
                provider=self.provider_name,
                model=self.model_name,
                total_tokens=18,
            )

    provider = EquationVisionProvider()
    enhancer = VlmMediaEnhancer(provider=provider)
    blocks = [
        DocumentBlock(
            block_id="eq1",
            block_type=BlockType.EQUATION,
            text="(11) r=√1-Btrt-1+βt-1.",
            image_ref="data:image/png;base64,AAAA",
        )
    ]

    enhanced, trace = enhancer.enhance(blocks)

    assert trace["success_count"] == 1
    assert trace["events"][0]["prompt_profile"] == EQUATION_LATEX_TRANSCRIPTION_PROFILE
    assert "strict mathematical formula transcription engine" in provider.calls[0]["prompt"]
    assert enhanced[0].text.startswith("$$")
    assert r"\sqrt{1-\beta_t}" in enhanced[0].text
    assert enhanced[0].metadata["media.visual_kind"] == "equation"
    assert enhanced[0].metadata["latex"].startswith("(11)")
    assert enhanced[0].metadata["equation"].startswith("(11)")
    assert enhanced[0].metadata["media.visual_payload"]["latex"].startswith("(11)")


def test_vlm_media_enhancer_prefers_pdf_crop_for_equation(monkeypatch):
    class EquationVisionProvider(FakeVisionProvider):
        def describe_image(self, *, image, prompt, mime_type="image/png"):
            self.calls.append({"image": image, "prompt": prompt, "mime_type": mime_type})
            return VisionModelResult(
                text=json.dumps(
                    {
                        "visual_kind": "equation",
                        "latex": r"r_t = \sqrt{1-\beta_t}\,r_{t-1}",
                        "transcribed_text": r"r_t = sqrt(1-beta_t) r_{t-1}",
                        "visible_text": ["r_t", "beta_t"],
                        "unclear_regions": [],
                        "confidence": "high",
                    }
                ),
                provider=self.provider_name,
                model=self.model_name,
                total_tokens=18,
            )

    crop_calls = []

    def fake_crop_pdf_block(*, document_path, block):
        crop_calls.append({"document_path": document_path, "block_id": block.block_id})
        return b"pdf-crop"

    monkeypatch.setattr(VlmMediaEnhancer, "_crop_pdf_block", staticmethod(fake_crop_pdf_block))

    provider = EquationVisionProvider()
    enhancer = VlmMediaEnhancer(provider=provider)
    blocks = [
        DocumentBlock(
            block_id="eq-pdf",
            block_type=BlockType.EQUATION,
            text="r=√1-Btrt-1",
            image_ref="data:image/png;base64,OLDTIGHTCROP",
            positions=[Position(page_num=1, x0=120, x1=260, top=300, bottom=318)],
        )
    ]

    enhanced, trace = enhancer.enhance(
        blocks,
        document_path="/tmp/source.pdf",
        content_type="application/pdf",
    )

    assert crop_calls == [{"document_path": "/tmp/source.pdf", "block_id": "eq-pdf"}]
    assert provider.calls[0]["image"] == b"pdf-crop"
    assert provider.calls[0]["mime_type"] == "image/png"
    assert trace["events"][0]["image_source"] == "pdf_position_crop"
    assert enhanced[0].metadata["media_enhancement_image_source"] == "pdf_position_crop"


def test_vlm_media_enhancer_keeps_direct_image_priority_for_non_equation(monkeypatch):
    def fail_if_called(*, document_path, block):
        raise AssertionError("non-equation media should use direct image input first")

    monkeypatch.setattr(VlmMediaEnhancer, "_crop_pdf_block", staticmethod(fail_if_called))

    provider = FakeVisionProvider()
    enhancer = VlmMediaEnhancer(provider=provider)
    blocks = [
        DocumentBlock(
            block_id="figure-pdf",
            block_type=BlockType.IMAGE,
            text="Figure 1.",
            image_ref="data:image/png;base64,FIGURECROP",
            positions=[Position(page_num=1, x0=120, x1=260, top=300, bottom=318)],
        )
    ]

    enhanced, trace = enhancer.enhance(
        blocks,
        document_path="/tmp/source.pdf",
        content_type="application/pdf",
    )

    assert provider.calls[0]["image"] == "data:image/png;base64,FIGURECROP"
    assert trace["events"][0]["image_source"] == "block_image_ref"
    assert enhanced[0].metadata["media_enhancement_image_source"] == "block_image_ref"


def test_vlm_media_enhancer_uses_larger_pdf_crop_options_for_equations():
    assert VlmMediaEnhancer._pdf_crop_options(
        DocumentBlock(block_id="eq", block_type=BlockType.EQUATION, text="")
    ) == (24.0, 14.0, 4.0)
    assert VlmMediaEnhancer._pdf_crop_options(
        DocumentBlock(block_id="img", block_type=BlockType.IMAGE, text="")
    ) == (0.0, 0.0, 2.0)


def test_vlm_media_enhancer_uses_context_prompt_profile():
    provider = FakeVisionProvider()
    enhancer = VlmMediaEnhancer(provider=provider)
    blocks = [
        DocumentBlock(
            block_id="img-context",
            block_type=BlockType.IMAGE,
            text="Figure A.",
            image_ref="data:image/png;base64,AAAA",
            metadata={
                "context_above": "The surrounding text defines ARR as annual recurring revenue.",
                "context_below": "The next paragraph compares 2023 and 2024.",
            },
        )
    ]

    enhanced, trace = enhancer.enhance(blocks)

    assert trace["success_count"] == 1
    assert enhanced[0].metadata["media_enhancement_prompt_profile"] == (
        VISUAL_FIGURE_PARSE_WITH_CONTEXT_PROFILE
    )
    assert trace["events"][0]["prompt_profile"] == VISUAL_FIGURE_PARSE_WITH_CONTEXT_PROFILE
    assert "Context above:" in provider.calls[0]["prompt"]
    assert "annual recurring revenue" in provider.calls[0]["prompt"]
    assert "Do not add facts from context" in provider.calls[0]["prompt"]


def test_vlm_media_enhancer_uses_page_transcription_profile_for_pdf_page_image():
    class PageVisionProvider(FakeVisionProvider):
        def describe_image(self, *, image, prompt, mime_type="image/png"):
            self.calls.append({"image": image, "prompt": prompt, "mime_type": mime_type})
            return VisionModelResult(
                text=json.dumps(
                    {
                        "visual_kind": "page",
                        "transcribed_text": "# Report\n\n| Metric | Value |\n| --- | --- |\n| ARR | 20 |",
                        "markdown_table": "| Metric | Value |\n| --- | --- |\n| ARR | 20 |",
                        "visible_text": ["Report", "Metric", "Value", "ARR", "20"],
                        "data_points": ["ARR=20"],
                        "axes_labels": [],
                        "legend_labels": [],
                        "units": [],
                        "unclear_regions": [],
                        "confidence": "high",
                    }
                ),
                provider=self.provider_name,
                model=self.model_name,
                total_tokens=33,
            )

    provider = PageVisionProvider()
    enhancer = VlmMediaEnhancer(provider=provider)
    blocks = [
        DocumentBlock(
            block_id="pdf-page-1",
            block_type=BlockType.IMAGE,
            text="Image-only PDF page 1. OCR text is unavailable in the fallback parser.",
            page_num=1,
            image_ref="pdf-page-image://1",
            metadata={"media.data_url": "data:image/png;base64,AAAA"},
        )
    ]

    enhanced, trace = enhancer.enhance(blocks, content_type="application/pdf")

    assert trace["success_count"] == 1
    assert enhanced[0].metadata["media_enhancement_prompt_profile"] == (
        PAGE_MARKDOWN_TRANSCRIPTION_PROFILE
    )
    assert enhanced[0].metadata["media.visual_kind"] == "page"
    assert enhanced[0].metadata["media.visual_payload"]["prompt_profile"] == (
        PAGE_MARKDOWN_TRANSCRIPTION_PROFILE
    )
    assert trace["events"][0]["prompt_profile"] == PAGE_MARKDOWN_TRANSCRIPTION_PROFILE
    assert "strict visual document transcription engine" in provider.calls[0]["prompt"]
    assert "clean Markdown transcription" in provider.calls[0]["prompt"]
    assert "# Report" in enhanced[0].text
