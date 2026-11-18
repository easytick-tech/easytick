from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from easytick import EasyTick, _base_client


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setenv("EASYTICK_SUPPRESS_FREE_TIER_WARNING", "1")
    monkeypatch.delenv("EASYTICK_API_KEY", raising=False)
    monkeypatch.delenv("EASYTICK_BASE_URL", raising=False)
    # No real backoff sleeps in tests.
    monkeypatch.setattr(_base_client.time, "sleep", lambda s: None)


@pytest.fixture
def make_client():
    """Build an EasyTick whose HTTP layer is an httpx.MockTransport."""
    clients: list[EasyTick] = []

    def _make(handler: Callable[[httpx.Request], httpx.Response], **kwargs) -> EasyTick:
        et = EasyTick(api_key="test-key", base_url="http://mock.invalid", **kwargs)
        et._client._client.close()
        et._client._client = httpx.Client(transport=httpx.MockTransport(handler))
        clients.append(et)
        return et

    yield _make
    for et in clients:
        et.close()


def symbols_of(request: httpx.Request) -> list[str]:
    return request.url.params["symbols"].split(",")


def bars_payload(symbols: list[str]) -> dict:
    return {"data": {s: {"timestamp": [1], "close": [1.0]} for s in symbols}}


class _Server:
    """Tiny local HTTP server; ``handler(path, query)`` -> (status, body dict)."""

    def __init__(self, handler):
        outer = self
        self.handler = handler
        self.requests: list[str] = []

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                u = urlparse(self.path)
                outer.requests.append(self.path)
                status, body = outer.handler(u.path, parse_qs(u.query))
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def local_server():
    servers: list[_Server] = []

    def _start(handler) -> _Server:
        s = _Server(handler)
        servers.append(s)
        return s

    yield _start
    for s in servers:
        s.close()
