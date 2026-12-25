"""OpenRouter adapter tests. All traffic goes through httpx.MockTransport (or a
fake async transport): no network connection is made and no credits are consumed.
The tests are plain sync functions that drive the async adapter with asyncio.run."""

import asyncio
import json
import logging
import socket
import time

import httpx
import pytest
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
from app.providers.openrouter import OPENROUTER_URL, OpenRouterClient

API_KEY = "sk-or-v1-TOPSECRETKEYVALUE"
SYSTEM = "SYSTEM-PRIVATE-INSTRUCTIONS"
USER = "USER-PRIVATE-CASE-TEXT"
SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string"}},
    "required": ["verdict"],
    "additionalProperties": False,
}
GOOD_CONTENT = '{"verdict": "JUSTIFIED"}'


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    real_connect = socket.socket.connect

    def refuse(self, address, *args, **kwargs):
        # Loopback is allowed only because asyncio itself uses it internally.
        if not (isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1")):
            raise AssertionError("network access attempted in a mocked test")
        return real_connect(self, address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", refuse)


def ok_body(content=GOOD_CONTENT, finish="stop", **extra):
    body = {
        "id": "gen-123",
        "model": "qwen/qwen4-35b-a3b-actual",
        "provider": "SomeProvider",
        "choices": [{"finish_reason": finish, "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }
    body.update(extra)
    return body


def make_client(handler, key=API_KEY, timeout=5, model="qwen/qwen4-35b-a3b"):
    return OpenRouterClient(
        SecretStr(key) if key else None, model, timeout, transport=httpx.MockTransport(handler)
    )


def respond(status=200, body=None, headers=None):
    def handler(request):
        return httpx.Response(status, json=body if body is not None else ok_body(), headers=headers)

    return handler


def call(client, **kw):
    return asyncio.run(client.complete_json(SYSTEM, USER, SCHEMA, **kw))


# 1 success
def test_successful_structured_response():
    result = call(make_client(respond()))
    assert result.parsed == {"verdict": "JUSTIFIED"}
    assert result.raw_output == GOOD_CONTENT
    assert result.request_id == "gen-123"
    assert result.requested_model == "qwen/qwen4-35b-a3b"
    assert result.model == "qwen/qwen4-35b-a3b-actual"
    assert result.provider == "SomeProvider"
    assert (result.input_tokens, result.output_tokens, result.total_tokens) == (11, 7, 18)
    assert result.finish_reason == "stop"


def test_missing_optional_metadata_is_none():
    body = {"choices": [{"message": {"content": GOOD_CONTENT}}]}
    result = call(make_client(respond(body=body)))
    assert result.request_id is None and result.provider is None and result.model is None
    assert result.total_tokens is None and result.finish_reason is None


# 2-5 request shape
def capture():
    seen = {}

    def handler(request):
        seen["request"] = request
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json=ok_body())

    return seen, handler


def test_request_endpoint_method_and_headers():
    seen, handler = capture()
    call(make_client(handler))
    req = seen["request"]
    assert req.method == "POST"
    assert str(req.url) == OPENROUTER_URL == "https://openrouter.ai/api/v1/chat/completions"
    assert req.headers["authorization"] == f"Bearer {API_KEY}"
    assert req.headers["content-type"] == "application/json"


def test_request_body_model_messages_and_non_streaming():
    seen, handler = capture()
    call(make_client(handler))
    body = seen["json"]
    assert body["model"] == "qwen/qwen4-35b-a3b"
    assert body["stream"] is False
    assert body["messages"] == [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": USER},
    ]
    assert "models" not in body  # no automatic model fallback


def test_json_schema_is_transmitted_strictly():
    seen, handler = capture()
    call(make_client(handler))
    assert seen["json"]["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "tribunal_agent_output", "strict": True, "schema": SCHEMA},
    }


def test_require_parameters_is_set():
    seen, handler = capture()
    call(make_client(handler))
    # No upstream fallback either; nothing else is sent as a preference.
    assert seen["json"]["provider"] == {"require_parameters": True, "allow_fallbacks": False}
    assert "models" not in seen["json"] and "route" not in seen["json"]


# 17 model override
def test_model_override_for_a_single_call():
    seen, handler = capture()
    client = make_client(handler)
    result = call(client, model_id="other/model")
    assert seen["json"]["model"] == "other/model" and result.requested_model == "other/model"
    call(client)
    assert seen["json"]["model"] == "qwen/qwen4-35b-a3b"


def test_client_built_from_settings_uses_configured_values():
    settings = Settings(
        _env_file=None, openrouter_api_key=API_KEY, tribunal_model_id="m/x",
        tribunal_agent_timeout_seconds=33,
    )
    client = OpenRouterClient.from_settings(settings, transport=httpx.MockTransport(respond()))
    assert client.model_id == "m/x" and client.timeout_seconds == 33
    assert call(client).requested_model == "m/x"


# 6 missing key
@pytest.mark.parametrize("key", [None, ""])
def test_missing_api_key_fails_before_any_request(key):
    def handler(request):
        raise AssertionError("no request may be sent")

    with pytest.raises(MissingApiKeyError):
        call(make_client(handler, key=key))


# 7-10 HTTP status mapping
@pytest.mark.parametrize(
    "status, exc",
    [
        (401, ProviderAuthenticationError),
        (402, InsufficientCreditsError),
        (429, RateLimitError),
        (502, ProviderUnavailableError),
        (503, ProviderUnavailableError),
        (500, ProviderUnavailableError),
        (400, InvalidRequestError),
        (422, InvalidRequestError),
        (403, InvalidRequestError),
    ],
)
def test_http_status_mapping(status, exc):
    err = {"error": {"code": status, "message": f"detail with {API_KEY} and {USER}"}}
    with pytest.raises(exc) as info:
        call(make_client(respond(status, err)))
    assert info.value.http_status == status
    assert info.value.execution_status == "FAILED" and info.value.error_code == "PROVIDER_ERROR"


def test_rate_limit_exposes_retry_after_without_retrying():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(429, json={"error": {"message": "slow down"}}, headers={"Retry-After": "7"})

    with pytest.raises(RateLimitError) as info:
        call(make_client(handler))
    assert info.value.retry_after_seconds == 7
    assert len(calls) == 1  # no automatic retry


def test_unsupported_structured_output_is_detected():
    err = {"error": {"code": 404, "message": "No endpoints found that can handle the requested parameters"}}
    with pytest.raises(UnsupportedStructuredOutputError):
        call(make_client(respond(404, err)))


def test_invalid_schema_is_an_invalid_request_not_unsupported():
    err = {"error": {"code": 400, "message": "Invalid schema: 'type' is required"}}
    with pytest.raises(InvalidRequestError) as info:
        call(make_client(respond(400, err)))
    assert not isinstance(info.value, UnsupportedStructuredOutputError)


def test_http_408_is_a_timeout():
    with pytest.raises(ProviderTimeoutError):
        call(make_client(respond(408, {"error": {"message": "t"}})))


def test_non_json_error_body_is_handled():
    def handler(request):
        return httpx.Response(502, content=b"<html>Bad gateway</html>")

    with pytest.raises(ProviderUnavailableError):
        call(make_client(handler))


# 11 timeout
def test_transport_timeout_raises_dedicated_exception():
    def handler(request):
        raise httpx.ReadTimeout("read timed out", request=request)

    with pytest.raises(ProviderTimeoutError) as info:
        call(make_client(handler))
    assert info.value.execution_status == "TIMED_OUT" and info.value.error_code == "TIMEOUT"


def test_connection_failure_is_provider_unavailable():
    def handler(request):
        raise httpx.ConnectError(f"cannot connect with {API_KEY}", request=request)

    with pytest.raises(ProviderUnavailableError) as info:
        call(make_client(handler))
    assert API_KEY not in str(info.value) and info.value.__cause__ is None


# 12-14 malformed content
def test_malformed_provider_json_body():
    def handler(request):
        return httpx.Response(200, content=b"{not json")

    with pytest.raises(InvalidProviderResponseError):
        call(make_client(handler))


@pytest.mark.parametrize("body", [{"choices": []}, {"choices": "x"}, {}, [1, 2], {"choices": [1]}])
def test_unexpected_response_shapes(body):
    with pytest.raises(InvalidProviderResponseError):
        call(make_client(respond(body=body)))


@pytest.mark.parametrize("content", [None, "", "   \n"])
def test_empty_assistant_content(content):
    with pytest.raises(InvalidProviderResponseError):
        call(make_client(respond(body=ok_body(content=content))))


@pytest.mark.parametrize("content", ["not json at all", '{"verdict": ', "```json\n{}\n```"])
def test_invalid_generated_json_is_not_repaired(content):
    with pytest.raises(InvalidJsonContentError) as info:
        call(make_client(respond(body=ok_body(content=content))))
    assert info.value.raw_output == content  # preserved for later persistence
    assert info.value.execution_status == "INVALID_OUTPUT"
    assert content not in str(info.value) and content not in repr(info.value)


@pytest.mark.parametrize("content", ["[1, 2]", '"text"', "42", "null"])
def test_json_that_is_not_an_object_is_rejected(content):
    with pytest.raises(InvalidJsonContentError):
        call(make_client(respond(body=ok_body(content=content))))


# 15 truncation
def test_truncated_output_is_not_a_success():
    with pytest.raises(TruncatedOutputError) as info:
        call(make_client(respond(body=ok_body(content='{"verdict": "JUS', finish="length"))))
    assert info.value.raw_output == '{"verdict": "JUS'
    assert info.value.execution_status == "INVALID_OUTPUT"


def test_truncation_with_parseable_json_is_still_rejected():
    with pytest.raises(TruncatedOutputError):
        call(make_client(respond(body=ok_body(finish="length"))))


@pytest.mark.parametrize("finish", ["error", "content_filter"])
def test_error_finish_reasons_are_rejected(finish):
    with pytest.raises(ProviderError):
        call(make_client(respond(body=ok_body(finish=finish))))


# 16 errors inside HTTP 200
@pytest.mark.parametrize(
    "code, exc",
    [(402, InsufficientCreditsError), (429, RateLimitError), (401, ProviderAuthenticationError),
     (503, ProviderUnavailableError), ("502", ProviderUnavailableError)],
)
def test_error_inside_http_200_body(code, exc):
    body = {"error": {"code": code, "message": "failure"}}
    with pytest.raises(exc):
        call(make_client(respond(200, body)))


def test_error_inside_http_200_without_code_is_a_provider_error():
    with pytest.raises(ProviderError):
        call(make_client(respond(200, {"error": {"message": "boom"}})))


def test_error_inside_choice_in_http_200():
    body = {"choices": [{"finish_reason": "error", "error": {"code": 503, "message": "upstream"},
                         "message": {"content": ""}}]}
    with pytest.raises(ProviderUnavailableError):
        call(make_client(respond(200, body)))


def test_http_200_with_error_is_not_returned_as_a_result():
    body = ok_body()
    body["error"] = {"code": 500, "message": "partial failure"}
    with pytest.raises(ProviderError):
        call(make_client(respond(200, body)))


# 18 no credential disclosure
def all_failures():
    yield respond(401, {"error": {"message": f"bad {API_KEY}"}})
    yield respond(402, {"error": {"message": USER}})
    yield respond(200, {"error": {"code": 500, "message": f"{API_KEY} {SYSTEM}"}})
    yield respond(body=ok_body(content=f"{USER} not json"))

    def boom(request):
        raise httpx.ConnectError(f"{API_KEY}", request=request)

    yield boom


def test_exceptions_never_disclose_secrets_or_private_text():
    for handler in all_failures():
        with pytest.raises(ProviderError) as info:
            call(make_client(handler))
        exc = info.value
        text = " ".join([str(exc), repr(exc), str(exc.args), exc.safe_message])
        for secret in (API_KEY, "Bearer", SYSTEM, USER, "authorization"):
            assert secret.lower() not in text.lower()


def test_logs_never_contain_credentials_or_content(caplog):
    caplog.set_level(logging.DEBUG)
    call(make_client(respond()))
    for handler in all_failures():
        with pytest.raises(ProviderError):
            call(make_client(handler))
    logged = caplog.text
    for secret in (API_KEY, SYSTEM, USER, GOOD_CONTENT, "Bearer"):
        assert secret not in logged


def test_client_repr_hides_the_key():
    assert API_KEY not in repr(make_client(respond()))


# construction / import
def test_constructing_a_client_makes_no_request():
    def handler(request):
        raise AssertionError("no request at construction")

    make_client(handler)
    OpenRouterClient.from_settings(Settings(_env_file=None))  # no key, no transport: still no I/O


def test_app_and_health_work_without_provider_credentials():
    from fastapi.testclient import TestClient
    from app.main import create_app

    r = TestClient(create_app(Settings(_env_file=None))).get("/api/health")
    assert r.status_code == 200


# ---------------------------------------------------------------- timeout tests
# Deterministic design: "slow" phases block forever on an asyncio.Event that is
# never set, so the outcome never depends on how fast the machine is. The short
# deadline (0.2s) only decides *when* the deadline fires, not *whether*.
DEADLINE = 0.2


class TrackedStream(httpx.AsyncByteStream):
    """Response body that can block forever before chunk ``block_at`` and records
    whether it was cancelled and closed."""

    def __init__(self, parts, block_at=None, pause=0.0):
        self.parts, self.block_at, self.pause = parts, block_at, pause
        self.cancelled = False
        self.closed = False
        self.yielded = 0
        self.on_block = None  # optional callback, called just before blocking

    async def __aiter__(self):
        try:
            for i, part in enumerate(self.parts):
                if i == self.block_at:
                    if self.on_block:
                        self.on_block()
                    await asyncio.Event().wait()
                if self.pause:
                    await asyncio.sleep(self.pause)
                self.yielded += 1
                yield part
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    async def aclose(self):
        self.closed = True


def body_parts(count=4):
    payload = json.dumps(ok_body()).encode()
    size = max(1, len(payload) // count)
    return [payload[i:i + size] for i in range(0, len(payload), size)]


class BlockedConnectTransport(httpx.AsyncBaseTransport):
    """Never finishes connecting: the request is never answered."""

    def __init__(self):
        self.calls = 0
        self.cancelled = False

    async def handle_async_request(self, request):
        self.calls += 1
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise


def assert_timed_out(exc):
    assert isinstance(exc, ProviderTimeoutError)
    assert exc.execution_status == "TIMED_OUT" and exc.error_code == "TIMEOUT"
    assert API_KEY not in str(exc) and API_KEY not in repr(exc)
    assert SYSTEM not in str(exc) and USER not in str(exc)
    assert exc.__cause__ is None


def timed_call(client):
    start = time.monotonic()
    with pytest.raises(ProviderTimeoutError) as info:
        call(client)
    assert_timed_out(info.value)
    elapsed = time.monotonic() - start
    # Fired at the deadline, not much later (lower bound allows coarse Windows timers).
    assert DEADLINE * 0.5 <= elapsed < DEADLINE + 2
    return info.value


def test_slow_connection_phase_times_out_and_is_cancelled():
    transport = BlockedConnectTransport()
    client = OpenRouterClient(SecretStr(API_KEY), "m", DEADLINE, transport=transport)
    timed_call(client)
    assert transport.calls == 1 and transport.cancelled


def test_slow_response_headers_time_out():
    calls = []

    async def handler(request):
        calls.append(1)
        await asyncio.Event().wait()  # headers never arrive

    timed_call(make_client(handler, timeout=DEADLINE))
    assert calls == [1]


def test_slow_first_body_byte_times_out_and_closes_the_response():
    stream = TrackedStream(body_parts(), block_at=0)

    async def handler(request):
        return httpx.Response(200, stream=stream)  # headers arrive at once

    timed_call(make_client(handler, timeout=DEADLINE))
    assert stream.cancelled and stream.closed and stream.yielded == 0


def test_slow_subsequent_chunk_times_out_and_closes_the_response():
    stream = TrackedStream(body_parts(), block_at=2)

    async def handler(request):
        return httpx.Response(200, stream=stream)

    timed_call(make_client(handler, timeout=DEADLINE))
    assert stream.yielded == 2  # the early chunks arrived, then the stream stalled
    assert stream.cancelled and stream.closed


def test_trickling_body_cannot_extend_the_total_deadline():
    # Every chunk is "fast" (0.05s, far below the deadline) but 8 chunks take 0.4s.
    stream = TrackedStream(body_parts(8), pause=0.05)

    async def handler(request):
        return httpx.Response(200, stream=stream)

    timed_call(make_client(handler, timeout=DEADLINE))
    assert stream.cancelled and stream.closed and stream.yielded < 8


def test_normal_streamed_response_before_the_deadline_succeeds():
    stream = TrackedStream(body_parts(), pause=0.01)

    async def handler(request):
        return httpx.Response(200, stream=stream)

    result = call(make_client(handler, timeout=5))
    assert result.parsed == {"verdict": "JUSTIFIED"}
    assert stream.closed and not stream.cancelled


def test_deadline_is_applied_as_one_total_timeout(monkeypatch):
    seen = []
    real = asyncio.timeout

    def recording(delay):
        seen.append(delay)
        return real(delay)

    monkeypatch.setattr(asyncio, "timeout", recording)
    call(make_client(respond(), timeout=45))
    assert seen == [45]  # exactly TRIBUNAL_AGENT_TIMEOUT_SECONDS, once, around everything


def test_response_finishing_inside_the_deadline_is_not_a_timeout():
    async def handler(request):
        await asyncio.sleep(DEADLINE / 4)
        return httpx.Response(200, json=ok_body())

    assert call(make_client(handler, timeout=DEADLINE)).parsed == {"verdict": "JUSTIFIED"}


def test_response_finishing_after_the_deadline_is_a_timeout_even_if_it_would_succeed():
    done = []

    async def handler(request):
        await asyncio.sleep(DEADLINE * 3)
        done.append(1)  # must never be reached: the request is cancelled first
        return httpx.Response(200, json=ok_body())

    timed_call(make_client(handler, timeout=DEADLINE))
    assert done == []


def test_cancellation_leaves_no_task_or_stream_running():
    stream = TrackedStream(body_parts(), block_at=1)

    async def handler(request):
        return httpx.Response(200, stream=stream)

    async def scenario():
        client = make_client(handler, timeout=DEADLINE)
        with pytest.raises(ProviderTimeoutError):
            await client.complete_json(SYSTEM, USER, SCHEMA)
        await client.aclose()
        await asyncio.sleep(0)
        return [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]

    assert asyncio.run(scenario()) == []
    assert stream.cancelled and stream.closed


def test_outside_cancellation_is_not_converted_into_a_timeout():
    stream = TrackedStream(body_parts(), block_at=0)

    async def handler(request):
        return httpx.Response(200, stream=stream)

    async def scenario():
        blocked = asyncio.Event()
        stream.on_block = blocked.set
        client = make_client(handler, timeout=30)
        task = asyncio.ensure_future(client.complete_json(SYSTEM, USER, SCHEMA))
        await blocked.wait()  # the request is now mid-body
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert stream.cancelled and stream.closed


def test_timeouts_are_never_retried():
    calls = []

    async def handler(request):
        calls.append(1)
        await asyncio.Event().wait()

    timed_call(make_client(handler, timeout=DEADLINE))
    assert calls == [1]


@pytest.mark.parametrize(
    "exc", [httpx.ConnectTimeout, httpx.WriteTimeout, httpx.ReadTimeout, httpx.PoolTimeout]
)
def test_every_httpx_timeout_type_maps_to_provider_timeout(exc):
    async def handler(request):
        raise exc(f"timeout with {API_KEY}", request=request)

    with pytest.raises(ProviderTimeoutError) as info:
        call(make_client(handler))
    assert_timed_out(info.value)


def test_timeout_is_logged_without_secrets(caplog):
    caplog.set_level(logging.DEBUG)

    async def handler(request):
        await asyncio.Event().wait()

    timed_call(make_client(handler, timeout=DEADLINE))
    for secret in (API_KEY, SYSTEM, USER, "Bearer"):
        assert secret not in caplog.text


def test_client_lifecycle_is_explicit():
    async def scenario():
        async with make_client(respond(), timeout=5) as client:
            assert not client._client.is_closed
            await client.complete_json(SYSTEM, USER, SCHEMA)
        return client._client.is_closed

    assert asyncio.run(scenario()) is True
