"""Schreibt docs/data.json für die Handy-Seite. Regionen aus früheren Läufen bleiben erhalten."""
import datetime as dt
import json
import os

from . import signals

PFAD = "docs/data.json"
SPALTEN = ["open", "high", "low", "close", "volume", "bb_up", "bb_lo", "sma50", "sma200",
           "rsi", "macd", "macd_sig", "stoch_k", "stoch_d", "cloud_top", "cloud_bot"]


def _p(x, n=4):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if x != x else round(x, n)


def _chart(d, n=160):
    t = d.tail(n)
    return {"d": [x.strftime("%Y-%m-%d") for x in t.index], **{c: [_p(v) for v in t[c]] for c in SPALTEN}}


def _eintrag(k, mit_chart):
    e = {"symbol": k["symbol"], "name": k["u"]["name"], "sektor": k["u"].get("sector"),
         "index": k["u"].get("index"), "kurs": _p(k["d"]["close"].iloc[-1], 2),
         "datum": k["d"].index[-1].strftime("%Y-%m-%d"), "note": k["note"], "score": k["score"],
         "rs": round(k["rs"]), "rs_steigt": k["rs_steigt"], "sektor_perz": round(k["sektor_perz"]),
         "setups": [{"name": s, "text": signals.SETUP_TEXT[s]} for s in k["setups"]],
         "ausloeser": k["ausloeser"], "paare": [list(p) for p in k["paare"]],
         "fund": k.get("fund"), "fund_details": k.get("fund_details", []), "zahlen": k.get("zahlen"),
         "alert": bool(k.get("alert")), "gesperrt": k.get("gesperrt")}
    if k.get("plan"):
        e["plan"] = {x: (_p(v, 2) if isinstance(v, float) else v) for x, v in k["plan"].items()}
    if mit_chart:
        e["chart"] = _chart(k["d"])
    return e


def schreiben(ergebnisse, jr, stats, regionen, papier=None, max_watch=60, max_charts=25):
    try:
        alt = json.load(open(PFAD, encoding="utf-8"))
    except Exception:
        alt = {}
    regs = {r["region"]: r for r in alt.get("regionen", []) if r.get("region") not in regionen}
    for res in ergebnisse:
        reg = res["regime"]
        regs[res["region"]] = {
            "region": res["region"], "stand": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "regime": reg, "breite": [round(res["breite"][0], 3), round(res["breite"][1], 3)],
            "n": res["n"], "raus": res["raus"],
            "sektoren": [{**s, "perz": round(s["perz"]), "rs": round(s["rs"], 4)} for s in res["sektoren"]],
            "watch": [_eintrag(k, i < max_charts or k.get("alert")) for i, k in enumerate(res["watch"][:max_watch])],
        }
    letzte = jr.tail(40).iloc[::-1].fillna("").to_dict("records") if not jr.empty else []
    out = {"stand": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "regionen": [regs[k] for k in sorted(regs)],
           "journal": {"stats": stats, "letzte": letzte, "papier": papier}}
    os.makedirs(os.path.dirname(PFAD), exist_ok=True)
    json.dump(out, open(PFAD, "w", encoding="utf-8"), ensure_ascii=False, default=str)
