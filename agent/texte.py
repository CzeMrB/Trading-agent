"""Telegram-Texte: tägliche Übersicht, Alert mit Handelsplan, Wochenbilanz."""
import datetime as dt

from . import signals
from .fmt import eur, pct, zahl

KURZ = {"Volatilität": "Vola", "Kreditaufschläge": "Kredit", "Zinskurve": "Kurve", "Marktbreite": "Breite"}


def digest(res, cfg, papier=None):
    r = res["regime"]
    z = [f"Trading-Agent {res['region']} · {dt.date.today():%d.%m.%Y}",
         f"Regime {r['score']}/100 {r['stufe']}, Risiko-Faktor {zahl(r['faktor'])}",
         " · ".join(f"{KURZ.get(k, k)} {v['wert']}" for k, v in r["teile"].items())]
    if r["fehlend"]:
        z.append("Fehlende Makrodaten: " + ", ".join(r["fehlend"]))
    z.append(f"Marktbreite: {zahl(100 * res['breite'][0], 0)} % über SMA50, {zahl(100 * res['breite'][1], 0)} % über SMA200 "
             f"({res['n']} Werte)")
    if res["sektoren"]:
        z.append("Stärkste Sektoren: " + ", ".join(s["name"] for s in res["sektoren"][:3]))
    w = res["watch"]
    z.append(f"\nWatchlist: {len(w)} Werte" + (", Top:" if w else ""))
    for i, k in enumerate(w[: cfg["digest"]["top_n"]], 1):
        f = "Fund. –" if k.get("fund") is None else f"Fund. {zahl(k['fund'], 1)}/10"
        z.append(f"{i}. {k['u']['name']} – Note {k['note']} ({k['score']}), {', '.join(k['setups'])}, "
                 f"RS {k['rs']:.0f}, {f}")
    z.append(f"\nNeue Alerts: {len(res['alerts'])}" + (" (folgen einzeln)" if res["alerts"] else ""))
    zurueck = [k for k in w if str(k.get("gesperrt", "")).startswith("Depotlimit")]
    if zurueck:
        z.append(f"Wegen Depotlimit nicht gemeldet: {', '.join(k['u']['name'] for k in zurueck[:8])}")
    if papier:
        z.append(papier_text(papier))
    return "\n".join(z)


def papier_text(p):
    return (f"Papierdepot: {eur(p['stand'], 0)} (Start {eur(p['start'], 0)}), realisiert {eur(p['realisiert'], 0)}, "
            f"offen {eur(p['offen'], 0)} in {p['trades_offen']} Positionen")


def alert(res, k):
    p = k["plan"]
    su, tr = k["paare"][0]
    sek = k["u"].get("sector") or "–"
    rang = next((i for i, s in enumerate(res["sektoren"], 1) if s["name"] == sek), None)
    z = [f"ALERT {res['region']} · {k['u']['name']} ({k['symbol']}) · Note {k['note']} ({k['score']})",
         f"Setup: {su} – {signals.SETUP_TEXT[su]}",
         f"Auslöser: {tr} – {signals.TRIGGER_TEXT[tr]}",
         f"Relative Stärke: {k['rs']:.0f}. Perzentil, RS-Linie {'steigt' if k['rs_steigt'] else 'flach/fallend'}",
         f"Sektor: {sek}" + (f", Rang {rang} von {len(res['sektoren'])}" if rang else "")]
    if k.get("fund") is not None:
        z.append(f"Fundamental {zahl(k['fund'], 1)}/10: " + "; ".join(k["fund_details"][:4]))
    z += ["", "Plan in Euro (Papierdepot, kein echter Kauf):",
          f"Einstieg um {eur(p['einstieg'])} (Kauf ab nächster Eröffnung)",
          f"Stop {eur(p['stop'])} ({pct(p['stop_pct'])}, 1R = {eur(p['r'])})",
          (f"Ausstieg: nachgezogener Stop {zahl(res.get('trail', 3), 1)} ATR unter dem höchsten Schluss, kein festes Ziel "
           f"(2,5R wären {eur(p['ziel'])})" if res.get("exit") == "nachgezogen" else f"Ziel {eur(p['ziel'])} ({zahl(p['crv'], 1)}R)"),
          f"Stückzahl {p['stueck']} = {eur(p['wert'])}, Risiko {eur(p['risiko'])}"]
    z += [f"Hinweis: {h}" for h in p["hinweise"]]
    if k.get("zahlen"):
        z.append(f"Nächste Quartalszahlen: {k['zahlen'][:10]}")
    z += [f"Regime {res['regime']['score']}/100 {res['regime']['stufe']}", "", "Filter und Plan, keine Anlageberatung."]
    return "\n".join(z)


def wochenbilanz(jr, stats, papier=None):
    offen = int((jr["status"] == "offen").sum()) if not jr.empty else 0
    z = ["Wochenbilanz Papierdepot", f"Offene Positionen: {offen}"]
    if papier:
        z.append(papier_text(papier))
    if not stats:
        z.append("Noch keine abgeschlossenen Alerts.")
    for s in stats:
        z.append(f"{s['gruppe']}: {s['n']} Trades, Treffer {zahl(100 * s['treffer'], 0)} %, "
                 f"Ø {zahl(s['r_schnitt'])}R, Summe {eur(s.get('eur'), 0)}")
    return "\n".join(z)
