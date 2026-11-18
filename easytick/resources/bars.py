"""K-line (OHLCV) data resources for EasyTick API."""

from __future__ import annotations

import asyncio
import concurrent.futures
from typing import (
    TYPE_CHECKING,
    Any,
    Dict,
    List,
    Literal,
    Optional,
    Union,
    overload,
)

from .._batch import _chunk_list, _get_progress_bar, _handle_batch_rate_limit, batched_get
from .._exceptions import RateLimitError
from .._cache import InstrumentNameCache
from .._types import NOT_GIVEN, NotGiven
from ._base import Resource

if TYPE_CHECKING:
    import pandas as pd
    import polars as pl

    from ..generated_model import AdjustmentEntry, AdjustType, BarSeries, Period

# Maximum symbols per batch request (API limit)
MAX_SYMBOLS_PER_BATCH = 100


def _make_frame(cols: dict, *, as_pl: bool = False):
    """Build a DataFrame from a dict of equal-length columns.

    Returns a polars DataFrame when ``as_pl`` is True, otherwise a pandas
    DataFrame. Both libraries are optional dependencies.
    """
    if as_pl:
        try:
            import polars as pl
        except ImportError as e:  # pragma: no cover
            raise ImportError(
                "polars is required for as_pl=True. Install with: pip install 'easytick[polars]'"
            ) from e
        return pl.DataFrame(cols)
    try:
        import pandas as pd
    except ImportError as e:  # pragma: no cover
        raise ImportError(
            "pandas is required for as_pd=True. Install with: pip install 'easytick[pandas]'"
        ) from e
    return pd.DataFrame(cols)


def _klines_to_dataframe(
    data: "BarSeries",
    symbol: Optional[str] = None,
    name: Optional[str] = None,
    *,
    as_pl: bool = False,
):
    """Convert compact K-line data to a pandas/polars DataFrame."""
    import datetime

    from ..utils import get_instrument_region, get_region_timezone

    timestamps = data["timestamp"]

    if not timestamps:
        trade_dates = []
        trade_times = []
    else:
        region = get_instrument_region(symbol) if symbol else None
        tz = get_region_timezone(region) if region else None

        if tz:
            trade_dates = []
            trade_times = []
            append_date = trade_dates.append
            append_time = trade_times.append
            fromtimestamp = datetime.datetime.fromtimestamp

            for ts in timestamps:
                dt = fromtimestamp(ts / 1000, tz)
                append_date(f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}")
                append_time(
                    f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d} {dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}"
                )
        else:
            n = len(timestamps)
            trade_dates = [None] * n
            trade_times = [None] * n

    n = len(timestamps)
    cols = {
        "symbol": [symbol] * n,
        "name": [name] * n,
        "timestamp": timestamps,
        "trade_date": trade_dates,
        "trade_time": trade_times,
        "open": data["open"],
        "high": data["high"],
        "low": data["low"],
        "close": data["close"],
        "volume": data["volume"],
        "amount": (data["amount"] if "amount" in data else [0.0] * n),
    }
    return _make_frame(cols, as_pl=as_pl)


def _batch_klines_to_dataframes(
    data: Dict[str, "BarSeries"],
    names: Optional[Dict[str, str]] = None,
    *,
    as_pl: bool = False,
):
    """Convert batch K-line data to DataFrames (pandas or polars)."""
    names = names or {}
    dfs: Dict[str, Any] = {}
    for symbol, kline_data in data.items():
        dfs[symbol] = _klines_to_dataframe(
            kline_data, symbol=symbol, name=names.get(symbol), as_pl=as_pl
        )
    return dfs


def _adjustments_to_dataframe(
    data: Dict[str, List["AdjustmentEntry"]],
    *,
    as_pl: bool = False,
):
    """Convert factor response to a single long-format DataFrame (pandas or polars)."""
    import datetime

    from ..utils import get_instrument_region, get_region_timezone

    syms: List[Optional[str]] = []
    tss: List[int] = []
    tdates: List[Optional[str]] = []
    facs: List[float] = []
    for symbol, entries in (data or {}).items():
        if not entries:
            continue
        region = get_instrument_region(symbol)
        tz = get_region_timezone(region) if region else None
        for e in entries:
            ts = e["timestamp"]
            if tz:
                dt = datetime.datetime.fromtimestamp(ts / 1000, tz)
                td = f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}"
            else:
                td = None
            syms.append(symbol)
            tss.append(ts)
            tdates.append(td)
            facs.append(e["ex_factor"])
    cols = {
        "symbol": syms,
        "timestamp": tss,
        "trade_date": tdates,
        "ex_factor": facs,
    }
    return _make_frame(cols, as_pl=as_pl)


class Bars(Resource):
    """Synchronous interface for K-line (OHLCV) data endpoints.

    Supports returning data as raw dicts or pandas DataFrames.
    When returning DataFrames, instrument names are automatically resolved
    from a local cache (fetched from the instruments API on first access).

    Examples
    --------
    >>> client = EasyTick(api_key="your-key")
    >>>
    >>> # Get raw K-line data
    >>> klines = client.bars.get("600000.SH", count=100)
    >>>
    >>> # Get as DataFrame (includes name column)
    >>> df = client.bars.get("600000.SH", count=100, as_pd=True)
    >>> print(df.head())
    """

    _instrument_cache: Optional[InstrumentNameCache]

    def __init__(
        self, client: Any, instrument_cache: Optional[InstrumentNameCache] = None
    ) -> None:
        super().__init__(client)
        self._instrument_cache = instrument_cache

    def _resolve_name(self, symbol: str) -> Optional[str]:
        if not self._instrument_cache:
            return None
        names = self._instrument_cache.resolve_sync([symbol], self._client)
        return names.get(symbol)

    def _resolve_names(self, symbols: List[str]) -> Dict[str, str]:
        if not self._instrument_cache:
            return {}
        return self._instrument_cache.resolve_sync(symbols, self._client)

    @overload
    def get(
        self,
        symbol: str,
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        adjust: Union["AdjustType", NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
    ) -> "BarSeries": ...

    @overload
    def get(
        self,
        symbol: str,
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        adjust: Union["AdjustType", NotGiven] = NOT_GIVEN,
        as_pd: Literal[True],
        as_pl: Literal[False] = False,
    ) -> "pd.DataFrame": ...

    @overload
    def get(
        self,
        symbol: str,
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        adjust: Union["AdjustType", NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[True],
    ) -> "pl.DataFrame": ...

    def get(
        self,
        symbol: str,
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        adjust: Union["AdjustType", NotGiven] = NOT_GIVEN,
        as_pd: bool = False,
        as_pl: bool = False,
    ) -> Union["BarSeries", "pd.DataFrame", "pl.DataFrame"]:
        """Get K-line (OHLCV) data for a single symbol.

        Parameters
        ----------
        symbol : str
            Instrument code (e.g., "600000.SH", "000001.SZ").
        period : str, optional
            K-line period. One of: "1m", "5m", "15m", "30m", "60m", "1d", "1w", "1M", "1Q", "1Y". Defaults to "1d".
        count : int, optional
            Number of K-lines to return. Default 50, max 10000.
        start_time : int, optional
            Start timestamp in milliseconds.
        end_time : int, optional
            End timestamp in milliseconds.
        adjust : str, optional
            Adjustment type: "forward" (前复权, default), "backward" (后复权),
            or "none" (不复权).
        as_pd : bool, optional
            If True, return a pandas DataFrame. If False (default), return
            the raw compact columnar data.

        Returns
        -------
        BarSeries or pd.DataFrame
            If as_pd=False: dict with keys 'timestamp', 'open', 'high',
            'low', 'close', 'volume', 'amount' (each a list).
            If as_pd=True: pandas DataFrame with datetime index.

        Examples
        --------
        >>> # Get forward-adjusted data (default)
        >>> df = client.bars.get("600519.SH", period="1d", count=100, as_pd=True)
        >>>
        >>> # Get unadjusted data
        >>> df_raw = client.bars.get("600519.SH", adjust="none", as_pd=True)
        >>>
        >>> # Get backward-adjusted data
        >>> df_hfq = client.bars.get("600519.SH", adjust="backward", as_pd=True)
        """
        params: Dict[str, Any] = {"symbol": symbol}
        if not isinstance(period, NotGiven):
            params["period"] = period
        if not isinstance(count, NotGiven):
            params["count"] = count
        if not isinstance(start_time, NotGiven) and start_time is not None:
            params["start_time"] = start_time
        if not isinstance(end_time, NotGiven) and end_time is not None:
            params["end_time"] = end_time
        if not isinstance(adjust, NotGiven):
            params["adjust"] = adjust

        response = self._client.get("/v1/bars", params=params)
        data = response["data"]

        if as_pd or as_pl:
            name = self._resolve_name(symbol)
            return _klines_to_dataframe(data, symbol=symbol, name=name, as_pl=as_pl)
        return data

    def _fetch_batch_chunk(
        self,
        symbols: List[str],
        params: Dict[str, Any],
        endpoint: str = "/v1/bars/batch",
    ) -> Dict[str, "BarSeries"]:
        """Fetch a single batch chunk.

        Rate limits (429) follow the client's ``on_rate_limit`` policy (raise,
        or warn and return ``{}`` for this chunk). Every other error propagates.
        """
        chunk_params = {**params, "symbols": ",".join(symbols)}
        try:
            response = self._client.get(endpoint, params=chunk_params)
        except RateLimitError as exc:
            _handle_batch_rate_limit(self._client, exc, symbols)  # raise or warn+skip
            return {}
        return response["data"]

    def _run_batch(
        self,
        symbols: List[str],
        params: Dict[str, Any],
        endpoint: str,
        batch_size: int,
        as_pd: bool,
        as_pl: bool,
        show_progress: bool,
        max_workers: int,
        progress_desc: str = "Fetching K-lines",
    ) -> Union[Dict[str, "BarSeries"], "pd.DataFrame", "pl.DataFrame"]:
        if not symbols:
            return {} if not as_pd else _batch_klines_to_dataframes({}, as_pl=as_pl)

        chunks = _chunk_list(symbols, batch_size)

        if len(chunks) == 1:
            data = self._fetch_batch_chunk(chunks[0], params, endpoint)
            if as_pd or as_pl:
                names = self._resolve_names(list(data.keys()))
                return _batch_klines_to_dataframes(data, names=names, as_pl=as_pl)
            return data

        pbar = _get_progress_bar(len(chunks), progress_desc, show_progress)

        all_data: Dict[str, "BarSeries"] = {}

        try:
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=max_workers
            ) as executor:
                futures = [
                    executor.submit(self._fetch_batch_chunk, chunk, params, endpoint)
                    for chunk in chunks
                ]
                try:
                    for future in concurrent.futures.as_completed(futures):
                        # Non-429 errors (and 429 under on_rate_limit="raise")
                        # propagate, same as the single-chunk path and
                        # batched_get — never silently drop a chunk.
                        all_data.update(future.result())
                        if pbar:
                            pbar.update(1)
                except BaseException:
                    for f in futures:
                        f.cancel()
                    raise
        finally:
            if pbar:
                pbar.close()

        if as_pd or as_pl:
            names = self._resolve_names(list(all_data.keys()))
            return _batch_klines_to_dataframes(all_data, names=names, as_pl=as_pl)
        return all_data

    @overload
    def batch(
        self,
        symbols: List[str],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        adjust: Union["AdjustType", NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
        show_progress: bool = False,
        max_workers: int = 5,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
    ) -> Dict[str, "BarSeries"]: ...

    @overload
    def batch(
        self,
        symbols: List[str],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        adjust: Union["AdjustType", NotGiven] = NOT_GIVEN,
        as_pd: Literal[True],
        as_pl: Literal[False] = False,
        show_progress: bool = False,
        max_workers: int = 5,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
    ) -> "pd.DataFrame": ...

    @overload
    def batch(
        self,
        symbols: List[str],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        adjust: Union["AdjustType", NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[True],
        show_progress: bool = False,
        max_workers: int = 5,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
    ) -> "pl.DataFrame": ...

    def batch(
        self,
        symbols: List[str],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        adjust: Union["AdjustType", NotGiven] = NOT_GIVEN,
        as_pd: bool = False,
        as_pl: bool = False,
        show_progress: bool = False,
        max_workers: int = 5,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
    ) -> Union[Dict[str, "BarSeries"], "pd.DataFrame", "pl.DataFrame"]:
        """Get K-line data for multiple symbols in batched concurrent requests.

        Automatically splits large symbol lists into chunks and fetches them
        concurrently. Rate-limited (429) chunks follow ``on_rate_limit``: with
        ``"warn"`` (default) they are skipped with a warning log listing the
        symbols, with ``"raise"`` a ``RateLimitError`` is raised. Any other error
        in any chunk (e.g. 4xx ``BadRequestError``, 5xx after retries, network
        errors) is raised — no chunk is ever dropped silently.

        Parameters
        ----------
        symbols : list of str
            List of symbol codes.
        period : str, optional
            K-line period. Defaults to "1d".
        count : int, optional
            Number of K-lines per symbol. Default 100.
        start_time : int, optional
            Start timestamp in milliseconds.
        end_time : int, optional
            End timestamp in milliseconds.
        adjust : str, optional
            Adjustment type: "forward" (前复权, default), "backward" (后复权),
            or "none" (不复权).
        as_pd : bool, optional
            If True, return dict of DataFrames. Default False.
        show_progress : bool, optional
            If True, display a progress bar (requires tqdm). Default False.
        max_workers : int, optional
            Maximum number of concurrent requests. Default 5.
        batch_size : int, optional
            Number of symbols per request. Default 100.
            Reduce this if the server enforces a lower per-request limit.

        Returns
        -------
        dict or pd.DataFrame
            If as_pd=False: dict mapping symbol codes to BarSeries.
            If as_pd=True: dict mapping symbol codes to DataFrames.

        Examples
        --------
        >>> symbols = (client.baskets.get("CN_Stock") or {}).get("symbols", [])[:500]
        >>> dfs = client.bars.batch(symbols, as_pd=True, show_progress=True)
        """
        params: Dict[str, Any] = {}
        if not isinstance(period, NotGiven):
            params["period"] = period
        if not isinstance(count, NotGiven):
            params["count"] = count
        if not isinstance(start_time, NotGiven) and start_time is not None:
            params["start_time"] = start_time
        if not isinstance(end_time, NotGiven) and end_time is not None:
            params["end_time"] = end_time
        if not isinstance(adjust, NotGiven):
            params["adjust"] = adjust

        return self._run_batch(
            symbols=symbols,
            params=params,
            endpoint="/v1/bars/batch",
            batch_size=batch_size,
            as_pd=as_pd,
            as_pl=as_pl,
            show_progress=show_progress,
            max_workers=max_workers,
            progress_desc="Fetching K-lines",
        )

    @overload
    def intraday(
        self,
        symbol: str,
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
    ) -> "BarSeries": ...

    @overload
    def intraday(
        self,
        symbol: str,
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        as_pd: Literal[True],
        as_pl: Literal[False] = False,
    ) -> "pd.DataFrame": ...

    @overload
    def intraday(
        self,
        symbol: str,
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[True],
    ) -> "pl.DataFrame": ...

    def intraday(
        self,
        symbol: str,
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        as_pd: bool = False,
        as_pl: bool = False,
    ) -> Union["BarSeries", "pd.DataFrame", "pl.DataFrame"]:
        """Get intraday minute K-line data for a single symbol.

        This endpoint returns today's minute-level K-line data. The data is
        continuously updated during trading hours.

        Parameters
        ----------
        symbol : str
            Instrument code (e.g., "600000.SH", "000001.SZ").
        period : str, optional
            K-line period. One of: "1m", "5m", "15m", "30m", "60m".
            Defaults to "1m".
        count : int, optional
            Number of K-lines to return. If not specified, returns all
            available data for today.
        as_pd : bool, optional
            If True, return a pandas DataFrame. If False (default), return
            the raw compact columnar data.

        Returns
        -------
        BarSeries or pd.DataFrame
            If as_pd=False: dict with keys 'timestamp', 'open', 'high',
            'low', 'close', 'volume', 'amount' (each a list).
            If as_pd=True: pandas DataFrame with datetime index.

        Examples
        --------
        >>> # Get today's 1-minute K-lines
        >>> data = client.bars.intraday("600000.SH")
        >>> print(f"Got {len(data['timestamp'])} bars")

        >>> # Get as DataFrame
        >>> df = client.bars.intraday("600000.SH", as_pd=True)
        >>> print(df.tail())

        >>> # Get 5-minute aggregated data
        >>> df = client.bars.intraday("600000.SH", period="5m", as_pd=True)
        """
        params: Dict[str, Any] = {"symbol": symbol}
        if not isinstance(period, NotGiven):
            params["period"] = period
        if not isinstance(count, NotGiven):
            params["count"] = count

        response = self._client.get("/v1/bars/intraday", params=params)
        data = response["data"]

        if as_pd or as_pl:
            name = self._resolve_name(symbol)
            return _klines_to_dataframe(data, symbol=symbol, name=name, as_pl=as_pl)
        return data

    @overload
    def intraday_batch(
        self,
        symbols: List[str],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
        show_progress: bool = False,
        max_workers: int = 5,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
    ) -> Dict[str, "BarSeries"]: ...

    @overload
    def intraday_batch(
        self,
        symbols: List[str],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        as_pd: Literal[True],
        as_pl: Literal[False] = False,
        show_progress: bool = False,
        max_workers: int = 5,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
    ) -> "pd.DataFrame": ...

    @overload
    def intraday_batch(
        self,
        symbols: List[str],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[True],
        show_progress: bool = False,
        max_workers: int = 5,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
    ) -> "pl.DataFrame": ...

    def intraday_batch(
        self,
        symbols: List[str],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        as_pd: bool = False,
        as_pl: bool = False,
        show_progress: bool = False,
        max_workers: int = 5,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
    ) -> Union[Dict[str, "BarSeries"], "pd.DataFrame", "pl.DataFrame"]:
        """Get intraday K-line data for multiple symbols in batched concurrent requests.

        Automatically splits large symbol lists into chunks and fetches them
        concurrently. Rate-limited (429) chunks follow ``on_rate_limit``: with
        ``"warn"`` (default) they are skipped with a warning log listing the
        symbols, with ``"raise"`` a ``RateLimitError`` is raised. Any other error
        in any chunk (e.g. 4xx ``BadRequestError``, 5xx after retries, network
        errors) is raised — no chunk is ever dropped silently.

        Parameters
        ----------
        symbols : list of str
            List of symbol codes.
        period : str, optional
            K-line period. One of: "1m", "5m", "15m", "30m", "60m".
            Defaults to "1m".
        count : int, optional
            Number of K-lines per symbol. If not specified, returns all
            available data for today.
        as_pd : bool, optional
            If True, return dict of DataFrames. Default False.
        show_progress : bool, optional
            If True, display a progress bar (requires tqdm). Default False.
        max_workers : int, optional
            Maximum number of concurrent requests. Default 5.
        batch_size : int, optional
            Number of symbols per request. Default 100.
            Reduce this if the server enforces a lower per-request limit.

        Returns
        -------
        dict or pd.DataFrame
            If as_pd=False: dict mapping symbol codes to BarSeries.
            If as_pd=True: dict mapping symbol codes to DataFrames.

        Examples
        --------
        >>> symbols = ["600000.SH", "000001.SZ", "600519.SH"]
        >>> dfs = client.bars.intraday_batch(symbols, as_pd=True)
        """
        params: Dict[str, Any] = {}
        if not isinstance(period, NotGiven):
            params["period"] = period
        if not isinstance(count, NotGiven):
            params["count"] = count

        return self._run_batch(
            symbols=symbols,
            params=params,
            endpoint="/v1/bars/intraday/batch",
            batch_size=batch_size,
            as_pd=as_pd,
            as_pl=as_pl,
            show_progress=show_progress,
            max_workers=max_workers,
            progress_desc="Fetching intraday K-lines",
        )

    @overload
    def intraday_basket(
        self,
        baskets: Union[str, List[str]],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
    ) -> Dict[str, "BarSeries"]: ...

    @overload
    def intraday_basket(
        self,
        baskets: Union[str, List[str]],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: Literal[True],
        as_pl: Literal[False] = False,
    ) -> Dict[str, "pd.DataFrame"]: ...

    @overload
    def intraday_basket(
        self,
        baskets: Union[str, List[str]],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[True],
    ) -> Dict[str, "pl.DataFrame"]: ...

    def intraday_basket(
        self,
        baskets: Union[str, List[str]],
        *,
        period: Union["Period", NotGiven] = NOT_GIVEN,
        count: Union[int, NotGiven] = NOT_GIVEN,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: bool = False,
        as_pl: bool = False,
    ) -> Union[
        Dict[str, "BarSeries"], Dict[str, "pd.DataFrame"], Dict[str, "pl.DataFrame"]
    ]:
        """Get intraday minute K-line data for all symbols in one or more baskets.

        This is the most efficient way to fetch intraday data for an entire
        market (e.g., all A-shares). Instead of specifying individual symbols,
        you pass a basket ID and the server returns data for every symbol
        in that basket in a single response.

        Availability and the per-symbol ``count`` cap are controlled by the
        server according to your account's permissions.

        Parameters
        ----------
        baskets : str or list of str
            Basket ID(s) (e.g., "CN_Stock", "CN_Index").
            Can be a single string or a list of strings.
        period : str, optional
            K-line period. One of: "1m", "5m", "15m", "30m", "60m".
            Defaults to "1m".
        count : int, optional
            Number of most recent K-lines per symbol.
        start_time : int, optional
            Start timestamp in milliseconds.
        end_time : int, optional
            End timestamp in milliseconds.
        as_pd : bool, optional
            If True, return dict of DataFrames. Default False.

        Returns
        -------
        dict
            If as_pd=False: dict mapping symbol codes to BarSeries.
            If as_pd=True: dict mapping symbol codes to DataFrames.

        Examples
        --------
        >>> data = client.bars.intraday_basket("CN_Stock", count=3)
        >>> print(f"Got {len(data)} symbols")

        >>> dfs = client.bars.intraday_basket("CN_Stock", count=1, as_pd=True)
        >>> dfs["600000.SH"].tail()
        """
        if isinstance(baskets, list):
            baskets_str = ",".join(baskets)
        else:
            baskets_str = baskets

        params: Dict[str, Any] = {"baskets": baskets_str}
        if not isinstance(period, NotGiven):
            params["period"] = period
        if not isinstance(count, NotGiven):
            params["count"] = count
        if not isinstance(start_time, NotGiven) and start_time is not None:
            params["start_time"] = start_time
        if not isinstance(end_time, NotGiven) and end_time is not None:
            params["end_time"] = end_time

        response = self._client.get("/v1/bars/intraday/basket", params=params)
        data: Dict[str, "BarSeries"] = response["data"]

        if as_pd or as_pl:
            names = self._resolve_names(list(data.keys()))
            return _batch_klines_to_dataframes(data, names=names, as_pl=as_pl)
        return data
