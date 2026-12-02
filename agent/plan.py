"""Handelsplan in Euro: Einstieg, Stop (ATR oder Swing-Tief), Ziel, Chance-Risiko, Stückzahl."""
import math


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
        hinweise.append(f"52-Wochen-Hoch als Widerstand bei {abstand:.1f}R")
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
        hinweise.append(f"Risikobudget {risiko_budget:.2f} € (Depot {a['size_eur']} € × {a['risk_pct']} % × Regime "
                        f"{faktor}) reicht nicht für 1 Stück bei Stop-Abstand {r:.2f} € bzw. Kurs {einstieg:.2f} €")
    return {"einstieg": einstieg, "stop": stop, "ziel": ziel, "r": r, "crv": p["target_r"],
            "stop_pct": -r / einstieg, "stueck": stueck, "wert": stueck * einstieg,
            "risiko": stueck * r, "ok": ok, "hinweise": hinweise}
