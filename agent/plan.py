"""Handelsplan in Euro: Einstieg, Stop (ATR oder Swing-Tief), Ziel, Chance-Risiko, Stückzahl."""
import math

from .fmt import zahl


def erstellen(zeile, cfg, faktor):
    p = cfg["plan"]
    a = cfg["account"]
    einstieg = float(zeile["close"])
    atr = float(zeile["atr"])
    stop = max(einstieg - p["atr_mult"] * atr, float(zeile["tief10"]) - 0.25 * atr)
    if einstieg - stop < atr:
        stop = einstieg - atr
    r = einstieg - stop
    ziel = einstieg + p["target_r"] * r
    hinweise = []
    hoch = zeile.get("hoch252")
    ok = True
    if hoch == hoch and einstieg < hoch < ziel:
        abstand = (hoch - einstieg) / r
        hinweise.append(f"52-Wochen-Hoch als Widerstand bei {zahl(abstand, 1)}R")
        if abstand < 1.0:
            ok = False
    risiko_budget = a["size_eur"] * a["risk_pct"] / 100 * faktor
    stueck = math.floor(risiko_budget / r) if r > 0 else 0
    max_stueck = math.floor(a["size_eur"] * a["max_position_pct"] / 100 / einstieg)
    if stueck > max_stueck:
        stueck = max_stueck
        hinweise.append("Stückzahl durch Positions-Obergrenze begrenzt")
    if stueck < 1:
        ok = False
        hinweise.append(f"Risikobudget {zahl(risiko_budget)} € (Depot {zahl(a['size_eur'], 0)} € × {zahl(a['risk_pct'], 1)} % × Marktlage "
                        f"{zahl(faktor)}) reicht nicht für 1 Stück bei Stop-Abstand {zahl(r)} € bzw. Kurs {zahl(einstieg)} €")
    return {"einstieg": einstieg, "stop": stop, "ziel": ziel, "r": r, "crv": p["target_r"],
            "stop_pct": -r / einstieg, "stueck": stueck, "wert": stueck * einstieg,
            "risiko": stueck * r, "ok": ok, "hinweise": hinweise}
