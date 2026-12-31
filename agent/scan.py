"""Täglicher Ablauf wie bei einem professionellen Trader:

1. Regime: wie viel Risiko verdient der Markt (Trend, Marktbreite, Volatilität, Kredit, Zinskurve)
2. Relative Stärke: Sektoren und Aktien gegeneinander ranken, nur die Spitze weiter
3. Universum und Watchlist: liquide Werte mit aktivem Setup und solider Fundamentalbasis
4. Setup + Auslöser: Alert nur bei passendem Paar und erlaubter Note
5. Risiko: jeder Alert kommt als Handelsplan in Euro mit Stop, Ziel und Stückzahl
6. Journal: jeder Alert wird automatisch nachverfolgt und in R ausgewertet
"""
import argparse
import datetime as dt
import json
import os

import numpy as np
import pandas as pd
import yaml

from . import (alert, data, depot, fundamentals, indicators as ind, journal, macro, markt, plan, regime,
               signals, texte, universe, web, wende)

STATE = "data/state.json"


def _state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {}


def note(score, cfg):
    g = cfg["grades"]
    return "A" if score >= g["A"] else "B" if score >= g["B"] else "C"


def region_scan(cfg, region, uni, state, stand_depot):
    print(f"\n=== Region {region} ===")
    bench_d, etfs, frames, raus = markt.laden(cfg, region, uni)
    if bench_d is None:
        print("  Markt-ETF ohne ausreichende Daten, Region übersprungen")
        return None
    print(f"  Universum: {len(frames)} Werte geprüft, {sum(raus.values())} aussortiert {dict(raus)}")
    if not frames:
        return None

    # 1) Regime
    b50 = float(np.mean([d["close"].iloc[-1] > d["sma50"].iloc[-1] for _, d in frames.values()]))
    b200 = float(np.mean([d["close"].iloc[-1] > d["sma200"].iloc[-1] for _, d in frames.values()]))
    reg = regime.bewerten(bench_d, b50, b200, macro.bausteine(region, bench_d), cfg)
    print(f"  Regime {reg['score']}/100 {reg['stufe']} (Risiko-Faktor {reg['faktor']})")
    for k, v in reg["teile"].items():
        print(f"    {k}: {v['wert']} – {v['text']}")

    # 2) Relative Stärke
    bc = bench_d["close"]
    rs = pd.Series({s: ind.rs_roh(d["close"], bc).iloc[-1] for s, (u, d) in frames.items()}).dropna()
    rs_perz = rs.rank(pct=True) * 99
    rs_up = {s: bool(ind.rs_steigt(d["close"], bc).iloc[-1]) for s, (u, d) in frames.items()}

    sektoren = {}
    for s, (u, d) in frames.items():
        sektoren.setdefault(u.get("sector") or "", []).append(s)
    sek_wert = {}
    min_sektor = cfg["relative_strength"].get("min_sector_size", 3)
    for name, mitglieder in sektoren.items():
        if not name or (name not in etfs and len(mitglieder) < min_sektor):
            continue
        if name in etfs:
            sym, ed = etfs[name]
            wert, quelle = ind.rs_roh(ed["close"], bc).iloc[-1], sym
        else:
            wert, quelle = rs.reindex(mitglieder).median(), f"{len(mitglieder)} Aktien"
        if wert == wert:
            sek_wert[name] = (float(wert), quelle, len(mitglieder))
    sek_rang = pd.Series({k: v[0] for k, v in sek_wert.items()}).rank(pct=True) * 100 if sek_wert else pd.Series(dtype=float)
    sek_liste = sorted(({"name": k, "perz": float(sek_rang[k]), "quelle": v[1], "n": v[2], "rs": v[0]}
                        for k, v in sek_wert.items()), key=lambda x: -x["perz"])

    # 3) Kandidaten mit aktivem Setup
    rc = cfg["relative_strength"]
    kand = []
    for s, (u, d) in frames.items():
        if s not in rs_perz:
            continue
        aktiv, trig, treffer = signals.aktuell(d)
        if not aktiv:
            continue
        if rs_perz[s] < rc["min_percentile"]:
            continue
        sp = float(sek_rang.get(u.get("sector") or "", 50.0))
        if sp < 100 - rc["sector_top_pct"]:
            continue
        kand.append({"symbol": s, "u": u, "d": d, "setups": aktiv, "ausloeser": trig, "paare": treffer,
                     "rs": float(rs_perz[s]), "rs_steigt": rs_up[s], "sektor_perz": sp})
    print(f"  {len(kand)} Werte mit aktivem Setup und ausreichender relativer Stärke")

    # Umkehr an der Unterstützung, eigene Watchlist fürs Trendwechsel-Depot. Darf das Autodepot nicht aufhalten.
    umkehr = None
    if cfg.get("wende") and not cfg["regions"][region].get("nur_watchlist"):
        try:
            umkehr = wende.kandidaten(frames, bc, cfg)
        except Exception as e:
            print(f"::warning::Umkehr-Watchlist {region} fehlgeschlagen ({e.__class__.__name__}: {e})")

    # Fundamentaldaten nur für Kandidaten
    fc = cfg["fundamentals"]
    if fc["enabled"]:
        for k in kand + (umkehr or []):
            js = fundamentals.laden(k["symbol"], fc["refresh_days"])
            k["m"] = fundamentals.kennzahlen(js) if js else None
        kgv = {}
        for k in kand:
            m = k.get("m")
            if m and m["fwd_kgv"] and m["fwd_kgv"] > 0:
                kgv.setdefault(m["sektor"] or k["u"].get("sector"), []).append(m["fwd_kgv"])
        for k in kand + (umkehr or []):
            m = k.get("m")
            if m:
                k["fund"], k["fund_details"] = fundamentals.punkte(m, np.median(kgv.get(m["sektor"] or k["u"].get("sector"), [0])) or None)
                k["zahlen"] = m["naechste_zahlen"]
            else:
                k["fund"], k["fund_details"], k["zahlen"] = None, ["keine Fundamentaldaten"], None

    if umkehr is not None:
        umkehr = sorted((k for k in umkehr if k.get("fund") is None or k["fund"] >= fc["min_score"]),
                        key=lambda k: (k["signaltag"], k["rs"]), reverse=True)
        print(f"  Umkehr-Watchlist: {len(umkehr)} Werte")

    watch = []
    for k in kand:
        f = k.get("fund")
        if f is not None and f < fc["min_score"]:
            continue
        k["score"] = round(0.45 * k["rs"] + 0.2 * k["sektor_perz"] + 0.35 * (10 * f if f is not None else 50))
        k["note"] = note(k["score"], cfg)
        watch.append(k)
    watch.sort(key=lambda x: -x["score"])
    print(f"  Watchlist: {len(watch)} Werte")

    # 4) + 5) Alerts mit Handelsplan
    alerts, heute = [], dt.date.today()
    # Erst das Journal nachführen (Stops, Ausstiege), dann zählt das Limit den aktuellen Stand
    positionen = stand_depot({s: d for s, (u, d) in frames.items()})
    gesperrt = state.setdefault("alerts", {})
    for k in sorted(watch, key=lambda x: -x["rs"]):
        if not k["paare"] or cfg["regions"][region].get("nur_watchlist"):
            continue
        grund = None
        if reg["faktor"] == 0:
            grund = "Regime risk-off"
        elif cfg["alerts"].get("nur_starkes_regime") and reg["faktor"] < 1:
            grund = "nur bei starkem Regime"
        elif k["note"] == "C":
            grund = "Note C"
        elif reg["stufe"] == "schwach" and k["note"] != cfg["regime"]["weak_min_grade"]:
            grund = "schwaches Regime, nur Note A"
        elif fc.get("require") and k.get("fund") is None:
            grund = "keine Fundamentaldaten"
        elif k.get("zahlen") and np.busday_count(heute, dt.date.fromisoformat(k["zahlen"][:10])) <= cfg["plan"]["earnings_blackout_days"]:
            grund = f"Quartalszahlen am {k['zahlen'][:10]}"
        elif k["symbol"] in gesperrt and (heute - dt.date.fromisoformat(gesperrt[k["symbol"]])).days < cfg["alerts"]["repeat_after_days"]:
            grund = "kürzlich schon gemeldet"
        if grund is None:
            k["plan"] = plan.erstellen(k["d"].iloc[-1], cfg, reg["faktor"])
            if not k["plan"]["ok"]:
                grund = "; ".join(k["plan"]["hinweise"])
        if grund is None and len(alerts) >= cfg["alerts"]["max_per_run"]:
            grund = "Höchstzahl Alerts je Lauf erreicht"
        if grund is None:
            sektor = k["u"].get("sector") or ""
            risiko = k["plan"]["stueck"] * (k["plan"]["einstieg"] - k["plan"]["stop"])
            wert = k["plan"]["stueck"] * k["plan"]["einstieg"]
            grund = depot.pruefen(positionen, sektor, risiko, cfg, wert)
            if grund is None:
                positionen.append({"sektor": sektor, "risiko": risiko, "wert": wert})
        if grund:
            k["gesperrt"] = grund
            print(f"    {k['symbol']} {k['paare'][0]} nicht gemeldet: {grund}")
            continue
        alerts.append(k)
    for k in alerts:
        gesperrt[k["symbol"]] = heute.isoformat()
        k["alert"] = True
    print(f"  Alerts: {len(alerts)}")
    return {"exit": cfg["plan"].get("exit", "ziel"), "trail": cfg["plan"].get("trail_atr", 3.0),
            "region": region, "regime": reg, "breite": (b50, b200), "n": len(frames), "raus": dict(raus),
            "sektoren": sek_liste, "watch": watch, "alerts": alerts, "frames": frames, "bench": bench_d,
            "umkehr": umkehr}


def lauf(region_arg="ALL", cfg_pfad="config.yaml", uni_pfad="universe.csv"):
    cfg = yaml.safe_load(open(cfg_pfad, encoding="utf-8"))
    data.konfigurieren(cfg)
    signals.aktivieren(cfg)
    state = _state()
    if data.online() and universe.faellig(state, cfg, universe.laden(uni_pfad)):
        print("Indexlisten werden aktualisiert …")
        if universe.aktualisieren(cfg, uni_pfad):
            state["universe_aktualisiert"] = dt.date.today().isoformat()
    uni = universe.laden(uni_pfad)
    regionen = list(cfg["regions"]) if region_arg == "ALL" else region_arg.split(",")

    jr = journal.laden()
    ergebnisse = []
    sektoren = {u["symbol"]: u.get("sector") for u in uni}
    alle_frames = {}

    def stand_depot(frames):
        nonlocal jr
        alle_frames.update(frames)
        jr = journal.aktualisieren(jr, frames, cfg["journal"]["max_hold_days"], cfg)
        return depot.offene(jr, sektoren)

    for region in regionen:
        beobachten = bool(cfg["regions"][region].get("nur_watchlist"))
        try:
            res = region_scan(cfg, region, uni, state, stand_depot)
        except Exception as e:
            if not beobachten:
                raise
            print(f"::warning::Region {region} fehlgeschlagen ({e.__class__.__name__}: {e})")     # darf das Autodepot nicht aufhalten
            continue
        if not res:
            continue
        res["nur_watchlist"] = beobachten
        ergebnisse.append(res)
        zeilen = []
        for k in res["alerts"]:
            p = k["plan"]
            zeilen.append({"datum": k["d"].index[-1].strftime("%Y-%m-%d"), "region": region,
                           "symbol": k["symbol"], "name": k["u"]["name"], "setup": k["paare"][0][0],
                           "ausloeser": k["paare"][0][1], "note": k["note"], "regime": res["regime"]["score"],
                           "einstieg_plan": round(p["einstieg"], 4), "stop": round(p["stop"], 4),
                           "ziel": round(p["ziel"], 4), "stueck": p["stueck"], "status": "offen",
                           "ausstieg_art": "nachgezogen" if cfg["plan"].get("exit") == "nachgezogen" else "ziel"})
        jr = journal.neu(jr, zeilen)
    journal.speichern(jr)
    stats = journal.statistik(jr)
    papier = journal.papierdepot(jr, cfg["account"]["size_eur"])

    wochenbilanz = dt.date.today().weekday() == 4 and region_arg in ("ALL", "US")
    for res in ergebnisse:
        if res["nur_watchlist"]:                    # nur auf der Seite, keine Telegram-Nachricht
            continue
        if cfg["digest"]["daily"] or res["alerts"]:
            alert.senden(texte.digest(res, cfg, papier))
        for k in res["alerts"]:
            alert.senden(texte.alert(res, k))
    if wochenbilanz:
        alert.senden(texte.wochenbilanz(jr, stats, papier))

    web.schreiben(ergebnisse, jr, stats, regionen, papier, alle_frames, cfg)
    try:
        wende.schreiben({r["region"]: (r["bench"].index[-1].strftime("%Y-%m-%d"), r["umkehr"])
                         for r in ergebnisse if r["umkehr"] is not None})
    except Exception as e:
        print(f"::warning::Umkehr-Watchlist nicht gespeichert ({e.__class__.__name__}: {e})")
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(state, open(STATE, "w"), indent=1)
    data.meta_speichern()
    return ergebnisse


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--region", default="ALL", help="ALL oder Regionen mit Komma, z. B. DE,EURO")
    a = p.parse_args()
    lauf(a.region or "ALL")
