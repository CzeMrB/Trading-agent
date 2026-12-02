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
    gebuehr, schlupf = journal.kosten_cfg(cfg)
    mults = (cfg.get("backtest") or {}).get("atr_mults") or [2.0, 2.5, 3.0]
    a = cfg["account"]
    trades = []
    for s, (u, d) in frames.items():
        _, _, p = signals.paare(d)
        rs_up = ind.rs_steigt(d["close"], bc)
        tage = np.where(p.values.any(axis=1))[0]
        for m in mults:
            cfg_bt = copy.deepcopy(cfg)
            cfg_bt["plan"]["atr_mult"] = m
            cfg_bt["account"]["size_eur"] = 1e12      # Stückzahl spielt für die Planprüfung keine Rolle
            frei_ab = 0
            for i in tage:
                if i < max(frei_ab, 260) or i + 1 >= len(d):
                    continue
                datum = d.index[i]
                sc = reg_score.get(datum, np.nan)
                if sc != sc:
                    continue
                faktor, stufe = regime.stufe(sc, cfg)
                if faktor == 0:
                    continue
                paar = p.columns[p.iloc[i].values][0].split("|")
                rsp = rs_perz.at[datum, s] if datum in rs_perz.index else np.nan
                turn = paar[0] == "Turnaround" and rc["turnaround_exempt"] and bool(rs_up.iloc[i])
                if not (rsp >= rc["min_percentile"] or turn):
                    continue
                pl = plan.erstellen(d.iloc[i], cfg_bt, faktor)
                if not pl["ok"]:
                    continue
                einstieg = d["open"].iloc[i + 1]
                if einstieg <= pl["stop"]:
                    continue
                res = journal.simulieren(d, i + 1, pl["stop"], pl["ziel"], max_tage)
                if not res:
                    continue
                j, preis, grund = res
                r_stk = einstieg - pl["stop"]
                stueck = max(1, math.floor(a["size_eur"] * a["risk_pct"] / 100 * faktor / r_stk))
                k = 2 * gebuehr + stueck * (einstieg + preis) * schlupf
                trades.append({"datum": datum, "symbol": s, "setup": paar[0], "ausloeser": paar[1],
                               "atr": f"{m:g} ATR", "regime": stufe, "status": grund,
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
    aktuell = f"{cfg['plan']['atr_mult']:g} ATR"
    basis = t[t["atr"] == aktuell] if (t["atr"] == aktuell).any() else t
    grenze = basis["datum"].quantile(0.7)
    out["grenze"] = str(pd.Timestamp(grenze).date())
    out["atr_aktuell"] = aktuell
    out["entwicklung"] = ausgabe(basis[basis["datum"] < grenze], f"Entwicklung bis {out['grenze']} ({aktuell}, nach Kosten)")
    out["pruefung"] = ausgabe(basis[basis["datum"] >= grenze], f"Ungesehene Prüfung ab {out['grenze']} ({aktuell}, nach Kosten)")
    out["atr_entwicklung"] = ausgabe(t[t["datum"] < grenze], "Stop-Abstand im Vergleich, Entwicklung", nach=("atr",))
    out["atr_pruefung"] = ausgabe(t[t["datum"] >= grenze], "Stop-Abstand im Vergleich, Prüfung", nach=("atr",))
    pr = basis[basis["datum"] >= grenze]
    print(f"\nKosten in der Prüfung: im Schnitt {zahl((pr['r_brutto'] - pr['r']).mean())}R pro Trade")
    out["regime"] = journal.statistik(basis, nach=("regime",))
    out["region"] = journal.statistik(basis, nach=("region",))
    json.dump(out, open("docs/backtest.json", "w"), ensure_ascii=False, default=str)
    zeilen = [f"Backtest {region_arg} nach Kosten, Prüfzeitraum ab {out['grenze']}", f"Kombinationen ({aktuell}):"]
    for x in out["pruefung"]:
        zeilen.append(f"{x['gruppe']}: {x['n']}, Treffer {zahl(100 * x['treffer'], 0)} %, Ø {zahl(x['r_schnitt'])}R")
    zeilen.append("Stop-Abstand:")
    for x in out["atr_pruefung"]:
        if x["gruppe"] != "Gesamt":
            zeilen.append(f"{x['gruppe']}: {x['n']}, Treffer {zahl(100 * x['treffer'], 0)} %, Ø {zahl(x['r_schnitt'])}R")
    zeilen.append("Ohne Fundamental- und Makrofilter, heutige Indexmitglieder (schönt das Ergebnis).")
    alert.senden("\n".join(zeilen))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--region", default="ALL")
    lauf(p.parse_args().region or "ALL")
