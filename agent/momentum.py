"""Zweites Papierdepot: Momentum. Kein echtes Geld, unabhängig vom Ausbruch-Depot.

Gleiche Regeln wie im Test (momentum_test.py, Variante 20 mit Marktfilter): Rangliste am Monatsende,
Umschichten zur Eröffnung des nächsten Handelstags. Gebucht wird am Abend dieses Tages.
Bestände werden als eingesetzte Euro je Kauftag gemerkt, so stören Splits und Dividenden nicht.
"""
import json
import os

import pandas as pd
import yaml

from . import alert, data, journal, markt, signals, universe
from .fmt import zahl

STAND = "data/momentum.json"
SEITE = "docs/momentum_depot.json"


def lauf():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    mc = cfg["momentum"]
    n = mc["anzahl"]
    data.konfigurieren(cfg)
    signals.aktivieren(cfg)
    uni = universe.laden()
    st = json.load(open(STAND, encoding="utf-8")) if os.path.exists(STAND) else {
        "kasse": float(cfg["account"]["size_eur"]), "halten": {}, "stichtag": "", "orders": 0,
        "verlauf": [], "protokoll": []}

    opens, closes, ueber, etfs, namen = {}, {}, {}, {}, {}
    for region in markt.handelsregionen(cfg):
        bench_d, _, frames, _ = markt.laden(cfg, region, uni)
        if bench_d is None or not frames:
            print(f"Momentum: {region} ohne Daten, heute keine Buchung")
            return
        etfs[region] = bench_d["close"]
        stark = bench_d["close"] > bench_d["sma200"]
        for s, (u, d) in frames.items():
            opens[s], closes[s] = d["open"], d["close"]
            namen[s] = u.get("name") or s
            ueber[s] = stark.reindex(d.index.union(stark.index)).ffill().reindex(d.index)
    # Gehaltene Werte, die heute aus dem Filter fallen, trotzdem bewerten
    for s, h in st["halten"].items():
        if s not in closes:
            df = markt._eur(s)
            if df is not None:
                opens[s], closes[s] = df["open"], df["close"]
            namen[s] = h["name"]
    data.meta_speichern()

    roh = pd.DataFrame(closes).sort_index()
    oeffnung = pd.DataFrame(opens).reindex(roh.index)
    schluss = roh.ffill()
    punkte = schluss.shift(21) / schluss.shift(252) - 1
    handelbar = roh.notna() | roh.shift(1).notna() | roh.shift(2).notna()
    frei = pd.DataFrame(ueber).reindex(index=roh.index, columns=roh.columns).ffill().fillna(False).astype(bool)
    punkte = punkte.where(handelbar & frei)

    gebuehr, schlupf = journal.kosten_cfg(cfg)

    def stueck(s, h):
        return (h["einsatz"] - gebuehr) / (oeffnung.at[pd.Timestamp(h["datum"]), s] * (1 + schlupf))

    def wert_von(s, h, tag):
        if s in schluss and pd.Timestamp(h["datum"]) in oeffnung.index:
            v = stueck(s, h) * schluss.at[tag, s]
            if v == v:
                h["wert"] = float(v)
        return h.get("wert", h["einsatz"])

    monat = pd.Series(roh.index, index=roh.index).groupby([roh.index.year, roh.index.month]).max()
    fertig = [t for t in monat.iloc[:-1] if t >= pd.Timestamp(mc["start"]) and str(t.date()) > st["stichtag"]]
    if fertig:
        stichtag = fertig[-1]
        tag = roh.index[roh.index > stichtag][0]
        x = punkte.loc[stichtag].dropna()
        ziel = list(x.sort_values(ascending=False).head(n).index)
        verkauft, gekauft = [], []
        for s in [s for s in st["halten"] if s not in ziel]:
            h = st["halten"].pop(s)
            preis = oeffnung.at[tag, s] if s in oeffnung else float("nan")
            erloes = stueck(s, h) * preis * (1 - schlupf) - gebuehr if preis == preis else h.get("wert", h["einsatz"])
            st["kasse"] += float(erloes)
            st["orders"] += 1
            verkauft.append(f"{h['name']} ({zahl(100 * (erloes / h['einsatz'] - 1), 1)} %)")
        neu = [s for s in ziel if s not in st["halten"] and oeffnung.at[tag, s] == oeffnung.at[tag, s]]
        offen = n - len(st["halten"])
        je = st["kasse"] / offen if offen > 0 else 0
        for s in neu[:offen]:
            if je <= 2 * gebuehr:
                break
            st["halten"][s] = {"name": namen[s], "datum": str(tag.date()), "einsatz": je}
            st["kasse"] -= je
            st["orders"] += 1
            gekauft.append(namen[s])
        st["stichtag"] = str(stichtag.date())
        st["protokoll"].append({"datum": str(tag.date()), "gekauft": gekauft, "verkauft": verkauft})
        if gekauft or verkauft:
            alert.senden("Momentum-Papierdepot (kein echtes Geld)\n" +
                         f"Umschichtung zur Eröffnung am {tag:%d.%m.%Y}\n" +
                         f"Gekauft: {', '.join(gekauft) or 'nichts'}\n" +
                         f"Verkauft: {', '.join(verkauft) or 'nichts'}")

    heute = roh.index[-1]
    positionen = []
    for s, h in st["halten"].items():
        v = wert_von(s, h, heute)
        kurs = float(schluss.at[heute, s]) if s in schluss else None      # Grundlage für den Zwischenstand auf der Seite
        positionen.append({"s": s, "kurs": kurs if kurs == kurs else None, "name": h["name"], "seit": h["datum"], "wert": v, "plus": v / h["einsatz"] - 1})
    gesamt = st["kasse"] + sum(p["wert"] for p in positionen)
    start = pd.Timestamp(mc["start"])
    sp = etfs["US"]
    sp_seit = float(sp.iloc[-1] / sp[sp.index <= start].iloc[-1] - 1)
    st["verlauf"] = [z for z in st["verlauf"] if z["d"] != str(heute.date())] + [
        {"d": str(heute.date()), "wert": round(gesamt, 2), "sp": round(sp_seit, 4)}]
    # Vorschau: Rangliste nach dem heutigen Stand, gekauft wird erst nach dem Monatsende
    rang = punkte.iloc[-1].dropna().sort_values(ascending=False).head(n)
    vorschau = [{"name": namen[s], "plus": float(v)} for s, v in rang.items()]
    json.dump(st, open(STAND, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"stand": str(heute.date()), "start": mc["start"], "startwert": cfg["account"]["size_eur"],
               "wert": gesamt, "kasse": st["kasse"], "sp500": sp_seit, "anzahl": n, "orders": st["orders"],
               "gekauft_einmal": bool(st["protokoll"]), "vorschau": vorschau, "verlauf": st["verlauf"],
               "positionen": sorted(positionen, key=lambda p: -p["plus"])},
              open(SEITE, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"Momentum-Papierdepot: {zahl(gesamt, 0)} €, {len(positionen)} Positionen")


if __name__ == "__main__":
    lauf()
