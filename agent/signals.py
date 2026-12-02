"""Setups (Zustand, hält einen Wert auf der Watchlist) und Auslöser (Ereignis heute).

Ein Alert entsteht nur aus einem passenden Paar Setup + Auslöser.
"""
import pandas as pd

SETUP_TEXT = {
    "Trendfortsetzung": "Rücksetzer im intakten Aufwärtstrend (über steigender SMA200, Test von SMA20/50)",
    "Basis nahe Hoch": "Enge Konsolidierung nahe 52-Wochen-Hoch (Bollinger-Squeeze)",
    "Turnaround": "Wende nach längerer Schwäche: über steigender SMA50, MACD dreht nach oben",
}
TRIGGER_TEXT = {
    "Ausbruch": "Schluss über 20-Tage-Hoch mit mind. 1,5-fachem Volumen",
    "SMA50-Rückeroberung": "Schluss zurück über SMA50 mit erhöhtem Volumen",
    "Ichimoku-Durchbruch": "Schluss bricht nach oben durch die Ichimoku-Wolke",
    "Stochastik-Wende": "Stochastik dreht aus überverkauft, Schluss über Vortageshoch",
}
ALLE_PAARE = {
    "Trendfortsetzung": ["Stochastik-Wende", "Ausbruch"],
    "Basis nahe Hoch": ["Ausbruch"],
    "Turnaround": ["SMA50-Rückeroberung", "Ichimoku-Durchbruch", "Ausbruch"],
}
# Nach dem Backtest vom 02.12.2026 behalten (in config.yaml unter signals: pairs: änderbar)
STANDARD = ["Trendfortsetzung|Ausbruch", "Basis nahe Hoch|Ausbruch", "Turnaround|Ichimoku-Durchbruch"]
PAARE = {su: [t for t in trs if f"{su}|{t}" in STANDARD] for su, trs in ALLE_PAARE.items()}


def aktivieren(cfg):
    global PAARE
    erlaubt = ((cfg or {}).get("signals") or {}).get("pairs") or STANDARD
    PAARE = {su: [t for t in trs if f"{su}|{t}" in erlaubt] for su, trs in ALLE_PAARE.items()}
    print("Aktive Kombinationen: " + ", ".join(f"{su} + {t}" for su, trs in PAARE.items() for t in trs))


def setups(d):
    c = d["close"]
    tief5 = d["low"].rolling(5).min()
    s = pd.DataFrame(index=d.index)
    s["Trendfortsetzung"] = ((c > d["sma200"]) & (d["sma50"] > d["sma200"]) & (d["sma200_stg"] > 0)
                             & ((tief5 <= d["sma20"] * 1.01) | (tief5 <= d["sma50"] * 1.02))
                             & (c >= d["sma50"] * 0.98) & d["rsi"].between(40, 62))
    s["Basis nahe Hoch"] = ((c >= 0.9 * d["hoch252"]) & (c > d["sma50"])
                            & (d["bw_rank"].rolling(10).min() <= 0.25))
    s["Turnaround"] = ((d["unter200"] >= 60) & (c > d["sma50"]) & (d["sma50_stg"] > 0)
                       & (d["macd_hist"] > d["macd_hist"].shift(3)))
    return s.fillna(False).astype(bool)


def ausloeser(d):
    c, v = d["close"], d["volume"]
    k, kd = d["stoch_k"], d["stoch_d"]
    t = pd.DataFrame(index=d.index)
    t["Ausbruch"] = (c > d["hoch20"]) & (v >= 1.5 * d["vol20"])
    t["SMA50-Rückeroberung"] = (c > d["sma50"]) & (c.shift() <= d["sma50"].shift()) & (v >= 1.2 * d["vol20"])
    t["Ichimoku-Durchbruch"] = (c > d["cloud_top"]) & (c.shift() <= d["cloud_top"].shift())
    t["Stochastik-Wende"] = ((k > kd) & (k.shift() <= kd.shift()) & (k.rolling(5).min() < 30)
                             & (c > d["high"].shift()))
    return t.fillna(False).astype(bool)


def paare(d):
    s, t = setups(d), ausloeser(d)
    s2 = s | s.shift(1, fill_value=False)
    p = pd.DataFrame(index=d.index)
    for su, trs in PAARE.items():
        for tr in trs:
            p[f"{su}|{tr}"] = s2[su] & t[tr]
    if p.empty:
        p = pd.DataFrame(index=d.index, columns=["keine"], data=False)
    return s, t, p


def aktuell(d):
    """(aktive Setups, heutige Auslöser, passende Paare) am letzten Handelstag."""
    s, t, p = paare(d)
    aktiv = [x for x in s.columns if s[x].iloc[-1]]
    trig = [x for x in t.columns if t[x].iloc[-1]]
    treffer = [tuple(x.split("|")) for x in p.columns if p[x].iloc[-1]]
    return aktiv, trig, treffer
