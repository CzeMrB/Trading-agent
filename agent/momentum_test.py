"""Backtest einer Momentum-Strategie (nur Test, ändert nichts am täglichen Scan).

Regeln, vor dem Test festgelegt:
- An jedem Monatsende Rangliste nach Kursgewinn der letzten 12 Monate ohne den letzten Monat.
- Die N stärksten halten (N = 10 und 20), freie Plätze zur nächsten Eröffnung zu gleichen Teilen kaufen,
  was nicht mehr unter den N stärksten ist, verkaufen. Gehaltenes wird nicht umgeschichtet.
- Marktfilter: liegt der Markt-ETF der Region unter seinem 200-Tage-Schnitt, wird dort nichts gehalten.
- Start mit dem Depot aus config.yaml, je Order Gebühr und Slippage wie dort, Bruchstücke erlaubt,
  ohne Steuern, Geld ohne Zinsen.

Grenzen: nur heutige Indexmitglieder. Das schönt gerade Momentum stark, deshalb steht der
Durchschnitt aller getesteten Aktien (gleiche Schönung) als Vergleich daneben.
"""
import datetime as dt
import json

import numpy as np
import pandas as pd
import yaml

from . import data, journal, markt, signals, universe
from .fmt import zahl

AB = ["2006-01-01", "2021-01-01"]


def simulieren(oeffnung, schluss, punkte, frei, stichtage, n, kapital, gebuehr, schlupf):
    tage = schluss.index
    bar, halten, wert, orders, gewaehlt = float(kapital), {}, [], 0, []
    plan_ = None
    for i, tag in enumerate(tage):
        if plan_ is not None:
            for s in [x for x in halten if x not in plan_]:
                preis = oeffnung.at[tag, s]
                if preis != preis:
                    preis = schluss.at[tag, s]
                bar += halten.pop(s) * preis * (1 - schlupf) - gebuehr
                orders += 1
            neu = [s for s in plan_ if s not in halten and oeffnung.at[tag, s] == oeffnung.at[tag, s]]
            offen = n - len(halten)
            je = bar / offen if offen > 0 else 0
            for s in neu[:offen]:
                if je <= gebuehr * 2 or bar < je - 1e-9:
                    break
                halten[s] = (je - gebuehr) / (oeffnung.at[tag, s] * (1 + schlupf))
                bar -= je
                orders += 1
            plan_ = None
        wert.append(bar + sum(m * schluss.at[tag, s] for s, m in halten.items()))
        if tag in stichtage:
            x = punkte.loc[tag].where(frei.loc[tag]).dropna()
            gewaehlt = list(x.sort_values(ascending=False).head(n).index)
            plan_ = gewaehlt
    return pd.Series(wert, index=tage), orders, gewaehlt


def kennzahlen(reihe, ab):
    x = reihe[reihe.index >= ab].dropna()
    if len(x) < 250:
        return None
    jahre = (x.index[-1] - x.index[0]).days / 365.25
    return {"pro_jahr": float((x.iloc[-1] / x.iloc[0]) ** (1 / jahre) - 1),
            "rueckgang": float((1 - x / x.cummax()).max())}


def jahr(reihe, j):
    ende = reihe[reihe.index.year <= j]
    davor = reihe[reihe.index.year < j]
    if not len(davor) or ende.index[-1].year != j:
        return None
    return float(ende.iloc[-1] / davor.iloc[-1] - 1)


def lauf():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    signals.aktivieren(cfg)
    data.LANG = True
    uni = universe.laden()
    opens, closes, ueber, etfs, namen = {}, {}, {}, {}, {}
    for region in markt.handelsregionen(cfg):
        bench_d, _, frames, _ = markt.laden(cfg, region, uni)
        if bench_d is None or not frames:
            print(f"{region}: keine Daten")
            continue
        print(f"{region}: {len(frames)} Werte")
        etfs[region] = bench_d["close"]
        stark = bench_d["close"] > bench_d["sma200"]
        for s, (u, d) in frames.items():
            opens[s], closes[s] = d["open"], d["close"]
            namen[s] = u.get("name") or s
            ueber[s] = stark.reindex(d.index.union(stark.index)).ffill().reindex(d.index)
    data.meta_speichern()
    roh = pd.DataFrame(closes).sort_index()
    oeffnung = pd.DataFrame(opens).reindex(roh.index)
    schluss = roh.ffill()
    punkte = schluss.shift(21) / schluss.shift(252) - 1
    handelbar = roh.notna() | roh.shift(1).notna() | roh.shift(2).notna()
    markt_ok = pd.DataFrame(ueber).reindex(roh.index).ffill().fillna(False).astype(bool)
    punkte = punkte.where(handelbar)
    immer = handelbar
    monat = pd.Series(roh.index, index=roh.index).groupby([roh.index.year, roh.index.month]).max()
    stichtage = set(monat.iloc[:-1])      # der laufende Monat ist noch nicht zu Ende
    stichtage = {t for t in stichtage if t >= pd.Timestamp(AB[0]) - pd.Timedelta(days=40)}

    kapital = cfg["account"]["size_eur"]
    gebuehr, schlupf = journal.kosten_cfg(cfg)
    reihen, orders, aktuell = {}, {}, {}
    for titel, n, frei in (("Momentum 10", 10, markt_ok), ("Momentum 20", 20, markt_ok),
                           ("Momentum 20 ohne Marktfilter", 20, immer)):
        reihen[titel], orders[titel], aktuell[titel] = simulieren(
            oeffnung, schluss, punkte, frei, stichtage, n, kapital, gebuehr, schlupf)
    start = pd.Timestamp(AB[0])
    reihen["Alle Aktien gleichgewichtet"] = (1 + roh.pct_change(fill_method=None).clip(-0.9, 3).mean(axis=1)).cumprod()
    reihen["S&P-500-ETF"] = etfs["US"].reindex(roh.index).ffill()
    reihen["DAX-ETF"] = etfs["DE"].reindex(roh.index).ffill()

    out = {"stand": dt.date.today().isoformat(), "zeilen": [], "hinweis": __doc__.split("Grenzen:")[1].strip()}
    for titel, r in reihen.items():
        r = r[r.index >= start]
        z = {"name": titel}
        for ab in AB:
            z[ab[:4]] = kennzahlen(r, pd.Timestamp(ab))
        z["jahre"] = {j: jahr(r, j) for j in (2008, 2011, 2018, 2020, 2022, 2025, 2026)}
        x = r.dropna()
        z["zwei_monate"] = float(x.iloc[-1] / x.iloc[-43] - 1)
        if titel in orders:
            z["orders_je_jahr"] = orders[titel] / ((r.index[-1] - r.index[0]).days / 365.25)
            z["endstand"] = float(r.iloc[-1])
        out["zeilen"].append(z)

    p = lambda v: "–" if v is None else f"{zahl(100 * v, 1)} %"
    for z in out["zeilen"]:
        teile = [f"ab {a[:4]}: {p(z[a[:4]]['pro_jahr'])} p.a., Rückgang {p(z[a[:4]]['rueckgang'])}" for a in AB if z[a[:4]]]
        print(f"ERGEBNIS {z['name']}: " + " | ".join(teile))
        print("ERGEBNIS    Jahre " + ", ".join(f"{j}: {p(v)}" for j, v in z["jahre"].items()) +
              f", letzte 2 Monate: {p(z['zwei_monate'])}" +
              (f", {zahl(z['orders_je_jahr'], 0)} Orders je Jahr" if "orders_je_jahr" in z else ""))
    out["spitze"] = [namen[s] for s in aktuell["Momentum 20"]]
    print("ERGEBNIS Aktuelle Spitze (Stand letztes Monatsende): " + ", ".join(out["spitze"]))
    json.dump(out, open("docs/momentum.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    lauf()
