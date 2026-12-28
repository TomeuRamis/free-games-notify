from datetime import UTC, datetime
from functools import partial

import cloudscraper
from epicstore_api import EpicGamesStoreAPI

from models import FreeGame

STORE_URL = "https://store.epicgames.com/en-US/p/{slug}"
FREE_GAMES_URL = "https://store.epicgames.com/en-US/free-games"
# Seconds without an answer before giving up; Epic can be slow.
TIMEOUT = 40


def _parse_date(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _slug(element: dict) -> str:
    mappings = element.get("offerMappings") or []
    slug = (
        (mappings[0].get("pageSlug") if mappings else None)
        or element.get("productSlug")
        or element.get("urlSlug")
    )
    return (slug or "").removesuffix("/home")


def _url(element: dict) -> str:
    slug = _slug(element)
    # Epic's mystery-game placeholders have the literal slug "[]".
    return FREE_GAMES_URL if slug in ("", "[]") else STORE_URL.format(slug=slug)


def parse_free_games(
    elements: list[dict], now: datetime | None = None
) -> list[FreeGame]:
    """Keep elements with an active promotion that makes the price 0.

    The original price may be 0 too: Epic lists its holiday giveaways that way.
    Always-free games are left out because they have no active promotion.

    Args:
        elements: raw `searchStore.elements` from the Epic API.
        now: timezone-aware time to check promotions against (default: now).

    Returns:
        One `FreeGame` per active free promotion.
    """
    now = now or datetime.now(UTC)
    games = []
    for el in elements:
        total = (el.get("price") or {}).get("totalPrice") or {}
        if total.get("discountPrice") != 0:
            continue
        offer_groups = (el.get("promotions") or {}).get("promotionalOffers") or []
        for group in offer_groups:
            for offer in group.get("promotionalOffers", []):
                start = _parse_date(offer["startDate"])
                end = _parse_date(offer["endDate"])
                if offer["discountSetting"]["discountPercentage"] == 0 and (
                    start <= now < end
                ):
                    games.append(
                        FreeGame(
                            id=el["id"],
                            namespace=el["namespace"],
                            title=el["title"],
                            url=_url(el),
                            original_price=(
                                total["fmtPrice"]["originalPrice"]
                                if total.get("originalPrice")
                                else ""
                            ),
                            start=start,
                            end=end,
                        )
                    )
    return games


def fetch_free_games() -> list[FreeGame]:
    """Fetch the current promotions from Epic and return the games free now.

    Raises:
        requests.RequestException: Epic is unreachable or does not answer in time.
    """
    # The session epicstore-api creates by default, plus the timeout it lacks: a
    # stalled connection would hang a cron run forever.
    session = cloudscraper.create_scraper()
    session.request = partial(session.request, timeout=TIMEOUT)
    data = EpicGamesStoreAPI(session=session).get_free_games()
    elements = data["data"]["Catalog"]["searchStore"]["elements"]
    return parse_free_games(elements)
