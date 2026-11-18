"""Base resource class for API resources."""

from __future__ import annotations

from typing import TYPE_CHECKING, Generic, TypeVar

if TYPE_CHECKING:
    from .._base_client import APIClient


ClientT = TypeVar("ClientT", bound="APIClient")


class Resource:
    """Base class for synchronous API resources."""

    _client: "APIClient"

    def __init__(self, client: "APIClient") -> None:
        self._client = client
