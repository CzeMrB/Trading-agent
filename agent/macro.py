"""Makro-Bausteine fürs Regime aus frei verfügbaren FRED-Daten (kein Schlüssel nötig).

US: VIX, Hochzins-Kreditaufschläge USA, Zinskurve 10J minus 2J.
DE: Schwankung des DAX-ETF, Hochzins-Kreditaufschläge Euro, Zinskurve Deutschland 10J minus 3M.
Jeder Baustein liefert (Wert 0..1, Text) oder fehlt, wenn nicht abrufbar.
"""
import io

import numpy as np
import pandas as pd
import requests

from . import data, fmt

_cache = {}


def fred(sid):
    if sid not in _cache:
        if data.OFFLINE:
            raise RuntimeError("offline")
        r = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", timeout=30)
        r.raise_for_status()
        df = pd.read_csv(io.StringIO(r.text))
        s = pd.to_numeric(df.iloc[:, 1], errors="coerce")
        s.index = pd.to_datetime(df.iloc[:, 0])
        _cache[sid] = s.dropna()
    return _cache[sid]


def _clip(x):
    return float(min(1.0, max(0.0, x)))


def _vix():
    v = fred("VIXCLS").iloc[-1]
    return _clip((30 - v) / 12), f"VIX {fmt.zahl(v, 1)}"


def _schwankung(bench_d):
    rv = bench_d["close"].pct_change().rolling(20).std() * np.sqrt(252)
    rv = rv.dropna()
    jetzt = rv.iloc[-1]
    perz = (rv.iloc[-252:] <= jetzt).mean()
    return _clip(1 - perz), f"Schwankung {fmt.pct(jetzt, 0, False)} p.a., höher als an {fmt.zahl(100 * perz, 0)} % der Tage im Jahr"


def _kredit(sid, name):
    s = fred(sid)
    jetzt, med = s.iloc[-1], s.iloc[-260:].median()
    faellt = len(s) > 22 and jetzt < s.iloc[-22]
    wert = 0.6 * (jetzt < med) + 0.4 * faellt
    return float(wert), (f"{name} {fmt.zahl(jetzt)} (Jahresmedian {fmt.zahl(med)}), "
                         f"{'fallend' if faellt else 'steigend'}")


def _kurve(x, text):
    return _clip((x + 0.5) / 0.75), f"{text} {fmt.zahl(x)} Prozentpunkte"


def bausteine(region, bench_d):
    out = {}

    def versuch(name, fn):
        try:
            out[name] = fn()
        except Exception as e:
            print(f"  Makro {region} {name}: nicht abrufbar ({e.__class__.__name__})")

    if region == "US":
        versuch("Volatilität", _vix)
        versuch("Kreditaufschläge", lambda: _kredit("BAMLH0A0HYM2", "Hochzins-Aufschlag USA"))
        versuch("Zinskurve", lambda: _kurve(fred("T10Y2Y").iloc[-1], "Zinskurve USA 10J–2J"))
    else:
        versuch("Volatilität", lambda: _schwankung(bench_d))
        versuch("Kreditaufschläge", lambda: _kredit("BAMLHE00EHYIOAS", "Hochzins-Aufschlag Euro"))
        versuch("Zinskurve", lambda: _kurve(fred("IRLTLT01DEM156N").iloc[-1] - fred("IR3TIB01DEM156N").iloc[-1],
                                             "Zinskurve DE 10J–3M"))
    return out
