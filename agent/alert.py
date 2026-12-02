import os

import requests


def senden(text):
    print("\n" + text)
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("(Kein Telegram-Zugang gesetzt, nur im Protokoll)")
        return False
    teile = [text[i:i + 3900] for i in range(0, len(text), 3900)] or [""]
    try:
        for t in teile:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              data={"chat_id": chat, "text": t, "disable_web_page_preview": "true"}, timeout=20)
            r.raise_for_status()
        return True
    except Exception as e:
        print(f"Telegram-Fehler: {e.__class__.__name__}")
        return False
