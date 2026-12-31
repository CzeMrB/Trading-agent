"""Trendwechsel-Depot: am Widerstand verkaufen oder laufen lassen? Gleiche Signale, nur der Ausstieg ist anders.

Signale: Umkehrkerze an der Unterstützung mit relativer Stärke wie im Autodepot, Kauf zur nächsten Eröffnung,
erster Stop unter der Unterstützung wie in der Watchlist. Verglichen wird:
Widerstand           alles am Widerstand verkaufen, der Stop bleibt stehen.
Widerstand, Stop folgt  alles am Widerstand verkaufen, vorher wird der Stop nachgezogen (so rechnet die Seite).
Halb                 halbe Position am Widerstand, der Rest läuft mit nachgezogenem Stop.
Laufen lassen        kein Ziel, nur der nachgezogene Stop.
"""
import json
import math
import multiprocessing
import os

import numpy as np
import pandas as pd
import yaml

from . import backtest as bt, data, depot, indicators as ind, journal, markt, regime, universe, wende

GRENZE = pd.Timestamp("2021-01-31")
ARTEN = ["Widerstand", "Widerstand, Stop folgt", "Halb", "Laufen lassen"]


def ausstieg(d, ab, stop, ziel, trail, max_tage):
    """(Index, Preis) oder None, wenn noch offen. Berührt ein Tag Stop und Ziel, zählt der Stop."""
    o, h, l, c, atr = (d[x].values for x in ("open", "high", "low", "close", "atr"))
    hoch = -np.inf
    for j in range(ab, min(len(d), ab + max_tage)):
        if o[j] <= stop:
            return j, o[j]
        if l[j] <= stop:
            return j, stop
        if ziel and o[j] >= ziel:
            return j, o[j]
        if ziel and h[j] >= ziel:
            return j, ziel
        if trail:
            hoch = max(hoch, c[j])
            stop = max(stop, hoch - trail * atr[j])
    return (ab + max_tage - 1, c[ab + max_tage - 1]) if ab + max_tage <= len(d) else None


def region_lauf(cfg, region, uni):
    bench_d, _, frames, _ = markt.laden(cfg, region, uni)
    bc, idx = bench_d["close"], bench_d.index
    rs = pd.DataFrame({s: ind.rs_roh(d["close"], bc) for s, (u, d) in frames.items()}).reindex(idx).rank(axis=1, pct=True) * 99
    b = [pd.DataFrame({s: (d["close"] > d[n]).where(d[n].notna()) for s, (u, d) in frames.items()}).reindex(idx).mean(axis=1)
         for n in ("sma50", "sma200")]
    f = lambda x: ((x - 0.3) / 0.4).clip(0, 1)
    score = (100 * (30 * ind.trend01(bench_d) + 30 * (0.5 * f(b[0]) + 0.5 * f(b[1]))) / 60).fillna(0)
    a, trail = cfg["account"], cfg["plan"].get("trail_atr", 3.0)
    max_tage = cfg["journal"].get("max_hold_days_trailing", 120)
    gebuehr, schlupf = journal.kosten_cfg(cfg)
    trades, kandidaten = [], {}
    for s, (u, d) in frames.items():
        rang = rs[s].reindex(d.index).values
        funde = wende.finden(d)["Kerze"]
        signale = []
        for i, x in sorted(funde.items()):
            if not rang[i] >= cfg["relative_strength"]["min_percentile"] or i + 1 >= len(d):
                continue
            atr = d["atr"].iloc[i]
            stop, einstieg = wende.stop(x, atr, cfg["wende"]["stop_atr"]), d["open"].iloc[i + 1]
            ziel = wende.widerstand(d.iloc[max(0, i - 300):i + 1])
            faktor, _ = regime.stufe(score.get(d.index[i], 0), cfg)
            if faktor and einstieg - stop >= 0.5 * atr and ziel > einstieg:
                signale.append((i, einstieg, stop, ziel, faktor, rang[i]))
        for art in ARTEN:
            frei_ab = 0
            for i, einstieg, stop, ziel, faktor, r in signale:
                if i < frei_ab:
                    continue
                folgt = trail if art != "Widerstand" else None
                am_ziel = ausstieg(d, i + 1, stop, ziel, folgt, max_tage) if art != "Laufen lassen" else None
                laeuft = ausstieg(d, i + 1, stop, None, trail, max_tage) if art in ("Halb", "Laufen lassen") else None
                teile = [am_ziel, laeuft] if art == "Halb" else [am_ziel or laeuft] if art != "Laufen lassen" else [laeuft]
                if any(t is None for t in teile):
                    continue
                j = max(t[0] for t in teile)
                preis = sum(t[1] for t in teile) / len(teile)
                r_stk = einstieg - stop
                stueck = max(1, math.floor(a["size_eur"] * a["risk_pct"] / 100 * faktor / r_stk))
                orders = 1 + (2 if art == "Halb" and teile[0] != teile[1] else 1)
                k = orders * gebuehr + stueck * (einstieg + preis) * schlupf
                trades.append({"datum": d.index[i], "art": art, "tage": j - i, "crv": (ziel - einstieg) / r_stk,
                               "r": (stueck * (preis - einstieg) - k) / (stueck * r_stk)})
                frei_ab = j + 1
                n = depot.stueckzahl(a["size_eur"] * a["risk_pct"] / 100 * faktor, r_stk, einstieg, cfg)
                if n < 1:
                    continue
                netto = n * (preis - einstieg) - (orders * gebuehr + n * (einstieg + preis) * schlupf)
                pf = depot.pfad(d, i + 1, einstieg, stop, n, folgt or (trail if art == "Laufen lassen" else None), d.index[j], netto)
                kandidaten.setdefault(art, []).append(
                    {"datum": d.index[i], "ende": d.index[j], "symbol": s, "sektor": u.get("sector") or "", "rs": float(r),
                     "einstieg": einstieg, "start_stop": stop, "stueck": n, "risiko": n * r_stk, "netto": netto,
                     "r": netto / (n * r_stk), **pf})
    return trades, kandidaten


def zeile(x):
    r = x["r"]
    m = (r - r.mean()).groupby(x["datum"].dt.to_period("M")).sum()      # Signale desselben Monats laufen zusammen
    return {"n": len(r), "treffer": round(float((r > 0).mean()), 3), "r": round(float(r.mean()), 3),
            "fehler": round(float(np.sqrt((m ** 2).sum()) / len(r)), 3), "tage": round(float(x["tage"].mean()), 1),
            "bester": round(float(r.max()), 1), "crv_median": round(float(x["crv"].median()), 2)}


def lauf():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    data.LANG = True
    uni = universe.laden()
    regionen = markt.handelsregionen(cfg)
    with multiprocessing.Pool(len(regionen)) as pool:
        teile = pool.starmap(region_lauf, [(cfg, r, uni) for r in regionen])
    t = pd.DataFrame([x for y, _ in teile for x in y])
    out = {"zeilen": [], "depot": []}
    for art in ARTEN:
        for z, m in (("vorher", t["datum"] < GRENZE), ("seit 2021", t["datum"] >= GRENZE)):
            out["zeilen"].append({"art": art, "zeit": z, **zeile(t[m & (t["art"] == art)])})
        kand = [x for _, k in teile for x in k.get(art, [])]
        out["depot"] += [{"art": art, **z} for z in bt.depot_vergleich(kand, cfg, GRENZE) if z["gruppe"].startswith("mit Limit")]
    os.makedirs("ergebnis", exist_ok=True)
    json.dump(out, open("ergebnis/umkehr_ziel.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    lauf()
