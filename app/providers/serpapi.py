"""SerpApi Google Flights provider (open registration; free tier 250 searches/month,
paid plans scale the quota).

Docs: https://serpapi.com/google-flights-api
Marked `expensive=True`: by default it joins only manual /check runs; set
SERPAPI_EVERY_CYCLE=1 to include it in every monitoring cycle (recommended
with a paid plan — see SERPAPI_CACHE_MINUTES and SERPAPI_DAILY_LIMIT to keep
the monthly quota under control).
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, datetime

import httpx

from ..config import settings
from ..models import Flight, utc
from .base import FlightProvider, SearchQuery

log = logging.getLogger(__name__)

URL = "https://serpapi.com/search.json"


class SerpApiProvider(FlightProvider):
    name = "serpapi"
    expensive = True

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(timeout=60)
        self._sem: asyncio.Semaphore | None = None  # lazily: needs a running loop
        self._budget_day: date | None = None
        self._budget_used = 0
        # per-(O-D pair, day) fare cache with TTL — Google prices don't move
        # every 5 minutes, and re-querying on each cycle would burn the quota
        self._cache: dict[tuple[str, str, str], tuple[float, list[Flight]]] = {}

    def _take_budget(self) -> bool:
        today = date.today()
        if self._budget_day != today:
            self._budget_day, self._budget_used = today, 0
        if self._budget_used >= settings.serpapi_daily_limit:
            return False
        self._budget_used += 1
        return True

    async def search_one_way(self, q: SearchQuery, *, allow_expensive: bool = True) -> list[Flight]:
        if not settings.serpapi_key:
            return []
        if self.expensive and not allow_expensive and not settings.serpapi_every_cycle:
            return []
        # first/last legs only: mid-route hub->hub pairs are covered by the
        # cheap providers, and burning quota on all ~150 pairs is pointless
        if (
            settings.serpapi_first_last_legs_only
            and q.origin != settings.origin
            and q.destination != settings.destination
        ):
            return []

        # exact target date only (one call); flex days are covered by cheap providers
        day = q.depart_from
        key = (q.origin, q.destination, day.isoformat())
        hit = self._cache.get(key)
        now = time.monotonic()
        if hit and now - hit[0] < settings.serpapi_cache_minutes * 60:
            return hit[1]
        if not self._take_budget():
            log.info("SerpApi daily budget exhausted (%d calls)", settings.serpapi_daily_limit)
            # serve the last known answer instead of dropping the legs entirely
            return hit[1] if hit else []

        params = {
            "api_key": settings.serpapi_key,
            "engine": "google_flights",
            "departure_id": q.origin,
            "arrival_id": q.destination,
            "outbound_date": day.isoformat(),
            "type": "2",  # one-way
            "travelers": "1",
            "currency": "USD",
            "hl": "en",
            "gl": "us",
        }
        if self._sem is None:
            self._sem = asyncio.Semaphore(4)
        async with self._sem:
            try:
                r = await self._client.get(URL, params=params)
                r.raise_for_status()
                data = r.json()
            except Exception as exc:  # noqa: BLE001
                log.warning("SerpApi %s->%s failed: %s", q.origin, q.destination, exc)
                return hit[1] if hit else []

        itineraries = (data.get("best_flights") or []) + (data.get("other_flights") or [])
        # Google mixes tariff classes into "best" results — sort by price and
        # keep only the cheapest few so business fares never reach the graph
        itineraries.sort(key=lambda it: it.get("price") or 10**9)
        out: list[Flight] = []
        for it in itineraries[:5]:
            flights = it.get("flights") or []
            if not flights:
                continue
            try:
                first, last = flights[0], flights[-1]
                depart = utc(
                    datetime.fromisoformat(
                        first["departure_airport"]["time"].replace("Z", "+00:00")
                    )
                )
                arrive = utc(
                    datetime.fromisoformat(last["arrival_airport"]["time"].replace("Z", "+00:00"))
                )
                price = float(it.get("price") or 0)
                if price <= 0:
                    continue
                search_url = (
                    f"https://www.google.com/travel/flights?q=Flights%20from%20"
                    f"{q.origin}%20to%20{q.destination}%20on%20{day.isoformat()}"
                )
                out.append(
                    Flight(
                        origin=first["departure_airport"]["id"],
                        destination=last["arrival_airport"]["id"],
                        depart_at=depart,
                        arrive_at=arrive,
                        price=price,
                        currency="USD",
                        airline=first.get("airline", "—"),
                        flight_no=str(first.get("flight_number", "")),
                        url=it.get("url") or search_url,
                    )
                )
            except (KeyError, ValueError, TypeError) as exc:
                log.debug("SerpApi itinerary parse error: %s", exc)
        self._cache[key] = (now, out)
        return out

    async def close(self) -> None:
        await self._client.aclose()
