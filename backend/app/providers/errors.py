"""Typed provider exceptions.

Messages are fixed, safe strings: they never contain the API key, request
headers, request configuration or provider response bodies. Every exception
carries the execution status and structured error code the future orchestration
layer should record (API_CONTRACT.md §9), so the adapter never decides retries.

``raw_output`` (when the model did generate text) is available as an attribute
for later persistence; it is deliberately excluded from ``str()`` and ``repr()``.
"""

from __future__ import annotations


class ProviderError(Exception):
    #: Execution status to record for the attempt (PENDING/RUNNING are not terminal).
    execution_status = "FAILED"
    #: Structured error code (agent_executions.error_code).
    error_code = "PROVIDER_ERROR"
    default_message = "The model provider request failed."
    #: Upstream provider named in the response, when there was one.
    served_provider: str | None = None

    def __init__(
        self,
        message: str | None = None,
        *,
        http_status: int | None = None,
        raw_output: str | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message or self.default_message)
        self.http_status = http_status
        self.raw_output = raw_output
        self.retry_after_seconds = retry_after_seconds

    @property
    def safe_message(self) -> str:
        return self.args[0]

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.args[0]!r}, http_status={self.http_status!r})"


class MissingApiKeyError(ProviderError):
    default_message = "OPENROUTER_API_KEY is not configured."


class ProviderAuthenticationError(ProviderError):
    default_message = "The provider rejected the credentials."


class InsufficientCreditsError(ProviderError):
    default_message = "The provider account has insufficient credits."


class RateLimitError(ProviderError):
    default_message = "The provider rate limit was exceeded."


class ProviderUnavailableError(ProviderError):
    default_message = "The provider is unavailable."


class ProviderTimeoutError(ProviderError):
    execution_status = "TIMED_OUT"
    error_code = "TIMEOUT"
    default_message = "The provider request timed out."


class InvalidRequestError(ProviderError):
    default_message = "The provider rejected the request."


class UnsupportedStructuredOutputError(ProviderError):
    default_message = "No provider endpoint supports the requested structured output."


class InvalidProviderResponseError(ProviderError):
    default_message = "The provider returned an invalid response."


class InvalidJsonContentError(ProviderError):
    execution_status = "INVALID_OUTPUT"
    error_code = "OUTPUT_PARSE_ERROR"
    default_message = "The model output was not a valid JSON object."


class TruncatedOutputError(ProviderError):
    execution_status = "INVALID_OUTPUT"
    error_code = "OUTPUT_PARSE_ERROR"
    default_message = "The model output was truncated or incomplete."
