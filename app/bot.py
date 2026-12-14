"""Telegram interface (aiogram v3): /start, /check, /status, /settings, /stop."""

from __future__ import annotations

import logging
from html import escape

from aiogram import Bot, Dispatcher, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command

from .config import EDITABLE, Settings, apply_override, settings
from .formatter import format_routes
from .monitor import Monitor
from .storage import Storage

log = logging.getLogger(__name__)


class TelegramBot:
    def __init__(self, monitor: Monitor, storage: Storage, cfg: Settings = settings) -> None:
        self.cfg = cfg
        self.bot = Bot(
            token=cfg.telegram_bot_token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
        )
        self.dp = Dispatcher()
        self.monitor = monitor
        self.storage = storage
        self.dp.message(Command("start"))(self.cmd_start)
        self.dp.message(Command("stop"))(self.cmd_stop)
        self.dp.message(Command("check"))(self.cmd_check)
        self.dp.message(Command("status"))(self.cmd_status)
        self.dp.message(Command("settings"))(self.cmd_settings)

    def is_admin(self, message: types.Message) -> bool:
        if not self.cfg.admin_ids:
            return True
        return message.from_user is not None and message.from_user.id in self.cfg.admin_ids

    def welcome(self) -> str:
        c = self.cfg
        return (
            "👋 <b>FlightChecker</b>\n\n"
            f"Watching routes {c.origin} ➔ {c.destination} around {c.depart}, "
            f"up to {c.max_segments} separate tickets.\n\n"
            "/check — search now and show the cheapest routes\n"
            "/status — monitoring status and price history\n"
            "/settings — view or change the search\n"
            "/stop — unsubscribe from alerts\n\n"
            f"You'll get an alert on every new lowest price (drops over "
            f"{c.price_drop_alert_pct:g}% are flagged)."
        )

    async def cmd_start(self, message: types.Message) -> None:
        username = message.from_user.username if message.from_user else None
        await self.storage.add_subscriber(message.chat.id, username)
        await message.answer(self.welcome())

    async def cmd_stop(self, message: types.Message) -> None:
        await self.storage.remove_subscriber(message.chat.id)
        await message.answer("🔕 Unsubscribed. Send /start to subscribe again.")

    async def cmd_check(self, message: types.Message) -> None:
        wait = await message.answer("🔎 Searching multi-leg routes… (up to a minute)")
        routes = (await self.monitor.search(manual=True))[: self.cfg.max_results]
        if not routes:
            await wait.edit_text("😕 No valid routes found. Try widening /settings.")
            return
        text = await format_routes(routes, fx=self.monitor.fx)
        await wait.edit_text(f"📊 <b>Top {len(routes)} cheapest routes</b>\n\n{text}")

    async def cmd_status(self, message: types.Message) -> None:
        c = self.cfg
        stats = await self.storage.history_stats()
        last = self.monitor.last_run
        last_text = f"{last:%Y-%m-%d %H:%M} UTC" if last else "not yet"
        await message.answer(
            f"🟢 {c.origin} ➔ {c.destination}, departing {c.depart} "
            f"(±{c.search_date_flex_days} days)\n"
            f"⏱ Every {c.check_interval_minutes} min · up to {c.max_segments} tickets · "
            f"layover {c.min_connect_hours:g}–{c.max_connect_hours:g}h\n"
            f"🗂 {escape(stats)}\n"
            f"🕒 Last run: {last_text}"
        )

    def settings_help(self) -> str:
        c = self.cfg
        return (
            "<b>Settings</b> — change with <code>/settings key value</code>\n"
            f"• <code>date</code> {c.depart} (YYYY-MM-DD)\n"
            f"• <code>flex</code> {c.search_date_flex_days} (days, 0–7)\n"
            f"• <code>segments</code> {c.max_segments} (1–4)\n"
            f"• <code>min_layover</code> {c.min_connect_hours:g}h\n"
            f"• <code>max_layover</code> {c.max_connect_hours:g}h\n"
            f"• <code>drop</code> {c.price_drop_alert_pct:g}%"
        )

    async def cmd_settings(self, message: types.Message) -> None:
        parts = (message.text or "").split()
        if len(parts) < 3:
            await message.answer(self.settings_help())
            return
        if not self.is_admin(message):
            await message.answer("⛔ Only the bot owner can change settings.")
            return
        key, raw = parts[1].lower(), parts[2]
        if key not in EDITABLE:
            await message.answer(
                f"Unknown key <code>{escape(key)}</code>.\n\n{self.settings_help()}"
            )
            return
        try:
            value = apply_override(self.cfg, key, raw)
        except ValueError as exc:
            await message.answer(f"❌ {escape(str(exc) or 'Invalid value')}")
            return
        await self.storage.set_setting(key, raw)
        await message.answer(f"✅ {key} = {escape(str(value))}\n\n{self.settings_help()}")

    async def notify(self, chat_id: int, text: str) -> None:
        await self.bot.send_message(chat_id, text)

    async def start(self) -> None:
        await self.dp.start_polling(self.bot)
