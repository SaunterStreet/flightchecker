import pytest

from app.config import Settings, apply_override


def test_from_env_parses_types():
    s = Settings.from_env(
        {
            "ORIGIN": "kuf",
            "MAX_SEGMENTS": "3",
            "MIN_CONNECT_HOURS": "4.5",
            "SERPAPI_EVERY_CYCLE": "true",
            "ASIAN_HUBS": "bkk, sgn",
            "ADMIN_IDS": "1, 2",
        }
    )
    assert s.origin == "KUF"
    assert s.max_segments == 3
    assert s.min_connect_hours == 4.5
    assert s.serpapi_every_cycle is True
    assert s.asian_hubs == ["BKK", "SGN"]
    assert s.admin_ids == [1, 2]


def test_from_env_rejects_garbage():
    with pytest.raises(ValueError, match="MAX_SEGMENTS"):
        Settings.from_env({"MAX_SEGMENTS": "many"})


def test_empty_date_defaults_to_future():
    from datetime import date

    assert Settings().depart > date.today()


def test_override_is_validated_and_rolled_back(cfg):
    assert apply_override(cfg, "segments", "9") == 4  # clamped
    with pytest.raises(ValueError):
        apply_override(cfg, "min_layover", "50")  # above max_layover
    assert cfg.min_connect_hours == 3
    with pytest.raises(ValueError):
        apply_override(cfg, "date", "tomorrow")
