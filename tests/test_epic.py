import json
from datetime import datetime, timezone
from pathlib import Path

from epic import parse_free_games

ELEMENTS = json.loads(
    (Path(__file__).parent / "fixtures" / "epic_sample.json").read_text(encoding="utf-8")
)
NOW = datetime(2026, 11, 5, 10, tzinfo=timezone.utc)


def test_only_active_free_promotions_are_returned():
    games = parse_free_games(ELEMENTS, now=NOW)
    assert [g.title for g in games] == ["Sorry We're Closed"]


def test_game_fields():
    game = parse_free_games(ELEMENTS, now=NOW)[0]
    assert game.url == "https://store.epicgames.com/en-US/p/sorry-were-closed-724c86"
    assert game.original_price == "$24.99"
    assert game.start == datetime(2026, 10, 29, 15, tzinfo=timezone.utc)
    assert game.end == datetime(2026, 11, 5, 16, tzinfo=timezone.utc)


def test_expired_promotion_is_ignored():
    later = datetime(2026, 11, 6, tzinfo=timezone.utc)
    assert parse_free_games(ELEMENTS, now=later) == []


def test_upcoming_free_promotion_is_ignored():
    # Flotsam is free from 2026-11-05T16:00Z but not yet live at NOW.
    assert "Flotsam" not in [g.title for g in parse_free_games(ELEMENTS, now=NOW)]


def test_slug_falls_back_and_strips_home():
    el = {
        "id": "1",
        "namespace": "n",
        "title": "T",
        "offerMappings": None,
        "productSlug": "some-game/home",
        "urlSlug": "x",
        "price": {
            "totalPrice": {
                "discountPrice": 0,
                "originalPrice": 100,
                "fmtPrice": {"originalPrice": "$1.00"},
            }
        },
        "promotions": {
            "promotionalOffers": [
                {
                    "promotionalOffers": [
                        {
                            "startDate": "2026-11-01T00:00:00.000Z",
                            "endDate": "2026-11-08T00:00:00.000Z",
                            "discountSetting": {"discountPercentage": 0},
                        }
                    ]
                }
            ]
        },
    }
    assert parse_free_games([el], now=NOW)[0].url.endswith("/p/some-game")
