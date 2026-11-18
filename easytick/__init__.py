"""EasyTick Python SDK - 高性能行情数据客户端。

面向开发者与 AI 的 A 股（沪深京）行情数据查询，提供简洁的同步接口。

Examples
--------
>>> from easytick import EasyTick
>>> client = EasyTick(api_key="your-api-key")
>>> df = client.bars.get("600000.SH", as_pd=True)
>>> print(df.tail())
"""

from .__version__ import __version__
from ._exceptions import (
    APIError,
    AuthenticationError,
    BadRequestError,
    ConnectionError,
    EasyTickError,
    InternalServerError,
    NotFoundError,
    PermissionError,
    RateLimitError,
    TimeoutError,
)
from .client import EasyTick
from .generated_model import (
    BarSeries,
    Instrument,
    InstrumentType,
    Period,
    Quote,
)
from .resources.ws import WebSocketClient

__all__ = [
    "__version__",
    # Main client
    "EasyTick",
    # Exceptions
    "EasyTickError",
    "APIError",
    "AuthenticationError",
    "PermissionError",
    "NotFoundError",
    "BadRequestError",
    "RateLimitError",
    "InternalServerError",
    "ConnectionError",
    "TimeoutError",
    # Types
    "BarSeries",
    "Instrument",
    "InstrumentType",
    "Period",
    "Quote",
    # Unified streaming
    "WebSocketClient",
]
