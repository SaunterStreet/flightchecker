"""Application configuration loaded from the environment (and an optional .env)."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from dotenv import load_dotenv

_TRUE = {"1", "true", "yes", "on"}


def _bool(value: str) -> bool:
    return value.strip().lower() in _TRUE


def _csv(value: str) -> list[str]:
    return [item.strip().upper() for item in value.split(",") if item.strip()]


def _ids(value: str) -> list[int]:
    return [int(item) for item in value.replace(" ", "").split(",") if item]


@dataclass
class Settings:
    # --- secrets ---
    telegram_bot_token: str = ""
    travelpayouts_token: str = ""
    serpapi_key: str = ""
    #: Telegram user ids allowed to change settings. Empty = anyone (dev only).
    admin_ids: list[int] = field(default_factory=list)

    # --- route ---
    origin: str = "KUF"
    destination: str = "DAD"
    #: YYYY-MM-DD; empty means "30 days from today".
    depart_date: str = ""

    # --- search graph ---
    max_segments: int = 4
    min_connect_hours: float = 5.0
    max_connect_hours: float = 20.0
    max_total_hours: float = 60.0
    search_date_flex_days: int = 2
    search_timeout_seconds: float = 60.0
    ru_cis_hubs: list[str] = field(
        default_factory=lambda: ["SVO", "DME", "VKO", "TAS", "DXB", "DWC"]
    )
    asian_hubs: list[str] = field(
        default_factory=lambda: ["TFU", "CTU", "CAN", "PKX", "PEK", "BKK", "DMK", "SGN", "HAN"]
    )

    # --- monitoring ---
    check_interval_minutes: int = 5
    price_drop_alert_pct: float = 3.0
    max_results: int = 3

    # --- currency ---
    currency_api_url: str = "https://open.er-api.com/v6/latest/USD"
    currency_cache_minutes: int = 60

    # --- provider budgets ---
    serpapi_daily_limit: int = 160
    serpapi_every_cycle: bool = False
    serpapi_cache_minutes: int = 360
    serpapi_first_last_legs_only: bool = True
    travelpayouts_cache_minutes: int = 30
    use_demo_provider: bool = True

    # --- infra ---
    database_path: str = "/data/flightchecker.db"
    health_port: int = 8080
    log_level: str = "INFO"

    @property
    def hubs(self) -> list[str]:
        return [*self.ru_cis_hubs, *self.asian_hubs]

    @property
    def depart(self) -> date:
        if not self.depart_date:
            return date.today() + timedelta(days=30)
        return date.fromisoformat(self.depart_date)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Build settings from environment variables (UPPER_CASE field names)."""
        if env is None:
            load_dotenv()
            env = os.environ
        parsers: dict[str, Callable[[str], Any]] = {
            "admin_ids": _ids,
            "ru_cis_hubs": _csv,
            "asian_hubs": _csv,
        }
        defaults = cls()
        values: dict[str, Any] = {}
        for name in cls.__dataclass_fields__:
            raw = env.get(name.upper())
            if raw is None or raw == "":
                continue
            current = getattr(defaults, name)
            if name in parsers:
                parse = parsers[name]
            elif isinstance(current, bool):
                parse = _bool
            elif isinstance(current, (int, float)):
                parse = type(current)
            else:
                parse = str.strip
            try:
                values[name] = parse(raw)
            except ValueError as exc:
                raise ValueError(f"Invalid value for {name.upper()}: {raw!r}") from exc
        settings = cls(**values)
        settings.origin = settings.origin.upper()
        settings.destination = settings.destination.upper()
        settings.validate()
        return settings

    def validate(self) -> None:
        self.depart  # noqa: B018 — raises ValueError on a bad date
        if not 1 <= self.max_segments <= 4:
            raise ValueError("MAX_SEGMENTS must be between 1 and 4")
        if self.min_connect_hours > self.max_connect_hours:
            raise ValueError("MIN_CONNECT_HOURS must not exceed MAX_CONNECT_HOURS")
        if self.origin == self.destination:
            raise ValueError("ORIGIN and DESTINATION must differ")


#: Settings a Telegram admin can change at runtime: key -> (field, parser).
EDITABLE: dict[str, tuple[str, Callable[[str], Any]]] = {
    "date": ("depart_date", lambda v: date.fromisoformat(v).isoformat()),
    "flex": ("search_date_flex_days", lambda v: max(0, min(7, int(v)))),
    "segments": ("max_segments", lambda v: max(1, min(4, int(v)))),
    "min_layover": ("min_connect_hours", float),
    "max_layover": ("max_connect_hours", float),
    "drop": ("price_drop_alert_pct", float),
}


def apply_override(target: Settings, key: str, raw: str) -> Any:
    """Parse and apply one runtime override. Raises KeyError/ValueError."""
    field_name, parse = EDITABLE[key]
    value = parse(raw)
    previous = getattr(target, field_name)
    setattr(target, field_name, value)
    try:
        target.validate()
    except ValueError:
        setattr(target, field_name, previous)
        raise
    return value


settings = Settings.from_env()
