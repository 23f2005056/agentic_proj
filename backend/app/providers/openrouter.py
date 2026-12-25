"""OpenRouter Chat Completions adapter (ADR-001, ADR-002).

One asynchronous, non-streaming, structured-output request per call. The adapter
performs no retries, no model fallback and no persistence, and it never logs
messages, generated text or credentials. The orchestration layer owns the
two-attempt policy.

Timeout: ``timeout_seconds`` is a genuine total deadline. The whole exchange
(connect, request write, response headers, first byte, every body chunk and the
end of the body) runs inside one ``asyncio.timeout`` block. On expiry the task
is cancelled at its current await point, the response context manager closes
the connection, and ``ProviderTimeoutError`` is raised.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import SecretStr

from app.config import Settings
from app.providers.errors import (
    InsufficientCreditsError,
    InvalidJsonContentError,
    InvalidProviderResponseError,
    InvalidRequestError,
    MissingApiKeyError,
    ProviderAuthenticationError,
    ProviderError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitError,
    TruncatedOutputError,
    UnsupportedStructuredOutputError,
)

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
SCHEMA_NAME = "tribunal_agent_output"
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
_TRUNCATED_OR_FAILED_FINISH = {"length"}
_ERROR_FINISH = {"error", "content_filter"}
_UNSUPPORTED = re.compile(
    r"no endpoints found|structured output|require_parameters|"
    r"does not support|doesn't support|not support",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ProviderResult:
    """A successful, parsed (but not yet schema-validated) model response."""

    request_id: str | None
    requested_model: str
    model: str | None
    provider: str | None
    parsed: dict[str, Any]
    raw_output: str
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    finish_reason: str | None


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class OpenRouterClient:
    def __init__(
        self,
        api_key: SecretStr | None,
        model_id: str,
        timeout_seconds: int,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        url: str = OPENROUTER_URL,
    ) -> None:
        self._api_key = api_key
        self.model_id = model_id
        self.timeout_seconds = timeout_seconds
        self._url = url
        # Constructing the client opens no connection. The per-operation HTTPX
        # limit is only a secondary bound; asyncio.timeout is the total deadline.
        self._client = httpx.AsyncClient(
            transport=transport, timeout=httpx.Timeout(timeout_seconds)
        )

    @classmethod
    def from_settings(
        cls, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> "OpenRouterClient":
        return cls(
            settings.openrouter_api_key,
            settings.tribunal_model_id,
            settings.tribunal_agent_timeout_seconds,
            transport=transport,
        )

    async def aclose(self) -> None:
        """Release the connection pool. The owner of the client must call this."""
        await self._client.aclose()

    async def __aenter__(self) -> "OpenRouterClient":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    def __repr__(self) -> str:  # never include the key
        return f"OpenRouterClient(model_id={self.model_id!r}, timeout_seconds={self.timeout_seconds})"

    # ------------------------------------------------------------------ public

    async def complete_json(
        self,
        system_message: str,
        user_message: str,
        json_schema: dict[str, Any],
        *,
        model_id: str | None = None,
    ) -> ProviderResult:
        """Run one structured-output completion. Raises a ProviderError on any failure."""
        if self._api_key is None:
            raise MissingApiKeyError()
        requested_model = model_id or self.model_id
        payload = {
            "model": requested_model,
            "messages": [
                {"role": "system", "content": system_message},
                {"role": "user", "content": user_message},
            ],
            "stream": False,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": SCHEMA_NAME, "strict": True, "schema": json_schema},
            },
            # Only an endpoint that supports every parameter sent, including the
            # strict schema, and no switch to another upstream provider if it fails.
            "provider": {"require_parameters": True, "allow_fallbacks": False},
        }
        headers = {
            "Authorization": f"Bearer {self._api_key.get_secret_value()}",
            "Content-Type": "application/json",
        }

        started = time.monotonic()
        status, response_headers, body = await self._post(payload, headers)
        elapsed = time.monotonic() - started

        try:
            result = self._interpret(status, response_headers, body, requested_model)
        except ProviderError as exc:
            exc.served_provider = self._served_provider(body)
            raise
        logger.info(
            "Provider call succeeded: model=%s status=%s elapsed=%.2fs request_id=%s",
            requested_model, status, elapsed, result.request_id,
        )
        return result

    # ----------------------------------------------------------------- private

    async def _post(self, payload: dict, headers: dict) -> tuple[int, httpx.Headers, bytes]:
        """Send the request under one total deadline.

        ``asyncio.timeout`` covers every phase. When it expires the current await
        is cancelled; ``async with ... stream(...)`` then closes the response (and
        its connection) before the exception leaves this block, so nothing keeps
        running afterwards. Cancellation from outside (not our deadline) is not
        swallowed: ``CancelledError`` propagates unchanged.
        """
        chunks: list[bytes] = []
        size = 0
        try:
            async with asyncio.timeout(self.timeout_seconds):
                async with self._client.stream(
                    "POST", self._url, json=payload, headers=headers
                ) as response:
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > MAX_RESPONSE_BYTES:
                            raise InvalidProviderResponseError(
                                "The provider response was too large."
                            )
                        chunks.append(chunk)
                    status, response_headers = response.status_code, response.headers
        except (TimeoutError, httpx.TimeoutException):
            logger.warning("Provider call timed out after %ss", self.timeout_seconds)
            raise ProviderTimeoutError() from None
        except httpx.HTTPError:
            # Connection-level failure. The exception text is dropped on purpose.
            logger.warning("Provider connection failed")
            raise ProviderUnavailableError() from None
        return status, response_headers, b"".join(chunks)

    def _interpret(
        self, status: int, headers: httpx.Headers, body: bytes, requested_model: str
    ) -> ProviderResult:
        data = self._load_json(body)
        if status >= 400:
            raise self._error_for(status, data, headers)

        if not isinstance(data, dict):
            raise InvalidProviderResponseError(http_status=status)

        # OpenRouter can report failures inside an HTTP 200 body.
        if data.get("error"):
            raise self._error_for(self._body_error_code(data["error"], status), data, headers)

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise InvalidProviderResponseError("The provider response contained no choices.")
        choice = choices[0]
        if choice.get("error"):
            raise self._error_for(
                self._body_error_code(choice["error"], 502), {"error": choice["error"]}, headers
            )

        finish_reason = choice.get("finish_reason")
        message = choice.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        text = content if isinstance(content, str) else None

        if finish_reason in _ERROR_FINISH:
            raise ProviderUnavailableError(
                "The provider ended the generation with an error.", raw_output=text
            )
        if finish_reason in _TRUNCATED_OR_FAILED_FINISH:
            raise TruncatedOutputError(raw_output=text)
        if text is None or not text.strip():
            raise InvalidProviderResponseError("The model returned empty content.")

        try:
            parsed = json.loads(text)
        except ValueError:
            raise InvalidJsonContentError(raw_output=text) from None
        if not isinstance(parsed, dict):
            raise InvalidJsonContentError(
                "The model output was valid JSON but not an object.", raw_output=text
            )

        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        return ProviderResult(
            request_id=data.get("id") if isinstance(data.get("id"), str) else None,
            requested_model=requested_model,
            model=data.get("model") if isinstance(data.get("model"), str) else None,
            provider=data.get("provider") if isinstance(data.get("provider"), str) else None,
            parsed=parsed,
            raw_output=text,
            input_tokens=_int_or_none(usage.get("prompt_tokens")),
            output_tokens=_int_or_none(usage.get("completion_tokens")),
            total_tokens=_int_or_none(usage.get("total_tokens")),
            finish_reason=finish_reason if isinstance(finish_reason, str) else None,
        )

    @staticmethod
    def _load_json(body: bytes) -> Any:
        try:
            return json.loads(body) if body else None
        except ValueError:
            return None

    @classmethod
    def _served_provider(cls, body: bytes) -> str | None:
        """The upstream provider named in an unsuccessful response, if any."""
        data = cls._load_json(body)
        if not isinstance(data, dict):
            return None
        error = data.get("error")
        metadata = error.get("metadata") if isinstance(error, dict) else None
        name = data.get("provider") or (
            metadata.get("provider_name") if isinstance(metadata, dict) else None
        )
        return name if isinstance(name, str) else None

    @staticmethod
    def _body_error_code(error: Any, default: int) -> int:
        code = error.get("code") if isinstance(error, dict) else None
        if isinstance(code, str) and code.isdigit():
            code = int(code)
        return code if isinstance(code, int) and not isinstance(code, bool) else default

    @staticmethod
    def _error_for(status: int, data: Any, headers: httpx.Headers) -> ProviderError:
        retry_after = None
        value = headers.get("retry-after")
        if value and value.isdigit():
            retry_after = int(value)
        kw = {"http_status": status}

        if status == 401:
            return ProviderAuthenticationError(**kw)
        if status == 402:
            return InsufficientCreditsError(**kw)
        if status == 408:
            return ProviderTimeoutError(**kw)
        if status == 429:
            return RateLimitError(retry_after_seconds=retry_after, **kw)
        if status >= 500:
            return ProviderUnavailableError(**kw)
        if status in (400, 404, 422):
            error = data.get("error") if isinstance(data, dict) else None
            message = error.get("message") if isinstance(error, dict) else None
            if isinstance(message, str) and _UNSUPPORTED.search(message):
                return UnsupportedStructuredOutputError(**kw)
        if status in (400, 403, 404, 422):
            return InvalidRequestError(**kw)
        return InvalidProviderResponseError(f"The provider returned HTTP {status}.", **kw)
