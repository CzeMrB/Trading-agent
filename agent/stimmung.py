"""Stimmung im Kopf der Seite: Durchschnitt der Marktlage der Länder, in denen der Agent handelt. Nur Anzeige."""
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


def schreiben(regionen):
    punkte = {r["region"]: r["regime"]["score"] for r in regionen if not r.get("nur_watchlist")}
    if not punkte:
        return
    try:
        tage = json.load(open(PFAD, encoding="utf-8"))["tage"]
    except Exception:
        tage = []
    json.dump(fortschreiben(tage, punkte, dt.datetime.now(dt.timezone.utc)), open(PFAD, "w", encoding="utf-8"))
