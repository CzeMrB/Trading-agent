"""Zwischenstände etwa alle 15 Minuten. Nur Anzeige, Signale und Regeln rechnen mit dem Tagesschluss.

Schreibt live.json: je Markt Abrufzeit, Handelstag und Werte {Kürzel: [Kurs in Euro, Änderung zum Vortag]}.
Unter "WELT" stehen Indizes, Rohstoffe und Bitcoin bei jedem Lauf, als {Kürzel: [Kurs, Änderung, Handelstag]},
in derselben Einheit wie in start.json. Yahoo liefert je nach Börse 0 bis 30 Minuten verzögert. Der Workflow legt die Datei auf den Zweig
"live", damit main und die Handy-Seite nicht viertelstündlich neu gebaut werden.
"""
import datetime as dt
import json
import sys
import time
from zoneinfo import ZoneInfo

from . import data, start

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


def krypto():
    """Coins des echten Depots, die nicht schon bei den globalen Werten stehen."""
    return [s for _, s in start.ECHT if s.endswith("-EUR") and s not in {g[1] for g in start.GLOBAL}]


def welt(kurse, fx, bisher):
    """Indizes, Rohstoffe und Bitcoin. bisher: Kurs je Kürzel aus dem Tageslauf, als Schutz vor falschen Einheiten."""
    out = {}
    for sym, usd in [(g[1], False) for g in start.GLOBAL] + [(s, False) for s in krypto()] + [(r[1], r[3]) for r in start.ROHSTOFFE]:
        df = kurse.get(sym)
        if df is None or len(df) < 2 or sym not in bisher or (usd and fx is None):
            continue
        c = (start.rohstoff_eur(df, sym, fx) if usd else df)["close"]
        kurs = float(c.iloc[-1])
        if not 0.7 < kurs / bisher[sym] < 1.3:
            print(f"  {sym}: {kurs:.4g} passt nicht zum Tageslauf ({bisher[sym]:.4g}), ausgelassen")
            continue
        out[sym] = [round(kurs, 4), round(kurs / float(c.iloc[-2]) - 1, 4), str(df.index[-1].date())]
    return out


def vix(df):
    """[Stand, Änderung, Handelstag]. Ohne Abgleich mit dem Tageslauf, denn der VIX kann sich an einem Tag verdoppeln."""
    if df is None or len(df) < 2:
        return None
    a, b = (float(x) for x in df["close"].iloc[-2:])
    return [round(b, 2), round(b / a - 1, 4), str(df.index[-1].date())] if 5 < b < 150 else None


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


def nachholen(symbole, kurse, abruf=None):
    """Was im Sammelabruf fehlt, einzeln noch einmal versuchen. Für Terminkontrakte liefert Yahoo bei kurzen
    Zeiträumen zeitweise gar nichts, bei längeren schon, deshalb erst ein Monat und dann fünf Jahre."""
    if abruf is None:
        def abruf(s, zeitraum):
            import yfinance as yf
            return data._norm(yf.Ticker(data.yahoo_symbol(s)).history(period=zeitraum, auto_adjust=True))
    for s in symbole:
        for zeitraum in ("1mo", "5y"):
            if s in kurse and len(kurse[s]) >= 2:
                break
            try:
                df = abruf(s, zeitraum)
                if df is not None and len(df) >= 2:
                    kurse[s] = df
                    print(f"  {s}: mit Zeitraum {zeitraum} nachgeholt")
            except Exception as e:
                print(f"  {s}: {e.__class__.__name__}: {e}")


def lauf(pfad="live.json", jetzt=None):
    jetzt = jetzt or dt.datetime.now(dt.timezone.utc)
    maerkte = offen(jetzt)
    try:
        stand = json.load(open(pfad, encoding="utf-8"))
    except (OSError, ValueError):
        stand = {}
    seite = json.load(open("docs/start.json", encoding="utf-8"))
    aktien = {a["s"] for l in seite["karten"].values() for a in l} | set(json.load(open("docs/kurse.json", encoding="utf-8")))
    try:
        echt = json.load(open("docs/echt.json", encoding="utf-8"))
    except (OSError, ValueError):
        echt = {}
    aktien |= {s for _, s in start.ECHT if not s.endswith("-EUR")}
    symbole = sorted(s for s in aktien if markt(s) in maerkte)
    global_ = [g[1] for g in start.GLOBAL] + krypto() + [r[1] for r in start.ROHSTOFFE]
    kurse = holen(symbole + global_ + [start.VIX, "EURUSD=X"])
    nachholen(global_ + [start.VIX, "EURUSD=X"], kurse)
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
    werte = welt(kurse, fx, {**{s: v[1] for s, v in echt.items()}, **{w["id"]: w["kurs"] for w in seite["welt"] + seite["rohstoffe"]}})
    print(f"Welt: {len(werte)} von {len(global_)} Werten, ohne: {' '.join(s for s in global_ if s not in werte) or '–'}")
    angst = vix(kurse.get(start.VIX))
    print(f"VIX: {angst or 'kein Kurs'}")
    if angst:
        werte[start.VIX] = angst
    if werte:
        stand["WELT"] = {"zeit": jetzt.strftime("%Y-%m-%dT%H:%M:%SZ"), "k": werte}
    json.dump(stand, open(pfad, "w", encoding="utf-8"), separators=(",", ":"), allow_nan=False)


if __name__ == "__main__":
    lauf(*sys.argv[1:2])
