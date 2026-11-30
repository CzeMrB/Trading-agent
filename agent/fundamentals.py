"""Optionaler Fundamentalcheck über EODHD. Feldnamen bitte einmal mit echten Daten gegenprüfen."""
import os

import requests


def pruefen(symbol):
    """(True/False/None, Text). None = nicht verfügbar."""
    try:
        r = requests.get(
            f"https://eodhd.com/api/fundamentals/{symbol}",
            params={"api_token": os.environ["EODHD_KEY"], "fmt": "json", "filter": "Highlights"},
            timeout=30,
        )
        r.raise_for_status()
        h = r.json()
        eps = float(h.get("QuarterlyEarningsGrowthYOY"))
        umsatz = float(h.get("QuarterlyRevenueGrowthYOY"))
        return eps > 0 and umsatz > 0, f"Gewinn {eps:+.0%}, Umsatz {umsatz:+.0%} zum Vorjahresquartal"
    except Exception:
        return None, "Fundamentaldaten nicht verfügbar"
