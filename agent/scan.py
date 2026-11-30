"""Ablauf: Markt-Momentum -> Branchen-ETFs gegen Markt -> Einzelaktien -> Makro -> Alert."""
import argparse
import csv
import datetime as dt
import json
import os

import yaml

from . import alert, data, fundamentals, indicators as ind, macro, signals, web

STATE = os.path.join(data.CACHE, "state.json")


def _lade(symbol):
    df = data.laden(symbol)
    if df is None or len(df) < 120:
        print(f"  übersprungen (zu wenig Daten): {symbol}")
        return None
    return ind.berechnen(df)


def marktlage(cfg):
    lage = {}
    for name, sym in cfg["markets"].items():
        d = _lade(sym)
        if d is None:
            continue
        c = d["close"].iloc[-1]
        punkte = int(c > d["sma200"].iloc[-1]) + int(c > d["sma50"].iloc[-1]) + int(ind.rendite(d, 20) > 0)
        lage[name] = {"score": punkte, "ret60": ind.rendite(d, cfg["sector"]["lookback_days"])}
    return lage


def lauf(cfg_pfad="config.yaml", universe_pfad="universe.csv"):
    cfg = yaml.safe_load(open(cfg_pfad, encoding="utf-8"))
    uni = list(csv.DictReader(open(universe_pfad, encoding="utf-8")))
    print("1) Markt-Momentum")
    lage = marktlage(cfg)
    for n, v in lage.items():
        print(f"  {n}: {v['score']}/3, {100 * v['ret60']:+.1f} % in {cfg['sector']['lookback_days']} Tagen")

    print("2) Branchen-ETFs gegen Markt")
    branchen = {}
    for sym in sorted({u["sector_etf"] for u in uni if u["sector_etf"]}):
        d = _lade(sym + ".US")
        if d is not None:
            branchen[sym] = ind.rendite(d, cfg["sector"]["lookback_days"])

    print("3) Einzelaktien")
    kandidaten, ueber50, gesamt, alle = [], {}, {}, []
    for u in uni:
        d = _lade(u["symbol"])
        if d is None:
            continue
        m = u["market"]
        gesamt[m] = gesamt.get(m, 0) + 1
        ueber50[m] = ueber50.get(m, 0) + int(d["close"].iloc[-1] > d["sma50"].iloc[-1])
        s = signals.erkennen(d)
        r_aktie = ind.rendite(d, cfg["stock"]["lookback_days"])
        etf = u["sector_etf"]
        markt_ret = lage[m]["ret60"] if m in lage else float("nan")
        if etf and etf in branchen:
            referenz, ref_name, branche_ok = branchen[etf], f"Branche {etf}", branchen[etf] > markt_ret
        else:
            referenz, ref_name, branche_ok = markt_ret, "Markt", True
        k = {"u": u, "signale": s, "r": r_aktie, "ref": referenz, "ref_name": ref_name, "d": d}
        alle.append(k)
        if (m in lage and lage[m]["score"] >= cfg["market"]["min_score"] and branche_ok
                and len(s) >= cfg["stock"]["min_signals"] and r_aktie > referenz):
            kandidaten.append(k)

    print("4) Makro")
    mk = macro.score()
    if mk is None:
        print("  Makrodaten nicht abrufbar")
        if cfg["macro"]["required"]:
            kandidaten = []
    else:
        for z in mk["details"]:
            print("  " + z)
        if mk["score"] < cfg["macro"]["min_score"]:
            print(f"  Makro {mk['score']}/{mk['max']} unter Schwelle {cfg['macro']['min_score']}, kein Alert")
            kandidaten = []

    if cfg["fundamentals"]["enabled"]:
        gefiltert = []
        for k in kandidaten:
            ok, text = fundamentals.pruefen(k["u"]["symbol"])
            k["fund"] = text
            if ok is not False:
                gefiltert.append(k)
        kandidaten = gefiltert

    web.schreiben(lage, mk, alle, kandidaten)
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    heute = dt.date.today()
    neu = [k for k in kandidaten
           if (heute - dt.date.fromisoformat(state.get(k["u"]["symbol"], "2000-01-01"))).days
           >= cfg["alert"]["repeat_after_days"]]
    neu.sort(key=lambda k: (-len(k["signale"]), -(k["r"] - k["ref"])))
    neu = neu[: cfg["alert"]["max_per_run"]]

    print("5) Ergebnis")
    if not neu:
        print("  Keine neuen Kandidaten.")
        return []
    zeilen = [f"Trading-Agent {heute.isoformat()}: {len(neu)} Kandidat(en)"]
    if mk:
        zeilen.append(f"Makro {mk['score']}/{mk['max']}")
    for k in neu:
        u = k["u"]
        zeilen.append(f"\n{u['name']} ({u['symbol']}), Markt {u['market']} ({lage[u['market']]['score']}/3)")
        zeilen += [f"- {t}" for t in k["signale"].values()]
        zeilen.append(f"- {100 * k['r']:+.1f} % in {cfg['stock']['lookback_days']} Tagen "
                      f"gegen {100 * k['ref']:+.1f} % {k['ref_name']}")
        if k.get("fund"):
            zeilen.append(f"- {k['fund']}")
        state[u["symbol"]] = heute.isoformat()
    zeilen.append("\nFilter, keine Anlageberatung.")
    alert.senden("\n".join(zeilen))
    os.makedirs(data.CACHE, exist_ok=True)
    json.dump(state, open(STATE, "w"))
    return neu


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--universe", default="universe.csv")
    a = p.parse_args()
    lauf(a.config, a.universe)
