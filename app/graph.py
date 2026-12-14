"""Multi-segment route search ("virtual interlining").

Builds routes ORIGIN -> hub* -> DESTINATION from 1..max_segments separately
booked tickets, enforcing a minimum/maximum self-transfer time between tickets
and a cap on total travel time.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from datetime import date, timedelta

from .config import Settings, settings
from .models import Flight, Route
from .providers.base import FlightProvider, SearchQuery

log = logging.getLogger(__name__)

#: Cheapest departures kept per O-D pair and calendar day, to bound the search.
PER_DAY_LIMIT = 5


def allowed_legs(cfg: Settings) -> list[tuple[str, str]]:
    """Tiered leg matrix: origin -> RU/CIS hubs -> Asian hubs -> destination.

    Going "backwards" (e.g. Asia -> Moscow) never makes a route cheaper, so those
    pairs are not queried at all. This keeps API usage at ~150 pairs, not ~270.
    """
    origin, dest = cfg.origin, cfg.destination
    ru, asia = set(cfg.ru_cis_hubs), set(cfg.asian_hubs)
    legs: list[tuple[str, str]] = []
    for o in [origin, *cfg.hubs]:
        for d in [*cfg.hubs, dest]:
            if o == d:
                continue
            if d == dest or d in asia:
                ok = o == origin or o in ru or o in asia
            elif d in ru:
                ok = o == origin
            else:
                ok = False
            if ok:
                legs.append((o, d))
    return legs


def cheapest_per_day(flights: list[Flight], limit: int = PER_DAY_LIMIT) -> list[Flight]:
    by_day: dict[date, list[Flight]] = defaultdict(list)
    for flight in flights:
        by_day[flight.depart_at.date()].append(flight)
    return [f for day in by_day.values() for f in sorted(day, key=lambda f: f.price)[:limit]]


class GraphSearcher:
    def __init__(self, provider: FlightProvider, cfg: Settings = settings) -> None:
        self.provider = provider
        self.cfg = cfg

    async def _fetch(self, query: SearchQuery, allow_expensive: bool) -> list[Flight]:
        try:
            flights = await self.provider.search_one_way(query, allow_expensive=allow_expensive)
        except Exception as exc:  # noqa: BLE001 — a failed leg must not kill the search
            log.error("Leg %s->%s failed: %s", query.origin, query.destination, exc)
            return []
        return cheapest_per_day(flights)

    async def fetch_legs(
        self, start: date, end: date, allow_expensive: bool
    ) -> dict[str, list[Flight]]:
        """Fetch every allowed leg concurrently; index flights by origin airport."""
        pairs = allowed_legs(self.cfg)
        results = await asyncio.gather(
            *(self._fetch(SearchQuery(o, d, start, end), allow_expensive) for o, d in pairs)
        )
        by_origin: dict[str, list[Flight]] = defaultdict(list)
        for flights in results:
            for flight in flights:
                by_origin[flight.origin].append(flight)
        for flights in by_origin.values():
            flights.sort(key=lambda f: f.depart_at)
        log.info("Fetched %d flights across %d O-D pairs", sum(map(len, results)), len(pairs))
        return by_origin

    async def find_routes(
        self,
        origin: str,
        destination: str,
        depart_date: date,
        flex_days: int = 0,
        allow_expensive: bool = False,
    ) -> list[Route]:
        start = depart_date - timedelta(days=flex_days)
        end = depart_date + timedelta(days=flex_days)
        by_origin = await self.fetch_legs(start, end, allow_expensive)
        routes = self.combine(by_origin, origin, destination, start, end)
        log.info("Found %d routes after dedup", len(routes))
        return routes

    def combine(
        self,
        by_origin: dict[str, list[Flight]],
        origin: str,
        destination: str,
        start: date,
        end: date,
    ) -> list[Route]:
        """Depth-first search over flights; returns the cheapest route per itinerary+date."""
        cfg = self.cfg
        min_gap = timedelta(hours=cfg.min_connect_hours)
        max_gap = timedelta(hours=cfg.max_connect_hours)
        max_total = timedelta(hours=cfg.max_total_hours)
        deadline = time.monotonic() + cfg.search_timeout_seconds
        best: dict[str, Route] = {}
        path: list[Flight] = []

        def dfs(airport: str, visited: set[str]) -> None:
            if time.monotonic() > deadline:
                return
            if airport == destination:
                route = Route(list(path))
                key = f"{route.signature()}@{route.depart_at.date()}"
                if key not in best or route.total_price < best[key].total_price:
                    best[key] = route
                return
            if len(path) >= cfg.max_segments:
                return
            for flight in by_origin.get(airport, ()):
                if flight.destination in visited:
                    continue
                if path:
                    gap = flight.depart_at - path[-1].arrive_at
                    if not min_gap <= gap <= max_gap:
                        continue
                    if flight.arrive_at - path[0].depart_at > max_total:
                        continue
                elif not start <= flight.depart_at.date() <= end:
                    continue
                path.append(flight)
                dfs(flight.destination, visited | {flight.destination})
                path.pop()

        dfs(origin, {origin})
        if time.monotonic() > deadline:
            log.warning("Route search hit the %ss time limit", cfg.search_timeout_seconds)
        return sorted(best.values(), key=lambda r: r.total_price)
