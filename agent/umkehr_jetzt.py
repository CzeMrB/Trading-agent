"""Wer steht nach heutigen Regeln auf der Umkehr-Watchlist? Nur zur Ansicht, mit den Kursen des letzten Tageslaufs."""
import json
import os

import numpy as np
import pandas as pd
import yaml

from . import data, fundamentals, indicators as ind, markt, umkehr_test as ut, universe


def lauf():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    uni, aus = universe.laden(), {"liste": [], "anzahl": {}}
    for region in markt.handelsregionen(cfg):
        bench, _, frames, _ = markt.laden(cfg, region, uni)
        roh = pd.Series({s: ind.rs_roh(d["close"], bench["close"]).iloc[-1] for s, (u, d) in frames.items()})
        rs, tag = roh.rank(pct=True) * 99, str(bench.index[-1].date())
        for s, (u, d) in frames.items():
            n = len(d)
            if n < 300:
                continue
            l, c, atr = d["low"].values, d["close"].values, d["atr"].values
            i, funde = n - 1, ut.finden(d)
            x = None
            for name in ("Doppelboden", "Bestätigt", "Kerze"):
                letzte = [j for j in funde[name] if j >= n - 10 and c[j:].min() >= funde[name][j]["stuetze"]]
                if letzte:
                    x = dict(funde[name][max(letzte)], stufe=name, signaltag=str(d.index[max(letzte)].date()))
                    break
            tief3 = l[-3:].min()
            if x is None and tief3 <= 0.9 * d["high"].iloc[-60:].max():
                h = ut.unterstuetzung(i, ut.tiefs(l), l, c, atr, tief3)
                x = h and {"stufe": "An der Unterstützung", "stuetze": h, "form": "", "signaltag": tag}
            if not x:
                continue
            aus["anzahl"][x["stufe"]] = aus["anzahl"].get(x["stufe"], 0) + 1
            if not rs.get(s, 0) >= cfg["relative_strength"]["min_percentile"]:
                continue
            js = fundamentals.laden(s, 7)
            m = fundamentals.kennzahlen(js) if js else None
            aus["liste"].append(dict(x, region=region, symbol=s, name=u["name"], stand=str(d.index[-1].date()), kurs=float(c[-1]),
                                     atr=float(atr[-1]), tief10=float(l[-10:].min()), rs=float(rs[s]),
                                     fund=fundamentals.punkte(m)[0] if m else None, zahlen=m["naechste_zahlen"] if m else None))
    os.makedirs("ergebnis", exist_ok=True)
    json.dump(aus, open("ergebnis/umkehr_jetzt.json", "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    lauf()
