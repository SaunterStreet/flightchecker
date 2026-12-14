"""Currency conversion: live rates with an in-memory cache and offline fallback."""

from __future__ import annotations

import asyncio
import logging
import time

import httpx

from .config import settings
from .models import Route

log = logging.getLogger(__name__)

#: Used when the rates API is unreachable. Units per 1 USD.
FALLBACK_RATES: dict[str, float] = {"USD": 1.0, "EUR": 0.92, "RUB": 92.0}


class CurrencyError(RuntimeError):
    pass


class CurrencyConverter:
    def __init__(self, api_url: str | None = None, ttl_minutes: int | None = None) -> None:
        self.api_url = api_url or settings.currency_api_url
        self.ttl = (ttl_minutes or settings.currency_cache_minutes) * 60
        self._rates: dict[str, float] = {}
        self._fetched_at: float | None = None
        self._lock: asyncio.Lock | None = None  # created lazily inside a running loop

    async def _refresh(self) -> None:
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(self.api_url)
                response.raise_for_status()
                rates = response.json().get("rates") or {}
            if "USD" not in rates or "RUB" not in rates:
                raise CurrencyError(f"incomplete rates payload: {sorted(rates)[:10]}")
            self._rates = {k.upper(): float(v) for k, v in rates.items()}
            log.info("FX rates refreshed: 1 USD = %.2f RUB", self._rates["RUB"])
        except Exception as exc:  # noqa: BLE001 — any failure means "use fallback"
            log.warning("FX API failed (%s); using fallback rates", exc)
            self._rates = dict(FALLBACK_RATES)
        self._fetched_at = time.monotonic()

    async def rates(self) -> dict[str, float]:
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            if self._fetched_at is None or time.monotonic() - self._fetched_at > self.ttl:
                await self._refresh()
            return self._rates

    async def convert(self, amount: float, source: str, target: str) -> float:
        source, target = source.upper(), target.upper()
        if source == target:
            return amount
        rates = await self.rates()
        try:
            return amount / rates[source] * rates[target]
        except KeyError as exc:
            raise CurrencyError(f"no rate for {source}->{target}") from exc

    async def route_total(self, route: Route, target: str) -> float:
        """Total route price in `target`; segments may be priced in different currencies."""
        return sum([await self.convert(s.price, s.currency, target) for s in route.segments])


converter = CurrencyConverter()
