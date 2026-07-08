"""OpenAI / OpenRouter / DeepSeek backed LLM client for DRB evaluation.

This file overrides the upstream DRB `utils/api.py` after the official vendor
files are downloaded. It keeps the public names expected by the official RACE
and FACT scripts while allowing scoring to use DeepSeek Pro via an
OpenAI-compatible `/chat/completions` endpoint.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any

import requests

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)

LLM_BACKEND = os.environ.get("LLM_BACKEND", "deepseek").lower()

_BACKEND_DEFAULTS = {
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "race": "openai/gpt-5.5",
        "fact": "openai/gpt-5.4-mini",
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "key_env": "OPENAI_API_KEY",
        "race": "gpt-5.5",
        "fact": "gpt-5.4-mini",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "key_env": "DEEPSEEK_API_KEY",
        "race": "deepseek-v4-flash",
        "fact": "deepseek-v4-flash",
    },
}

if LLM_BACKEND not in _BACKEND_DEFAULTS:
    raise ValueError(
        f"Unknown LLM_BACKEND={LLM_BACKEND!r}; expected one of "
        f"{list(_BACKEND_DEFAULTS)}"
    )

_BACKEND = _BACKEND_DEFAULTS[LLM_BACKEND]
_BASE_URL_ENV = {
    "openrouter": "OPENROUTER_BASE_URL",
    "openai": "OPENAI_BASE_URL",
    "deepseek": "DEEPSEEK_BASE_URL",
}[LLM_BACKEND]
_BASE_URL = os.environ.get(_BASE_URL_ENV, _BACKEND["base_url"])
_KEY_ENV = _BACKEND["key_env"]
API_KEY = os.environ.get(_KEY_ENV, "")

Model = os.environ.get("RACE_MODEL", _BACKEND["race"])
FACT_Model = os.environ.get("FACT_MODEL", _BACKEND["fact"])

READ_API_KEY = os.environ.get("JINA_API_KEY", "")
JINA_HTTP_TIMEOUT_S = int(os.environ.get("JINA_HTTP_TIMEOUT", "30"))

MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "64000"))
HTTP_TIMEOUT_S = int(os.environ.get("LLM_HTTP_TIMEOUT", "600"))
HTTP_RETRIES = int(os.environ.get("LLM_HTTP_RETRIES", "3"))
HTTP_RETRY_DELAY_S = float(os.environ.get("LLM_HTTP_RETRY_DELAY_S", "2"))

_STAGE_CFG = {
    "clean": {"reasoning_effort": None, "thinking": "disabled"},
    "score": {"reasoning_effort": "medium", "thinking": "enabled"},
    "fact": {"reasoning_effort": None, "thinking": "disabled"},
}


def _resolve_stage(stage: str | None) -> dict[str, str]:
    if stage is None:
        return _STAGE_CFG["score"]
    if stage not in _STAGE_CFG:
        raise ValueError(f"Unknown stage={stage!r}; expected {list(_STAGE_CFG)}")
    return _STAGE_CFG[stage]


class AIClient:
    """OpenAI-compatible chat-completions client used by RACE and FACT."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or API_KEY
        if not self.api_key:
            raise ValueError(
                f"API key not provided. Set env {_KEY_ENV} for backend {LLM_BACKEND}."
            )
        self.model = model or Model
        self.base_url = _BASE_URL.rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if LLM_BACKEND == "openrouter":
            headers["HTTP-Referer"] = os.environ.get(
                "OPENROUTER_REFERER",
                "https://github.com/Ayanami0730/deep_research_bench",
            )
            headers["X-Title"] = os.environ.get("OPENROUTER_TITLE", "DRB")
        return headers

    @staticmethod
    def _build_messages(user_prompt: str, system_prompt: str) -> list[dict[str, str]]:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})
        return messages

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        last_exc: Exception | None = None
        for attempt in range(1, HTTP_RETRIES + 1):
            try:
                response = requests.post(
                    url,
                    headers=self._headers(),
                    json=payload,
                    timeout=HTTP_TIMEOUT_S,
                )
                if response.status_code == 200:
                    return response.json()
                if response.status_code in {429, 500, 502, 503, 504} and attempt < HTTP_RETRIES:
                    time.sleep(HTTP_RETRY_DELAY_S * attempt)
                    continue
                raise Exception(
                    f"{LLM_BACKEND} chat/completions {response.status_code}: "
                    f"{response.text[:500]}"
                )
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < HTTP_RETRIES:
                    time.sleep(HTTP_RETRY_DELAY_S * attempt)
                    continue
                raise

        if last_exc is not None:
            raise last_exc
        raise RuntimeError("Unexpected request failure without captured exception.")

    def generate(
        self,
        user_prompt: str,
        system_prompt: str = "",
        model: str | None = None,
        return_metadata: bool = False,
        stage: str | None = None,
    ) -> str | tuple[str, str]:
        stage_cfg = _resolve_stage(stage)
        payload: dict[str, Any] = {
            "model": model or self.model,
            "messages": self._build_messages(user_prompt, system_prompt),
        }

        if LLM_BACKEND == "deepseek":
            payload["max_tokens"] = MAX_OUTPUT_TOKENS
            payload["thinking"] = {"type": stage_cfg["thinking"]}
            if stage_cfg["thinking"] == "enabled" and stage_cfg.get("reasoning_effort"):
                payload["reasoning_effort"] = stage_cfg["reasoning_effort"]
        else:
            payload["max_completion_tokens"] = MAX_OUTPUT_TOKENS
            payload["reasoning_effort"] = stage_cfg["reasoning_effort"]

        try:
            data = self._post(payload)
        except Exception as exc:
            raise Exception(f"Failed to generate content: {exc}") from exc

        try:
            choice = data["choices"][0]
            content = choice["message"]["content"] or ""
            stop_reason = choice.get("finish_reason", "stop")
        except (KeyError, IndexError, TypeError) as exc:
            raise Exception(f"Malformed response from {LLM_BACKEND}: {data!r}") from exc

        if return_metadata:
            return content, stop_reason
        return content


def call_model(user_prompt: str) -> str:
    """Default FACT pipeline call."""

    client = AIClient(model=FACT_Model)
    return client.generate(user_prompt, stage="fact")


class WebScrapingJinaTool:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.environ.get("JINA_API_KEY")
        if not self.api_key:
            raise ValueError("Jina API key not provided. Set JINA_API_KEY.")

    def __call__(self, url: str) -> dict[str, Any]:
        try:
            jina_url = f"https://r.jina.ai/{url}"
            headers = {
                "Accept": "application/json",
                "Authorization": self.api_key,
                "X-Timeout": "60000",
                "X-With-Generated-Alt": "true",
            }
            response = requests.get(jina_url, headers=headers, timeout=JINA_HTTP_TIMEOUT_S)
            if response.status_code != 200:
                raise Exception(f"Jina AI Reader Failed for {url}: {response.status_code}")
            response_dict = response.json()
            return {
                "url": response_dict["data"]["url"],
                "title": response_dict["data"]["title"],
                "description": response_dict["data"]["description"],
                "content": response_dict["data"]["content"],
                "publish_time": response_dict["data"].get("publishedTime", "unknown"),
            }
        except Exception as exc:
            logger.error(str(exc))
            return {
                "url": url,
                "content": "",
                "error": str(exc),
            }


_jina_tool: WebScrapingJinaTool | None = None


def scrape_url(url: str) -> dict[str, Any]:
    global _jina_tool
    if _jina_tool is None:
        _jina_tool = WebScrapingJinaTool()
    return _jina_tool(url)


if __name__ == "__main__":
    print(f"Backend: {LLM_BACKEND}")
    print(f"Base URL: {_BASE_URL}")
    print(f"RACE Model: {Model}")
    print(f"FACT Model: {FACT_Model}")
    print(f"Key env: {_KEY_ENV} (set={bool(API_KEY)})")
