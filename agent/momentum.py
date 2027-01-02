"""Zweites Papierdepot: Momentum. Kein echtes Geld, unabhängig vom Ausbruch-Depot.

Rangliste am Monatsende, Umschichten zur Eröffnung des nächsten Handelstags, gebucht am Abend dieses Tages.
Regeln (Werte in config.yaml, momentum); Auswahl und Beträge rechnet der Test in momentum_test.py mit denselben Funktionen:
- die stärksten Aktien über zwölf Monate ohne den letzten, nur wenn der Markt-ETF über seinem 200-Tage-Schnitt liegt,
- Mindestumsatz wie beim Autodepot (regions, min_turnover_eur),
- Gewinnwachstum und steigende Gewinnschätzungen (nicht im Test, alte Daten dazu fehlen),
- Obergrenze je Branche, Beträge nach Schwankung; der Bestand wird nicht nachgewichtet, Gewinner dürfen wachsen,
- nachgezogener Stop, das Geld bleibt danach bis zum nächsten Monatswechsel in bar.
Bestände werden als eingesetzte Euro je Kauftag gemerkt, so stören Splits und Dividenden nicht.
"""
import json
import os

import numpy as np
import pandas as pd
import yaml

from . import alert, data, fundamentals, indicators as ind, journal, markt, signals, universe
from .fmt import zahl

STAND = "data/momentum.json"
SEITE = "docs/momentum_depot.json"

# Die Branchen der deutschen Indizes sind Freitext. Der erste Treffer gewinnt, die Namen selbst gehen vor.
BRANCHEN = [
    ("Industrials", ("energy technology", "personnel", "printing")),
    ("Healthcare", ("medical", "biotech", "pharma")),
    ("Technology", ("software", "semiconductor", "computer", "information security", "it services", "it and")),
    ("Utilities", ("renewable",)),
    ("Energy", ("energy",)),
    ("Real Estate", ("real estate",)),
    ("Financial Services", ("financial", "bank", "insurance", "investment", "private equity")),
    ("Communication Services", ("telecommunication", "media", "publishing")),
    ("Basic Materials", ("materials", "chemi", "steel", "metal", "mining")),
    ("Consumer Defensive", ("food", "cosmetics", "meal kit", "consumer goods")),
    ("Consumer Cyclical", ("automotive", "apparel", "clothing", "commerce", "retail", "tourism", "sport", "leisure",
                           "delivery", "car rental", "packaging")),
    ("Industrials", ("industr", "aerospace", "defence", "airline", "airport", "engineering", "machinery", "manufacturing",
                     "construction", "logistic", "distribution", "conglomerate", "rail", "waste", "equipment")),
]


def branche(text):
    """Einheitliche Branche (Yahoo-Name) zu einer Angabe aus universe.csv, leer wenn unbekannt."""
    t = (text or "").lower().strip()
    if t == "it":
        return "Technology"
    namen = {n.lower(): n for n, _ in BRANCHEN}
    return namen.get(t) or next((n for n, w in BRANCHEN if any(x in t for x in w)), "")


def auswahl(rang, branche_von, mc, passt=lambda s: True):
    """Aus der Rangliste (stärkste zuerst) die Zielaktien. Je Branche höchstens so viele, wie bei gleichen Teilen
    in die Obergrenze passen. Aktien ohne bekannte Branche zählen zusammen als eine."""
    n = mc["anzahl"]
    je = max(1, int(n * mc["max_branche_pct"] / 100 + 1e-9)) if mc.get("max_branche_pct") else n
    ziel, zaehler = [], {}
    for s in rang:
        if len(ziel) == n:
            break
        if zaehler.get(branche_von(s), 0) < je and passt(s):
            ziel.append(s)
            zaehler[branche_von(s)] = zaehler.get(branche_von(s), 0) + 1
    return ziel


def betraege(ziel, bestand, vola, kasse, branche_von, mc):
    """Kaufbeträge in Euro für die Zielaktien, die noch nicht im Bestand (Aktie: Wert) sind."""
    neu = [s for s in ziel if s not in bestand]
    gesamt = kasse + sum(bestand.values())
    kehr = pd.Series({s: 1 / vola[s] if vola.get(s, 0) > 0 else np.nan for s in ziel}, dtype=float)
    kehr = kehr.fillna(kehr.min()).fillna(1.0)              # ohne Schwankungswert vorsichtig wie die wildeste
    anteil = (kehr / kehr.sum() * len(ziel) / mc["anzahl"]).clip(upper=mc["max_position_pct"] / 100)
    wunsch = {s: gesamt * anteil[s] for s in neu}
    faktor = min(1.0, kasse / sum(wunsch.values())) if neu else 0
    je_branche = {}
    for s, w in bestand.items():
        je_branche[branche_von(s)] = je_branche.get(branche_von(s), 0) + w
    grenze = gesamt * (mc.get("max_branche_pct") or 100) / 100
    out = {}
    for s in neu:
        b = branche_von(s)
        e = min(wunsch[s] * faktor, grenze - je_branche.get(b, 0))
        if e >= mc["min_kauf_eur"]:
            out[s] = e
            je_branche[b] = je_branche.get(b, 0) + e
    return out


def qualitaet(m):
    """True oder False, None ohne Daten. Gewinnwachstum: letztes Quartal mit Gewinn und besser als im Vorjahr.
    Schätzungen: Gewinnschätzung fürs laufende Jahr höher als vor 90 Tagen. Ein fehlender Wert zählt nicht dagegen."""
    if not m:
        return None
    paar = m.get("eps_paar")
    wachstum = paar[0] > 0 and paar[0] > paar[1] if paar else None if m["eps_wachstum"] is None else m["eps_wachstum"] > 0
    jetzt, vor = m["trend_jetzt"], m["trend_vor"]
    schaetzung = None if jetzt is None or vor is None else jetzt > vor
    bekannt = [x for x in (wachstum, schaetzung) if x is not None]
    return all(bekannt) if bekannt else None


class Pruefer:
    """Qualitätsfilter mit Abruf nur für Aktien, die in der Rangliste an der Reihe sind."""

    def __init__(self, aktiv, bestand, refresh_tage):
        self.aktiv, self.bestand, self.refresh, self.ergebnis = aktiv, bestand, refresh_tage, {}
        self.werte = {}

    def __call__(self, s):
        if not self.aktiv:
            return True
        if s not in self.ergebnis:
            js = fundamentals.laden(s, self.refresh)
            m = fundamentals.kennzahlen(js) if js else None
            self.ergebnis[s] = qualitaet(m)
            self.werte[s] = m and (m.get("eps_paar") or m["eps_wachstum"], (m["trend_vor"], m["trend_jetzt"]))
        ok = self.ergebnis[s]
        return s in self.bestand if ok is None else ok      # ohne Daten kein neuer Kauf, aber auch kein Verkauf

    def ausfall(self):
        """Yahoo liefert gerade kaum Fundamentaldaten: dann nichts umschichten."""
        e = list(self.ergebnis.values())
        return bool(e) and sum(x is None for x in e) > len(e) / 2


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

    kerzen, ueber, etfs, namen, branchen = {}, {}, {}, {}, {}
    for region in markt.handelsregionen(cfg):
        bench_d, _, frames, _ = markt.laden(cfg, region, uni)
        if bench_d is None or not frames:
            print(f"Momentum: {region} ohne Daten, heute keine Buchung")
            return
        etfs[region] = bench_d["close"]
        stark = bench_d["close"] > bench_d["sma200"]
        for s, (u, d) in frames.items():
            kerzen[s] = d
            namen[s], branchen[s] = u.get("name") or s, branche(u.get("sector"))
            ueber[s] = stark.reindex(d.index.union(stark.index)).ffill().reindex(d.index)
    # Gehaltene Werte, die heute aus dem Filter fallen, trotzdem bewerten
    for s, h in st["halten"].items():
        if s not in kerzen:
            df = markt._eur(s)
            if df is not None:
                kerzen[s] = ind.berechnen(df)
            namen[s] = h["name"]
        branchen[s] = h.get("branche", "")

    roh = pd.DataFrame({s: d["close"] for s, d in kerzen.items()}).sort_index()
    oeffnung = pd.DataFrame({s: d["open"] for s, d in kerzen.items()}).reindex(roh.index)
    schluss = roh.ffill()
    punkte = schluss.shift(21) / schluss.shift(252) - 1
    handelbar = roh.notna() | roh.shift(1).notna() | roh.shift(2).notna()
    frei = pd.DataFrame(ueber).reindex(index=roh.index, columns=roh.columns).ffill().fillna(False).astype(bool)
    punkte = punkte.where(handelbar & frei)
    vola = schluss.pct_change(fill_method=None).rolling(mc["vola_tage"]).std()

    gebuehr, schlupf = journal.kosten_cfg(cfg)
    trail = mc.get("stop_atr")

    def stueck(s, h):
        return (h["einsatz"] - gebuehr) / (oeffnung.at[pd.Timestamp(h["datum"]), s] * (1 + schlupf))

    def wert_von(s, h, tag):
        if s in schluss and pd.Timestamp(h["datum"]) in oeffnung.index:
            v = stueck(s, h) * schluss.at[tag, s]
            if v == v:
                h["wert"] = float(v)
        return h.get("wert", h["einsatz"])

    def start_stop(s, h):
        """(Kerzen, Index des Kauftags, erster Stop) oder None. Immer neu gerechnet, weil sich bereinigte Kurse ändern."""
        d = kerzen.get(s)
        if not trail or d is None or pd.Timestamp(h["datum"]) not in d.index:
            return None
        ab = d.index.get_loc(pd.Timestamp(h["datum"]))
        return (d, ab, d["open"].iloc[ab] - trail * d["atr"].iloc[ab - 1]) if ab else None

    def verkaufen(s, erloes):
        h = st["halten"].pop(s)
        st["kasse"] += float(erloes)
        st["orders"] += 1
        return f"{h['name']} ({zahl(100 * (erloes / h['einsatz'] - 1), 1)} %)"

    def stops(vor=None):
        """Verkauft, was am Stop liegt (vor: nur Handelstage vor diesem Tag)."""
        je_tag = {}
        for s, h in list(st["halten"].items()):
            x = start_stop(s, h)
            if x is None:
                continue
            d, ab, stop = x
            res = journal.simulieren(d if vor is None else d[d.index < vor], ab, stop, None, trail=trail)
            if res:
                je_tag.setdefault(d.index[res[0]], []).append(
                    verkaufen(s, stueck(s, h) * res[1] * (1 - schlupf) - gebuehr))
        for tag, liste in sorted(je_tag.items()):
            st["protokoll"].append({"datum": str(tag.date()), "gekauft": [], "verkauft": liste, "grund": "Stop"})
            alert.senden("Momentum-Papierdepot (kein echtes Geld)\n" +
                         f"Am Stop verkauft am {tag:%d.%m.%Y}: {', '.join(liste)}")

    def rangliste(tag):
        return list(punkte.loc[tag].dropna().sort_values(ascending=False).index)

    monat = pd.Series(roh.index, index=roh.index).groupby([roh.index.year, roh.index.month]).max()
    fertig = [t for t in monat.iloc[:-1] if t >= pd.Timestamp(mc["start"]) and str(t.date()) > st["stichtag"]]
    refresh = cfg["fundamentals"]["refresh_days"]
    if fertig:
        stichtag = fertig[-1]
        tag = roh.index[roh.index > stichtag][0]
        stops(vor=tag)
        pruefer = Pruefer(mc.get("qualitaet"), st["halten"], min(refresh, 2))
        ziel = auswahl(rangliste(stichtag), branchen.get, mc, pruefer)
        if pruefer.ausfall():
            print("::warning::Momentum: kaum Fundamentaldaten, Umschichtung beim nächsten Lauf")
        else:
            verkauft, gekauft = [], []
            for s in [s for s in st["halten"] if s not in ziel]:
                h = st["halten"][s]
                preis = oeffnung.at[tag, s] if s in oeffnung else float("nan")
                verkauft.append(verkaufen(s, stueck(s, h) * preis * (1 - schlupf) - gebuehr if preis == preis
                                          else h.get("wert", h["einsatz"])))
            bestand = {s: wert_von(s, h, stichtag) for s, h in st["halten"].items()}
            ziel = [s for s in ziel if s in bestand or oeffnung.at[tag, s] == oeffnung.at[tag, s]]
            for s, e in betraege(ziel, bestand, vola.loc[stichtag].to_dict(), st["kasse"], branchen.get, mc).items():
                st["halten"][s] = {"name": namen[s], "datum": str(tag.date()), "einsatz": float(e), "branche": branchen[s]}
                st["kasse"] -= float(e)
                st["orders"] += 1
                gekauft.append(namen[s])
            st["stichtag"] = str(stichtag.date())
            st["protokoll"].append({"datum": str(tag.date()), "gekauft": gekauft, "verkauft": verkauft})
            if gekauft or verkauft:
                alert.senden("Momentum-Papierdepot (kein echtes Geld)\n" +
                             f"Umschichtung zur Eröffnung am {tag:%d.%m.%Y}\n" +
                             f"Gekauft: {', '.join(gekauft) or 'nichts'}\n" +
                             f"Verkauft: {', '.join(verkauft) or 'nichts'}")
    stops()

    heute = roh.index[-1]
    positionen = []
    for s, h in st["halten"].items():
        v = wert_von(s, h, heute)
        kurs = float(schluss.at[heute, s]) if s in schluss else None      # Grundlage für den Zwischenstand auf der Seite
        x = start_stop(s, h)
        positionen.append({"s": s, "kurs": kurs if kurs == kurs else None, "name": h["name"], "seit": h["datum"],
                           "branche": branchen[s], "stop": journal.aktueller_stop(*x, trail) if x else None,
                           "wert": v, "plus": v / h["einsatz"] - 1})
    gesamt = st["kasse"] + sum(p["wert"] for p in positionen)
    start = pd.Timestamp(mc["start"])
    sp = etfs["US"]
    sp_seit = float(sp.iloc[-1] / sp[sp.index <= start].iloc[-1] - 1)
    st["verlauf"] = [z for z in st["verlauf"] if z["d"] != str(heute.date())] + [
        {"d": str(heute.date()), "wert": round(gesamt, 2), "sp": round(sp_seit, 4)}]
    # Vorschau: Auswahl nach dem heutigen Stand, gekauft wird erst nach dem Monatsende
    pruefer = Pruefer(mc.get("qualitaet"), st["halten"], refresh)
    ziel = auswahl(rangliste(heute), branchen.get, mc, pruefer)
    if pruefer.ausfall():
        print("::warning::Momentum: kaum Fundamentaldaten, Vorschau unvollständig")
    vorschau = [{"name": namen[s], "branche": branchen[s], "plus": float(punkte.at[heute, s])} for s in ziel]
    data.meta_speichern()
    json.dump(st, open(STAND, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"stand": str(heute.date()), "start": mc["start"], "startwert": cfg["account"]["size_eur"],
               "wert": gesamt, "kasse": st["kasse"], "sp500": sp_seit, "anzahl": n, "orders": st["orders"],
               "gekauft_einmal": any(p["gekauft"] for p in st["protokoll"]), "protokoll": st["protokoll"][-12:], "vorschau": vorschau, "verlauf": st["verlauf"],
               "regeln": {"branche": mc["max_branche_pct"], "position": mc["max_position_pct"], "stop_atr": trail},
               "positionen": sorted(positionen, key=lambda p: -p["plus"])},
              open(SEITE, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"Momentum-Papierdepot: {zahl(gesamt, 0)} €, {len(positionen)} Positionen, Vorschau nach Prüfung von "
          f"{len(pruefer.ergebnis)} Aktien: " + ", ".join(f"{v['name']} ({v['branche'] or 'Branche unbekannt'})" for v in vorschau))
    print("  durchgefallen: " + ", ".join(namen[s] for s, ok in pruefer.ergebnis.items() if ok is False) +
          " | ohne Daten: " + ", ".join(namen[s] for s, ok in pruefer.ergebnis.items() if ok is None))
    print("  Gewinn je Aktie (jetzt, Vorjahr) und Schätzung (vor 90 Tagen, jetzt): " +
          "; ".join(f"{namen[s]} {w}" for s, w in pruefer.werte.items()))


if __name__ == "__main__":
    lauf()
