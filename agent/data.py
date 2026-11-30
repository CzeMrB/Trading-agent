"""Tageskurse von EODHD holen, bereinigt um Splits und Dividenden, mit lokalem Cache."""
import datetime as dt
import os

import pandas as pd
import requests

CACHE = os.environ.get("AGENT_CACHE", "cache")
HISTORIE_TAGE = 800


def _pfad(symbol):
    return os.path.join(CACHE, symbol.replace("/", "_") + ".csv")


def _von_eodhd(symbol):
    start = (dt.date.today() - dt.timedelta(days=HISTORIE_TAGE)).isoformat()
    r = requests.get(
        f"https://eodhd.com/api/eod/{symbol}",
        params={"api_token": os.environ["EODHD_KEY"], "fmt": "json", "period": "d", "from": start},
        timeout=30,
    )
    r.raise_for_status()
    df = pd.DataFrame(r.json())
    df["date"] = pd.to_datetime(df["date"])
    faktor = df["adjusted_close"] / df["close"]
    for spalte in ("open", "high", "low"):
        df[spalte] = df[spalte] * faktor
    df["close"] = df["adjusted_close"]
    return df.set_index("date").sort_index()[["open", "high", "low", "close", "volume"]].dropna()


def laden(symbol):
    """Frische Daten holen, wenn Schlüssel da ist, sonst Cache. None bei Fehler."""
    os.makedirs(CACHE, exist_ok=True)
    pfad = _pfad(symbol)
    if os.environ.get("EODHD_KEY"):
        try:
            df = _von_eodhd(symbol)
            df.to_csv(pfad)
            return df
        except Exception as e:  # Netz- oder Symbolfehler: auf Cache zurückfallen
            print(f"  Warnung {symbol}: {e}")
    if os.path.exists(pfad):
        return pd.read_csv(pfad, parse_dates=["date"]).set_index("date").sort_index()
    return None
