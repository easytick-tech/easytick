"""Real-time quote resources for EasyTick API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Literal, Optional, Union, overload

from .._types import NOT_GIVEN, NotGiven
from ..utils import (
    instrument_timestamp_to_trade_date,
    instrument_timestamp_to_trade_time,
)
from ._base import Resource

if TYPE_CHECKING:
    import pandas as pd
    import polars as pl

    from ..generated_model import Quote


def _quotes_to_dataframe(data: List["Quote"], *, as_pl: bool = False):
    """Convert quote data to a pandas DataFrame.

    Parameters
    ----------
    data : list of Quote
        List of quote dictionaries.

    Returns
    -------
    pd.DataFrame
        DataFrame with symbol as index. Includes trade_date, trade_time columns
        and flattened ext fields ("ext.name", "ext.turnover_rate").
    """
    from .bars import _make_frame

    if not data:
        return _make_frame([], as_pl=as_pl)

    # Build rows with flattened ext fields
    rows = []
    for q in data:
        row = {
            k: v
            for k, v in q.items()
            if k != "ext"  # ext is flattened separately below
        }

        # Add trade_date and trade_time
        row["trade_date"] = instrument_timestamp_to_trade_date(
            q["symbol"], q["timestamp"], unit="ms"
        )
        row["trade_time"] = instrument_timestamp_to_trade_time(
            q["symbol"], q["timestamp"], unit="ms"
        )

        # Flatten ext field with "ext." prefix for all fields
        ext = q.get("ext")
        if ext:
            for key, value in ext.items():
                # Skip None values and nested dicts (like bid_ask)
                if value is not None and not isinstance(value, dict):
                    row[f"ext.{key}"] = value

        rows.append(row)

    return _make_frame(rows, as_pl=as_pl)


class Quotes(Resource):
    """Synchronous interface for real-time quote endpoints.

    Supports querying quotes by symbol codes or basket IDs.

    Examples
    --------
    >>> client = EasyTick(api_key="your-key")
    >>>
    >>> # Get quotes by symbols
    >>> quotes = client.quotes.get(symbols=["600000.SH", "000001.SZ"])
    >>>
    >>> # Get quotes by basket
    >>> quotes = client.quotes.get(baskets=["CN_Stock"])
    """

    @overload
    def get(
        self,
        *,
        symbols: Union[List[str], str, None] = None,
        baskets: Union[List[str], str, None] = None,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
    ) -> List["Quote"]: ...

    @overload
    def get(
        self,
        *,
        symbols: Union[List[str], str, None] = None,
        baskets: Union[List[str], str, None] = None,
        as_pd: Literal[True],
        as_pl: Literal[False] = False,
    ) -> "pd.DataFrame": ...

    @overload
    def get(
        self,
        *,
        symbols: Union[List[str], str, None] = None,
        baskets: Union[List[str], str, None] = None,
        as_pd: Literal[False] = False,
        as_pl: Literal[True],
    ) -> "pl.DataFrame": ...

    def get(
        self,
        *,
        symbols: Union[List[str], str, None] = None,
        baskets: Union[List[str], str, None] = None,
        as_pd: bool = False,
        as_pl: bool = False,
    ) -> Union[List["Quote"], "pd.DataFrame", "pl.DataFrame"]:
        """Get real-time quotes for symbols or baskets.

        Must provide either `symbols` or `baskets`, but not both.

        Parameters
        ----------
        symbols : str or list of str, optional
            Instrument code(s) to query. Can be a single symbol, comma-separated
            string, or list of symbols.
        baskets : str or list of str, optional
            Basket ID(s) to query. Can be a single ID, comma-separated
            string, or list of IDs.
        as_pd : bool, optional
            If True, return a pandas DataFrame indexed by symbol.
            If False (default), return a list of Quote dicts.

        Returns
        -------
        list of Quote or pd.DataFrame
            Quote data for the requested symbols.

            Each Quote contains:
            - symbol: Instrument code
            - last_price: Latest price
            - prev_close: Previous close
            - open, high, low: OHLC prices
            - volume: Trading volume
            - amount: Trading amount
            - timestamp: Quote timestamp (milliseconds)
            - ext: extension data (name, turnover_rate=成交量*系数/流通股本; 普通A股系数100, 可转债1000)

        Raises
        ------
        ValueError
            If neither or both of `symbols` and `baskets` are provided.

        Examples
        --------
        >>> # Query by symbols
        >>> quotes = client.quotes.get(symbols=["600000.SH", "000001.SZ"])
        >>> for q in quotes:
        ...     print(f"{q['symbol']}: {q['last_price']}")

        >>> # Query by basket, as DataFrame
        >>> df = client.quotes.get(baskets="CN_Stock", as_pd=True)
        >>> print(df[["last_price", "volume"]].head())

        >>> # Find top gainers
        >>> df["change_pct"] = (df["last_price"] - df["prev_close"]) / df["prev_close"] * 100
        >>> top_gainers = df.nlargest(10, "change_pct")
        """
        if (symbols is None) == (baskets is None):
            raise ValueError("Must provide either 'symbols' or 'baskets', but not both")

        # Determine whether to use GET (small query) or POST (large query)
        if symbols is not None:
            if isinstance(symbols, str):
                symbols_list = [s.strip() for s in symbols.split(",")]
            else:
                symbols_list = symbols

            if len(symbols_list) <= 20:
                # Use GET for small queries
                response = self._client.get(
                    "/v1/quotes", params={"symbols": ",".join(symbols_list)}
                )
            else:
                # Use POST for large queries
                response = self._client.post(
                    "/v1/quotes", json={"symbols": symbols_list}
                )
        else:
            # Basket query
            if isinstance(baskets, str):
                baskets_list = [u.strip() for u in baskets.split(",")]
            else:
                baskets_list = baskets

            if len(baskets_list) <= 5:
                response = self._client.get(
                    "/v1/quotes", params={"baskets": ",".join(baskets_list)}
                )
            else:
                response = self._client.post(
                    "/v1/quotes", json={"baskets": baskets_list}
                )

        data = response["data"]

        if as_pd or as_pl:
            return _quotes_to_dataframe(data, as_pl=as_pl)
        return data

    @overload
    def get_by_symbols(
        self,
        symbols: List[str],
        *,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
    ) -> List["Quote"]: ...

    @overload
    def get_by_symbols(
        self, symbols: List[str], *, as_pd: Literal[True], as_pl: Literal[False] = False
    ) -> "pd.DataFrame": ...

    @overload
    def get_by_symbols(
        self, symbols: List[str], *, as_pd: Literal[False] = False, as_pl: Literal[True]
    ) -> "pl.DataFrame": ...

    def get_by_symbols(
        self,
        symbols: List[str],
        *,
        as_pd: bool = False,
        as_pl: bool = False,
    ) -> Union[List["Quote"], "pd.DataFrame", "pl.DataFrame"]:
        """Get real-time quotes for a list of symbols.

        This is a convenience method that always uses POST for batch queries.

        Parameters
        ----------
        symbols : list of str
            List of symbol codes.
        as_pd : bool, optional
            If True, return a pandas DataFrame.

        Returns
        -------
        list of Quote or pd.DataFrame
            Quote data for the requested symbols.

        Examples
        --------
        >>> quotes = client.quotes.get_by_symbols(["600000.SH", "000001.SZ", "000001.SZ"])
        """
        response = self._client.post("/v1/quotes", json={"symbols": symbols})
        data = response["data"]

        if as_pd or as_pl:
            return _quotes_to_dataframe(data, as_pl=as_pl)
        return data

    @overload
    def get_by_baskets(
        self,
        baskets: List[str],
        *,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
    ) -> List["Quote"]: ...

    @overload
    def get_by_baskets(
        self, baskets: List[str], *, as_pd: Literal[True], as_pl: Literal[False] = False
    ) -> "pd.DataFrame": ...

    @overload
    def get_by_baskets(
        self, baskets: List[str], *, as_pd: Literal[False] = False, as_pl: Literal[True]
    ) -> "pl.DataFrame": ...

    def get_by_baskets(
        self,
        baskets: List[str],
        *,
        as_pd: bool = False,
        as_pl: bool = False,
    ) -> Union[List["Quote"], "pd.DataFrame", "pl.DataFrame"]:
        """Get real-time quotes for all symbols in the specified baskets.

        Parameters
        ----------
        baskets : list of str
            List of basket IDs.
        as_pd : bool, optional
            If True, return a pandas DataFrame.

        Returns
        -------
        list of Quote or pd.DataFrame
            Quote data for all symbols in the baskets.

        Examples
        --------
        >>> # Get all A-share quotes
        >>> quotes = client.quotes.get_by_baskets(["CN_Stock"], as_pd=True)
        """
        response = self._client.post("/v1/quotes", json={"baskets": baskets})
        data = response["data"]

        if as_pd or as_pl:
            return _quotes_to_dataframe(data, as_pl=as_pl)
        return data
