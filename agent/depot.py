"""Depotsteuerung und Depotverlauf.

Offenes Risiko einer Position = Stückzahl × (Einstieg − aktueller Stop), nie unter null.
Ein nachgezogener Stop über dem Einstieg gibt also wieder Platz für neue Positionen.
"""
import math

import numpy as np
import pandas as pd


def limits(cfg):
    d = (cfg or {}).get("depot") or {}
    return float(d.get("max_risiko_gesamt_pct") or 0), float(d.get("max_risiko_sektor_pct") or 0)


def _zahl(x, sonst=0.0):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return sonst
    return sonst if x != x else x


def offene(jr, sektoren):
    """Offene Journal-Positionen als [{sektor, risiko, wert}] in Euro (wert = Kaufwert)."""
    out = []
    for _, z in jr[jr["status"] == "offen"].iterrows():
        einstieg = _zahl(z["einstieg"], _zahl(z["einstieg_plan"]))
        stop = max(_zahl(z["stop"]), _zahl(z.get("stop_aktuell")))
        out.append({"sektor": sektoren.get(z["symbol"]) or "",
                    "risiko": _zahl(z["stueck"]) * max(0.0, einstieg - stop),
                    "wert": _zahl(z["stueck"]) * einstieg})
    return out


def pruefen(positionen, sektor, risiko, cfg, wert=0.0):
    """None, wenn die neue Position ins Limit passt, sonst der Grund."""
    gesamt, je_sektor = limits(cfg)
    depot = cfg["account"]["size_eur"]
    if gesamt:
        r = sum(p["risiko"] for p in positionen)
        if r + risiko > depot * gesamt / 100 + 1e-9:
            return f"Depotlimit: {r:.0f} € Risiko offen, höchstens {depot * gesamt / 100:.0f} €"
    if je_sektor and sektor:
        r = sum(p["risiko"] for p in positionen if p["sektor"] == sektor)
        if r + risiko > depot * je_sektor / 100 + 1e-9:
            return f"Depotlimit Branche {sektor}: {r:.0f} € offen, höchstens {depot * je_sektor / 100:.0f} €"
    max_wert = float((cfg.get("depot") or {}).get("max_wert_sektor_pct") or 0)
    if max_wert and sektor:
        w = sum(p.get("wert", 0.0) for p in positionen if p["sektor"] == sektor)
        if w + wert > depot * max_wert / 100 + 1e-9:
            return f"Depotlimit Branche {sektor}: {w:.0f} € investiert, höchstens {depot * max_wert / 100:.0f} €"
    return None


def pfad(d, ab, einstieg, stop, stueck, trail, ausstieg_datum=None, netto=None):
    """Tageswerte einer Position: Gewinn in Euro und gültiger Stop, ab Kauftag bis Ausstieg."""
    t = d.iloc[ab:]
    if ausstieg_datum is not None:
        t = t[t.index <= pd.Timestamp(ausstieg_datum)]
    if t.empty:
        return None
    stops = pd.Series(float(stop), index=t.index)
    if trail:
        nach = (t["close"].cummax() - trail * t["atr"]).cummax()
        # Der neue Stop gilt ab dem Folgetag
        stops = pd.Series(np.fmax(nach.shift(1).values, float(stop)), index=t.index)
    pnl = stueck * (t["close"] - einstieg)
    if netto is not None:
        pnl.iloc[-1] = netto
    return {"pnl": pnl, "stop": stops, "close": t["close"]}


def kurve(pfade, abgeschlossen):
    """Summe aller Positionen je Tag; abgeschlossene behalten ihr Endergebnis."""
    if not pfade:
        return pd.Series(dtype=float)
    tage = sorted(set().union(*[p.index for p in pfade]))
    summe = pd.Series(0.0, index=pd.Index(tage))
    for p, zu in zip(pfade, abgeschlossen):
        x = p.reindex(summe.index).ffill()
        if not zu:
            x[x.index > p.index[-1]] = p.iloc[-1]
        summe += x.fillna(0)
    return summe


def max_rueckgang(stand):
    """Größter Rückgang vom Höchststand als Anteil (positiv)."""
    if stand.empty:
        return 0.0
    return float((1 - stand / stand.cummax()).max())


def simulieren(kandidaten, cfg, mit_limit):
    """Alle Signale in zeitlicher Reihenfolge in EIN Depot, am selben Tag die stärkste Aktie zuerst."""
    offen, genommen = [], []
    for k in sorted(kandidaten, key=lambda x: (x["datum"], -x["rs"])):
        offen = [p for p in offen if p["ende"] > k["datum"]]
        stand = []
        for p in offen:
            s = p["stop"].asof(k["datum"])
            s = p["start_stop"] if s != s else s
            stand.append({"sektor": p["sektor"], "risiko": p["stueck"] * max(0.0, p["einstieg"] - s),
                          "wert": p["stueck"] * p["einstieg"]})
        if mit_limit and pruefen(stand, k["sektor"], k["risiko"], cfg, k["stueck"] * k["einstieg"]):
            continue
        offen.append(k)
        genommen.append(k)
    return genommen


def stueckzahl(budget, r_stk, einstieg, cfg):
    a = cfg["account"]
    return min(math.floor(budget / r_stk), math.floor(a["size_eur"] * a["max_position_pct"] / 100 / einstieg))
