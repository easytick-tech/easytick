"""Basket resources for EasyTick API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List

from ._base import Resource

if TYPE_CHECKING:
    from ..generated_model import BasketDetail, BasketSummary


class Baskets(Resource):
    """Synchronous interface for basket (symbol pool) endpoints.

    Baskets are predefined collections of symbols, such as "A-shares" or "US equities".

    Examples
    --------
    >>> client = EasyTick(api_key="your-key")
    >>> baskets = client.baskets.list()
    >>> for u in baskets:
    ...     print(f"{u['id']}: {u['name']} ({u['symbol_count']} symbols)")
    """

    def list(self) -> List["BasketSummary"]:
        """Get list of all available baskets.

        Returns
        -------
        list of BasketSummary
            List of basket summaries containing:
            - id: Unique identifier (e.g., "CN_Stock")
            - name: Display name
            - region: Region code
            - symbol_count: Number of symbols
            - description: Optional description

        Examples
        --------
        >>> baskets = client.baskets.list()
        >>> cn_equity = next(u for u in baskets if u['id'] == 'CN_Stock')
        >>> print(f"A-shares: {cn_equity['symbol_count']} symbols")
        """
        response = self._client.get("/v1/baskets")
        return response["data"]

    def get(self, basket_id: str) -> "BasketDetail":
        """Get detailed information for a specific basket.

        Parameters
        ----------
        basket_id : str
            Basket identifier (e.g., "CN_Stock", "CN_ETF").

        Returns
        -------
        BasketDetail
            Basket details including the full list of symbols:
            - id: Unique identifier
            - name: Display name
            - region: Region code
            - symbol_count: Number of symbols
            - symbols: List of symbol codes
            - description: Optional description

        Examples
        --------
        >>> basket = client.baskets.get("CN_Stock")
        >>> print(f"Found {len(basket['symbols'])} A-share symbols")
        """
        response = self._client.get("/v1/baskets", params={"id": basket_id})
        return response["data"]

    def batch(self, ids: List[str]) -> Dict[str, "BasketDetail"]:
        """Batch get detailed information for multiple baskets.

        Only valid basket IDs will be included in the response.

        Parameters
        ----------
        ids : list of str
            List of basket identifiers (e.g., ["CN_Stock", "CN_ETF"]).

        Returns
        -------
        dict of str to BasketDetail
            Mapping from valid basket ID to its detail.

        Examples
        --------
        >>> details = client.baskets.batch(["CN_Stock", "CN_ETF"])
        >>> for uid, detail in details.items():
        ...     print(f"{uid}: {detail['symbol_count']} symbols")
        """
        response = self._client.post("/v1/baskets/batch", json={"ids": ids})
        return response["data"]
