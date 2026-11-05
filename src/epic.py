from datetime import UTC, datetime

from epicstore_api import EpicGamesStoreAPI

from models import FreeGame

STORE_URL = "https://store.epicgames.com/en-US/p/{slug}"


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


def parse_free_games(
    elements: list[dict], now: datetime | None = None
) -> list[FreeGame]:
    """Keep elements with an active promotion that makes the price 0."""
    now = now or datetime.now(UTC)
    games = []
    for el in elements:
        total = (el.get("price") or {}).get("totalPrice") or {}
        if total.get("discountPrice") != 0 or not total.get("originalPrice"):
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
                            url=STORE_URL.format(slug=_slug(el)),
                            original_price=total["fmtPrice"]["originalPrice"],
                            start=start,
                            end=end,
                        )
                    )
    return games


def fetch_free_games() -> list[FreeGame]:
    data = EpicGamesStoreAPI().get_free_games()
    elements = data["data"]["Catalog"]["searchStore"]["elements"]
    return parse_free_games(elements)
