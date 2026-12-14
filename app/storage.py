"""SQLite persistence (aiosqlite): price history, settings overrides, subscribers."""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

import aiosqlite

from .config import settings

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    checked_at TEXT NOT NULL,
    route_signature TEXT NOT NULL,
    hops TEXT NOT NULL,
    price_rub REAL,
    price_usd REAL,
    depart_date TEXT
);
CREATE INDEX IF NOT EXISTS idx_history_route ON price_history(route_signature);

CREATE TABLE IF NOT EXISTS kv_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subscribers (
    chat_id INTEGER PRIMARY KEY,
    username TEXT,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Storage:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or settings.database_path
        self._db: aiosqlite.Connection | None = None

    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("Storage.init() was not called")
        return self._db

    async def init(self) -> None:
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        try:
            self._db = await aiosqlite.connect(self.path)
        except Exception as exc:
            raise RuntimeError(
                f"Cannot open database at {self.path}: {exc!r}. "
                "With a Linux bind mount, run: sudo chown -R $(id -u):$(id -g) ./data"
            ) from exc
        self.db.row_factory = aiosqlite.Row
        await self.db.executescript(SCHEMA)
        await self.db.commit()
        log.info("SQLite ready at %s", self.path)

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    # ---- price history ----
    async def save_price(
        self, signature: str, hops: str, price_rub: float, price_usd: float, depart_date: str
    ) -> None:
        await self.db.execute(
            "INSERT INTO price_history"
            " (checked_at, route_signature, hops, price_rub, price_usd, depart_date)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (_now(), signature, hops, price_rub, price_usd, depart_date),
        )
        await self.db.commit()

    async def lowest_price(self, signature: str | None = None) -> tuple[float, float] | None:
        """Historical low as (RUB, USD), globally or for one route."""
        query = "SELECT MIN(price_rub) AS rub, MIN(price_usd) AS usd FROM price_history"
        params: tuple[str, ...] = ()
        if signature:
            query += " WHERE route_signature = ?"
            params = (signature,)
        async with self.db.execute(query, params) as cur:
            row = await cur.fetchone()
        if row is None or row["rub"] is None:
            return None
        return float(row["rub"]), float(row["usd"] or 0.0)

    async def history_stats(self) -> str:
        async with self.db.execute(
            "SELECT COUNT(*) AS n, MIN(checked_at) AS first, MIN(price_rub) AS low"
            " FROM price_history"
        ) as cur:
            row = await cur.fetchone()
        if row is None or row["n"] == 0:
            return "No price history yet."
        return (
            f"{row['n']} prices recorded since {row['first'][:16].replace('T', ' ')}, "
            f"all-time low {row['low']:,.0f} RUB"
        )

    # ---- runtime settings overrides ----
    async def set_setting(self, key: str, value: str) -> None:
        await self.db.execute(
            "INSERT INTO kv_settings (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self.db.commit()

    async def overrides(self) -> dict[str, str]:
        async with self.db.execute("SELECT key, value FROM kv_settings") as cur:
            return {row["key"]: row["value"] for row in await cur.fetchall()}

    # ---- subscribers ----
    async def add_subscriber(self, chat_id: int, username: str | None) -> None:
        await self.db.execute(
            "INSERT OR IGNORE INTO subscribers (chat_id, username, created_at) VALUES (?, ?, ?)",
            (chat_id, username, _now()),
        )
        await self.db.commit()

    async def remove_subscriber(self, chat_id: int) -> None:
        await self.db.execute("DELETE FROM subscribers WHERE chat_id = ?", (chat_id,))
        await self.db.commit()

    async def subscribers(self) -> list[int]:
        async with self.db.execute("SELECT chat_id FROM subscribers") as cur:
            return [row["chat_id"] for row in await cur.fetchall()]
