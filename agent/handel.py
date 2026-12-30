"""Daten für das manuelle Depot, das nach den Regeln des Autodepots läuft (docs/depot.js rechnet im Browser).

docs/handel.json: Regeln, Risiko-Faktor je Region und je Wert [Region, Branche, Tag, Schluss, ATR, 10-Tage-Tief].
docs/tage/N.json: fortlaufend nummeriert, je Wert die seit der letzten Datei abgeschlossenen Tageskerzen
[Tag, Eröffnung, Hoch, Tief, Schluss, ATR, Split-Faktor]. Die Seite holt nur, was ihr seit dem letzten Besuch
fehlt, und führt damit Stops und Verkäufe nach. Vorhandene Dateien ändern sich nie.
"""
import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

from . import fx, indicators as ind, journal, web

PFAD = "docs/handel.json"
TAGE = "docs/tage"
SPLIT = 0.15            # ändert sich ein alter Schlusskurs rückwirkend stärker, war es ein Aktiensplit
MAX_NACHTRAG = 60
# Euro-Stoxx-Werte tragen deutsche Branchennamen, das Aktienuniversum englische
BRANCHE = {"Technik": "Technology", "Gesundheit": "Healthcare", "Finanzen": "Financial Services",
           "Immobilien": "Real Estate", "Rohstoffe & Chemie": "Basic Materials", "Industrie": "Industrials",
           "Kommunikation & Medien": "Communication Services", "Sonstige": ""}


def fertig_bis(sym, jetzt):
    """Letzter Tag, dessen Kerze abgeschlossen sein kann (heute erst nach Börsenschluss samt Verzögerung)."""
    zone, schluss = (("America/New_York", dt.time(16, 20)) if sym.endswith(".US") else ("Europe/Berlin", dt.time(17, 55)))
    ort = jetzt.astimezone(ZoneInfo(zone))
    return ort.date() if ort.time() >= schluss else ort.date() - dt.timedelta(days=1)


def regeln(cfg):
    p, j = cfg["plan"], cfg.get("journal") or {}
    gebuehr, schlupf = journal.kosten_cfg(cfg)
    return {**web.regeln(cfg), "gebuehr": gebuehr, "schlupf": schlupf,
            "max_tage": j.get("max_hold_days_trailing", 120), "trail_atr": p.get("trail_atr", 3.0)}


def neue_kerzen(d, alt):
    """Kerzen seit dem alten Stand. Nach einem Split trägt die erste den Faktor neuer Kurs / alter Kurs."""
    if not alt:
        return []
    tage = d.index.strftime("%Y-%m-%d")
    neu = d[tage > alt[2]].tail(MAX_NACHTRAG)
    out = [[t.strftime("%Y-%m-%d"), *(round(float(z[c]), 4) for c in ("open", "high", "low", "close", "atr"))]
           for t, z in neu.iterrows()]
    gleich = d[tage == alt[2]]
    if out and len(gleich):
        f = float(gleich["close"].iloc[0]) / alt[3]
        if abs(f - 1) > SPLIT:
            out[0].append(round(f, 6))
    return out


def schreiben(cfg, werte, reihe, faktor, jetzt=None):
    """werte: {Kürzel: (Region, Branche)}, reihe(Kürzel) liefert Tageskerzen in Heimatwährung oder None."""
    jetzt = jetzt or dt.datetime.now(dt.timezone.utc)
    try:
        alt = json.load(open(PFAD, encoding="utf-8"))
    except (OSError, ValueError):
        alt = {"nr": 0, "werte": {}}
    neu, datei = dict(alt["werte"]), {}
    # Auch Werte weiterführen, die aus dem Index gefallen sind: Sie können noch im Depot liegen
    for sym in dict.fromkeys([*werte, *alt["werte"]]):
        vorher = alt["werte"].get(sym)
        region, sektor = werte.get(sym) or vorher[:2]
        try:
            df = reihe(sym)
            if df is None:
                continue
            df = fx.in_eur(df.dropna(subset=["open", "high", "low", "close"]), sym)
            d = ind.berechnen(df[[t.date() <= fertig_bis(sym, jetzt) for t in df.index]])
            if len(d) < 30:
                continue
            kerzen = neue_kerzen(d, vorher)
            z = d.iloc[-1]
        except Exception as e:
            print(f"  {sym}: keine Handelsdaten ({e.__class__.__name__}: {e})")
            continue
        if kerzen:
            datei[sym] = kerzen
        if not vorher or d.index[-1].strftime("%Y-%m-%d") >= vorher[2]:
            neu[sym] = [region, sektor, d.index[-1].strftime("%Y-%m-%d"),
                        *(round(float(z[c]), 4) for c in ("close", "atr", "tief10"))]
    nr = alt["nr"]
    if datei:
        nr += 1
        os.makedirs(TAGE, exist_ok=True)
        _json(f"{TAGE}/{nr}.json", datei)
    _json(PFAD, {"nr": nr, "regeln": regeln(cfg), "faktor": faktor, "werte": neu})
    print(f"Manuelles Depot: {len(neu)} Werte, Datei {nr}, {len(datei)} mit neuen Kerzen")


def _json(pfad, inhalt):
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump(inhalt, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def lauf(cfg, uni, europa, reihe):
    """uni: Aktienuniversum, europa: [(Kürzel, Name, Branche)] des Euro Stoxx 50."""
    werte = {u["symbol"]: (u["region"], u.get("sector") or "") for u in uni}
    for sym, _, b in europa:
        if sym.rsplit(".", 1)[-1] in ("DE", "PA", "AS", "BR", "LS", "MI", "MC", "HE", "IR"):
            zwilling = werte.get(sym[:-3] + ".XETRA") if sym.endswith(".DE") else None
            if zwilling or sym not in werte:            # Euro-Länder stehen mit eigener Marktlage schon im Universum
                werte[sym] = zwilling or ("DE", BRANCHE.get(b, b))
    regionen = json.load(open(web.PFAD, encoding="utf-8"))["regionen"]
    schreiben(cfg, werte, reihe, {r["region"]: [r["regime"]["faktor"], r["regime"]["stufe"]] for r in regionen})
