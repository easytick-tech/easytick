"""Real-time market data over the EasyTick WebSocket endpoint (``/v1/ws``).

Two channels are available:

* ``quotes``    — real-time snapshot updates
* ``orderbook`` — level-2 depth updates

Register one callback per channel, declare the symbols you want, then call
:meth:`WebSocketClient.connect`. Subscriptions are remembered and replayed
automatically after a dropped connection, so handlers keep firing across
reconnects without any extra bookkeeping on your side.

Example
-------
.. code-block:: python

    ws = et.ws

    @ws.on_quotes
    def on_tick(batch):
        for tick in batch:
            print(tick["symbol"], tick["last_price"])

    @ws.on_orderbook
    def on_book(batch):
        for book in batch:
            print(book["symbol"], book["bid_prices"][0])

    ws.subscribe("quotes", ["600000.SH", "000001.SZ"])
    ws.subscribe("orderbook", ["600000.SH"])
    ws.connect()  # blocks until close() or Ctrl+C
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Literal, Optional, Set

if TYPE_CHECKING:
    from .._base_client import APIClient

from .._exceptions import (
    APIError,
    AuthenticationError,
    ConnectionError as WsConnectionError,
    PermissionError,
)

log = logging.getLogger("easytick.ws")

# A channel the server can push on. Also doubles as the callback registry key.
Channel = Literal["quotes", "orderbook"]
# A channel handler receives one decoded ``data`` list per server frame.
Handler = Callable[[List[Dict[str, Any]]], None]

# Backoff between reconnect attempts after a drop that follows a healthy connect.
_RECONNECT_DELAY_SEC = 3.0


def _ws_connect_error(exc: Exception, reason: str) -> Exception:
    """Map an initial WS handshake failure to a clear SDK exception.

    A direct rejection carries an HTTP status (401/403/...); a rejection seen
    through a proxy/CDN often arrives as a bare connection drop with no status,
    which we surface as a connection error carrying the server's reason.
    """
    status = _handshake_status(exc)
    if status == 401:
        return AuthenticationError(reason, code="UNAUTHORIZED", status_code=401)
    if status == 403:
        return PermissionError(reason, code="FORBIDDEN", status_code=403)
    if status is not None:
        return APIError(reason, code="WS_REJECTED", status_code=status)
    return WsConnectionError(f"WebSocket 连接失败（可能无权限或网络/代理问题）：{reason}")


def _ws_endpoint(base_url: str, api_key: str) -> str:
    """Turn an http(s) API base URL into the ws(s) ``/v1/ws`` endpoint."""
    trimmed = base_url.strip().rstrip("/")
    scheme = "wss" if trimmed.startswith("https") else "ws"
    host = trimmed.removeprefix("https://").removeprefix("http://")
    return f"{scheme}://{host}/v1/ws?api_key={api_key}"


def _handshake_status(exc: Exception) -> Optional[int]:
    """Best-effort HTTP status code from a websocket handshake failure."""
    response = getattr(exc, "response", None)
    code = getattr(response, "status_code", None)
    return code if isinstance(code, int) else None


def _explain(exc: Exception) -> str:
    """Human-readable reason for a connection failure, unwrapping JSON bodies."""
    response = getattr(exc, "response", None)
    body = getattr(response, "body", None) if response is not None else None
    if not body:
        return str(exc)
    text = (
        body.decode("utf-8", "replace")
        if isinstance(body, (bytes, bytearray))
        else str(body)
    )
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text.strip()[:200]
    message = payload.get("message") or payload.get("error") or text
    code = payload.get("code")
    return f"{code}: {message}" if code else str(message)


class WebSocketClient:
    """Synchronous client for the EasyTick realtime WebSocket (``/v1/ws``).

    The transport is asyncio-based; when driven synchronously the event loop
    runs on a dedicated background thread so your callbacks fire without you
    having to manage ``asyncio`` yourself.

    Parameters
    ----------
    client : APIClient
        Underlying HTTP client; only its ``base_url`` and ``api_key`` are used.
    """

    def __init__(self, client: "APIClient") -> None:
        self._endpoint = _ws_endpoint(client.base_url, client.api_key or "")
        self._handlers: Dict[str, Handler] = {}
        self._on_error: Optional[Callable[[str], None]] = None
        # Desired subscription state per channel; the single source of truth that
        # gets replayed on every (re)connect.
        self._wanted: Dict[str, Set[str]] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._conn: Any = None
        self._shutdown = False

    # -- callback registration (each returns the fn, so it works as a decorator) --

    def on_quotes(self, fn: Handler) -> Handler:
        """Register the handler invoked with each ``quotes`` batch."""
        self._handlers["quotes"] = fn
        return fn

    def on_orderbook(self, fn: Handler) -> Handler:
        """Register the handler invoked with each ``orderbook`` batch."""
        self._handlers["orderbook"] = fn
        return fn

    def on_error(self, fn: Callable[[str], None]) -> Callable[[str], None]:
        """Register a handler invoked with the reason of a fatal/server error."""
        self._on_error = fn
        return fn

    # -- subscription management --

    def subscribe(self, channel: Channel, symbols: List[str]) -> None:
        """Add *symbols* to *channel*. Safe before or after :meth:`connect`.

        Besides concrete symbols (e.g. ``"600000.SH"``), accounts that allow it may
        also pass bare exchange suffixes (``"SH"`` / ``"SZ"`` / ``"BJ"``) to
        follow an entire market.
        """
        self._wanted.setdefault(channel, set()).update(symbols)
        self._tell_server("subscribe", channel, symbols)

    def unsubscribe(self, channel: Channel, symbols: List[str]) -> None:
        """Remove *symbols* from *channel*."""
        self._wanted.get(channel, set()).difference_update(symbols)
        self._tell_server("unsubscribe", channel, symbols)

    def _tell_server(self, op: str, channel: str, symbols: List[str]) -> None:
        """Forward a live sub/unsub to the server if the loop is running."""
        if self._conn and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._send({"op": op, "channel": channel, "symbols": symbols}),
                self._loop,
            )

    # -- lifecycle --

    def connect(self, *, block: bool = True) -> None:
        """Open the connection and start dispatching frames.

        Parameters
        ----------
        block : bool
            ``True`` (default) runs on the calling thread until :meth:`close`
            or ``KeyboardInterrupt``. ``False`` runs on a daemon thread and
            returns immediately.
        """
        # Whether the stream is allowed is decided by the server at handshake
        # time; the client does not pre-judge based on key presence, so loosening
        # the policy server-side needs no client change. A failed initial connect
        # is raised (block) or reported via on_error (background), never looped.
        if block:
            try:
                asyncio.run(self._serve())
            except KeyboardInterrupt:
                log.info("interrupted; closing websocket")
            return

        def _run() -> None:
            try:
                asyncio.run(self._serve())
            except Exception as exc:  # noqa: BLE001
                reason = _explain(exc)
                if self._on_error is not None:
                    self._on_error(reason)
                log.error("websocket thread exited: %s", reason)

        self._thread = threading.Thread(target=_run, name="easytick-ws", daemon=True)
        self._thread.start()

    def close(self) -> None:
        """Request shutdown; stops reconnecting and closes any live connection."""
        self._shutdown = True
        if self._conn and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._disconnect(), self._loop)

    # -- async internals --

    async def _send(self, payload: dict) -> None:
        if self._conn is not None:
            await self._conn.send(json.dumps(payload))

    async def _disconnect(self) -> None:
        if self._conn is not None:
            await self._conn.close()

    async def _serve(self) -> None:
        """Connect, (re)subscribe and pump frames, reconnecting on recoverable errors."""
        import websockets

        self._loop = asyncio.get_event_loop()
        ever_connected = False
        while not self._shutdown:
            try:
                async with websockets.connect(
                    self._endpoint,
                    ping_interval=20,
                    ping_timeout=10,
                    max_size=16 * 1024 * 1024,
                    compression="deflate",
                ) as conn:
                    self._conn = conn
                    ever_connected = True
                    log.info("websocket connected: %s", self._endpoint.split("?", 1)[0])
                    await self._replay_subscriptions()
                    await self._pump(conn)
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001 - surfaced via on_error / logs
                if self._shutdown:
                    break
                reason = _explain(exc)
                # Could not establish the stream at all: the server rejected us
                # (no permission / bad key) or the endpoint is unreachable. Surface
                # once \u2014 by raising (block mode, caller handles it) or via the
                # background wrapper's on_error (non-block). Don't do both here.
                if not ever_connected:
                    raise _ws_connect_error(exc, reason)
                # Dropped after a healthy connection: notify and reconnect.
                if self._on_error is not None:
                    self._on_error(reason)
                log.warning(
                    "websocket dropped (%s); reconnecting in %.0fs",
                    reason,
                    _RECONNECT_DELAY_SEC,
                )
                await asyncio.sleep(_RECONNECT_DELAY_SEC)
            finally:
                self._conn = None
        log.info("websocket closed")

    async def _replay_subscriptions(self) -> None:
        """Re-send every desired subscription after a fresh connect."""
        for channel, symbols in self._wanted.items():
            if symbols:
                await self._send(
                    {"op": "subscribe", "channel": channel, "symbols": sorted(symbols)}
                )

    async def _pump(self, conn: Any) -> None:
        """Read frames until the connection ends, routing them to handlers."""
        async for raw in conn:
            frame = json.loads(raw)
            op = frame.get("op")
            if op in self._handlers:
                self._handlers[op](frame.get("data", []))
            elif op == "subscribed":
                log.info(
                    "subscribed [%s]: %s symbols",
                    frame.get("channel", "?"),
                    frame.get("total", 0),
                )
            elif op == "error":
                reason = frame.get("message", "unknown error")
                log.warning("server error: %s", reason)
                if self._on_error is not None:
                    self._on_error(reason)
