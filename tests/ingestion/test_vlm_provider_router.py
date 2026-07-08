import base64
import io

from PIL import Image

from open_deep_research.vlm import build_vision_model_provider, vision_model_profiles
from open_deep_research.vlm.providers.openai_compatible import (
    OpenAICompatibleVisionProvider,
)


def test_vision_profiles_expose_qwen_and_glm():
    profiles = vision_model_profiles()

    assert profiles["qwen3vl_flash"]["model"] == "qwen3-vl-flash"
    assert profiles["qwen3vl_flash"]["api_key_env"] == "DASHSCOPE_API_KEY"
    assert profiles["glmcv_flashx"]["model"] == "glm-4.6v-flashx"
    assert profiles["glmcv_flashx"]["base_url"] == "https://api.z.ai/api/paas/v4"


def test_build_vision_provider_uses_qwen_profile(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-key")

    provider = build_vision_model_provider(provider="qwen3vl_flash")

    assert isinstance(provider, OpenAICompatibleVisionProvider)
    assert provider.provider_name == "aliyun"
    assert provider.model_name == "qwen3-vl-flash"
    assert provider.base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert provider.temperature == 0.1
    assert provider.max_tokens == 1024


def test_build_vision_provider_can_select_glm_budget_profile(monkeypatch):
    monkeypatch.setenv("ZAI_API_KEY", "test-key")

    provider = build_vision_model_provider(provider="glmcv_flashx")

    assert isinstance(provider, OpenAICompatibleVisionProvider)
    assert provider.provider_name == "z_ai"
    assert provider.model_name == "glm-4.6v-flashx"
    assert provider.base_url == "https://api.z.ai/api/paas/v4"


def test_model_profile_override_takes_precedence_over_default_provider(monkeypatch):
    monkeypatch.setenv("ZAI_API_KEY", "test-key")

    provider = build_vision_model_provider(
        provider="qwen3vl_flash",
        model="glmcv-flashx",
    )

    assert provider.provider_name == "z_ai"
    assert provider.model_name == "glm-4.6v-flashx"


def test_openai_compatible_provider_sends_image_text_temperature_and_tokens():
    provider = OpenAICompatibleVisionProvider(
        api_key="test-key",
        provider_name="test_vendor",
        model_name="test-vision",
        base_url="https://example.test/v1",
        temperature=0.2,
        max_tokens=256,
    )
    calls = []

    class FakeCompletions:
        @staticmethod
        def create(**kwargs):
            calls.append(kwargs)

            class Message:
                content = "caption"

            class Choice:
                message = Message()
                finish_reason = "stop"

            class Response:
                id = "resp_1"
                choices = [Choice()]
                usage = None

            return Response()

    class FakeClient:
        class chat:
            completions = FakeCompletions()

    provider._client = FakeClient()

    result = provider.describe_image(
        image="data:image/png;base64,AAAA",
        prompt="Describe this image.",
        mime_type="image/png",
    )

    assert result.text == "caption"
    assert calls[0]["model"] == "test-vision"
    assert calls[0]["temperature"] == 0.2
    assert calls[0]["max_tokens"] == 256
    content = calls[0]["messages"][0]["content"]
    assert content[0]["type"] == "image_url"
    assert content[1]["type"] == "text"


def test_openai_compatible_provider_upsizes_tiny_local_images_before_model_call():
    image = Image.new("RGB", (4, 4), color="red")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    data_url = OpenAICompatibleVisionProvider._image_to_data_url(
        image=buffer.getvalue(),
        mime_type="image/png",
    )

    _, encoded = data_url.split(",", 1)
    with Image.open(io.BytesIO(base64.b64decode(encoded))) as normalized:
        assert normalized.size[0] >= 16
        assert normalized.size[1] >= 16
