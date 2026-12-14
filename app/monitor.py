"""Monitoring engine: run a search cycle, record prices, decide which routes to alert on."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from .config import Settings, settings
from .currency import CurrencyConverter, converter
from .formatter import format_route
from .graph import GraphSearcher
from .models import Route
from .providers.base import FlightProvider
from .storage import Storage

log = logging.getLogger(__name__)

Notifier = Callable[[int, str], Awaitable[None]]


class AlertReason(StrEnum):
    FIRST_SEEN = "first price recorded"
    NEW_LOWEST = "new lowest price"
    PRICE_DROP = "price drop"


@dataclass(frozen=True)
class Alert:
    route: Route
    price_rub: float
    price_usd: float
    reason: AlertReason
    drop_pct: float = 0.0

    @property
    def headline(self) -> str:
        if self.reason is AlertReason.PRICE_DROP:
            return f"PRICE DROP −{self.drop_pct:.1f}%"
        return self.reason.value.upper()


def decide(
    rub: float,
    historical_low: float | None,
    drop_threshold_pct: float,
) -> tuple[AlertReason, float] | None:
    """Pure alert rule: alert on the first price, any new low, flag big drops."""
    if historical_low is None:
        return AlertReason.FIRST_SEEN, 0.0
    if rub >= historical_low:
        return None
    drop = (historical_low - rub) / historical_low * 100
    if drop >= drop_threshold_pct:
        return AlertReason.PRICE_DROP, drop
    return AlertReason.NEW_LOWEST, drop


class Monitor:
    def __init__(
        self,
        provider: FlightProvider,
        storage: Storage,
        notifier: Notifier | None = None,
        cfg: Settings = settings,
        fx: CurrencyConverter = converter,
    ) -> None:
        self.cfg = cfg
        self.fx = fx
        self.searcher = GraphSearcher(provider, cfg)
        self.storage = storage
        self.notifier = notifier
        self._lock = asyncio.Lock()
        self.last_routes: list[Route] = []
        self.last_run: datetime | None = None

    async def search(self, manual: bool = False) -> list[Route]:
        """Search routes; quota-limited providers only join manual searches."""
        return await self.searcher.find_routes(
            self.cfg.origin,
            self.cfg.destination,
            self.cfg.depart,
            flex_days=self.cfg.search_date_flex_days,
            allow_expensive=manual,
        )

    async def run_check(self, manual: bool = False) -> list[Alert]:
        """One monitoring cycle. Returns the alerts that should be broadcast."""
        if self._lock.locked():
            log.info("Check already in progress, skipping")
            return []
        async with self._lock:
            try:
                return await self._run(manual)
            except Exception:
                log.exception("Monitoring cycle failed")
                return []

    async def _run(self, manual: bool) -> list[Alert]:
        routes = await self.search(manual)
        self.last_routes = routes
        self.last_run = datetime.now(UTC)
        if not routes:
            log.warning("No routes found this cycle")
            return []

        low = await self.storage.lowest_price()
        historical = low[0] if low else None
        alerts: list[Alert] = []
        for route in routes[: self.cfg.max_results]:
            rub = await self.fx.route_total(route, "RUB")
            usd = await self.fx.route_total(route, "USD")
            await self.storage.save_price(
                route.signature(),
                " ➔ ".join(route.hops()),
                rub,
                usd,
                route.depart_at.date().isoformat(),
            )
            verdict = decide(rub, historical, self.cfg.price_drop_alert_pct)
            if verdict:
                reason, drop = verdict
                alerts.append(Alert(route, rub, usd, reason, drop))
                historical = rub if historical is None else min(historical, rub)
        return alerts

    async def broadcast(self, alerts: list[Alert]) -> None:
        if not alerts or self.notifier is None:
            return
        chats = await self.storage.subscribers()
        for alert in alerts:
            text = f"<b>{alert.headline}</b>\n\n" + await format_route(alert.route, fx=self.fx)
            for chat_id in chats:
                try:
                    await self.notifier(chat_id, text)
                except Exception:
                    log.exception("Notify chat %s failed", chat_id)
