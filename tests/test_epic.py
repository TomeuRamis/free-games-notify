import json
import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest
import requests

import epic
from epic import parse_free_games

ELEMENTS = json.loads(
    (Path(__file__).parent / "fixtures" / "epic_sample.json").read_text(
        encoding="utf-8"
    )
)
NOW = datetime(2026, 11, 5, 10, tzinfo=UTC)


def test_only_active_free_promotions_are_returned():
    games = parse_free_games(ELEMENTS, now=NOW)
    assert [g.title for g in games] == ["Sorry We're Closed"]


def test_game_fields():
    game = parse_free_games(ELEMENTS, now=NOW)[0]
    assert game.url == "https://store.epicgames.com/en-US/p/sorry-were-closed-724c86"
    assert game.original_price == "$24.99"
    assert game.start == datetime(2026, 10, 29, 15, tzinfo=UTC)
    assert game.end == datetime(2026, 11, 5, 16, tzinfo=UTC)


def test_expired_promotion_is_ignored():
    later = datetime(2026, 11, 6, tzinfo=UTC)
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


def _holiday_gift(**overrides) -> dict:
    """A holiday giveaway as Epic lists it: the original price is 0 too."""
    return {
        "id": "gift",
        "namespace": "n",
        "title": "UNBEATABLE",
        "offerMappings": [],
        "productSlug": "unbeatable-e0ea49",
        "urlSlug": "holidaysale-mysterygame11-2026",
        "price": {
            "totalPrice": {
                "discountPrice": 0,
                "originalPrice": 0,
                "fmtPrice": {"originalPrice": "0"},
            }
        },
        "promotions": {
            "promotionalOffers": [
                {
                    "promotionalOffers": [
                        {
                            "startDate": "2026-12-26T16:00:00.000Z",
                            "endDate": "2026-12-27T16:00:00.000Z",
                            "discountSetting": {"discountPercentage": 0},
                        }
                    ]
                }
            ],
            "upcomingPromotionalOffers": [],
        },
    } | overrides


HOLIDAY = datetime(2026, 12, 27, 10, tzinfo=UTC)


def test_holiday_gift_with_zero_original_price_is_returned():
    [game] = parse_free_games([_holiday_gift()], now=HOLIDAY)
    assert game.title == "UNBEATABLE"
    assert game.url == "https://store.epicgames.com/en-US/p/unbeatable-e0ea49"
    assert game.original_price == ""


def test_upcoming_mystery_game_is_ignored():
    active = _holiday_gift()["promotions"]["promotionalOffers"]
    upcoming = {"promotionalOffers": [], "upcomingPromotionalOffers": active}
    assert parse_free_games([_holiday_gift(promotions=upcoming)], now=HOLIDAY) == []


def test_always_free_game_without_promotion_is_ignored():
    assert parse_free_games([_holiday_gift(promotions=None)], now=HOLIDAY) == []


def test_placeholder_slug_links_to_free_games_page():
    [game] = parse_free_games([_holiday_gift(productSlug="[]")], now=HOLIDAY)
    assert game.url == "https://store.epicgames.com/en-US/free-games"


def test_fetch_gives_up_when_epic_does_not_answer(monkeypatch):
    with socket.create_server(("127.0.0.1", 0)) as server:  # accepts, never answers
        port = server.getsockname()[1]
        monkeypatch.setattr(epic, "TIMEOUT", 0.2)

        class StalledApi:
            def __init__(self, session):
                self.session = session

            def get_free_games(self):
                return self.session.get(f"http://127.0.0.1:{port}/")

        monkeypatch.setattr(epic, "EpicGamesStoreAPI", StalledApi)
        with pytest.raises(requests.Timeout):
            epic.fetch_free_games()
