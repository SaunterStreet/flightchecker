"""Aggregating provider: merges legs from every configured provider.

More providers -> better leg coverage -> better virtual-interlining combos.
`expensive` providers (paid/quota-limited) are skipped in the periodic loop
and only participate on manual checks.
"""

from __future__ import annotations

import asyncio
import logging

from ..models import Flight
from .base import FlightProvider, SearchQuery

log = logging.getLogger(__name__)


class MultiProvider(FlightProvider):
    name = "aggregate"

    def __init__(self, providers: list[FlightProvider]) -> None:
        self.providers = providers

    async def search_one_way(self, q: SearchQuery, *, allow_expensive: bool = True) -> list[Flight]:
        active = [p for p in self.providers if allow_expensive or not p.expensive]

        async def one(p: FlightProvider) -> list[Flight]:
            try:
                return await p.search_one_way(q, allow_expensive=allow_expensive)
            except Exception:
                log.exception("Provider %s failed on %s->%s", p.name, q.origin, q.destination)
                return []

        results = await asyncio.gather(*(one(p) for p in active))
        legs = [f for chunk in results for f in chunk]
        # drop duplicate (same times & airline) legs coming from different sources
        seen: set[tuple] = set()
        unique: list[Flight] = []
        for f in legs:
            key = (f.origin, f.destination, f.depart_at, f.airline, f.price, f.currency)
            if key not in seen:
                seen.add(key)
                unique.append(f)
        return unique

    async def close(self) -> None:
        for p in self.providers:
            try:
                await p.close()
            except Exception:  # noqa: BLE001
                log.warning("Closing provider %s failed", p.name)
