"""Travelpayouts / Aviasales Data API provider (open registration, free).

Docs: https://support.travelpayouts.com/hc/en-us/articles/203956163-Aviasales-Data-API
Endpoint: GET /aviasales/v3/prices_for_dates — cheapest cached fares found by
Aviasales users over the last 48h. Ideal for the RU/CIS market (KUF, SVO, DME…).

One call per O-D pair covers a whole month (departure_at=YYYY-MM), so the
periodic 5-min loop stays well inside the documented rate limits.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta

import httpx

from ..config import settings
from ..models import Flight, utc
from .base import FlightProvider, SearchQuery

log = logging.getLogger(__name__)

URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"


class TravelpayoutsProvider(FlightProvider):
    name = "travelpayouts"

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(timeout=30)
        self._sem: asyncio.Semaphore | None = None  # lazily: needs a running loop
        # month-level fare cache: the API itself serves 48h-cached prices,
        # so re-querying the same pair every 5-min cycle is waste + rate-limit risk
        self._cache: dict[tuple[str, str, int, int], tuple[float, list[Flight]]] = {}

    def _cache_ttl(self) -> float:
        return settings.travelpayouts_cache_minutes * 60

    async def search_one_way(self, q: SearchQuery, *, allow_expensive: bool = True) -> list[Flight]:
        if not settings.travelpayouts_token:
            return []
        # month granularity: one request covers the whole departure window
        months = sorted(
            {
                (q.depart_from.year, q.depart_from.month),
                (q.depart_to.year, q.depart_to.month),
            }
        )
        out: list[Flight] = []
        now = time.monotonic()
        for year, month in months:
            key = (q.origin, q.destination, year, month)
            hit = self._cache.get(key)
            if hit and now - hit[0] < self._cache_ttl():
                out.extend(hit[1])
                continue
            fetched = await self._fetch_month(q, year, month)
            if fetched or hit is None:
                self._cache[key] = (now, fetched)
            else:
                # refresh failed (e.g. 429) — serve the stale copy instead of nothing
                out.extend(hit[1])
                continue
            out.extend(fetched)
        return out

    async def _fetch_month(self, q: SearchQuery, year: int, month: int) -> list[Flight]:
        if self._sem is None:
            self._sem = asyncio.Semaphore(10)  # stay polite with rate limits
        params = {
            "origin": q.origin,
            "destination": q.destination,
            "departure_at": f"{year:04d}-{month:02d}",
            "one_way": "true",
            "direct": "false",
            "currency": "rub",
            "market": "ru",
            "locale": "ru",
            "sorting": "price",
            "unique": "false",  # up to 30 cheapest offers, not just one per date
            "limit": 30,
            "page": 1,
            "token": settings.travelpayouts_token,
        }
        async with self._sem:
            try:
                r = await self._client.get(URL, params=params)
                r.raise_for_status()
                items = r.json().get("data", [])
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "Travelpayouts %s->%s %04d-%02d failed: %s",
                    q.origin,
                    q.destination,
                    year,
                    month,
                    exc,
                )
                return []

        out: list[Flight] = []
        for it in items:
            try:
                depart = utc(datetime.fromisoformat(it["departure_at"]))
                if not (q.depart_from <= depart.date() <= q.depart_to):
                    continue
                # API returns durations in minutes; no explicit arrival timestamp
                duration_min = it.get("duration_to") or it.get("duration") or 120
                link = it.get("link", "")
                out.append(
                    Flight(
                        origin=it.get("origin", q.origin),
                        destination=it.get("destination", q.destination),
                        depart_at=depart,
                        arrive_at=depart + timedelta(minutes=int(duration_min)),
                        price=float(it["price"]),
                        currency="RUB",
                        airline=it.get("airline", "—"),
                        flight_no=str(it.get("flight_number", "")),
                        url=f"https://www.aviasales.ru{link}" if link else "",
                    )
                )
            except (KeyError, ValueError, TypeError) as exc:
                log.debug("Travelpayouts item parse error: %s (%s)", exc, it)
        return out

    async def close(self) -> None:
        await self._client.aclose()
