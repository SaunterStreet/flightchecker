"""Entry point: wire providers, storage, monitor, scheduler and the Telegram bot."""

from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from .bot import TelegramBot
from .config import EDITABLE, Settings, apply_override, settings
from .health import start_health_server
from .monitor import Monitor
from .providers import (
    DemoProvider,
    FlightProvider,
    MultiProvider,
    SerpApiProvider,
    TravelpayoutsProvider,
)
from .storage import Storage

log = logging.getLogger("flightchecker")


def build_provider(cfg: Settings = settings) -> FlightProvider:
    """Aggregate every provider that has credentials; fall back to demo data."""
    providers: list[FlightProvider] = []
    if cfg.travelpayouts_token:
        providers.append(TravelpayoutsProvider())
    if cfg.serpapi_key:
        providers.append(SerpApiProvider())
    if not providers and cfg.use_demo_provider:
        log.warning("No API keys set: using the DEMO provider (synthetic prices)")
        providers.append(DemoProvider())
    if not providers:
        raise SystemExit(
            "No flight provider configured: set TRAVELPAYOUTS_TOKEN and/or SERPAPI_KEY, "
            "or USE_DEMO_PROVIDER=1"
        )
    log.info("Providers: %s", ", ".join(p.name for p in providers))
    return MultiProvider(providers)


async def restore_overrides(storage: Storage, cfg: Settings) -> None:
    """Re-apply settings changed via /settings before the last restart."""
    for key, raw in (await storage.overrides()).items():
        if key not in EDITABLE:
            continue
        try:
            apply_override(cfg, key, raw)
        except ValueError:
            log.warning("Ignoring invalid stored override %s=%r", key, raw)


async def main() -> None:
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    if not settings.telegram_bot_token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set (get one from @BotFather)")

    start_health_server(settings.health_port)
    storage = Storage()
    await storage.init()
    await restore_overrides(storage, settings)

    provider = build_provider()
    monitor = Monitor(provider, storage)
    bot = TelegramBot(monitor, storage)
    monitor.notifier = bot.notify

    async def cycle() -> None:
        await monitor.broadcast(await monitor.run_check())

    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        cycle,
        "interval",
        minutes=settings.check_interval_minutes,
        id="price_check",
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    log.info("Checking every %d min", settings.check_interval_minutes)
    first_run = asyncio.create_task(cycle())

    try:
        await bot.start()  # aiogram handles SIGINT/SIGTERM and returns on shutdown
    finally:
        first_run.cancel()
        scheduler.shutdown(wait=False)
        await provider.close()
        await bot.bot.session.close()
        await storage.close()


if __name__ == "__main__":
    asyncio.run(main())
