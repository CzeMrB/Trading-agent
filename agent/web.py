"""Schreibt docs/data.json für die Handy-Seite (GitHub Pages)."""
import datetime as dt
import json
import os

import numpy as np

SPALTEN = ["open", "high", "low", "close", "volume", "bb_up", "bb_lo", "sma50", "sma200",
           "rsi", "macd", "macd_sig", "stoch_k", "stoch_d", "cloud_top", "cloud_bot"]


def _p(x, n=3):
    return None if x is None or x != x else round(float(x), n)


def _chart(d, n=120):
    t = d.tail(n)
    return {"d": [x.strftime("%Y-%m-%d") for x in t.index], **{c: [_p(v) for v in t[c]] for c in SPALTEN}}


def schreiben(lage, mk, alle, kandidaten, pfad="docs/data.json", max_werte=60, max_charts=25):
    kand = {k["u"]["symbol"] for k in kandidaten}

    def rel(k):
        x = k["r"] - k["ref"]
        return -9 if x != x else x

    alle = sorted(alle, key=lambda k: (k["u"]["symbol"] not in kand, -len(k["signale"]), -rel(k)))
    werte = []
    for i, k in enumerate(alle[:max_werte]):
        u = k["u"]
        werte.append({"symbol": u["symbol"], "name": u["name"], "markt": u["market"],
                      "kandidat": u["symbol"] in kand, "signale": list(k["signale"].values()),
                      "ret": _p(100 * k["r"], 1), "ref": _p(100 * k["ref"], 1), "ref_name": k["ref_name"],
                      "chart": _chart(k["d"]) if i < max_charts else None})
    out = {"stand": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "maerkte": {n: {"score": v["score"], "ret60": _p(100 * v["ret60"], 1)} for n, v in lage.items()},
           "makro": mk, "werte": werte}
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    json.dump(out, open(pfad, "w", encoding="utf-8"), ensure_ascii=False)
