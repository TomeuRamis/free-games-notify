import os
import json

import operator
from typing import List
import telebot

from datetime import datetime, timezone

from epicstore_api import EpicGamesStoreAPI

from dto.epicgamestore_dto import EpicGamesStore_dto


def request_free_games() -> List[EpicGamesStore_dto]:
    """Fetches current free games from the store."""
    api = EpicGamesStoreAPI()

    free_games = api.get_free_games()["data"]["Catalog"]["searchStore"]["elements"]
    return_list: List[EpicGamesStore_dto] = []
    for game in free_games:
        return_list.append(EpicGamesStore_dto(**game))

    return return_list


def list_currently_free_games() -> List[EpicGamesStore_dto]:
    fg = request_free_games()
    return_list: List[EpicGamesStore_dto] = []
    for g in fg:
        # if g.viewableDate and g.viewableDate <= datetime.now(tz=timezone.utc):
        return_list.append(g)
    return return_list


for g in list_currently_free_games():
    print(f"{g}\n")


def request_games() -> List[str]:
    OUTPUT_JSON = os.environ.get("CHATID_FILE", "")
    BOT_TOKEN = os.environ.get("TELEGRAM_BOT_API_KEY", "")

    free_games = request_free_games()

    # Few odd items do not seems game and don't have the promotion attribute, so let's check it !
    free_games = sorted(
        filter(lambda g: g.get("promotions"), free_games),
        key=operator.itemgetter("title"),
    )

    output = list()

    for game in free_games:
        game_title = game["title"]
        game_publisher = game["seller"]["name"]
        try:
            game_url = f"https://store.epicgames.com/fr/p/{game['catalogNs']['mappings'][0]['pageSlug']}"
        except TypeError:
            game_url = None

        # Can be useful when you need to also show the thumbnail of the game.
        # Like in Discord's embeds for example, or anything else.
        # Here I showed it just as example and won't use it.
        for image in game["keyImages"]:
            if image["type"] == "Thumbnail":
                game_thumbnail = image["url"]

        game_price = game["price"]["totalPrice"]["fmtPrice"]["originalPrice"]
        game_price_promo = game["price"]["totalPrice"]["fmtPrice"]["discountPrice"]

        game_promotions = game["promotions"]["promotionalOffers"]
        upcoming_promotions = game["promotions"]["upcomingPromotionalOffers"]

        if game_promotions and game["price"]["totalPrice"]["discountPrice"] == 0:
            # Promotion is active.
            promotion_data = game_promotions[0]["promotionalOffers"][0]
            start_date_iso, end_date_iso = (
                promotion_data["startDate"][:-1],
                promotion_data["endDate"][:-1],
            )
            # Remove the last "Z" character so Python's datetime can parse it.
            start_date = datetime.fromisoformat(start_date_iso)
            end_date = datetime.fromisoformat(end_date_iso)

            output.append(
                f"* {game_title} ({game_price}) is FREE now, until {end_date} --> {game_url}"
            )

        elif not game_promotions and upcoming_promotions:
            # Promotion is not active yet, but will be active soon.
            promotion_data = upcoming_promotions[0]["promotionalOffers"][0]
            start_date_iso, end_date_iso = (
                promotion_data["startDate"][:-1],
                promotion_data["endDate"][:-1],
            )
            # Remove the last "Z" character so Python's datetime can parse it.
            start_date = datetime.fromisoformat(start_date_iso)
            end_date = datetime.fromisoformat(end_date_iso)
            output.append(
                f"* {game_title} ({game_price}) will be free from {start_date} to {end_date} UTC --> {game_url}"
            )

        elif game_promotions:
            # Promotion is active.
            promotion_data = game_promotions[0]["promotionalOffers"][0]
            start_date_iso, end_date_iso = (
                promotion_data["startDate"][:-1],
                promotion_data["endDate"][:-1],
            )
            # Remove the last "Z" character so Python's datetime can parse it.
            start_date = datetime.fromisoformat(start_date_iso)
            end_date = datetime.fromisoformat(end_date_iso)
            output.append(
                f"* {game_title} is in promotion ({game_price} -> {game_price_promo}) from {start_date} to {end_date} UTC --> {game_url}"
            )
        else:
            output.append(f"* {game_title} is always free --> {game_url}")

    os.makedirs(os.path.dirname(OUTPUT_JSON), exist_ok=True)
    with open(OUTPUT_JSON, "w") as f:
        json.dump(output, f)

    bot = telebot.TeleBot(BOT_TOKEN)
    chat_IDs = [123456789]
    with open(OUTPUT_JSON, "r") as f:
        chat_IDs = json.load(f)

    for chat in chat_IDs:
        bot.send_message(chat, "Hola")

    return output


request_games()
