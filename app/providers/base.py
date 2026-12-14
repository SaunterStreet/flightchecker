"""Provider interface: a provider returns cheapest tickets for one O-D pair on/around a date."""

from __future__ import annotations

import abc
from dataclasses import dataclass
from datetime import date

from ..models import Flight


@dataclass
class SearchQuery:
    origin: str
    destination: str
    depart_from: date  # window start (inclusive)
    depart_to: date  # window end (inclusive)
    max_price: float | None = None


class FlightProvider(abc.ABC):
    name: str = "base"
    #: paid/quota-limited providers are skipped in the periodic loop
    #: and only used on manual /check runs unless explicitly enabled.
    expensive: bool = False

    @abc.abstractmethod
    async def search_one_way(self, q: SearchQuery, *, allow_expensive: bool = True) -> list[Flight]:
        """Return available one-way tickets for the O-D pair within the date window."""

    async def close(self) -> None:  # noqa: B027 — optional hook
        """Release network clients; providers without resources need not override."""
