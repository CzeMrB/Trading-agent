"""Backtest: Umkehr an einer Unterstützung. Bedingungen stehen vor dem Test fest und werden nicht nachgestellt.

Unterstützung, Rücksetzer und Kerzen stehen in agent/wende.py, die auch die Watchlist damit füllt.
Kerze     an der Unterstützung ein Hammer, ein Engulfing oder ein Morgenstern.
Bestätigt nach einer solchen Kerze innerhalb von 10 Tagen der erste Schluss über dem Hoch der Umkehrtage, vorher kein
          Schluss unter deren Tief.
Doppelboden  zwei Tiefs auf gleicher Höhe (3 %) nach mindestens 10 % Rückgang, erster Schluss über dem Hoch dazwischen.
Zufall    Kauf an zufälligen Tagen, sonst alles gleich (Vergleichsmaß: So viel bringt der Markt allein).
Kauf zur nächsten Eröffnung, erster Stop unter dem 10-Tage-Tief, Ausstieg, Kosten und Marktlage wie im Autodepot.
"""
import datetime as dt
import json
import math
import multiprocessing

import numpy as np
import pandas as pd
import yaml

from . import backtest as bt, data, depot, indicators as ind, journal, markt, regime, signals, universe, wende

GRENZE = pd.Timestamp("2021-01-31")       # wie im Test der Einstiege (docs/einstieg.json)
SIGNALE = ["Kerze", "Bestätigt", "Doppelboden", "Zufall"]
FILTER = ["ohne", "Autodepot", "3 Monate"]


def stop_fuer(d, i):
    c, a = d["close"].iloc[i], d["atr"].iloc[i]
    return min(d["tief10"].iloc[i] - 0.25 * a, c - a)


def region_test(cfg, region, uni, trades, kandidaten):
    bench_d, _, frames, _ = markt.laden(cfg, region, uni)
    if bench_d is None or not frames:
        print(f"{region}: keine Daten")
        return
    print(f"{region}: {len(frames)} Werte")
    bc, idx = bench_d["close"], bench_d.index
    rang = lambda fn: pd.DataFrame({s: fn(d) for s, (u, d) in frames.items()}).reindex(idx).rank(axis=1, pct=True) * 99
    rs12 = rang(lambda d: ind.rs_roh(d["close"], bc))
    rs3 = rang(lambda d: d["close"] / d["close"].shift(63) - 1)
    b = {n: pd.DataFrame({s: (d["close"] > d[n]).where(d[n].notna()) for s, (u, d) in frames.items()}).reindex(idx).mean(axis=1)
         for n in ("sma50", "sma200")}
    f = lambda x: ((x - 0.3) / 0.4).clip(0, 1)
    score = (100 * (30 * ind.trend01(bench_d) + 30 * (0.5 * f(b["sma50"]) + 0.5 * f(b["sma200"]))) / 60).fillna(0)

    a = cfg["account"]
    trail = cfg["plan"].get("trail_atr", 3.0)
    max_tage = cfg["journal"].get("max_hold_days_trailing", 120)
    gebuehr, schlupf = journal.kosten_cfg(cfg)
    zufall = np.random.default_rng(7)
    for s, (u, d) in frames.items():
        treffer = wende.finden(d)
        treffer["Zufall"] = {int(i): {"form": "", "vol_kerze": False, "vol_fallend": False}
                             for i in np.where(zufall.random(len(d)) < 0.01)[0]}
        r12, r3 = rs12[s].reindex(d.index).values, rs3[s].reindex(d.index).values
        for name, tage in treffer.items():
            for filt in FILTER:
                frei_ab = 0
                for i in sorted(tage):
                    if i < max(frei_ab, 260) or i + 1 >= len(d):
                        continue
                    if (filt == "Autodepot" and not r12[i] >= cfg["relative_strength"]["min_percentile"]) or \
                            (filt == "3 Monate" and not r3[i] >= 50):
                        continue
                    datum = d.index[i]
                    sc = score.get(datum, np.nan)
                    if sc != sc:
                        continue
                    faktor, _ = regime.stufe(sc, cfg)
                    stop, einstieg = stop_fuer(d, i), d["open"].iloc[i + 1]
                    if faktor == 0 or einstieg - stop < 0.5 * d["atr"].iloc[i]:   # sonst Kurslücke bis fast an den Stop
                        continue
                    res = journal.simulieren(d, i + 1, stop, None, max_tage, trail)
                    if not res:
                        continue
                    j, preis, _ = res
                    r_stk = einstieg - stop
                    stueck = max(1, math.floor(a["size_eur"] * a["risk_pct"] / 100 * faktor / r_stk))
                    k = 2 * gebuehr + stueck * (einstieg + preis) * schlupf
                    trades.append({"datum": datum, "signal": name, "filter": filt, "region": region, "tage": j - i,
                                   "r": (stueck * (preis - einstieg) - k) / (stueck * r_stk), "form": tage[i]["form"],
                                   "vol_kerze": tage[i]["vol_kerze"], "vol_fallend": tage[i]["vol_fallend"]})
                    frei_ab = j + 1
                    n = depot.stueckzahl(a["size_eur"] * a["risk_pct"] / 100 * faktor, r_stk, einstieg, cfg)
                    if n < 1 or name == "Zufall":
                        continue
                    netto = n * (preis - einstieg) - (2 * gebuehr + n * (einstieg + preis) * schlupf)
                    pf = depot.pfad(d, i + 1, einstieg, stop, n, trail, d.index[j], netto)
                    kandidaten.setdefault((name, filt), []).append(
                        {"datum": datum, "ende": d.index[j], "symbol": s, "sektor": u.get("sector") or "", "rs": float(r3[i]),
                         "einstieg": einstieg, "start_stop": stop, "stueck": n, "risiko": n * r_stk, "netto": netto,
                         "r": netto / (n * r_stk), **pf})


def zeile(x):
    r = x["r"]
    # Fehler nach Monaten gebündelt, weil Signale desselben Monats zusammen laufen
    m = (r - r.mean()).groupby(x["datum"].dt.to_period("M")).sum()
    return {"n": int(len(r)), "treffer": round(float((r > 0).mean()), 3), "r": round(float(r.mean()), 3),
            "fehler": round(float(np.sqrt((m ** 2).sum()) / len(r)), 3), "tage": round(float(x["tage"].mean()), 1)}


def region_lauf(cfg, region, uni):
    trades, kandidaten = [], {}
    region_test(cfg, region, uni, trades, kandidaten)
    return trades, kandidaten


def lauf():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    signals.aktivieren(cfg)
    data.LANG = True
    uni = universe.laden()
    trades, kandidaten = [], {}
    regionen = markt.handelsregionen(cfg)
    with multiprocessing.Pool(len(regionen)) as pool:                  # Regionen gleichzeitig rechnen
        for tr, ka in pool.starmap(region_lauf, [(cfg, r, uni) for r in regionen]):
            trades += tr
            for k, v in ka.items():
                kandidaten.setdefault(k, []).extend(v)
    t = pd.DataFrame(trades)
    out = {"stand": dt.date.today().isoformat(), "grenze": str(GRENZE.date()), "gruppen": [], "details": [], "depot": []}
    zeiten = {"vorher": t["datum"] < GRENZE, "seit 2021": t["datum"] >= GRENZE}
    for s in SIGNALE:
        for fi in FILTER:
            for z, m in zeiten.items():
                for reg in ("alle", "DE", "US"):
                    x = t[m & (t["signal"] == s) & (t["filter"] == fi) & ((reg == "alle") | (t["region"] == reg))]
                    if len(x):
                        out["gruppen"].append({"signal": s, "filter": fi, "zeit": z, "region": reg, **zeile(x)})
        for sp in ("form", "vol_kerze", "vol_fallend"):
            for z, m in zeiten.items():
                for w, x in t[m & (t["signal"] == s) & (t["filter"] == "3 Monate")].groupby(sp):
                    if s != "Zufall":
                        out["details"].append({"signal": s, "merkmal": sp, "wert": str(w), "zeit": z, **zeile(x)})
    for (s, fi), kand in kandidaten.items():
        for z in bt.depot_vergleich(kand, cfg, GRENZE):
            if z["gruppe"].startswith("mit Limit"):
                out["depot"].append({"signal": s, "filter": fi, **z})
    json.dump(out, open("docs/umkehr_test.json", "w"), ensure_ascii=False, indent=1, default=str)
    print(json.dumps(out["gruppen"], ensure_ascii=False))


if __name__ == "__main__":
    lauf()
