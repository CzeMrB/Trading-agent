"""Umkehr an der Unterstützung: Watchlist des Trendwechsel-Depots (Käufe von Hand, docs/depot.js).

Unterstützung: mindestens zwei bestätigte Tiefs der letzten 250 Tage im Abstand von höchstens 1 ATR, seither kein
Schluss mehr als 1 ATR darunter. Rücksetzer: mindestens 10 % unter dem 60-Tage-Hoch, Tief der letzten drei Tage an der
Unterstützung, Schluss darüber. Auf die Liste kommt, wer dort eine Umkehrkerze zeigt (Hammer, Engulfing, Morgenstern),
am Signaltag stark genug war und genug Fundamentalpunkte hat. Bestätigung, Doppelboden und Volumen sind nur Hinweise.
Der Stop liegt unter der Unterstützung, weil sie oft noch einmal unterschritten wird (agent/umkehr_test.py).
Der Widerstand darüber wird angezeigt. Wird er erreicht, warnt die Seite nur, der Trade läuft weiter.
Von der Liste fällt, wer unter der Unterstützung schließt, zu weit darüber steht oder dessen Signal zu alt ist.
"""
import datetime as dt
import json

import numpy as np
import pandas as pd

from . import indicators as ind, web

PFAD = "docs/wende.json"
K = 5                                     # ein Tief gilt erst fünf Tage später als bestätigt


def tiefs(l):
    m = pd.Series(l).rolling(2 * K + 1, center=True).min().values
    return np.where(l == m)[0]


def kerzen(d):
    o, h, l, c, a = (d[x] for x in ("open", "high", "low", "close", "atr"))
    koerper, spanne = (c - o).abs(), h - l
    unten, oben = np.minimum(o, c) - l, h - np.maximum(o, c)
    hammer = (spanne >= 0.8 * a) & (unten >= 2 * koerper) & (unten >= 0.5 * spanne) & (oben <= 0.25 * spanne)
    engulfing = (c > o) & (c.shift() < o.shift()) & (o <= c.shift()) & (c >= o.shift()) & (koerper >= 0.5 * a)
    stern = ((o.shift(2) - c.shift(2) >= 0.6 * a) & (koerper.shift() <= 0.3 * a) & (c > o)
             & (c > (o.shift(2) + c.shift(2)) / 2))
    return {"Hammer": hammer.values, "Engulfing": engulfing.values, "Morgenstern": stern.values}


def unterstuetzung(i, piv, l, c, atr, tief3):
    """Höhe der Unterstützung, an der Tag i gerade steht, oder None."""
    a = atr[i]
    p = piv[(piv >= i - 250) & (piv <= i - 10)]
    p = p[np.abs(l[p] - tief3) <= 2 * a]
    for n in range(len(p) - 1, 0, -1):
        gleich = p[:n + 1][np.abs(l[p[:n + 1]] - l[p[n]]) <= a]
        if len(gleich) < 2:
            continue
        hoehe = l[gleich].mean()
        if hoehe - a <= tief3 <= hoehe + 0.5 * a and c[i] > hoehe and c[gleich[0]:i + 1].min() >= hoehe - a:
            return float(hoehe)
    return None


def finden(d, ab=260):
    """{Signal: {Tag: Angaben}}, nur Tage ab Position ab."""
    ab = max(ab, 260)
    l, h, c, atr = (d[x].values for x in ("low", "high", "close", "atr"))
    vol, vol20 = d["volume"].values, d["vol20"].shift().values
    vol5 = d["volume"].rolling(5).mean().shift().values
    vol50 = d["volume"].rolling(50).mean().shift().values
    piv = tiefs(l)
    tief3 = d["low"].rolling(3).min().values
    hoch3 = d["high"].rolling(3).max().values
    hoch60 = d["high"].rolling(60).max().values
    formen = kerzen(d)
    irgend = formen["Hammer"] | formen["Engulfing"] | formen["Morgenstern"]
    aus = {s: {} for s in ("Kerze", "Bestätigt", "Doppelboden")}
    for i in np.where(irgend & (tief3 <= 0.9 * hoch60))[0]:
        if i < ab:
            continue
        u = unterstuetzung(i, piv, l, c, atr, tief3[i])
        if u is None:
            continue
        x = {"stuetze": u, "tief": float(tief3[i]), "form": next(f for f in formen if formen[f][i]),
             "vol_kerze": bool(vol[i] >= 1.2 * vol20[i]), "vol_fallend": bool(vol5[i] < vol50[i])}
        aus["Kerze"][i] = x
        for j in range(i + 1, min(i + 11, len(c))):
            if c[j] < tief3[i]:
                break
            if c[j] > hoch3[i]:
                aus["Bestätigt"].setdefault(j, dict(x, vol_kerze=bool(vol[j] >= 1.2 * vol20[j])))
                break
    for n, b in enumerate(piv):
        if b < ab - 41:                      # so lange nach dem zweiten Tief zählt der Doppelboden
            continue
        for a in piv[:n][::-1]:
            if b - a > 80:
                break
            if b - a < 10 or a < 260 or abs(l[a] / l[b] - 1) > 0.03:
                continue
            nacken, boden = h[a + 1:b].max(), min(l[a], l[b])
            if l[a + 1:b].min() < boden or nacken < 1.05 * max(l[a], l[b]) or h[a - 60:a].max() * 0.9 < l[a]:
                continue
            for j in range(b + 1, min(b + 41, len(c))):
                if c[j] < boden:
                    break
                if c[j] > nacken:
                    if j >= max(ab, b + K):               # vorher war das zweite Tief noch nicht bestätigt
                        aus["Doppelboden"].setdefault(j, {"stuetze": float(boden), "form": "Doppelboden",
                                                          "vol_kerze": bool(vol[j] >= 1.2 * vol20[j]),
                                                          "vol_fallend": bool(vol5[b] < vol50[b])})
                    break
            break
    return aus


def widerstand(d):
    """Widerstand für die Warnung: das nächste Niveau über dem Kurs mit mindestens zwei Hochs im Abstand von höchstens 1 ATR,
    sonst das nächste einzelne Hoch, sonst das höchste Hoch der letzten 60 Tage."""
    h, a, kurs, n = d["high"].values, float(d["atr"].iloc[-1]), float(d["close"].iloc[-1]), len(d)
    piv = tiefs(-h)
    p = piv[(piv >= n - 250) & (h[piv] > kurs + 0.5 * a)]
    for hoch in np.sort(h[p]):
        gleich = h[p][np.abs(h[p] - hoch) <= a]
        if len(gleich) >= 2:
            return float(gleich.mean())
    return float(h[p].min()) if len(p) else float(h[-60:].max())


def stop(x, atr, puffer):
    """Unter der Unterstützung und unter dem Tief der Umkehr."""
    return min(x["stuetze"], x["tief"]) - puffer * atr


def kandidaten(frames, bench_close, cfg):
    """[{symbol, u, d, Signalangaben}] ohne Fundamentaldaten."""
    wc, rc = cfg["wende"], cfg["relative_strength"]
    tage = wc["max_tage"]
    rang = pd.DataFrame({s: ind.rs_roh(d["close"], bench_close).tail(tage + 10) for s, (u, d) in frames.items()}).rank(axis=1, pct=True) * 99
    out = []
    for s, (u, d) in frames.items():
        n, c = len(d), d["close"].values
        funde = finden(d, n - tage)
        for i in sorted(funde["Kerze"], reverse=True):
            x, a = funde["Kerze"][i], float(d["atr"].iloc[i])
            rs = rang.at[d.index[i], s] if d.index[i] in rang.index else np.nan
            if not rs >= rc["min_percentile"] or c[i:].min() < x["stuetze"] or c[-1] > x["stuetze"] + wc["max_abstand_atr"] * a:
                continue
            heute = rang[s].dropna()
            out.append({"symbol": s, "u": u, "d": d, **x, "signaltag": d.index[i].strftime("%Y-%m-%d"),
                        "stop": stop(x, a, wc["stop_atr"]), "rs": float(heute.iloc[-1]) if len(heute) else float(rs),
                        "bestaetigt": bool(c[i:].max() > d["high"].iloc[i - 2:i + 1].max()),
                        "doppelboden": bool(funde["Doppelboden"]), "widerstand": widerstand(d)})
            break
    return out


def schreiben(ergebnisse):
    """ergebnisse: {Region: Kandidaten mit Fundamentaldaten}. Regionen aus früheren Läufen bleiben erhalten."""
    try:
        with open(PFAD, encoding="utf-8") as f:
            regionen = json.load(f)["regionen"]
    except (OSError, ValueError, KeyError):
        regionen = {}
    for region, (tag, liste) in ergebnisse.items():
        regionen[region] = {"tag": tag, "liste": [
            {"symbol": k["symbol"], "name": k["u"]["name"], "sektor": k["u"].get("sector"), "index": k["u"].get("index"),
             "kurs": web._p(k["d"]["close"].iloc[-1], 2), "datum": k["d"].index[-1].strftime("%Y-%m-%d"),
             "stuetze": web._p(k["stuetze"], 2), "widerstand": web._p(k["widerstand"], 2), "stop": web._p(k["stop"], 2), "rs": round(k["rs"]),
             **{f: k.get(f) for f in ("signaltag", "form", "bestaetigt", "doppelboden", "vol_kerze", "vol_fallend",
                                      "fund", "fund_details", "zahlen")}, "chart": web._chart(k["d"])} for k in liste]}
    with open(PFAD, "w", encoding="utf-8") as f:
        json.dump({"stand": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "regionen": regionen}, f,
                  ensure_ascii=False, separators=(",", ":"), allow_nan=False)
