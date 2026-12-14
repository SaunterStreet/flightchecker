"""Render routes as Telegram HTML messages (price shown in RUB and USD)."""

from __future__ import annotations

from html import escape

from .currency import CurrencyConverter, converter
from .models import Route

CITY_NAMES = {
    "KUF": "Samara",
    "SVO": "Moscow (SVO)",
    "DME": "Moscow (DME)",
    "VKO": "Moscow (VKO)",
    "TAS": "Tashkent",
    "DXB": "Dubai",
    "DWC": "Dubai (DWC)",
    "TFU": "Chengdu (TFU)",
    "CTU": "Chengdu (CTU)",
    "CAN": "Guangzhou",
    "PKX": "Beijing (PKX)",
    "PEK": "Beijing (PEK)",
    "BKK": "Bangkok (BKK)",
    "DMK": "Bangkok (DMK)",
    "SGN": "Ho Chi Minh City",
    "HAN": "Hanoi",
    "DAD": "Da Nang",
}


def city(iata: str) -> str:
    return CITY_NAMES.get(iata, iata)


def route_line(route: Route) -> str:
    return " ➔ ".join(city(code) for code in route.hops())


async def format_route(
    route: Route,
    rank: int | None = None,
    fx: CurrencyConverter = converter,
) -> str:
    rub = await fx.route_total(route, "RUB")
    usd = await fx.route_total(route, "USD")
    layovers = ", ".join(f"{hours:.0f}h in {code}" for code, hours in route.layovers) or "none"
    title = "🚨 <b>Cheap route found</b>" if rank is None else f"<b>#{rank}</b>"

    lines = [
        title,
        f"✈️ {escape(route_line(route))}",
        f"💰 <b>~{rub:,.0f} RUB</b> (${usd:,.0f})",
        f"⏳ {route.total_hours:.0f}h total · layovers: {layovers}",
        f"📅 Departs {route.depart_at:%Y-%m-%d %H:%M} UTC",
    ]
    for i, seg in enumerate(route.segments, 1):
        leg = f"{seg.origin} ➔ {seg.destination}"
        if seg.url:
            leg = f'<a href="{escape(seg.url, quote=True)}">{leg}</a>'
        lines.append(
            f"{i}. {leg} · {escape(seg.airline)} · {seg.price:,.0f} {escape(seg.currency)}"
        )
    return "\n".join(lines)


async def format_routes(routes: list[Route], fx: CurrencyConverter = converter) -> str:
    return "\n\n".join([await format_route(r, rank=i, fx=fx) for i, r in enumerate(routes, 1)])
