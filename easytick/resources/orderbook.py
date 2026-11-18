"""Market depth (order book) resources for EasyTick API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List

from .._batch import batched_get
from ._base import Resource

if TYPE_CHECKING:
    from ..generated_model import OrderBook

DEFAULT_DEPTH_BATCH_SIZE = 100


class OrderBooks(Resource):
    """Synchronous interface for market depth endpoint.

    Examples
    --------
    >>> client = EasyTick(api_key="your-key")
    >>> depth = client.orderbook.get("600000.SH")
    >>> print(depth["bid_prices"], depth["ask_prices"])
    """

    def get(self, symbol: str) -> "OrderBook":
        """Get 5-level market depth for a single symbol.

        Parameters
        ----------
        symbol : str
            Instrument code (e.g. "600000.SH").

        Returns
        -------
        OrderBook
            Market depth data with bid/ask prices and volumes.

        Examples
        --------
        >>> depth = client.orderbook.get("600000.SH")
        >>> for i in range(5):
        ...     print(f"Bid {i+1}: {depth['bid_prices'][i]} x {depth['bid_volumes'][i]}")
        ...     print(f"Ask {i+1}: {depth['ask_prices'][i]} x {depth['ask_volumes'][i]}")
        """
        response = self._client.get("/v1/orderbook", params={"symbol": symbol})
        return response["data"]

    def batch(
        self,
        symbols: List[str],
        *,
        batch_size: int = DEFAULT_DEPTH_BATCH_SIZE,
        max_workers: int = 5,
        show_progress: bool = False,
    ) -> Dict[str, "OrderBook"]:
        """Get 5-level market depth for multiple symbols.

        Automatically splits large symbol lists into chunks and fetches
        them concurrently. Rate-limited (429) chunks follow ``on_rate_limit``
        (``"warn"``: skipped with a warning log; ``"raise"``: raised); any other
        error in any chunk is raised.

        Parameters
        ----------
        symbols : list of str
            List of symbol codes (e.g. ["600000.SH", "000001.SZ"]).
        batch_size : int, optional
            Number of symbols per request. Default 100.
        max_workers : int, optional
            Maximum number of concurrent requests. Default 5.
        show_progress : bool, optional
            If True, display a progress bar (requires tqdm). Default False.

        Returns
        -------
        dict[str, OrderBook]
            Mapping from symbol code to market depth data.

        Examples
        --------
        >>> depths = client.orderbook.batch(["600000.SH", "000001.SZ", "600519.SH"])
        >>> for sym, d in depths.items():
        ...     print(f"{sym}: bid1={d['bid_prices'][0]}, ask1={d['ask_prices'][0]}")
        """
        return batched_get(
            self._client,
            "/v1/orderbook/batch",
            symbols,
            {},
            batch_size=batch_size,
            max_workers=max_workers,
            show_progress=show_progress,
            progress_desc="Fetching market depth",
        )
