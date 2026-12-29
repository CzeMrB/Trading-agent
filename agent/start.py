"""Daten für die Startseite: globale Marktlage und Heatmap. Nur Anzeige, keine Signale.

Heatmap: Tagesänderung in der Heimatwährung, Kästchengröße nach Handelsumsatz der letzten 20 Tage
(Börsenwerte gibt es kostenlos nicht zuverlässig).
"""
import json
import re

import yaml

from . import data, fx, universe

GLOBAL = [("MSCI World", "EUNL.DE", "€", "ETF"), ("S&P 500", "^GSPC", "", "Index"), ("DAX", "^GDAXI", "", "Index"),
          ("Gold", "4GLD.DE", "€", "je Gramm"), ("Bitcoin", "BTC-EUR", "€", "")]
INDIZES = ["DAX", "MDAX", "SDAX", "S&P 500"]      # Nasdaq-100 und Dow sind in der Liste nicht vollständig getrennt
BRANCHEN = [("Technik", r"tech|software|semicon|\bIT\b|information|computer"),
            ("Gesundheit", r"health|pharm|biotech|medical"),
            ("Finanzen", r"financ|bank|insur|invest|equity|holding"),
            ("Immobilien", r"real estate"),
            ("Versorger & Energie", r"utilit|energy|solar|wind"),
            ("Rohstoffe & Chemie", r"material|chemi|steel|metal|mining|packag"),
            ("Kommunikation & Medien", r"communication|media|publishing"),
            ("Industrie", r"industr|aero|defen|machin|engineer|constr|logistic|airline|airport|rail|handling|waste|manufactur|personnel|distribut|conglom|electrical|printing|delivery"),
            ("Konsum", r"consumer|auto|apparel|cloth|cosmet|food|sport|leisure|tourism|retail|commerce|meal|car rental|agri")]


def branche(sektor):
    for name, muster in BRANCHEN:
        if re.search(muster, sektor or "", re.I):
            return name
    return "Sonstige"


def reihe(sym):
    df = data.laden(sym)
    if df is None or len(df) < 2:
        return None
    return df


def lauf():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    uni = universe.laden()
    data.vorladen([g[1] for g in GLOBAL] + [u["symbol"] for u in uni])
    welt = []
    for name, sym, einheit, zusatz in GLOBAL:
        df = reihe(sym)
        if df is None:
            continue
        c = df["close"]
        welt.append({"name": name, "kurs": float(c.iloc[-1]), "einheit": einheit, "zusatz": zusatz,
                     "tag": float(c.iloc[-1] / c.iloc[-2] - 1), "monat": float(c.iloc[-1] / c.iloc[-22] - 1),
                     "datum": str(df.index[-1].date()), "linie": [round(float(x), 2) for x in c.iloc[-60:]]})
    karten = {i: [] for i in INDIZES}
    for u in uni:
        teile = [t.strip() for t in (u.get("index") or "").split(";")]
        if not any(t in karten for t in teile):
            continue
        df = reihe(u["symbol"])
        if df is None:
            continue
        c = df["close"]
        umsatz = float((c * df["volume"]).iloc[-20:].mean())
        if not umsatz > 0:
            continue
        kurz = u["symbol"].rsplit(".", 1)[0]
        e = {"s": u["symbol"], "k": kurz, "n": u.get("name") or kurz, "b": branche(u.get("sector")),
             "t": round(float(c.iloc[-1] / c.iloc[-2] - 1), 4), "g": round(umsatz / 1e6, 2),
             "d": str(df.index[-1].date())}
        for t in teile:
            if t in karten:
                karten[t].append(e)
    data.meta_speichern()
    json.dump({"welt": welt, "karten": {k: v for k, v in karten.items() if v}},
              open("docs/start.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("Startseite: " + ", ".join(f"{k} {len(v)}" for k, v in karten.items()) + f", {len(welt)} globale Werte")


if __name__ == "__main__":
    lauf()
