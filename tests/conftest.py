from datetime import UTC, datetime, timedelta

import pytest

from app.config import Settings
from app.currency import CurrencyConverter
from app.models import Flight


def flight(
    origin: str, dest: str, depart: str, hours: float, price: float, currency: str = "RUB"
) -> Flight:
    start = datetime.fromisoformat(depart).replace(tzinfo=UTC)
    return Flight(origin, dest, start, start + timedelta(hours=hours), price, currency, "Test Air")


class FixedRates(CurrencyConverter):
    """Converter with static rates: no network in tests."""

    def __init__(self) -> None:
        super().__init__(api_url="http://unused", ttl_minutes=60)

    async def rates(self) -> dict[str, float]:
        return {"USD": 1.0, "RUB": 100.0, "EUR": 0.9}


@pytest.fixture
def cfg() -> Settings:
    return Settings(
        origin="KUF",
        destination="DAD",
        depart_date="2027-03-10",
        ru_cis_hubs=["SVO"],
        asian_hubs=["SGN"],
        min_connect_hours=3,
        max_connect_hours=20,
        max_total_hours=60,
    )


@pytest.fixture
def fx() -> FixedRates:
    return FixedRates()
