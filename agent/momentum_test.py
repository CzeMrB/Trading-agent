"""Backtest einer Momentum-Strategie (nur Test, ändert nichts am täglichen Scan).

Regeln, vor dem Test festgelegt:
- An jedem Monatsende Rangliste nach Kursgewinn der letzten 12 Monate ohne den letzten Monat.
- Die N stärksten halten (N = 10 und 20), freie Plätze zur nächsten Eröffnung zu gleichen Teilen kaufen,
  was nicht mehr unter den N stärksten ist, verkaufen. Gehaltenes wird nicht umgeschichtet.
- Marktfilter: liegt der Markt-ETF der Region unter seinem 200-Tage-Schnitt, wird dort nichts gehalten.
- Start mit dem Depot aus config.yaml, je Order Gebühr und Slippage wie dort, Bruchstücke erlaubt,
  ohne Steuern, Geld ohne Zinsen.

Dazu Stufe für Stufe die Regeln des Papierdepots (momentum.py): Mindestumsatz am Stichtag, Obergrenze je Branche,
Beträge nach Schwankung, nachgezogener Stop. Die Weite des Stops wird nur mit den Jahren bis 2020 gewählt, die Jahre
danach prüfen die Wahl. Gewinnwachstum und Schätzungen fehlen, weil es dazu keine alten kostenlosen Daten gibt.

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
from .momentum import auswahl, betraege, branche

STOPS = [3, 5, 8]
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


def simulieren_regeln(k, rang, stichtage, vola, branchen, mc, stop_atr, kapital, gebuehr, schlupf):
    """Wie momentum.lauf über die ganze Zeit. k: Felder open, high, low, close, atr als Tabellen (Tage mal Aktien),
    rang: Rangliste je Stichtag. Rückgabe: Wert je Tag, Orders, größter Branchenanteil und Baranteil je Tag."""
    tage, sp = k["close"].index, {s: i for i, s in enumerate(k["close"].columns)}
    o, h, l, c, atr = (k[x].values for x in ("open", "high", "low", "close", "atr"))
    c_voll = k["close"].ffill().values
    bar, halten, orders, plan_ = float(kapital), {}, 0, None
    wert, klumpen, bares, am_stop = [], [], [], 0
    for i, tag in enumerate(tage):
        if plan_ is not None:
            for s in [x for x in halten if x not in plan_]:
                preis = o[i, sp[s]] if o[i, sp[s]] == o[i, sp[s]] else c_voll[i, sp[s]]
                bar += halten.pop(s)["stk"] * preis * (1 - schlupf) - gebuehr
                orders += 1
            bestand = {s: p["stk"] * c_voll[i - 1, sp[s]] for s, p in halten.items()}
            ziel = [s for s in plan_ if s in halten or o[i, sp[s]] == o[i, sp[s]]]
            for s, e in betraege(ziel, bestand, vola.loc[tage[i - 1]].to_dict(), bar, branchen.get, mc).items():
                preis = o[i, sp[s]]
                a = k["atr_voll"].values[i - 1, sp[s]]
                halten[s] = {"stk": (e - gebuehr) / (preis * (1 + schlupf)), "hoch": 0.0,
                             "stop": preis - stop_atr * a if stop_atr else 0.0}
                bar -= e
                orders += 1
            plan_ = None
        if stop_atr:
            for s in list(halten):
                p, j = halten[s], sp[s]
                if c[i, j] != c[i, j]:
                    continue
                if o[i, j] <= p["stop"] or l[i, j] <= p["stop"]:
                    bar += p["stk"] * min(o[i, j], p["stop"]) * (1 - schlupf) - gebuehr
                    orders += 1
                    am_stop += 1
                    del halten[s]
                    continue
                p["hoch"] = max(p["hoch"], c[i, j])
                p["stop"] = max(p["stop"], p["hoch"] - stop_atr * atr[i, j])
        je = {}
        for s, p in halten.items():
            je[branchen[s]] = je.get(branchen[s], 0) + p["stk"] * c_voll[i, sp[s]]
        gesamt = bar + sum(je.values())
        wert.append(gesamt)
        klumpen.append(max(je.values(), default=0) / gesamt)
        bares.append(bar / gesamt)
        if tag in stichtage:
            plan_ = auswahl(rang[tag], branchen.get, mc)
    f = lambda x: pd.Series(x, index=tage)
    return f(wert), orders, f(klumpen), f(bares), am_stop


def kennzahlen(reihe, ab, bis=None):
    x = reihe[(reihe.index >= ab) & (reihe.index <= (bis or reihe.index[-1]))].dropna()
    if len(x) < 250:
        return None
    jahre = (x.index[-1] - x.index[0]).days / 365.25
    return {"pro_jahr": float((x.iloc[-1] / x.iloc[0]) ** (1 / jahre) - 1),
            "rueckgang": float((1 - x / x.cummax()).max()),
            "schwankung": float(x.pct_change().std() * 252 ** 0.5)}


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
    felder, branchen, umsatz_ok = {x: {} for x in ("open", "high", "low", "close", "atr")}, {}, {}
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
            namen[s], branchen[s] = u.get("name") or s, branche(u.get("sector"))
            for x in felder:
                felder[x][s] = d[x]
            umsatz_ok[s] = d["umsatz20"] >= cfg["regions"][region]["min_turnover_eur"]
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

    # Regeln des Papierdepots, Stufe für Stufe
    mc = cfg["momentum"]
    k = {x: pd.DataFrame(f).reindex(roh.index) for x, f in felder.items()}
    k["atr_voll"] = k["atr"].ffill()
    vola = schluss.pct_change(fill_method=None).rolling(mc["vola_tage"]).std()
    liquide = pd.DataFrame(umsatz_ok).reindex(index=roh.index, columns=roh.columns).ffill().fillna(False).astype(bool)
    def rangliste(frei):
        return {t: list(punkte.loc[t].where(frei.loc[t]).dropna().sort_values(ascending=False).index) for t in stichtage}
    alle, umsatz = rangliste(markt_ok), rangliste(markt_ok & liquide)
    gleich = pd.DataFrame(1.0, index=vola.index, columns=vola.columns)
    offen_ = {**mc, "max_branche_pct": None, "max_position_pct": 100}
    stufen = [("Neu gerechnet, noch ohne neue Regeln", alle, gleich, offen_, None),
              ("+ Mindestumsatz", umsatz, gleich, offen_, None),
              ("+ Branchengrenze", umsatz, gleich, mc, None),
              ("+ Gewichtung nach Schwankung", umsatz, vola, mc, None)]
    stufen += [(f"+ Stop {x} ATR", umsatz, vola, mc, x) for x in STOPS]
    stufen += [(f"Nur Stop {x} ATR", alle, gleich, offen_, x) for x in STOPS]
    zusatz = {}
    for titel, rang, v, regeln, stop in stufen:
        reihen[titel], orders[titel], klumpen, bares, am_stop = simulieren_regeln(
            k, rang, stichtage, v, branchen, regeln, stop, kapital, gebuehr, schlupf)
        ab = klumpen.index >= pd.Timestamp(AB[0])
        zusatz[titel] = {"groesste_branche": float(klumpen[ab].mean()), "groesste_branche_max": float(klumpen[ab].max()),
                         "bar": float(bares[ab].mean()), "am_stop": am_stop}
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
        z["bis2020"] = kennzahlen(r, start, pd.Timestamp("2020-12-31"))
        z.update(zusatz.get(titel, {}))
        z["jahre"] = {j: jahr(r, j) for j in (2008, 2011, 2018, 2020, 2022, 2025, 2026)}
        x = r.dropna()
        z["zwei_monate"] = float(x.iloc[-1] / x.iloc[-43] - 1)
        if titel in orders:
            z["orders_je_jahr"] = orders[titel] / ((r.index[-1] - r.index[0]).days / 365.25)
            z["endstand"] = float(r.iloc[-1])
        out["zeilen"].append(z)

    p = lambda v: "–" if v is None or v != v else f"{zahl(100 * v, 1)} %"
    for z in out["zeilen"]:
        teile = [f"ab {a[:4]}: {p(z[a[:4]]['pro_jahr'])} p.a., Rückgang {p(z[a[:4]]['rueckgang'])}, Schwankung {p(z[a[:4]]['schwankung'])}"
                 for a in AB if z[a[:4]]]
        b = z["bis2020"]
        teile.append(f"bis 2020: {p(b['pro_jahr'])} p.a., Rückgang {p(b['rueckgang'])}, Schwankung {p(b['schwankung'])}")
        if "bar" in z:
            teile.append(f"größte Branche im Schnitt {p(z['groesste_branche'])}, höchstens {p(z['groesste_branche_max'])}, "
                         f"bar {p(z['bar'])}, {z['am_stop']} mal Stop")
        print(f"ERGEBNIS {z['name']}: " + " | ".join(teile))
        print("ERGEBNIS    Jahre " + ", ".join(f"{j}: {p(v)}" for j, v in z["jahre"].items()) +
              f", letzte 2 Monate: {p(z['zwei_monate'])}" +
              (f", {zahl(z['orders_je_jahr'], 0)} Orders je Jahr" if "orders_je_jahr" in z else ""))
    out["spitze"] = [namen[s] for s in aktuell["Momentum 20"]]
    print("ERGEBNIS Aktuelle Spitze (Stand letztes Monatsende): " + ", ".join(out["spitze"]))
    json.dump(out, open("docs/momentum.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    lauf()
