from app.monitor import AlertReason, Monitor, decide
from app.providers import DemoProvider
from app.storage import Storage


def test_decide_rules():
    assert decide(100, None, 3) == (AlertReason.FIRST_SEEN, 0.0)
    assert decide(100, 100, 3) is None
    reason, drop = decide(99, 100, 3)
    assert reason is AlertReason.NEW_LOWEST and round(drop) == 1
    reason, drop = decide(90, 100, 3)
    assert reason is AlertReason.PRICE_DROP and round(drop) == 10


async def test_cycle_alerts_once_then_stays_quiet(cfg, fx):
    cfg.ru_cis_hubs, cfg.asian_hubs = ["SVO"], ["TFU", "SGN"]
    storage = Storage(":memory:")
    await storage.init()
    await storage.add_subscriber(42, "me")
    sent: list[tuple[int, str]] = []

    async def notifier(chat_id: int, text: str) -> None:
        sent.append((chat_id, text))

    monitor = Monitor(DemoProvider(), storage, notifier, cfg=cfg, fx=fx)
    first = await monitor.run_check()
    assert first and first[0].reason is AlertReason.FIRST_SEEN
    await monitor.broadcast(first)
    assert sent and sent[0][0] == 42 and "FIRST PRICE RECORDED" in sent[0][1]

    # same (deterministic) demo prices again -> nothing new to report
    assert await monitor.run_check() == []
    assert "prices recorded" in await storage.history_stats()
    await storage.close()
