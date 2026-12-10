"""Backtest der Setup-Auslöser-Paare mit denselben Regeln wie der tägliche Scan.

Lange Historie ab 2005 (eigener Speicher, je Wert 1 API-Aufruf, danach monatlich neu).
Mit Regime aus Trend und Marktbreite, relativer Stärke im Querschnitt und Handelsplan (Stop, Ziel, Zeit).
Ergebnisse in R, getrennt in Entwicklung (erste 70 % der Zeit) und ungesehene Prüfung (letzte 30 %).

Grenzen: Fundamental- und Makrodaten sind nicht enthalten (keine zeitgenauen Daten), Sektorfilter
entfällt, und das Universum besteht aus den heutigen Indexmitgliedern (Überlebende), was Ergebnisse schönt.
"""
import argparse
import copy
import datetime as dt
import json
import math

import numpy as np
import pandas as pd
import yaml

from . import alert, data, indicators as ind, journal, markt, plan, regime, signals, universe
from .fmt import zahl


START_ATR = 2.5
VARIANTEN = [
    {"name": "A Standard, Ziel 2,5R", "exit": "ziel"},
    {"name": "B Standard, nachgezogen", "exit": "nachgezogen"},
    {"name": "C Streng, Ziel 2,5R", "exit": "ziel", "min_pct": 80, "nur_stark": True},
    {"name": "D Streng, nachgezogen", "exit": "nachgezogen", "min_pct": 80, "nur_stark": True},
]


def region_test(cfg, region, uni):
    print(f"\n=== Backtest {region} ===")
    bench_d, _, frames, raus = markt.laden(cfg, region, uni)
    if bench_d is None or not frames:
        print("  Keine Daten")
        return []
    print(f"  {len(frames)} Werte, Zeitraum {bench_d.index[0]:%Y-%m-%d} bis {bench_d.index[-1]:%Y-%m-%d}")
    bc = bench_d["close"]
    idx = bench_d.index
    rs = pd.DataFrame({s: ind.rs_roh(d["close"], bc) for s, (u, d) in frames.items()}).reindex(idx)
    rs_perz = rs.rank(axis=1, pct=True) * 99
    ueber50 = pd.DataFrame({s: (d["close"] > d["sma50"]).where(d["sma50"].notna()) for s, (u, d) in frames.items()}).reindex(idx)
    ueber200 = pd.DataFrame({s: (d["close"] > d["sma200"]).where(d["sma200"].notna()) for s, (u, d) in frames.items()}).reindex(idx)
    b50, b200 = ueber50.mean(axis=1), ueber200.mean(axis=1)
    f = lambda x: ((x - 0.3) / 0.4).clip(0, 1)
    reg_score = (100 * (30 * ind.trend01(bench_d) + 30 * (0.5 * f(b50) + 0.5 * f(b200))) / 60).fillna(0)

    rc = cfg["relative_strength"]
    max_tage = cfg["journal"]["max_hold_days"]
    max_trail = cfg["journal"].get("max_hold_days_trailing", 120)
    trail_atr = cfg["plan"].get("trail_atr", 3.0)
    gebuehr, schlupf = journal.kosten_cfg(cfg)
    a = cfg["account"]
    cfg_bt = copy.deepcopy(cfg)
    cfg_bt["plan"]["atr_mult"] = START_ATR
    cfg_bt["account"]["size_eur"] = 1e12          # Stückzahl spielt für die Planprüfung keine Rolle
    trades = []
    for s, (u, d) in frames.items():
        _, _, p = signals.paare(d)
        tage = np.where(p.values.any(axis=1))[0]
        for v in VARIANTEN:
            min_pct = v.get("min_pct", rc["min_percentile"])
            trail = trail_atr if v["exit"] == "nachgezogen" else None
            frei_ab = 0
            for i in tage:
                if i < max(frei_ab, 260) or i + 1 >= len(d):
                    continue
                datum = d.index[i]
                sc = reg_score.get(datum, np.nan)
                if sc != sc:
                    continue
                faktor, stufe = regime.stufe(sc, cfg)
                if faktor == 0 or (v.get("nur_stark") and faktor < 1):
                    continue
                paar = p.columns[p.iloc[i].values][0].split("|")
                rsp = rs_perz.at[datum, s] if datum in rs_perz.index else np.nan
                if not rsp >= min_pct:
                    continue
                pl = plan.erstellen(d.iloc[i], cfg_bt, faktor)
                if not pl["ok"]:
                    continue
                einstieg = d["open"].iloc[i + 1]
                if einstieg <= pl["stop"]:
                    continue
                res = journal.simulieren(d, i + 1, pl["stop"], pl["ziel"], max_trail if trail else max_tage, trail)
                if not res:
                    continue
                j, preis, grund = res
                r_stk = einstieg - pl["stop"]
                stueck = max(1, math.floor(a["size_eur"] * a["risk_pct"] / 100 * faktor / r_stk))
                k = 2 * gebuehr + stueck * (einstieg + preis) * schlupf
                trades.append({"datum": datum, "symbol": s, "setup": paar[0], "ausloeser": paar[1],
                               "variante": v["name"], "regime": stufe, "status": grund, "tage": j - i,
                               "r_brutto": (preis - einstieg) / r_stk,
                               "r": (stueck * (preis - einstieg) - k) / (stueck * r_stk)})
                frei_ab = j + 1
    print(f"  {len(trades)} simulierte Trades")
    return trades


def ausgabe(t, titel, nach=("setup", "ausloeser")):
    print(f"\n{titel}")
    stats = journal.statistik(t, nach=nach)
    for s in stats:
        print(f"  {s['gruppe']}: {s['n']} Trades, Treffer {zahl(100 * s['treffer'], 0)} %, "
              f"Ø {zahl(s['r_schnitt'])}R, Summe {zahl(s['r_summe'], 1)}R")
    return stats


def lauf(region_arg="ALL"):
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    signals.aktivieren(cfg)
    data.LANG = True
    uni = universe.laden()
    regionen = list(cfg["regions"]) if region_arg == "ALL" else [region_arg]
    alle = []
    for r in regionen:
        alle += [dict(t, region=r) for t in region_test(cfg, r, uni)]
    data.meta_speichern()
    out = {"stand": dt.date.today().isoformat(), "hinweis": __doc__.split("Grenzen:")[1].strip()}
    if not alle:
        print("Keine Trades.")
        json.dump(out, open("docs/backtest.json", "w"), ensure_ascii=False)
        return
    t = pd.DataFrame(alle).sort_values("datum")
    grenze = t[t["variante"] == VARIANTEN[0]["name"]]["datum"].quantile(0.7)
    out["grenze"] = str(pd.Timestamp(grenze).date())
    ent, pr = t[t["datum"] < grenze], t[t["datum"] >= grenze]
    out["varianten_entwicklung"] = ausgabe(ent, f"Varianten, Entwicklung bis {out['grenze']} (nach Kosten)", nach=("variante",))
    out["varianten_pruefung"] = ausgabe(pr, f"Varianten, ungesehene Prüfung ab {out['grenze']} (nach Kosten)", nach=("variante",))
    for v in VARIANTEN:
        x = pr[pr["variante"] == v["name"]]
        if not len(x):
            print(f"  {v['name']}: keine Trades im Prüfzeitraum")
            continue
        g = x[x["r"] > 0]["r"]
        print(f"  {v['name']}: Ø Haltedauer {x['tage'].mean():.0f} Tage, Ø Gewinner {zahl(g.mean() if len(g) else 0, 2)}R, "
              f"bester Trade {zahl(x['r'].max(), 1)}R")
    out["entwicklung"] = ausgabe(ent[ent["variante"] == VARIANTEN[0]["name"]], "Kombinationen, Entwicklung (Variante A)")
    out["pruefung"] = ausgabe(pr[pr["variante"] == VARIANTEN[0]["name"]], "Kombinationen, Prüfung (Variante A)")
    out["pruefung_b"] = ausgabe(pr[pr["variante"] == VARIANTEN[1]["name"]], "Kombinationen, Prüfung (Variante B)")
    out["regime"] = journal.statistik(pr, nach=("variante", "regime"))
    json.dump(out, open("docs/backtest.json", "w"), ensure_ascii=False, default=str)
    zeilen = [f"Backtest {region_arg} nach Kosten, Start-Stop {START_ATR:g} ATR, Prüfzeitraum ab {out['grenze']}"]
    for x in out["varianten_pruefung"]:
        if x["gruppe"] != "Gesamt":
            zeilen.append(f"{x['gruppe']}: {x['n']} Trades, Treffer {zahl(100 * x['treffer'], 0)} %, Ø {zahl(x['r_schnitt'])}R")
    zeilen.append("Ohne Fundamental- und Makrofilter, heutige Indexmitglieder (schönt das Ergebnis).")
    alert.senden("\n".join(zeilen))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--region", default="ALL")
    lauf(p.parse_args().region or "ALL")
