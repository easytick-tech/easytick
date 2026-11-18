"""Generic batched GET utilities for splitting large symbol lists across requests.

Handles URL length limits by automatically chunking the symbol list and
merging ``response["data"]`` dicts from each chunk.  Both synchronous
(ThreadPoolExecutor) and asynchronous (asyncio.Semaphore) variants are
provided so that any resource can reuse the same logic.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional

from ._exceptions import RateLimitError

log = logging.getLogger("easytick.batch")

if TYPE_CHECKING:
    from ._base_client import APIClient

DEFAULT_BATCH_SIZE = 100
DEFAULT_MAX_WORKERS = 5


def _chunk_list(lst: List[str], chunk_size: int) -> List[List[str]]:
    return [lst[i : i + chunk_size] for i in range(0, len(lst), chunk_size)]


def _default_merge(accumulated: Dict[str, Any], chunk_data: Dict[str, Any]) -> None:
    """Default chunk merge: shallow-update the accumulated dict in place."""
    accumulated.update(chunk_data)


def _get_progress_bar(total: int, desc: str, show: bool):
    if show:
        try:
            from tqdm.auto import tqdm

            return tqdm(total=total, desc=desc, leave=False)
        except ImportError:
            pass
    return None


def _handle_batch_rate_limit(client: "APIClient", exc: RateLimitError, chunk: List[str]) -> None:
    """Apply the client's ``on_rate_limit`` policy for a rate-limited batch chunk.

    - ``raise``: re-raise, aborting the whole batch call.
    - ``warn`` (default): log a warning with the specific error and the skipped
      symbols; the caller treats this chunk as empty and keeps successful ones.
    """
    if getattr(client, "on_rate_limit", "warn") == "raise":
        raise exc
    ra = getattr(exc, "retry_after", None)
    hint = f"（约 {int(ra)}s 后恢复）" if ra else ""
    endpoint = getattr(exc, "endpoint", None) or "?"
    msg = getattr(exc, "message", None) or str(exc)
    log.warning(
        "触发频率限制 [%s]，已跳过 %d 个标的%s：%s | 跳过标的=%s",
        endpoint, len(chunk), hint, msg, ",".join(chunk),
    )


def batched_get(
    client: "APIClient",
    endpoint: str,
    symbols: List[str],
    params: Dict[str, Any],
    *,
    symbols_param: str = "symbols",
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_workers: int = DEFAULT_MAX_WORKERS,
    show_progress: bool = False,
    progress_desc: str = "Fetching data",
    merge: Optional[Callable[[Dict[str, Any], Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Fetch *endpoint* in chunks, merging ``response["data"]`` dicts.

    Parameters
    ----------
    merge : callable, optional
        ``merge(accumulated, chunk_data)`` – custom merge strategy.
        Defaults to ``accumulated.update(chunk_data)``.
    """
    if not symbols:
        return {}

    if isinstance(symbols, str):
        symbols = symbols.split(",")

    chunks = _chunk_list(symbols, batch_size)
    _merge = merge or _default_merge

    if len(chunks) == 1:
        chunk_params = {**params, symbols_param: ",".join(chunks[0])}
        try:
            return client.get(endpoint, params=chunk_params)["data"]
        except RateLimitError as exc:
            _handle_batch_rate_limit(client, exc, chunks[0])
            return {}

    pbar = _get_progress_bar(len(chunks), progress_desc, show_progress)
    all_data: Dict[str, Any] = {}

    def _fetch(chunk: List[str]) -> Dict[str, Any]:
        chunk_params = {**params, symbols_param: ",".join(chunk)}
        try:
            return client.get(endpoint, params=chunk_params)["data"]
        except RateLimitError as exc:
            _handle_batch_rate_limit(client, exc, chunk)
            return {}

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_fetch, c) for c in chunks]
            try:
                for future in concurrent.futures.as_completed(futures):
                    # Non-429 errors propagate: never drop a chunk silently.
                    _merge(all_data, future.result())
                    if pbar:
                        pbar.update(1)
            except BaseException:
                for f in futures:
                    f.cancel()
                raise
    finally:
        if pbar:
            pbar.close()

    return all_data
