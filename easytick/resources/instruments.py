"""Instrument resources for EasyTick API."""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional, Union, overload

from ._base import Resource

if TYPE_CHECKING:
    from ..generated_model import Instrument, InstrumentType


class Instruments(Resource):
    """Synchronous interface for instrument endpoints.

    Examples
    --------
    >>> client = EasyTick(api_key="your-key")
    >>> inst = client.instruments.get("600000.SH")
    >>> print(f"{inst['symbol']}: {inst['name']}")
    """

    @overload
    def get(self, symbol: str) -> "Instrument": ...

    @overload
    def get(self, symbol: List[str]) -> List["Instrument"]: ...

    def get(
        self, symbol: Union[str, List[str]]
    ) -> Union["Instrument", List["Instrument"]]:
        """Get metadata for one or more instruments.

        Parameters
        ----------
        symbol : str or list of str
            Instrument code(s). Can be a single symbol string or a list of symbols.

        Returns
        -------
        Instrument or list of Instrument
            If a single symbol is provided, returns a single Instrument dict.
            If a list is provided, returns a list of Instrument dicts.

            Each Instrument contains:
            - symbol: Full symbol code (e.g., "600000.SH")
            - code: Exchange-specific code (e.g., "600000")
            - exchange: Exchange code (e.g., "SH")
            - name: Instrument name
            - type: Type (cn_stock, cn_etf, cn_index, cn_bond)
            - ext: Market-specific extension data

        Examples
        --------
        >>> # Single instrument
        >>> inst = client.instruments.get("600000.SH")
        >>> print(inst['name'])

        >>> # Multiple instruments
        >>> insts = client.instruments.get(["600000.SH", "000001.SZ"])
        >>> for i in insts:
        ...     print(f"{i['symbol']}: {i['name']}")
        """
        if isinstance(symbol, str):
            response = self._client.get("/v1/instruments", params={"symbols": symbol})
            data = response["data"]
            return data[0] if data else {}
        else:
            # Use POST for batch queries
            response = self._client.post("/v1/instruments", json={"symbols": symbol})
            return response["data"]

    def batch(self, symbols: List[str]) -> List["Instrument"]:
        """Get metadata for multiple instruments.

        This method uses POST to handle large batches without URL length limits.

        Parameters
        ----------
        symbols : list of str
            List of symbol codes (up to 1000).

        Returns
        -------
        list of Instrument
            List of instrument metadata dicts.

        Examples
        --------
        >>> insts = client.instruments.batch(["600000.SH", "000001.SZ", "000001.SZ"])
        >>> for i in insts:
        ...     print(f"{i['symbol']}: {i['name']}")
        """
        response = self._client.post("/v1/instruments", json={"symbols": symbols})
        return response["data"]
