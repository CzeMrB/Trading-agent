"""Backtest: drei Einstiege im Muster Trendfortsetzung, sonst alles gleich.

Ausbruch  (heutige Regel): Schluss über 20-Tage-Hoch mit 1,5-fachem Volumen.
Abprall   (im Rücksetzer): Setup aktiv, Tagestief an SMA20 (max. 1 % darüber) oder SMA50 (max. 2 % darüber),
          grüne Kerze mit Schluss über dem Vortageshoch.
Rücktest  (nach dem Ausbruch): in den 10 Tagen danach Tagestief zurück bis höchstens 1 % über die
          Ausbruchsmarke, grüne Kerze mit Schluss über der Marke. Nur der erste je Ausbruch.
Kauf jeweils zur nächsten Eröffnung, Stop, Ausstieg, Kosten, Regime und relative Stärke wie heute.
Die Bedingungen stehen vor dem Test fest und werden nicht nachgestellt.
"""
import copy
import datetime as dt
import json
import math

import numpy as np
import pandas as pd
import yaml

from . import backtest as bt, data, depot, indicators as ind, journal, markt, plan, regime, signals, universe
from .fmt import zahl

NAMEN = ["Ausbruch", "Abprall", "Rücktest"]


def einstiege(d):
    s, t, _ = signals.paare(d)
    setup = s["Trendfortsetzung"] | s["Trendfortsetzung"].shift(1, fill_value=False)
    c, o, h, l = d["close"], d["open"], d["high"], d["low"]
    ausbruch = setup & t["Ausbruch"]
    abprall = setup & (c > o) & (c > h.shift()) & ((l <= d["sma20"] * 1.01) | (l <= d["sma50"] * 1.02))
    ruecktest = pd.Series(False, index=d.index)
    for i in np.where(ausbruch.values)[0]:
        marke = d["hoch20"].iloc[i]
        for j in range(i + 1, min(i + 11, len(d))):
            if l.iloc[j] <= marke * 1.01 and c.iloc[j] > marke and c.iloc[j] > o.iloc[j]:
                ruecktest.iloc[j] = True
                break
    return {"Ausbruch": ausbruch, "Abprall": abprall, "Rücktest": ruecktest}


def region_test(cfg, region, uni, trades, kandidaten):
    bench_d, _, frames, _ = markt.laden(cfg, region, uni)
    if bench_d is None or not frames:
        print(f"{region}: keine Daten")
        return
    print(f"{region}: {len(frames)} Werte")
    bc, idx = bench_d["close"], bench_d.index
    rs_perz = pd.DataFrame({s: ind.rs_roh(d["close"], bc) for s, (u, d) in frames.items()}).reindex(idx).rank(axis=1, pct=True) * 99
    b50 = pd.DataFrame({s: (d["close"] > d["sma50"]).where(d["sma50"].notna()) for s, (u, d) in frames.items()}).reindex(idx).mean(axis=1)
    b200 = pd.DataFrame({s: (d["close"] > d["sma200"]).where(d["sma200"].notna()) for s, (u, d) in frames.items()}).reindex(idx).mean(axis=1)
    f = lambda x: ((x - 0.3) / 0.4).clip(0, 1)
    score = (100 * (30 * ind.trend01(bench_d) + 30 * (0.5 * f(b50) + 0.5 * f(b200))) / 60).fillna(0)

    a = cfg["account"]
    trail = cfg["plan"].get("trail_atr", 3.0)
    max_tage = cfg["journal"].get("max_hold_days_trailing", 120)
    gebuehr, schlupf = journal.kosten_cfg(cfg)
    cfg_bt = copy.deepcopy(cfg)
    cfg_bt["plan"]["atr_mult"] = bt.START_ATR
    cfg_bt["account"]["size_eur"] = 1e12
    for s, (u, d) in frames.items():
        for name, signal in einstiege(d).items():
            frei_ab = 0
            for i in np.where(signal.values)[0]:
                if i < max(frei_ab, 260) or i + 1 >= len(d):
                    continue
                datum = d.index[i]
                sc = score.get(datum, np.nan)
                rsp = rs_perz.at[datum, s] if datum in rs_perz.index else np.nan
                if sc != sc or not rsp >= cfg["relative_strength"]["min_percentile"]:
                    continue
                faktor, _ = regime.stufe(sc, cfg)
                if faktor == 0:
                    continue
                pl = plan.erstellen(d.iloc[i], cfg_bt, faktor)
                einstieg = d["open"].iloc[i + 1]
                if not pl["ok"] or einstieg <= pl["stop"]:
                    continue
                res = journal.simulieren(d, i + 1, pl["stop"], pl["ziel"], max_tage, trail)
                if not res:
                    continue
                j, preis, grund = res
                r_stk = einstieg - pl["stop"]
                stueck = max(1, math.floor(a["size_eur"] * a["risk_pct"] / 100 * faktor / r_stk))
                k = 2 * gebuehr + stueck * (einstieg + preis) * schlupf
                trades.append({"datum": datum, "variante": name, "r": (stueck * (preis - einstieg) - k) / (stueck * r_stk),
                               "tage": j - i})
                frei_ab = j + 1
                n = depot.stueckzahl(a["size_eur"] * a["risk_pct"] / 100 * faktor, r_stk, einstieg, cfg)
                if n < 1:
                    continue
                netto = n * (preis - einstieg) - (2 * gebuehr + n * (einstieg + preis) * schlupf)
                pf = depot.pfad(d, i + 1, einstieg, pl["stop"], n, trail, d.index[j], netto)
                kandidaten[name].append({"datum": datum, "ende": d.index[j], "symbol": s, "sektor": u.get("sector") or "",
                                         "rs": float(rsp), "einstieg": einstieg, "start_stop": pl["stop"], "stueck": n,
                                         "risiko": n * r_stk, "netto": netto, "r": netto / (n * r_stk), **pf})


def lauf():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    signals.aktivieren(cfg)
    data.LANG = True
    uni = universe.laden()
    trades, kandidaten = [], {n: [] for n in NAMEN}
    for r in markt.handelsregionen(cfg):
        region_test(cfg, r, uni, trades, kandidaten)
    data.meta_speichern()
    t = pd.DataFrame(trades)
    if t.empty:
        print("Keine Trades.")
        return
    grenze = t[t["variante"] == "Ausbruch"]["datum"].quantile(0.7)
    out = {"stand": dt.date.today().isoformat(), "grenze": str(pd.Timestamp(grenze).date()), "zeilen": []}
    for name in NAMEN:
        for zeitraum, x in (("Entwicklung", t[(t["variante"] == name) & (t["datum"] < grenze)]),
                            ("Prüfung", t[(t["variante"] == name) & (t["datum"] >= grenze)])):
            if x.empty:
                continue
            z = {"einstieg": name, "zeitraum": zeitraum, "n": len(x), "treffer": float((x["r"] > 0).mean()),
                 "r_schnitt": float(x["r"].mean()), "tage": float(x["tage"].mean())}
            out["zeilen"].append(z)
        out[name] = [z for z in bt.depot_vergleich(kandidaten[name], cfg, pd.Timestamp(grenze))
                     if z["gruppe"].startswith("mit Limit")]
    print(f"\nPrüfzeitraum ab {out['grenze']}, nach Kosten")
    for z in out["zeilen"]:
        print(f"ERGEBNIS {z['einstieg']} {z['zeitraum']}: {z['n']} Trades, Treffer {zahl(100 * z['treffer'], 0)} %, "
              f"Ø {zahl(z['r_schnitt'])}R, {zahl(z['tage'], 0)} Tage")
    for name in NAMEN:
        for z in out[name]:
            print(f"ERGEBNIS Depot {name}: " + bt.depot_zeile(z))
    json.dump(out, open("docs/einstieg.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    lauf()
