"""Issue 2: multi-chunk batches must not silently drop failed chunks."""

from __future__ import annotations

import threading

import httpx
import pytest

from easytick import (
    BadRequestError,
    ConnectionError,
    InternalServerError,
    RateLimitError,
)

from .conftest import bars_payload, symbols_of

SYMS = [f"{i:06d}.SZ" for i in range(150)]


def _all_400(request):
    return httpx.Response(400, json={"code": "TOO_MANY_SYMBOLS", "message": "标的数量超限"})


@pytest.mark.parametrize("method", ["batch", "intraday_batch"])
def test_multi_chunk_4xx_raises(make_client, method):
    et = make_client(_all_400)
    with pytest.raises(BadRequestError, match="标的数量超限"):
        getattr(et.bars, method)(SYMS)


@pytest.mark.parametrize("method", ["batch", "intraday_batch"])
def test_single_chunk_4xx_raises(make_client, method):
    et = make_client(_all_400)
    with pytest.raises(BadRequestError):
        getattr(et.bars, method)(SYMS[:10])


def test_partial_failure_raises_not_partial_result(make_client):
    def handler(request):
        syms = symbols_of(request)
        if SYMS[120] in syms:
            return httpx.Response(400, json={"code": "BAD", "message": "bad chunk"})
        return httpx.Response(200, json=bars_payload(syms))

    et = make_client(handler)
    with pytest.raises(BadRequestError, match="bad chunk"):
        et.bars.batch(SYMS, batch_size=50)


def test_multi_chunk_5xx_raises_after_retries(make_client):
    calls = []
    lock = threading.Lock()

    def handler(request):
        syms = symbols_of(request)
        if SYMS[0] in syms:
            with lock:
                calls.append(1)
            return httpx.Response(503, json={"code": "UNAVAILABLE", "message": "down"})
        return httpx.Response(200, json=bars_payload(syms))

    et = make_client(handler, max_retries=2)
    with pytest.raises(InternalServerError):
        et.bars.batch(SYMS, batch_size=50)
    assert len(calls) == 3


def test_multi_chunk_network_error_raises(make_client):
    def handler(request):
        syms = symbols_of(request)
        if SYMS[0] in syms:
            raise httpx.ReadError("connection reset", request=request)
        return httpx.Response(200, json=bars_payload(syms))

    et = make_client(handler, max_retries=0)
    with pytest.raises(ConnectionError):
        et.bars.batch(SYMS, batch_size=50)


def test_multi_chunk_success_merges(make_client):
    et = make_client(lambda r: httpx.Response(200, json=bars_payload(symbols_of(r))))
    data = et.bars.batch(SYMS, batch_size=40)
    assert set(data) == set(SYMS)


def _429_on_first_chunk(request):
    syms = symbols_of(request)
    if SYMS[0] in syms:
        return httpx.Response(
            429, json={"code": "RATE_LIMITED", "message": "slow down"},
            headers={"Retry-After": "30"},
        )
    return httpx.Response(200, json=bars_payload(syms))


@pytest.mark.parametrize("method", ["batch", "intraday_batch"])
def test_multi_chunk_429_warn_keeps_rest(make_client, caplog, method):
    et = make_client(_429_on_first_chunk)
    with caplog.at_level("WARNING", logger="easytick.batch"):
        data = getattr(et.bars, method)(SYMS, batch_size=50)
    assert set(data) == set(SYMS[50:])
    msgs = " ".join(r.getMessage() for r in caplog.records)
    assert "slow down" in msgs and SYMS[0] in msgs


@pytest.mark.parametrize("method", ["batch", "intraday_batch"])
def test_multi_chunk_429_raise(make_client, method):
    et = make_client(_429_on_first_chunk, on_rate_limit="raise")
    with pytest.raises(RateLimitError) as ei:
        getattr(et.bars, method)(SYMS, batch_size=50)
    assert ei.value.retry_after == 30


def test_orderbook_batch_multi_chunk_4xx_raises(make_client):
    et = make_client(_all_400)
    with pytest.raises(BadRequestError):
        et.orderbook.batch(SYMS, batch_size=50)
