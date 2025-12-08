import json
import os
import telebot

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_API_KEY", "")
OUTPUT_JSON = os.environ.get("CHATID_FILE", "")

bot = telebot.TeleBot(BOT_TOKEN)

with open(OUTPUT_JSON, "r") as f:
    chat_IDs = json.load(f)


@bot.message_handler(commands=["start", "hello"])
def send_welcome(message):
    bot.reply_to(message, "Chat id saved!")
    chat_IDs.append(message.chat.id)

    os.makedirs(os.path.dirname(OUTPUT_JSON), exist_ok=True)
    with open(OUTPUT_JSON, "w"):
        json.dump(chat_IDs)


# bot.infinity_polling()
