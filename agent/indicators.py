import numpy as np
import pandas as pd


def berechnen(df):
    d = df.copy()
    c, h, l, v = d["close"], d["high"], d["low"], d["volume"]
    d["sma20"] = c.rolling(20).mean()
    d["sma50"] = c.rolling(50).mean()
    d["sma200"] = c.rolling(200).mean()
    sd = c.rolling(20).std(ddof=0)
    d["bb_up"] = d["sma20"] + 2 * sd
    d["bb_lo"] = d["sma20"] - 2 * sd
    d["bw"] = (d["bb_up"] - d["bb_lo"]) / d["sma20"]
    d["bw_rank"] = d["bw"].rolling(120).rank(pct=True)
    d["vol20"] = v.rolling(20).mean()
    diff = c.diff()
    auf = diff.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    ab = (-diff.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    d["rsi"] = 100 - 100 / (1 + auf / ab.replace(0, np.nan))
    d["macd"] = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    d["macd_sig"] = d["macd"].ewm(span=9, adjust=False).mean()
    d["macd_hist"] = d["macd"] - d["macd_sig"]
    tief14, hoch14 = l.rolling(14).min(), h.rolling(14).max()
    d["stoch_k"] = 100 * (c - tief14) / (hoch14 - tief14).replace(0, np.nan)
    d["stoch_d"] = d["stoch_k"].rolling(3).mean()
    tenkan = (h.rolling(9).max() + l.rolling(9).min()) / 2
    kijun = (h.rolling(26).max() + l.rolling(26).min()) / 2
    span_a = ((tenkan + kijun) / 2).shift(26)
    span_b = ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)
    d["cloud_top"] = np.maximum(span_a, span_b)
    d["cloud_bot"] = np.minimum(span_a, span_b)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    d["hoch20"] = h.rolling(20).max().shift(1)
    d["tief10"] = l.rolling(10).min()
    d["hoch252"] = h.rolling(252, min_periods=120).max()
    d["sma200_stg"] = d["sma200"] - d["sma200"].shift(20)
    d["sma50_stg"] = d["sma50"] - d["sma50"].shift(10)
    d["unter200"] = (c < d["sma200"]).astype(float).rolling(120).sum()
    d["umsatz20"] = (c * v).rolling(20).mean()
    return d


def _perf(s):
    r = lambda n: s / s.shift(n) - 1
    return 0.4 * r(63) + 0.2 * r(126) + 0.2 * r(189) + 0.2 * r(252)


def rs_roh(close, bench_close):
    """Gewichtete 3/6/9/12-Monats-Performance minus Markt (Prinzip IBD)."""
    b = bench_close.reindex(close.index).ffill()
    return _perf(close) - _perf(b)


def rs_steigt(close, bench_close):
    ratio = close / bench_close.reindex(close.index).ffill()
    return (ratio > ratio.shift(20)) & (ratio > ratio.rolling(50).mean())


def trend01(d):
    """Trendanteil fürs Regime als Serie 0..1."""
    c = d["close"]
    return (0.5 * (c > d["sma200"]) + 0.25 * (d["sma200_stg"] > 0) + 0.25 * (c > d["sma50"])).astype(float)
