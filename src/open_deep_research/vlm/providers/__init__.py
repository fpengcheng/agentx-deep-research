"""Concrete VLM providers."""

from open_deep_research.vlm.providers.dashscope import DashScopeVisionProvider
from open_deep_research.vlm.providers.openai_compatible import (
    OpenAICompatibleVisionProvider,
)

__all__ = ["DashScopeVisionProvider", "OpenAICompatibleVisionProvider"]
