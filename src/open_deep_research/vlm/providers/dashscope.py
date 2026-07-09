"""DashScope/Qwen-VL provider using the OpenAI-compatible API."""

from __future__ import annotations

import base64
import binascii
import os
from dataclasses import dataclass

from openai import OpenAI

from open_deep_research.vlm.base import VisionModelResult


@dataclass
class DashScopeVisionProvider:
    """Qwen-VL provider compatible with Alibaba DashScope."""

    api_key: str | None = None
    model_name: str = "qwen3-vl-flash"
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    timeout_seconds: int = 60
    provider_name: str = "dashscope"
    temperature: float = 0.1
    max_tokens: int = 1024

    def __post_init__(self) -> None:
        self.api_key = self.api_key or os.getenv("DASHSCOPE_API_KEY")
        if not self.api_key:
            raise ValueError("DASHSCOPE_API_KEY is required for DashScope VLM calls.")
        self._client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=float(self.timeout_seconds),
        )

    def describe_image(
        self,
        *,
        image: bytes | str,
        prompt: str,
        mime_type: str = "image/png",
    ) -> VisionModelResult:
        data_url = self._image_to_data_url(image=image, mime_type=mime_type)
        response = self._client.chat.completions.create(
            model=self.model_name,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        text = ""
        if response.choices:
            text = (response.choices[0].message.content or "").strip()
        usage = getattr(response, "usage", None)
        input_tokens = getattr(usage, "prompt_tokens", None) if usage else None
        output_tokens = getattr(usage, "completion_tokens", None) if usage else None
        total_tokens = getattr(usage, "total_tokens", None) if usage else None
        return VisionModelResult(
            text=text,
            provider=self.provider_name,
            model=self.model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            raw_metadata={
                "response_id": getattr(response, "id", None),
                "finish_reason": (
                    getattr(response.choices[0], "finish_reason", None)
                    if response.choices
                    else None
                ),
            },
        )

    @staticmethod
    def _image_to_data_url(*, image: bytes | str, mime_type: str) -> str:
        if isinstance(image, str):
            stripped = image.strip()
            if stripped.startswith(("data:", "http://", "https://")):
                return stripped
            if os.path.exists(stripped):
                with open(stripped, "rb") as handle:
                    image = handle.read()
            else:
                try:
                    image = base64.b64decode(stripped, validate=True)
                except (binascii.Error, ValueError):
                    raise ValueError(
                        "Image input must be bytes, an existing file path, an http(s) URL, "
                        "a data URL, or valid base64."
                    ) from None
        encoded = base64.b64encode(image).decode("utf-8")
        return f"data:{mime_type};base64,{encoded}"
