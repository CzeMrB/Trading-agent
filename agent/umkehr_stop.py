"""Wie weit unter die Unterstützung gehört der Stop? Baut auf agent/umkehr_test.py auf.

Basis ist der tiefere Wert aus Unterstützung und Tief der Umkehrtage, der Stop liegt 0 bis 1,5 ATR darunter.
Dazu die Messung: Wie oft wird die Unterstützung in den 20 Tagen nach dem Signal noch einmal berührt, wie oft
unterschritten, und wie tief gingen die Unterschreitungen bei Umkehren, die danach noch aufgingen
(Kurs erreicht innerhalb von 40 Tagen 2 ATR über dem Signal)?
"""
import json
import math
import multiprocessing
import os

import numpy as np
import pandas as pd
import yaml

from . import data, indicators as ind, journal, markt, regime, umkehr_test as ut, universe

PUFFER = [0, 0.25, 0.5, 0.75, 1.0, 1.5]


def region_lauf(cfg, region, uni):
    bench_d, _, frames, _ = markt.laden(cfg, region, uni)
    idx = bench_d.index
    rs3 = pd.DataFrame({s: d["close"] / d["close"].shift(63) - 1 for s, (u, d) in frames.items()}).reindex(idx).rank(axis=1, pct=True) * 99
    b = [pd.DataFrame({s: (d["close"] > d[n]).where(d[n].notna()) for s, (u, d) in frames.items()}).reindex(idx).mean(axis=1)
         for n in ("sma50", "sma200")]
    f = lambda x: ((x - 0.3) / 0.4).clip(0, 1)
    score = (100 * (30 * ind.trend01(bench_d) + 30 * (0.5 * f(b[0]) + 0.5 * f(b[1]))) / 60).fillna(0)
    a, trail = cfg["account"], cfg["plan"].get("trail_atr", 3.0)
    max_tage = cfg["journal"].get("max_hold_days_trailing", 120)
    gebuehr, schlupf = journal.kosten_cfg(cfg)
    trades, tests = [], []
    for s, (u, d) in frames.items():
        l, h, c, atr = (d[x].values for x in ("low", "high", "close", "atr"))
        tief3, r3 = d["low"].rolling(3).min().values, rs3[s].reindex(d.index).values
        funde = ut.finden(d)
        for name in ("Kerze", "Bestätigt"):
            for i, x in funde[name].items():
                basis = min(x["stuetze"], l[max(0, i - 12):i + 1].min() if name == "Bestätigt" else tief3[i])
                if i + 40 < len(d):
                    ziel = np.where(h[i + 1:i + 41] >= c[i] + 2 * atr[i])[0]
                    bis = ziel[0] if len(ziel) else 40
                    tests.append({"signal": name, "datum": d.index[i], "stark": bool(r3[i] >= 50),
                                  "beruehrt": bool(l[i + 1:i + 21].min() <= basis + 0.25 * atr[i]),
                                  "darunter": bool(l[i + 1:i + 21].min() < basis), "aufgegangen": bool(len(ziel)),
                                  "tiefe_atr": float(max(0, basis - l[i + 1:i + 2 + bis].min()) / atr[i]),
                                  "tiefe_pct": float(100 * max(0, basis - l[i + 1:i + 2 + bis].min()) / basis),
                                  "atr_pct": float(100 * atr[i] / c[i])})
            for p in PUFFER:
                frei_ab = 0
                for i, x in sorted(funde[name].items()):
                    if i < max(frei_ab, 260) or i + 1 >= len(d):
                        continue
                    faktor, _ = regime.stufe(score.get(d.index[i], 0), cfg)
                    basis = min(x["stuetze"], l[max(0, i - 12):i + 1].min() if name == "Bestätigt" else tief3[i])
                    stop, einstieg = min(basis - p * atr[i], c[i] - 0.5 * atr[i]), d["open"].iloc[i + 1]
                    if faktor == 0 or einstieg - stop < 0.5 * atr[i]:
                        continue
                    res = journal.simulieren(d, i + 1, stop, None, max_tage, trail)
                    if not res:
                        continue
                    j, preis, grund = res
                    r_stk = einstieg - stop
                    stueck = max(1, math.floor(a["size_eur"] * a["risk_pct"] / 100 * faktor / r_stk))
                    k = 2 * gebuehr + stueck * (einstieg + preis) * schlupf
                    trades.append({"datum": d.index[i], "signal": name, "puffer": p, "stark": bool(r3[i] >= 50), "tage": j - i,
                                   "r": (stueck * (preis - einstieg) - k) / (stueck * r_stk), "erster_stop": grund == "Stop"})
                    frei_ab = j + 1
    return trades, tests


def lauf():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    data.LANG = True
    uni = universe.laden()
    regionen = markt.handelsregionen(cfg)
    with multiprocessing.Pool(len(regionen)) as pool:
        teile = pool.starmap(region_lauf, [(cfg, r, uni) for r in regionen])
    t = pd.DataFrame([x for y, _ in teile for x in y])
    q = pd.DataFrame([x for _, y in teile for x in y])
    out = {"stops": [], "tests": []}
    for z in ("vorher", "seit 2021"):
        for stark in (False, True):
            w = lambda y: y[((y["datum"] >= ut.GRENZE) == (z == "seit 2021")) & (y["stark"] | (not stark))]
            for (s, p), x in w(t).groupby(["signal", "puffer"]):
                out["stops"].append({"signal": s, "zeit": z, "nur_stark": stark, "puffer": p, **ut.zeile(x)})
            for s, x in w(q).groupby("signal"):
                g = x[x["aufgegangen"]]
                qu = lambda sp: [round(float(v), 2) for v in g[sp].quantile([.5, .75, .8, .9, .95])]
                out["tests"].append({"signal": s, "zeit": z, "nur_stark": stark, "n": len(x), "beruehrt": round(float(x["beruehrt"].mean()), 3),
                                     "darunter": round(float(x["darunter"].mean()), 3), "aufgegangen": round(float(x["aufgegangen"].mean()), 3),
                                     "auf_nach_unterschreiten": round(float((g["tiefe_atr"] > 0).mean()), 3),
                                     "tiefe_atr": qu("tiefe_atr"), "tiefe_pct": qu("tiefe_pct"), "atr_pct_median": round(float(x["atr_pct"].median()), 2)})
    os.makedirs("ergebnis", exist_ok=True)
    json.dump(out, open("ergebnis/umkehr_stop.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    lauf()
