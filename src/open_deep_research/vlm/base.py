"""Small provider contract for vision-language model calls."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class VisionModelResult:
    """Normalized response from a vision-language provider."""

    text: str
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    raw_metadata: dict = field(default_factory=dict)


class VisionModelProvider(Protocol):
    """Provider interface modeled after DeepDoc vision abstraction."""

    provider_name: str
    model_name: str

    def describe_image(
        self,
        *,
        image: bytes | str,
        prompt: str,
        mime_type: str = "image/png",
    ) -> VisionModelResult: ...
