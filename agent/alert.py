import os

import requests


def senden(text):
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    print(text)
    if not token or not chat:
        print("(Kein Telegram-Zugang gesetzt, Ausgabe nur im Log)")
        return False
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat, "text": text[:4000]},
        timeout=20,
    )
    r.raise_for_status()
    return True
