"""Alles in Euro: US-Kurse werden mit dem täglichen EUR/USD-Kurs umgerechnet."""
from . import data

_fx = None


def waehrung(sym):
    return "USD" if sym.endswith(".US") else "EUR"


def eurusd():
    global _fx
    if _fx is None:
        df = data.laden("EURUSD.FOREX")
        _fx = False if df is None or df.empty else df["close"]
    return None if _fx is False else _fx


def in_eur(df, sym):
    if df is None or waehrung(sym) == "EUR":
        return df
    fx = eurusd()
    if fx is None:
        raise RuntimeError("EUR/USD-Kurs fehlt, US-Werte lassen sich nicht in Euro rechnen")
    f = fx.reindex(df.index.union(fx.index)).ffill().reindex(df.index)
    out = df.copy()
    for c in ("open", "high", "low", "close"):
        out[c] = out[c] / f
    return out.dropna()
