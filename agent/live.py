"""Zwischenstände für die Heatmap, alle 15 Minuten zu Börsenzeiten. Nur Anzeige, keine Signale und keine Depots.

Schreibt live.json: je Markt Abrufzeit, Handelstag und Werte {Kürzel: [Kurs in Euro, Änderung zum Vortag]}.
Yahoo liefert Xetra und Euronext etwa 15 Minuten verzögert. Der Workflow legt die Datei auf den Zweig
"live", damit main und die Handy-Seite nicht viertelstündlich neu gebaut werden.
"""
import datetime as dt
import json
import sys
import time
from zoneinfo import ZoneInfo

from . import data

# Zeitzone und Abruffenster: ab Handelsbeginn plus Verzögerung, nach Schluss mit Luft für verspätete Läufe
MAERKTE = {"EU": ("Europe/Berlin", dt.time(9, 15), dt.time(18, 30)),
           "US": ("America/New_York", dt.time(9, 40), dt.time(17, 0))}
ASIEN = {"T", "HK", "KS", "TW", "NS"}


def markt(sym):
    ende = sym.rsplit(".", 1)[-1]
    return "US" if ende == "US" else None if ende in ASIEN else "EU"


def offen(jetzt):
    """Märkte im Abruffenster mit ihrem heutigen Datum."""
    out = {}
    for name, (zone, von, bis) in MAERKTE.items():
        ort = jetzt.astimezone(ZoneInfo(zone))
        if ort.weekday() < 5 and von <= ort.time() <= bis:
            out[name] = ort.date()
    return out


def eintrag(df, tag, usd=None):
    """[Kurs in Euro, Änderung zum Vortag] oder None, wenn es für den Tag noch keinen Kurs gibt (z. B. Feiertag)."""
    if df is None or len(df) < 2 or df.index[-1].date() != tag:
        return None
    c = df["close"]
    return [round(float(c.iloc[-1]) / (usd or 1), 2), round(float(c.iloc[-1] / c.iloc[-2] - 1), 4)]


def holen(symbole):
    out = {}
    namen = {}                                  # SAP.XETRA (DAX) und SAP.DE (Euro Stoxx) sind bei Yahoo derselbe Wert
    for s in symbole:
        namen.setdefault(data.yahoo_symbol(s), []).append(s)
    ys = list(namen)
    for i in range(0, len(ys), data.PAKET):
        try:
            res = data._yahoo_paket(ys[i:i + data.PAKET], period="5d")
        except Exception as e:
            print(f"  Yahoo-Abruf fehlgeschlagen ({e.__class__.__name__}: {e})")
            res = {}
        out.update({s: df for y, df in res.items() for s in namen[y]})
        time.sleep(1.0)
    return out


def lauf(pfad="live.json", jetzt=None):
    jetzt = jetzt or dt.datetime.now(dt.timezone.utc)
    maerkte = offen(jetzt)
    if not maerkte:
        print("Keine Börse offen, nichts zu tun.")
        return
    try:
        stand = json.load(open(pfad, encoding="utf-8"))
    except (OSError, ValueError):
        stand = {}
    karten = json.load(open("docs/start.json", encoding="utf-8"))["karten"]
    symbole = sorted({a["s"] for l in karten.values() for a in l if markt(a["s"]) in maerkte})
    kurse = holen(symbole + (["EURUSD=X"] if "US" in maerkte else []))
    fx = kurse.pop("EURUSD=X", None)
    usd = None if fx is None else float(fx["close"].iloc[-1])
    for name, tag in maerkte.items():
        if name == "US" and not usd:
            print("US: kein EUR/USD-Kurs, alter Stand bleibt.")
            continue
        werte = {}
        for s in symbole:
            if markt(s) == name:
                e = eintrag(kurse.get(s), tag, usd if name == "US" else None)
                if e:
                    werte[s] = e
        print(f"{name}: {len(werte)} von {sum(markt(s) == name for s in symbole)} Werten mit Kurs vom {tag}")
        if werte:
            stand[name] = {"zeit": jetzt.strftime("%Y-%m-%dT%H:%M:%SZ"), "tag": str(tag), "k": werte}
    json.dump(stand, open(pfad, "w", encoding="utf-8"), separators=(",", ":"), allow_nan=False)


if __name__ == "__main__":
    lauf(*sys.argv[1:2])
