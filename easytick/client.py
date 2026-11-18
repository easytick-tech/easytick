"""Main client class for EasyTick API.

Provides the primary interface for interacting with the EasyTick API.
"""

from __future__ import annotations

import os
from typing import Any, Optional

from ._base_client import DEFAULT_MAX_RETRIES, APIClient
from ._cache import InstrumentNameCache
from ._types import Headers, Timeout
from .resources import (
    Adjustments,
    Bars,
    Baskets,
    Instruments,
    OrderBooks,
    Quotes,
    WebSocketClient,
)

__all__ = ["EasyTick"]


class EasyTick:
    """Client for EasyTick market data API.

        Provides access to market data including K-lines, quotes, order books,
    instruments, and baskets.

        Parameters
        ----------
        api_key : str, optional
            API key for authentication. If not provided, reads from EASYTICK_API_KEY;
        if still missing, the client runs in keyless free-tier mode (lower daily quotas)
            environment variable.
        base_url : str, optional
            Base URL for the API. Defaults to https://api.easytick.cn.
            Can also be set via EASYTICK_BASE_URL environment variable.
        timeout : float, optional
            Request timeout in seconds. Defaults to 30.0.
        max_retries : int, optional
            Maximum number of retry attempts for failed requests. Defaults to 3.
            Retries occur on network errors (connection failures and connections
            dropped mid-request), timeouts and server errors (5xx). Rate limits
            (429) are never retried; see ``on_rate_limit``.
        default_headers : dict, optional
            Default headers to include in all requests.
        on_rate_limit : {"warn", "raise"}, optional
            Policy for rate limits (429) in batch calls: ``"warn"`` (default)
            logs a warning and skips the rate-limited chunk; ``"raise"`` raises
            ``RateLimitError``. Single-request calls always raise on 429.

        Attributes
        ----------
        bars : Bars
            K-line (OHLCV) data endpoints, including adjustment factors.
            Supports DataFrame conversion and forward/backward adjustment.
        quotes : Quotes
            Real-time quote snapshot endpoints.
        orderbook : OrderBooks
            Market depth (5-level order book) endpoint.
        instruments : Instruments
            Instrument metadata endpoints.
        baskets : Baskets
            Basket (symbol pool) endpoints.
        ws : WebSocketClient
            Unified WebSocket streaming with per-channel subscriptions (``/v1/ws``).
            Supports ``quotes`` and ``orderbook`` channels.

        Examples
        --------
        Basic usage:

        >>> from easytick import EasyTick
        >>>
        >>> client = EasyTick(api_key="your-api-key")
        >>>
        >>> # Get forward-adjusted K-line data (default)
        >>> df = client.bars.get("600519.SH", as_pd=True)
        >>>
        >>> # Get unadjusted K-line data
        >>> df_raw = client.bars.get("600519.SH", adjust="none", as_pd=True)
        >>>
        >>> # Get adjustment factors
        >>> factors = client.adjustments.get("600519.SH", as_pd=True)

        Real-time streaming:

        >>> ws = client.ws
        >>> @ws.on_quotes
        ... def handle(quotes):
        ...     for q in quotes:
        ...         print(f"{q['symbol']}: {q['last_price']}")
        >>> ws.subscribe("quotes", ["600000.SH"])
        >>> ws.connect()

        Using context manager:

        >>> with EasyTick(api_key="your-api-key") as client:
        ...     df = client.bars.get("000001.SZ", as_pd=True)
        ...     print(df.tail())

        Using environment variable:

        >>> import os
        >>> os.environ["EASYTICK_API_KEY"] = "your-api-key"
        >>> client = EasyTick()  # Uses EASYTICK_API_KEY
    """

    bars: Bars
    quotes: Quotes
    orderbook: OrderBooks
    instruments: Instruments
    baskets: Baskets
    adjustments: Adjustments
    ws: WebSocketClient

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: Timeout = 30.0,
        max_retries: int = DEFAULT_MAX_RETRIES,
        default_headers: Optional[Headers] = None,
        cache_dir: Optional[str] = None,
        on_rate_limit: str = "warn",
    ) -> None:
        self._client = APIClient(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
            default_headers=default_headers,
            on_rate_limit=on_rate_limit,
        )
        self._instrument_cache = InstrumentNameCache(cache_dir=cache_dir)

        self.bars = Bars(self._client, instrument_cache=self._instrument_cache)
        self.quotes = Quotes(self._client)
        self.orderbook = OrderBooks(self._client)
        self.instruments = Instruments(self._client)
        self.baskets = Baskets(self._client)
        self.adjustments = Adjustments(self._client)
        self.ws = WebSocketClient(self._client)

    def __enter__(self) -> "EasyTick":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client.

        This releases any network resources held by the client.
        Called automatically when using the client as a context manager.
        """
        self._client.close()

    @property
    def instrument_cache(self) -> InstrumentNameCache:
        """The shared instrument name cache."""
        return self._instrument_cache

    @property
    def api_key(self) -> Optional[str]:
        """The API key used for authentication. None for free tier."""
        return self._client.api_key

    @property
    def base_url(self) -> str:
        """The base URL for API requests."""
        return self._client.base_url
