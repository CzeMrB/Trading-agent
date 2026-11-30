import numpy as np
import pandas as pd


def berechnen(df):
    d = df.copy()
    c, h, l, v = d["close"], d["high"], d["low"], d["volume"]
    d["sma20"] = c.rolling(20).mean()
    d["sma50"] = c.rolling(50).mean()
    d["sma200"] = c.rolling(200).mean()
    abw = c.rolling(20).std(ddof=0)
    d["bb_up"] = d["sma20"] + 2 * abw
    d["bb_lo"] = d["sma20"] - 2 * abw
    d["vol20"] = v.rolling(20).mean()
    diff = c.diff()
    auf = diff.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    ab = (-diff.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    d["rsi"] = 100 - 100 / (1 + auf / ab.replace(0, np.nan))
    d["macd"] = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    d["macd_sig"] = d["macd"].ewm(span=9, adjust=False).mean()
    tief, hoch = l.rolling(14).min(), h.rolling(14).max()
    d["stoch_k"] = 100 * (c - tief) / (hoch - tief).replace(0, np.nan)
    d["stoch_d"] = d["stoch_k"].rolling(3).mean()
    tenkan = (h.rolling(9).max() + l.rolling(9).min()) / 2
    kijun = (h.rolling(26).max() + l.rolling(26).min()) / 2
    span_a = ((tenkan + kijun) / 2).shift(26)
    span_b = ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)
    d["cloud_top"] = np.maximum(span_a, span_b)
    d["cloud_bot"] = np.minimum(span_a, span_b)
    return d


def rendite(d, tage):
    if len(d) <= tage:
        return float("nan")
    return d["close"].iloc[-1] / d["close"].iloc[-1 - tage] - 1
