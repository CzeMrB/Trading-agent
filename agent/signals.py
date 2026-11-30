"""Technische Signale auf Tagesbasis. Rückgabe: {schluessel: Text}."""
import numpy as np


def _kürzlich(bedingung, n):
    return bool(bedingung.iloc[-n:].fillna(False).any())


def erkennen(d):
    c = d["close"]
    aus = {}

    ueber50 = (c > d["sma50"]) & (c.shift() <= d["sma50"].shift())
    rsi = d["rsi"].iloc[-1]
    if _kürzlich(ueber50, 5) and d["macd"].iloc[-1] > d["macd_sig"].iloc[-1] and 45 <= rsi <= 70:
        aus["turnaround"] = f"Turnaround: Kurs über SMA50, MACD positiv, RSI {rsi:.0f}"

    bb = (c > d["bb_up"]) & (c.shift() <= d["bb_up"].shift()) & (d["volume"] > 1.5 * d["vol20"])
    if _kürzlich(bb, 3) and c.iloc[-1] > d["sma200"].iloc[-1]:
        aus["ausbruch"] = "Bollinger-Ausbruch mit Volumen im Aufwärtstrend (über SMA200)"

    wolke = (c > d["cloud_top"]) & (c.shift() <= d["cloud_top"].shift())
    if _kürzlich(wolke, 5):
        aus["ichimoku"] = "Ichimoku: Kurs durchbricht die Wolke nach oben"

    k, dd = d["stoch_k"], d["stoch_d"]
    stoch = (k > dd) & (k.shift() <= dd.shift()) & (np.minimum(k, dd).rolling(5).min() < 30)
    if _kürzlich(stoch, 3):
        aus["stochastik"] = "Stochastik dreht aus dem überverkauften Bereich nach oben"
    return aus
