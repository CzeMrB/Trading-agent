"""Stimmung im Kopf der Seite: Durchschnitt der Marktlage der Länder, in denen der Agent handelt, dazu der VIX. Nur Anzeige."""
import datetime as dt
import json

PFAD = "docs/stimmung.json"
TAGE = 260


def _mittel(punkte):
    return int(sum(punkte.values()) / len(punkte) + 0.5)


def fortschreiben(tage, punkte, jetzt):
    """tage: [[Tag, {Region: Punkte}], ...]. Der US-Lauf endet manchmal nach Mitternacht (UTC), zählt aber zum Börsentag davor."""
    heute = (jetzt - dt.timedelta(hours=6)).date()
    je = {**dict(tage), heute.isoformat(): punkte}
    tage = sorted(je.items())[-TAGE:]
    frueher = [p for t, p in tage if t <= (heute - dt.timedelta(days=7)).isoformat()]
    return {"stand": jetzt.strftime("%Y-%m-%d %H:%M UTC"), "wert": _mittel(punkte),
            "woche": _mittel(frueher[-1]) if frueher else None, "teile": punkte, "tage": [list(t) for t in tage]}


def _lesen():
    try:
        return json.load(open(PFAD, encoding="utf-8"))
    except Exception:
        return {}


def schreiben(regionen):
    punkte = {r["region"]: r["regime"]["score"] for r in regionen if not r.get("nur_watchlist")}
    if not punkte:
        return
    alt = _lesen()
    neu = fortschreiben(alt.get("tage") or [], punkte, dt.datetime.now(dt.timezone.utc))
    json.dump({"vix": alt.get("vix"), **neu}, open(PFAD, "w", encoding="utf-8"))


def vix(kurs, tag):
    """Letzter Tagesstand des VIX. Zwischenstände kommen aus live.json."""
    alt = _lesen()
    if alt:
        json.dump({**alt, "vix": [round(kurs, 2), str(tag)]}, open(PFAD, "w", encoding="utf-8"))
