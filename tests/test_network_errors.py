"""Issue 3: all httpx transport errors become easytick.ConnectionError and retry."""

from __future__ import annotations

import httpx
import pytest

import easytick
from easytick import ConnectionError, EasyTickError, RateLimitError, TimeoutError

TRANSPORT_ERRORS = [
    httpx.ReadError,
    httpx.WriteError,
    httpx.RemoteProtocolError,
    httpx.ConnectError,
    httpx.CloseError,
    httpx.ProxyError,
]


@pytest.mark.parametrize("exc_cls", TRANSPORT_ERRORS)
def test_transport_error_wrapped(make_client, exc_cls):
    calls = []

    def handler(request):
        calls.append(1)
        raise exc_cls("peer closed connection", request=request)

    et = make_client(handler, max_retries=2)
    with pytest.raises(ConnectionError) as ei:
        et.bars.get("600519.SH")
    assert isinstance(ei.value, EasyTickError)
    assert isinstance(ei.value.__cause__, exc_cls)
    assert len(calls) == 3  # 1 + 2 retries


@pytest.mark.parametrize("exc_cls", [httpx.ReadError, httpx.RemoteProtocolError])
def test_transport_error_retried_then_succeeds(make_client, exc_cls):
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            raise exc_cls("dropped", request=request)
        return httpx.Response(200, json={"data": {"close": [1.0]}})

    et = make_client(handler)
    assert et.bars.get("600519.SH") == {"close": [1.0]}
    assert len(calls) == 3


def test_timeout_still_timeout_error(make_client):
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    et = make_client(handler, max_retries=1)
    with pytest.raises(TimeoutError) as ei:
        et.bars.get("600519.SH")
    assert isinstance(ei.value.__cause__, httpx.ReadTimeout)


def test_429_not_retried(make_client):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(429, json={"code": "RATE_LIMITED", "message": "x"})

    et = make_client(handler, max_retries=3)
    with pytest.raises(RateLimitError):
        et.bars.get("600519.SH")
    assert len(calls) == 1


def test_public_defaults_unchanged():
    import inspect

    sig = inspect.signature(easytick.EasyTick.__init__)
    assert sig.parameters["timeout"].default == 30.0
    assert sig.parameters["max_retries"].default == 3
    assert sig.parameters["on_rate_limit"].default == "warn"
    bsig = inspect.signature(easytick.EasyTick(api_key="k").bars.batch)
    assert bsig.parameters["batch_size"].default == 100
    assert bsig.parameters["max_workers"].default == 5
