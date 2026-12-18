"""OpenAI-compatible AI provider adapter."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings


class AiProviderError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.status_code = status_code


@dataclass(frozen=True)
class ProviderResponse:
    content: str
    model: str
    usage: dict[str, int]
    latency_ms: int
    finish_reason: str | None = None


def parse_json_object(content: str) -> dict[str, Any]:
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise AiProviderError(
                "ai_invalid_json", "AI response did not contain a JSON object"
            ) from None
        try:
            value = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AiProviderError(
                "ai_invalid_json", "AI response JSON could not be parsed"
            ) from exc
    if not isinstance(value, dict):
        raise AiProviderError("ai_invalid_json", "AI response must be a JSON object")
    return value


class OpenAiCompatibleProvider:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._semaphore = threading.BoundedSemaphore(settings.ai_max_concurrency)

    def _endpoint(self) -> str:
        assert self.settings.ai_api_base is not None
        base = self.settings.ai_api_base.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return base + "/chat/completions"

    @staticmethod
    def _content_from_message(message: Any) -> str:
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            texts: list[str] = []
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    texts.append(part["text"])
            return "\n".join(texts)
        return ""

    def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        max_tokens: int | None = None,
        temperature: float = 0.0,
        transport: httpx.BaseTransport | None = None,
    ) -> ProviderResponse:
        if not self.settings.ai_api_base:
            raise AiProviderError(
                "ai_not_configured",
                "AI provider is not configured (PARTSTOW_AI_API_BASE and PARTSTOW_AI_MODEL)",
            )
        started = time.perf_counter()
        headers = {"Content-Type": "application/json"}
        if self.settings.ai_api_key:
            headers["Authorization"] = f"Bearer {self.settings.ai_api_key}"
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens or self.settings.ai_max_output_tokens,
        }
        timeout = httpx.Timeout(
            self.settings.ai_request_timeout_seconds,
            connect=self.settings.ai_connect_timeout_seconds,
        )
        last_error: AiProviderError | None = None
        for attempt in range(self.settings.ai_max_retries + 1):
            if attempt > 0:
                delay = min(
                    self.settings.ai_max_retries_wait_seconds,
                    self.settings.ai_retry_backoff_seconds * (2 ** (attempt - 1)),
                )
                time.sleep(delay)
            with self._semaphore:
                try:
                    with httpx.Client(
                        timeout=timeout,
                        follow_redirects=False,
                        transport=transport,
                    ) as client:
                        response = client.post(self._endpoint(), json=payload, headers=headers)
                except httpx.TimeoutException:
                    last_error = AiProviderError(
                        "ai_timeout", "AI provider request timed out", retryable=True
                    )
                    continue
                except httpx.HTTPError:
                    last_error = AiProviderError(
                        "ai_network_error", "AI provider network request failed", retryable=True
                    )
                    continue
            status = response.status_code
            if status == 429:
                last_error = AiProviderError(
                    "ai_rate_limited",
                    "AI provider rate limit exceeded",
                    retryable=True,
                    status_code=status,
                )
                continue
            if status >= 500 or status == 408:
                last_error = AiProviderError(
                    "ai_provider_unavailable",
                    "AI provider is temporarily unavailable",
                    retryable=True,
                    status_code=status,
                )
                continue
            if status in {401, 403}:
                raise AiProviderError(
                    "ai_auth_failed",
                    "AI provider authentication failed",
                    status_code=status,
                )
            if status == 404:
                raise AiProviderError(
                    "ai_model_or_endpoint_not_found",
                    "AI provider endpoint or model was not found",
                    status_code=status,
                )
            if status < 200 or status >= 300:
                raise AiProviderError(
                    "ai_request_rejected",
                    "AI provider rejected the request",
                    status_code=status,
                )
            try:
                body = response.json()
            except ValueError as exc:
                raise AiProviderError(
                    "ai_invalid_response", "AI provider returned invalid JSON"
                ) from exc
            if not isinstance(body, dict):
                raise AiProviderError(
                    "ai_invalid_response", "AI provider returned an invalid response"
                )
            choices = body.get("choices")
            if not isinstance(choices, list) or not choices:
                raise AiProviderError("ai_invalid_response", "AI provider response has no choices")
            choice = choices[0] if isinstance(choices[0], dict) else {}
            message = choice.get("message") if isinstance(choice, dict) else None
            content = self._content_from_message(message)
            if not content.strip():
                raise AiProviderError("ai_invalid_response", "AI provider returned empty content")
            raw_usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
            usage: dict[str, int] = {}
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                value = raw_usage.get(key)
                if isinstance(value, int) and value >= 0:
                    usage[key] = value
            return ProviderResponse(
                content=content,
                model=str(body.get("model") or model),
                usage=usage,
                latency_ms=round((time.perf_counter() - started) * 1000),
                finish_reason=(
                    str(choice.get("finish_reason"))
                    if isinstance(choice, dict) and choice.get("finish_reason")
                    else None
                ),
            )
        if last_error is None:
            last_error = AiProviderError(
                "ai_provider_unavailable", "AI provider request failed", retryable=True
            )
        raise last_error
