from app.formatter import format_route
from app.models import Route
from app.storage import Storage

from .conftest import flight


async def test_storage_roundtrip():
    s = Storage(":memory:")
    await s.init()
    assert await s.lowest_price() is None
    await s.save_price("A-B", "A ➔ B", 5000, 50, "2027-03-10")
    await s.save_price("A-B", "A ➔ B", 4000, 40, "2027-03-10")
    assert await s.lowest_price() == (4000, 40)
    await s.set_setting("flex", "3")
    await s.set_setting("flex", "4")
    assert await s.overrides() == {"flex": "4"}
    await s.add_subscriber(1, None)
    await s.add_subscriber(1, None)
    assert await s.subscribers() == [1]
    await s.remove_subscriber(1)
    assert await s.subscribers() == []
    await s.close()


async def test_format_mixed_currencies_and_escaping(fx):
    route = Route(
        [
            flight("KUF", "SVO", "2027-03-10T06:00", 2, 3000, "RUB"),
            flight("SVO", "DAD", "2027-03-10T12:00", 10, 300, "USD"),
        ]
    )
    object.__setattr__(route.segments[0], "airline", "Air <Test> & Co")
    text = await format_route(route, fx=fx)
    assert "~33,000 RUB" in text and "($330)" in text
    assert "Air &lt;Test&gt; &amp; Co" in text
    assert "Samara ➔ Moscow (SVO) ➔ Da Nang" in text
