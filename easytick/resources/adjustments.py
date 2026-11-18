"""Adjustment factor resource — GET /v1/adjustments and /v1/adjustments/batch."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Literal, Union, overload

from .._batch import batched_get
from .._types import NOT_GIVEN, NotGiven
from ._base import Resource
from .bars import MAX_SYMBOLS_PER_BATCH, _adjustments_to_dataframe

if TYPE_CHECKING:
    import pandas as pd
    import polars as pl

    from ..generated_model import AdjustmentEntry


class Adjustments(Resource):
    """历史除权除息因子（前/后复权还原）。

    - 单只标的：``GET /v1/adjustments``（:meth:`get`）。
    - 批量：``GET /v1/adjustments/batch``（:meth:`batch`）。
    """

    def _params(
        self, start_time: Union[int, None, NotGiven], end_time: Union[int, None, NotGiven]
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {}
        if not isinstance(start_time, NotGiven) and start_time is not None:
            params["start_time"] = start_time
        if not isinstance(end_time, NotGiven) and end_time is not None:
            params["end_time"] = end_time
        return params

    # ── 单只标的 ─────────────────────────────────────────────
    @overload
    def get(
        self,
        symbol: str,
        *,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
    ) -> List["AdjustmentEntry"]: ...

    @overload
    def get(
        self,
        symbol: str,
        *,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: Literal[True],
        as_pl: Literal[False] = False,
    ) -> "pd.DataFrame": ...

    @overload
    def get(
        self,
        symbol: str,
        *,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[True],
    ) -> "pl.DataFrame": ...

    def get(
        self,
        symbol: str,
        *,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: bool = False,
        as_pl: bool = False,
    ) -> Union[List["AdjustmentEntry"], "pd.DataFrame", "pl.DataFrame"]:
        """获取**单只**标的的除权除息因子。

        Parameters
        ----------
        symbol : str
            标的代码（如 ``"600519.SH"``）。
        start_time, end_time : int, optional
            按毫秒时间戳过滤（含端点）。
        as_pd / as_pl : bool, optional
            返回 pandas / polars 长表（列：symbol, timestamp, trade_date, ex_factor）。

        Returns
        -------
        list or DataFrame
            as_pd/as_pl 为 False 时返回 ``[{timestamp, ex_factor}, ...]``。

        Examples
        --------
        >>> factors = client.adjustments.get("600519.SH")
        >>> df = client.adjustments.get("600519.SH", as_pd=True)
        """
        params = self._params(start_time, end_time)
        params["symbol"] = symbol
        data: List["AdjustmentEntry"] = self._client.get("/v1/adjustments", params=params)["data"]
        if as_pd or as_pl:
            return _adjustments_to_dataframe({symbol: data}, as_pl=as_pl)
        return data

    # ── 批量 ─────────────────────────────────────────────────
    @overload
    def batch(
        self,
        symbols: List[str],
        *,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[False] = False,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
        show_progress: bool = False,
        max_workers: int = 5,
    ) -> Dict[str, List["AdjustmentEntry"]]: ...

    @overload
    def batch(
        self,
        symbols: List[str],
        *,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: Literal[True],
        as_pl: Literal[False] = False,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
        show_progress: bool = False,
        max_workers: int = 5,
    ) -> "pd.DataFrame": ...

    @overload
    def batch(
        self,
        symbols: List[str],
        *,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: Literal[False] = False,
        as_pl: Literal[True],
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
        show_progress: bool = False,
        max_workers: int = 5,
    ) -> "pl.DataFrame": ...

    def batch(
        self,
        symbols: List[str],
        *,
        start_time: Union[int, None, NotGiven] = NOT_GIVEN,
        end_time: Union[int, None, NotGiven] = NOT_GIVEN,
        as_pd: bool = False,
        as_pl: bool = False,
        batch_size: int = MAX_SYMBOLS_PER_BATCH,
        show_progress: bool = False,
        max_workers: int = 5,
    ) -> Union[Dict[str, List["AdjustmentEntry"]], "pd.DataFrame", "pl.DataFrame"]:
        """批量获取**多只**标的的除权除息因子（自动分批并发）。

        Parameters
        ----------
        symbols : list of str
            标的代码列表（如 ``["600519.SH", "000001.SZ"]``）。
        start_time, end_time : int, optional
            按毫秒时间戳过滤（含端点）。
        as_pd / as_pl : bool, optional
            返回 pandas / polars 长表。
        batch_size : int, optional
            每次请求的标的数上限（默认 100）。
        show_progress : bool, optional
            多批请求时显示进度条。
        max_workers : int, optional
            并发请求线程数（默认 5）。

        Returns
        -------
        dict or DataFrame
            as_pd/as_pl 为 False 时返回 ``{symbol: [{timestamp, ex_factor}, ...]}``。

        Examples
        --------
        >>> factors = client.adjustments.batch(["600519.SH", "000001.SZ"])
        >>> df = client.adjustments.batch(["600519.SH", "000001.SZ"], as_pd=True)
        """
        data = batched_get(
            self._client,
            "/v1/adjustments/batch",
            symbols,
            self._params(start_time, end_time),
            batch_size=batch_size,
            max_workers=max_workers,
            show_progress=show_progress,
            progress_desc="Fetching adjustments",
        )
        if as_pd or as_pl:
            return _adjustments_to_dataframe(data, as_pl=as_pl)
        return data
