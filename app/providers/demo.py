"""Demo provider: deterministic pseudo-random prices so the bot works end-to-end
without any API keys. Disable with USE_DEMO_PROVIDER=0."""

from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime, timedelta

from ..models import Flight, utc
from .base import FlightProvider, SearchQuery

log = logging.getLogger(__name__)

# Known direct legs from the hub topology (KUF/MOW/TAS/DXB <-> Asia hubs etc.)
DEMO_LEGS = {
    ("KUF", "SVO"),
    ("KUF", "DME"),
    ("KUF", "VKO"),
    ("KUF", "TAS"),
    ("KUF", "DXB"),
    ("SVO", "TFU"),
    ("SVO", "CTU"),
    ("SVO", "CAN"),
    ("SVO", "PEK"),
    ("SVO", "PKX"),
    ("SVO", "BKK"),
    ("SVO", "SGN"),
    ("SVO", "HAN"),
    ("SVO", "DXB"),
    ("DME", "TFU"),
    ("DME", "CAN"),
    ("DME", "BKK"),
    ("TAS", "BKK"),
    ("TAS", "SGN"),
    ("DXB", "BKK"),
    ("DXB", "SGN"),
    ("DWC", "BKK"),
    ("TFU", "SGN"),
    ("TFU", "DAD"),
    ("CTU", "SGN"),
    ("CAN", "SGN"),
    ("CAN", "DAD"),
    ("PEK", "SGN"),
    ("PKX", "SGN"),
    ("BKK", "DAD"),
    ("DMK", "DAD"),
    ("SGN", "DAD"),
    ("HAN", "DAD"),
    ("KUF", "DAD"),
}

AIRLINES = {
    ("KUF", "SVO"): "Pobeda",
    ("KUF", "DME"): "S7",
    ("KUF", "VKO"): "Red Wings",
    ("SVO", "TFU"): "Sichuan Airlines",
    ("SVO", "CTU"): "Air China",
    ("SVO", "CAN"): "China Southern",
    ("SVO", "BKK"): "Aeroflot",
    ("TFU", "SGN"): "VietJet Air",
    ("CAN", "SGN"): "China Southern",
    ("BKK", "DAD"): "Thai AirAsia",
    ("SGN", "DAD"): "VietJet Air",
    ("KUF", "TAS"): "Uzbekistan Airways",
    ("TAS", "BKK"): "Uzbekistan Airways",
    ("KUF", "DXB"): "flydubai",
    ("DXB", "BKK"): "Emirates",
    ("KUF", "DAD"): "—",
}
DEMO_PRICE_RUB = {
    ("KUF", "SVO"): 3500,
    ("KUF", "DME"): 4800,
    ("KUF", "VKO"): 4200,
    ("KUF", "TAS"): 12000,
    ("KUF", "DXB"): 18000,
    ("KUF", "DAD"): 95000,
    ("SVO", "TFU"): 16000,
    ("SVO", "CTU"): 19000,
    ("SVO", "CAN"): 21000,
    ("SVO", "PEK"): 18000,
    ("SVO", "PKX"): 17500,
    ("SVO", "BKK"): 28000,
    ("SVO", "SGN"): 32000,
    ("SVO", "HAN"): 30000,
    ("SVO", "DXB"): 20000,
    ("DME", "TFU"): 17000,
    ("DME", "CAN"): 22000,
    ("DME", "BKK"): 27000,
    ("TAS", "BKK"): 15000,
    ("TAS", "SGN"): 19000,
    ("DXB", "BKK"): 14000,
    ("DXB", "SGN"): 17000,
    ("DWC", "BKK"): 13000,
    ("TFU", "SGN"): 9000,
    ("TFU", "DAD"): 12000,
    ("CTU", "SGN"): 9500,
    ("CAN", "SGN"): 10000,
    ("CAN", "DAD"): 11000,
    ("PEK", "SGN"): 10500,
    ("PKX", "SGN"): 9800,
    ("BKK", "DAD"): 6000,
    ("DMK", "DAD"): 5500,
    ("SGN", "DAD"): 2500,
    ("HAN", "DAD"): 3000,
}
LEG_HOURS = {
    ("KUF", "SVO"): 1.8,
    ("KUF", "DME"): 1.9,
    ("KUF", "VKO"): 1.8,
    ("KUF", "TAS"): 3.5,
    ("KUF", "DXB"): 5.0,
    ("KUF", "DAD"): 16.0,
    ("SVO", "TFU"): 8.0,
    ("SVO", "CTU"): 8.5,
}


def _seeded_price(origin: str, dest: str, day: date) -> float:
    key = f"{origin}{dest}{day}".encode()
    h = int(hashlib.md5(key, usedforsecurity=False).hexdigest(), 16)
    base = DEMO_PRICE_RUB.get((origin, dest), 15000)
    variance = 0.75 + (h % 100) / 100.0 * 0.6  # +/-25-35%
    return round(base * variance / 10) * 10


class DemoProvider(FlightProvider):
    name = "demo"

    async def search_one_way(self, q: SearchQuery, *, allow_expensive: bool = True) -> list[Flight]:
        leg = (q.origin, q.destination)
        if leg not in DEMO_LEGS and (q.destination, q.origin) not in DEMO_LEGS:
            return []
        leg = leg if leg in DEMO_LEGS else (q.destination, q.origin)
        default_hours = 3.0
        hours = LEG_HOURS.get(leg, default_hours)

        flights: list[Flight] = []
        day = q.depart_from
        while day <= q.depart_to:
            for hour in (7, 13, 19):
                depart = utc(datetime(day.year, day.month, day.day, hour, 0))
                arrive = depart + timedelta(hours=hours + (hour % 3))
                price = _seeded_price(leg[0], leg[1], day) + hour * 50
                flights.append(
                    Flight(
                        origin=leg[0],
                        destination=leg[1],
                        depart_at=depart,
                        arrive_at=arrive,
                        price=price,
                        currency="RUB",
                        airline=AIRLINES.get(leg, "Regional Carrier"),
                        url=f"https://www.aviasales.ru/search/{leg[0]}{day.strftime('%d%m')}{leg[1]}1",
                    )
                )
            day += timedelta(days=1)
        return flights
