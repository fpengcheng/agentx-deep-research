"""Provider factory for vision-language model calls."""

from __future__ import annotations

import os
from dataclasses import dataclass

from open_deep_research.vlm.base import VisionModelProvider
from open_deep_research.vlm.providers.openai_compatible import (
    OpenAICompatibleVisionProvider,
)

VISION_DEFAULT = "qwen3vl_flash"
VISION_BUDGET = "glmcv_flashx"


@dataclass(frozen=True)
class VisionModelProfile:
    vendor: str
    model: str
    base_url: str
    api_key_env: str
    temperature: float = 0.1
    max_tokens: int = 1024


VISION_MODEL_PROFILES: dict[str, VisionModelProfile] = {
    "qwen3vl_flash": VisionModelProfile(
        vendor="aliyun",
        model="qwen3-vl-flash",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key_env="DASHSCOPE_API_KEY",
    ),
    "glmcv_flashx": VisionModelProfile(
        vendor="z_ai",
        model="glm-4.6v-flashx",
        base_url="https://api.z.ai/api/paas/v4",
        api_key_env="ZAI_API_KEY",
    ),
}

_PROVIDER_PROFILE_ALIASES = {
    "dashscope": "qwen3vl_flash",
    "aliyun": "qwen3vl_flash",
    "alibaba": "qwen3vl_flash",
    "qwen": "qwen3vl_flash",
    "tongyi_qianwen": "qwen3vl_flash",
    "tongyi-qianwen": "qwen3vl_flash",
    "z_ai": "glmcv_flashx",
    "zai": "glmcv_flashx",
    "z.ai": "glmcv_flashx",
    "glm": "glmcv_flashx",
}


def vision_model_profiles() -> dict[str, dict[str, object]]:
    """Return configured built-in vision profiles for UI/config discovery."""

    return {
        name: {
            "vendor": profile.vendor,
            "model": profile.model,
            "base_url": profile.base_url,
            "api_key_env": profile.api_key_env,
            "temperature": profile.temperature,
            "max_tokens": profile.max_tokens,
        }
        for name, profile in VISION_MODEL_PROFILES.items()
    }


def build_vision_model_provider(
    *,
    provider: str = VISION_DEFAULT,
    model: str = "",
    base_url: str | None = None,
    api_key_env: str = "",
    timeout_seconds: int = 60,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> VisionModelProvider:
    """Build a VLM provider from runtime config."""

    profile = _resolve_profile(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key_env=api_key_env,
    )
    explicit_model = (model or "").strip()
    explicit_model_key = explicit_model.lower().replace("-", "_")
    if explicit_model_key in VISION_MODEL_PROFILES:
        explicit_model = ""

    return OpenAICompatibleVisionProvider(
        api_key=os.getenv(api_key_env or profile.api_key_env),
        api_key_env=api_key_env or profile.api_key_env,
        model_name=explicit_model or profile.model,
        base_url=base_url or profile.base_url,
        timeout_seconds=timeout_seconds,
        provider_name=profile.vendor,
        temperature=profile.temperature if temperature is None else temperature,
        max_tokens=profile.max_tokens if max_tokens is None else max_tokens,
    )


def _resolve_profile(
    *,
    provider: str,
    model: str,
    base_url: str | None,
    api_key_env: str,
) -> VisionModelProfile:
    provider_key = (provider or "").strip().lower().replace("-", "_")
    model_key = (model or "").strip().lower().replace("-", "_")
    profile_name = (
        model_key
        if model_key in VISION_MODEL_PROFILES
        else provider_key
        if provider_key in VISION_MODEL_PROFILES
        else _PROVIDER_PROFILE_ALIASES.get(provider_key)
    )
    if profile_name:
        return VISION_MODEL_PROFILES[profile_name]
    if provider_key in {"openai_compatible", "openai-compatible"}:
        if not model:
            raise ValueError("model is required for openai_compatible VLM provider.")
        if not base_url:
            raise ValueError("base_url is required for openai_compatible VLM provider.")
        return VisionModelProfile(
            vendor="openai_compatible",
            model=model,
            base_url=base_url,
            api_key_env=api_key_env or "OPENAI_API_KEY",
        )
    raise ValueError(f"Unsupported VLM provider: {provider}")
