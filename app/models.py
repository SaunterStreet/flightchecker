"""Domain models: single flights (tickets) and combined multi-leg routes."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime


def utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC.

    APIs return a mix of offset-aware strings (Travelpayouts/SerpApi, each
    airport in its local zone) and naive ones; comparing them raw raises
    TypeError, so every datetime entering a Flight goes through this."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True)
class Flight:
    """A single point-to-point ticket (one separately booked segment)."""

    origin: str
    destination: str
    depart_at: datetime
    arrive_at: datetime
    price: float  # in `currency`
    currency: str  # RUB / USD / EUR
    airline: str = "—"
    flight_no: str = ""
    url: str = ""

    @property
    def duration_hours(self) -> float:
        return (self.arrive_at - self.depart_at).total_seconds() / 3600


@dataclass
class Route:
    """A virtual-interlining combination of separate tickets."""

    segments: list[Flight] = field(default_factory=list)

    @property
    def origin(self) -> str:
        return self.segments[0].origin

    @property
    def destination(self) -> str:
        return self.segments[-1].destination

    @property
    def total_price(self) -> float:
        return sum(s.price for s in self.segments)

    @property
    def currencies(self) -> set[str]:
        return {s.currency for s in self.segments}

    @property
    def depart_at(self) -> datetime:
        return self.segments[0].depart_at

    @property
    def arrive_at(self) -> datetime:
        return self.segments[-1].arrive_at

    @property
    def total_hours(self) -> float:
        return (self.arrive_at - self.depart_at).total_seconds() / 3600

    @property
    def layovers(self) -> list[tuple[str, float]]:
        """[(airport, hours), ...] between consecutive separately-booked tickets."""
        return [
            (
                self.segments[i].destination,
                (self.segments[i + 1].depart_at - self.segments[i].arrive_at).total_seconds()
                / 3600,
            )
            for i in range(len(self.segments) - 1)
        ]

    def hops(self) -> list[str]:
        return [self.segments[0].origin] + [s.destination for s in self.segments]

    def signature(self) -> str:
        """Stable identity of the route for dedup / history."""
        return "-".join(self.hops())
