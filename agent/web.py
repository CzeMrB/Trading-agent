"""Schreibt docs/data.json für die Handy-Seite. Regionen aus früheren Läufen bleiben erhalten."""
import datetime as dt
import json
import os

import pandas as pd

from . import depot, signals, stimmung

PFAD = "docs/data.json"
SPALTEN = ["open", "high", "low", "close", "volume", "vol20", "sma20", "sma50", "sma200", "hoch20", "rsi",
           "bb_up", "bb_lo", "macd", "macd_sig", "stoch_k", "stoch_d", "cloud_top", "cloud_bot"]


def _p(x, n=4):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if x != x else round(x, n)


def _chart(d, n=260):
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


def trade_verlaeufe(jr, frames, cfg, alt):
    """Tagesverlauf je Journal-Trade. Ohne neue Kurse (andere Region) bleibt der alte Verlauf."""
    out = {}
    trail_atr = (cfg.get("plan") or {}).get("trail_atr", 3.0)
    for _, z in jr.iterrows():
        key = f"{z['symbol']}|{z['datum']}"
        einstieg = z["einstieg"]
        d = frames.get(z["symbol"])
        if d is None or einstieg != einstieg or str(z["status"]).startswith("verworfen"):
            if key in alt:
                out[key] = alt[key]
            continue
        ab = d.index.searchsorted(pd.Timestamp(z["datum"]), side="right")
        zu = z["status"] != "offen"
        trail = trail_atr if z.get("ausstieg_art") == "nachgezogen" else None
        p = depot.pfad(d, ab, einstieg, z["stop"], z["stueck"], trail,
                       z["ausstieg_datum"] if zu else None, z["gewinn_eur"] if zu else z["offen_eur"] if z["offen_eur"] == z["offen_eur"] else None)
        if p is None:
            continue
        out[key] = {"d": [x.strftime("%Y-%m-%d") for x in p["close"].index],
                    "c": [_p(v, 2) for v in p["close"]], "s": [_p(v, 2) for v in p["stop"]],
                    "pnl": [_p(v, 2) for v in p["pnl"]], "einstieg": _p(einstieg, 2),
                    "ziel": None if trail else _p(z["ziel"], 2), "zu": bool(zu)}
    return out


def verlauf(trades, start):
    """Depotstand je Tag aus den Verläufen aller Trades."""
    pfade = [pd.Series(t["pnl"], index=pd.to_datetime(t["d"]), dtype=float).dropna() for t in trades.values()]
    zu = [t["zu"] for t, p in zip(trades.values(), pfade) if len(p)]
    summe = depot.kurve([p for p in pfade if len(p)], zu)
    return {"d": [x.strftime("%Y-%m-%d") for x in summe.index], "stand": [round(start + float(v), 2) for v in summe]}


def regeln(cfg):
    """Die heute gültigen Parameter, für die Anzeige auf der Handy-Seite."""
    p, d, a = cfg.get("plan") or {}, cfg.get("depot") or {}, cfg["account"]
    return {"muster": [x.replace("|", " + ") for x in (cfg.get("signals") or {}).get("pairs") or signals.STANDARD],
            "depot": a["size_eur"], "risiko": a["risk_pct"], "position": a["max_position_pct"],
            "stop_atr": p.get("atr_mult"), "exit": p.get("exit", "ziel"), "trail_atr": p.get("trail_atr", 3.0),
            "gesamt": d.get("max_risiko_gesamt_pct"), "branche": d.get("max_risiko_sektor_pct"),
            "branche_wert": d.get("max_wert_sektor_pct"), "start": (cfg.get("journal") or {}).get("start")}


def schreiben(ergebnisse, jr, stats, regionen, papier=None, frames=None, cfg=None, max_watch=60, max_charts=25):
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
            "n": res["n"], "raus": res["raus"], "nur_watchlist": bool(res.get("nur_watchlist")),
            "sektoren": [{**s, "perz": round(s["perz"]), "rs": round(s["rs"], 4)} for s in res["sektoren"]],
            "watch": [_eintrag(k, i < max_charts or k.get("alert")) for i, k in enumerate(res["watch"][:max_watch])],
        }
    letzte = jr.tail(40).iloc[::-1].fillna("").to_dict("records") if not jr.empty else []
    out = {"stand": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
           "regionen": [regs[k] for k in sorted(regs, key=lambda k: (bool(regs[k].get("nur_watchlist")), k))],
           "journal": {"stats": stats, "letzte": letzte, "papier": papier}}
    if cfg is not None:
        trades = trade_verlaeufe(jr, frames or {}, cfg, (alt.get("journal") or {}).get("trades") or {})
        out["journal"]["trades"] = trades
        out["journal"]["verlauf"] = verlauf(trades, cfg["account"]["size_eur"])
        out["regeln"] = regeln(cfg)
    os.makedirs(os.path.dirname(PFAD), exist_ok=True)
    json.dump(out, open(PFAD, "w", encoding="utf-8"), ensure_ascii=False, default=str)
    stimmung.schreiben(out["regionen"])
