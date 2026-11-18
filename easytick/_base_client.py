"""Base HTTP client implementation with retry support for sync and async operations."""

from __future__ import annotations

import asyncio
import os
import random
import sys
import time
from typing import Any, Optional, TypeVar, Union

import httpx

from . import __version__
from ._exceptions import (
    APIError,
    ConnectionError,
    InternalServerError,
    RateLimitError,
    TimeoutError,
    raise_for_status,
)
from ._types import NOT_GIVEN, Headers, NotGiven, Query, Timeout

__all__ = ["APIClient"]

DEFAULT_BASE_URL = "https://api.easytick.cn"
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 3

T = TypeVar("T")


def _should_retry(exception: Exception, has_api_key: bool = True) -> bool:
    """Determine if an exception is retryable.

    Rate limits (429) are never auto-retried — retrying a per-minute limit
    blocks, and a keyless 24h quota cannot recover in-process. 429 handling is a
    caller policy (see ``on_rate_limit``): warn-and-continue or raise.
    """
    if isinstance(exception, (ConnectionError, TimeoutError)):
        return True
    if isinstance(exception, RateLimitError):
        return False
    if isinstance(exception, InternalServerError):
        return True
    return False


# Parse the standard ``Retry-After`` header (delta-seconds form) for display on
# the raised/logged RateLimitError; the SDK does not auto-wait on it.
def _parse_retry_after(value: Optional[str]) -> Optional[float]:
    """Parse a ``Retry-After`` header (delta-seconds form) into seconds.

    Only the numeric delta-seconds form is honored; the HTTP-date form returns
    ``None`` (treated as "no usable hint").
    """
    if not value:
        return None
    try:
        secs = float(value.strip())
    except (TypeError, ValueError):
        return None
    return secs if secs >= 0 else None


_FREE_TIER_SUPPRESS_ENV = "EASYTICK_SUPPRESS_FREE_TIER_WARNING"
_free_tier_notified = False


def _warn_free_tier() -> None:
    """Print a concise one-time stderr notice when running without an API key."""
    global _free_tier_notified
    if _free_tier_notified:
        return
    if os.environ.get(_FREE_TIER_SUPPRESS_ENV, "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return
    _free_tier_notified = True
    print(
        "EasyTick · 免 Key 体验模式：未检测到 API Key，可用接口与额度由服务端决定，不建议用于生产。\n"
        "           正式使用请注册并创建 API Key → https://easytick.cn/dashboard/keys\n"
        "           （设置 EASYTICK_SUPPRESS_FREE_TIER_WARNING=1 可关闭此提示）",
        file=sys.stderr,
    )


def _calculate_retry_delay(
    attempt: int, base_delay: float = 1.0, max_delay: float = 30.0
) -> float:
    """Calculate exponential backoff delay with jitter.

    Parameters
    ----------
    attempt : int
        Current attempt number (0-indexed).
    base_delay : float
        Base delay in seconds.
    max_delay : float
        Maximum delay in seconds.

    Returns
    -------
    float
        Delay in seconds.
    """
    # Exponential backoff: 1s, 2s, 4s, 8s, ...
    delay = base_delay * (2**attempt)
    # Add jitter (±25%)
    jitter = delay * 0.25 * (2 * random.random() - 1)
    delay = delay + jitter
    # Cap at max delay
    return min(delay, max_delay)


class BaseClient:
    """Base class with shared configuration for API clients."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Timeout = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        default_headers: Optional[Headers] = None,
        on_rate_limit: str = "warn",
    ) -> None:
        if api_key is None:
            self.api_key = os.environ.get("EASYTICK_API_KEY")
        else:
            self.api_key = api_key

        if not self.api_key:
            _warn_free_tier()

        if on_rate_limit not in ("warn", "raise"):
            raise ValueError(
                f"on_rate_limit must be 'warn' or 'raise', got {on_rate_limit!r}"
            )
        self.on_rate_limit = on_rate_limit

        self.base_url = (
            base_url or os.environ.get("EASYTICK_BASE_URL") or DEFAULT_BASE_URL
        ).rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self._default_headers = dict(default_headers) if default_headers else {}

    def _build_headers(self, extra_headers: Optional[Headers] = None) -> dict[str, str]:
        """Build request headers with authentication."""
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Accept-Encoding": "zstd, gzip",
            "User-Agent": f"easytick-python-sdk/{__version__}",
            **self._default_headers,
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def _build_url(self, path: str) -> str:
        """Build full URL from path."""
        return f"{self.base_url}{path}"


class APIClient(BaseClient):
    """Synchronous HTTP client for EasyTick API with automatic retry.

    Parameters
    ----------
    api_key : str, optional
        API key for authentication. If not provided, reads from EASYTICK_API_KEY;
        if still missing, the client runs in keyless free-tier mode (lower daily quotas)
        environment variable.
    base_url : str, optional
        Base URL for the API. Defaults to https://api.easytick.cn.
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
        Policy for rate limits (429) in batch calls: ``"warn"`` (default) logs
        a warning and skips the rate-limited chunk; ``"raise"`` raises
        ``RateLimitError``. Single-request calls always raise on 429.

    Examples
    --------
    >>> client = APIClient(api_key="your-api-key")
    >>> response = client.get("/v1/instruments", params={"symbols": "600000.SH"})
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Timeout = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        default_headers: Optional[Headers] = None,
        on_rate_limit: str = "warn",
    ) -> None:
        super().__init__(
            api_key, base_url, timeout, max_retries, default_headers, on_rate_limit
        )
        self._client = httpx.Client(timeout=timeout)

    def __enter__(self) -> "APIClient":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._client.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Query] = None,
        json: Optional[dict[str, Any]] = None,
        extra_headers: Optional[Headers] = None,
        timeout: Union[Timeout, NotGiven] = NOT_GIVEN,
        max_retries: Union[int, NotGiven] = NOT_GIVEN,
    ) -> Any:
        """Make an HTTP request with automatic retry on failures.

        Parameters
        ----------
        method : str
            HTTP method (GET, POST, etc.).
        path : str
            API endpoint path.
        params : dict, optional
            Query parameters.
        json : dict, optional
            JSON request body.
        extra_headers : dict, optional
            Additional headers for this request.
        timeout : float, optional
            Override timeout for this request.
        max_retries : int, optional
            Override max retries for this request.

        Returns
        -------
        Any
            Parsed JSON response.

        Raises
        ------
        APIError
            If the API returns an error response after all retries.
        ConnectionError
            If there's a network issue (connect failure or connection dropped
            mid-request) after all retries; the original ``httpx`` exception
            is kept as ``__cause__``.
        TimeoutError
            If the request times out after all retries.
        """
        url = self._build_url(path)
        headers = self._build_headers(extra_headers)
        request_timeout = timeout if not isinstance(timeout, NotGiven) else self.timeout
        retries = (
            max_retries if not isinstance(max_retries, NotGiven) else self.max_retries
        )

        # Filter out None values from params
        if params:
            params = {k: v for k, v in params.items() if v is not None}

        last_exception: Optional[Exception] = None

        for attempt in range(retries + 1):
            try:
                response = self._client.request(
                    method,
                    url,
                    params=params,
                    json=json,
                    headers=headers,
                    timeout=request_timeout,
                )

                # Parse response
                try:
                    response_body = response.json()
                except Exception:
                    response_body = {"message": response.text, "code": "PARSE_ERROR"}

                # Check for errors (may raise retryable exceptions)
                retry_after = _parse_retry_after(response.headers.get("retry-after"))
                raise_for_status(response.status_code, response_body, retry_after)

                return response_body

            except httpx.ConnectError as e:
                last_exception = ConnectionError(f"Failed to connect to {url}: {e}")
                last_exception.__cause__ = e
            except httpx.TimeoutException as e:
                last_exception = TimeoutError(f"Request to {url} timed out")
                last_exception.__cause__ = e
            except httpx.TransportError as e:
                # Connection dropped mid-request (ReadError, WriteError,
                # RemoteProtocolError, ...). All endpoints are read-only
                # queries, so retrying is safe.
                last_exception = ConnectionError(
                    f"Network error during request to {url}: "
                    f"{type(e).__name__}: {e}"
                )
                last_exception.__cause__ = e
            except APIError as e:
                e.endpoint = f"{method.upper()} {path}"
                last_exception = e
                if not _should_retry(e, has_api_key=bool(self.api_key)):
                    raise

            # Check if we should retry
            if attempt < retries and _should_retry(
                last_exception, has_api_key=bool(self.api_key)
            ):
                delay = _calculate_retry_delay(attempt)
                time.sleep(delay)
            else:
                break

        # All retries exhausted
        if last_exception:
            raise last_exception
        raise RuntimeError("Unexpected state: no exception but request failed")

    def get(
        self,
        path: str,
        *,
        params: Optional[Query] = None,
        extra_headers: Optional[Headers] = None,
        timeout: Union[Timeout, NotGiven] = NOT_GIVEN,
        max_retries: Union[int, NotGiven] = NOT_GIVEN,
    ) -> Any:
        """Make a GET request with automatic retry."""
        return self._request(
            "GET",
            path,
            params=params,
            extra_headers=extra_headers,
            timeout=timeout,
            max_retries=max_retries,
        )

    def post(
        self,
        path: str,
        *,
        json: Optional[dict[str, Any]] = None,
        params: Optional[Query] = None,
        extra_headers: Optional[Headers] = None,
        timeout: Union[Timeout, NotGiven] = NOT_GIVEN,
        max_retries: Union[int, NotGiven] = NOT_GIVEN,
    ) -> Any:
        """Make a POST request with automatic retry."""
        return self._request(
            "POST",
            path,
            json=json,
            params=params,
            extra_headers=extra_headers,
            timeout=timeout,
            max_retries=max_retries,
        )
