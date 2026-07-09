"""OpenAI-compatible vision-language provider."""

from __future__ import annotations

import base64
import binascii
import io
import os
from dataclasses import dataclass

from openai import OpenAI

from open_deep_research.vlm.base import VisionModelResult


@dataclass
class OpenAICompatibleVisionProvider:
    """Vision provider using OpenAI-compatible chat completions."""

    api_key: str | None = None
    api_key_env: str = "DASHSCOPE_API_KEY"
    model_name: str = "qwen3-vl-flash"
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    timeout_seconds: int = 60
    provider_name: str = "aliyun"
    temperature: float = 0.1
    max_tokens: int = 1024

    def __post_init__(self) -> None:
        self.api_key = self.api_key or os.getenv(self.api_key_env)
        if not self.api_key:
            raise ValueError(f"{self.api_key_env} is required for {self.provider_name} VLM calls.")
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
                        {"type": "image_url", "image_url": {"url": data_url}},
                        {"type": "text", "text": prompt},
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
            if stripped.startswith(("http://", "https://")):
                return stripped
            if stripped.startswith("data:"):
                normalized = OpenAICompatibleVisionProvider._normalize_data_url(stripped)
                if normalized:
                    return normalized
                raise ValueError("Invalid image data URL for VLM request.")
            if os.path.exists(stripped):
                with open(stripped, "rb") as handle:
                    image = handle.read()
            else:
                try:
                    image = base64.b64decode(stripped, validate=True)
                except (binascii.Error, ValueError):
                    raise ValueError(
                        "Image input must be bytes, an existing file path, an http(s) URL, "
                        "a valid data URL, or valid base64."
                    ) from None
        image, mime_type = OpenAICompatibleVisionProvider._normalize_image_bytes(
            image,
            mime_type=mime_type,
        )
        encoded = base64.b64encode(image).decode("utf-8")
        return f"data:{mime_type};base64,{encoded}"

    @staticmethod
    def _normalize_data_url(data_url: str) -> str | None:
        if ";base64," not in data_url:
            return None
        header, encoded = data_url.split(",", 1)
        mime_type = header.replace("data:", "").replace(";base64", "") or "image/png"
        try:
            payload = base64.b64decode(encoded)
        except (binascii.Error, ValueError):
            return None
        payload, mime_type = OpenAICompatibleVisionProvider._normalize_image_bytes(
            payload,
            mime_type=mime_type,
        )
        return f"data:{mime_type};base64,{base64.b64encode(payload).decode('utf-8')}"

    @staticmethod
    def _normalize_image_bytes(
        image: bytes,
        *,
        mime_type: str,
        min_side: int = 16,
    ) -> tuple[bytes, str]:
        try:
            from PIL import Image
        except Exception:
            return image, mime_type
        try:
            with Image.open(io.BytesIO(image)) as img:
                width, height = img.size
                if width >= min_side and height >= min_side:
                    return image, mime_type
                scale = max(min_side / max(width, 1), min_side / max(height, 1))
                new_size = (
                    max(min_side, int(round(width * scale))),
                    max(min_side, int(round(height * scale))),
                )
                resample = getattr(Image.Resampling, "NEAREST", Image.NEAREST)
                resized = img.convert("RGB").resize(new_size, resample=resample)
                output = io.BytesIO()
                resized.save(output, format="PNG")
                return output.getvalue(), "image/png"
        except Exception:
            return image, mime_type
