from open_deep_research_app.model_routes.resolver import (
    DEFAULT_VISION_MODEL,
    resolve_model_matrix,
)
from open_deep_research_app.model_routes.resolver import (
    test_model_capabilities as check_model_capabilities,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceModelMatrix


def test_media_routes_default_to_vision_model_not_base_text_model():
    _, resolved = resolve_model_matrix(
        WorkspaceModelMatrix(base_model="deepseek:deepseek-v4-flash")
    )

    assert resolved["media_description"]["model"] == DEFAULT_VISION_MODEL
    assert resolved["media_description"]["source"] == "vision_default"
    assert resolved["table_image_understanding"]["model"] == DEFAULT_VISION_MODEL


def test_dashscope_vision_model_exposes_vision_capability(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-key")

    result = check_model_capabilities(
        model=DEFAULT_VISION_MODEL,
        route="media_description",
    )

    assert result["status"] == "passed"
    assert result["configured"] is True
    assert result["missing_capabilities"] == []
