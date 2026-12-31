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

from . import alert, data, depot, indicators as ind, journal, markt, plan, regime, signals, universe
from .fmt import zahl


START_ATR = 2.5
VARIANTEN = [
    {"name": "A Standard, Ziel 2,5R", "exit": "ziel"},
    {"name": "B Standard, nachgezogen", "exit": "nachgezogen"},
    {"name": "C Streng, Ziel 2,5R", "exit": "ziel", "min_pct": 80, "nur_stark": True},
    {"name": "D Streng, nachgezogen", "exit": "nachgezogen", "min_pct": 80, "nur_stark": True},
]


def region_test(cfg, region, uni, kandidaten):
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
    max_tage = cfg["journal"].get("max_hold_days", 30)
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
                # Gleiche Regeln wie live (Ausstiegsart aus config.yaml) für die Depot-Simulation
                if v["exit"] == cfg["plan"].get("exit", "ziel") and not v.get("min_pct") and not v.get("nur_stark"):
                    n = depot.stueckzahl(a["size_eur"] * a["risk_pct"] / 100 * faktor, r_stk, einstieg, cfg)
                    if n < 1:
                        continue
                    netto = n * (preis - einstieg) - (2 * gebuehr + n * (einstieg + preis) * schlupf)
                    pf = depot.pfad(d, i + 1, einstieg, pl["stop"], n, trail, d.index[j], netto)
                    kandidaten.append({"datum": datum, "ende": d.index[j], "symbol": s, "sektor": u.get("sector") or "",
                                       "rs": float(rsp), "einstieg": einstieg, "start_stop": pl["stop"], "stueck": n,
                                       "risiko": n * r_stk, "netto": netto, "r": netto / (n * r_stk), **pf})
    print(f"  {len(trades)} simulierte Trades")
    return trades


def ausgabe(t, titel, nach=("setup", "ausloeser")):
    print(f"\n{titel}")
    stats = journal.statistik(t, nach=nach)
    for s in stats:
        print(f"  {s['gruppe']}: {s['n']} Trades, Treffer {zahl(100 * s['treffer'], 0)} %, "
              f"Ø {zahl(s['r_schnitt'])}R, Summe {zahl(s['r_summe'], 1)}R")
    return stats


def depot_vergleich(kandidaten, cfg, grenze):
    """Alle Signale in einem gemeinsamen Depot, einmal ohne und einmal mit Risikolimit."""
    start = cfg["account"]["size_eur"]
    out = []
    for titel, mit in (("ohne Limit", False), ("mit Limit", True)):
        g = depot.simulieren(kandidaten, cfg, mit)
        for zeitraum, ab in (("gesamt", None), ("Prüfung", grenze)):
            x = [k for k in g if ab is None or k["datum"] >= ab]
            if not x:
                continue
            stand = start + depot.kurve([k["pnl"] for k in x], [True] * len(x))
            tage = max((stand.index[-1] - stand.index[0]).days, 1)
            gewinn = sum(k["netto"] for k in x)
            out.append({"gruppe": f"{titel}, {zeitraum}", "n": len(x), "r_schnitt": float(np.mean([k["r"] for k in x])),
                        "eur": float(gewinn), "eur_je_jahr": float(gewinn / tage * 365),
                        "rueckgang": depot.max_rueckgang(stand)})
    return out


def depot_zeile(z):
    return (f"{z['gruppe']}: {z['n']} Trades, Ø {zahl(z['r_schnitt'])}R, {zahl(z['eur'], 0)} € "
            f"({zahl(z['eur_je_jahr'], 0)} € je Jahr), größter Rückgang {zahl(100 * z['rueckgang'], 1)} %")


def lauf(region_arg="ALL"):
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    signals.aktivieren(cfg)
    data.LANG = True
    uni = universe.laden()
    regionen = markt.handelsregionen(cfg) if region_arg == "ALL" else region_arg.split(",")
    alle, kandidaten = [], []
    for r in regionen:
        alle += [dict(t, region=r) for t in region_test(cfg, r, uni, kandidaten)]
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
    out["depot"] = depot_vergleich(kandidaten, cfg, pd.Timestamp(out["grenze"]))
    gesamt, je_sektor = depot.limits(cfg)
    print(f"\nGemeinsames Depot {cfg['account']['size_eur']} €, Limit {gesamt:g} % gesamt, {je_sektor:g} % je Branche")
    for z in out["depot"]:
        print("  " + depot_zeile(z))
    json.dump(out, open("docs/backtest.json", "w"), ensure_ascii=False, default=str)
    zeilen = [f"Backtest {region_arg} nach Kosten, Start-Stop {START_ATR:g} ATR, Prüfzeitraum ab {out['grenze']}"]
    for x in out["varianten_pruefung"]:
        if x["gruppe"] != "Gesamt":
            zeilen.append(f"{x['gruppe']}: {x['n']} Trades, Treffer {zahl(100 * x['treffer'], 0)} %, Ø {zahl(x['r_schnitt'])}R")
    zeilen.append(f"\nGemeinsames Depot, Limit {gesamt:g} % gesamt und {je_sektor:g} % je Branche:")
    zeilen += [depot_zeile(z) for z in out["depot"]]
    zeilen.append("Ohne Fundamental- und Makrofilter, heutige Indexmitglieder (schönt das Ergebnis).")
    alert.senden("\n".join(zeilen))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--region", default="ALL")
    lauf(p.parse_args().region or "ALL")
