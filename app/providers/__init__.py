"""Flight data sources. Add one by subclassing `FlightProvider`."""

from .aggregating import MultiProvider
from .base import FlightProvider, SearchQuery
from .demo import DemoProvider
from .serpapi import SerpApiProvider
from .travelpayouts import TravelpayoutsProvider

__all__ = [
    "DemoProvider",
    "FlightProvider",
    "MultiProvider",
    "SearchQuery",
    "SerpApiProvider",
    "TravelpayoutsProvider",
]
