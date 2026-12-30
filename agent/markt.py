"""Lädt eine Region: Markt-ETF, Sektor-ETFs und bereinigtes Aktienuniversum, alles in Euro."""
from collections import Counter

from . import data, fx, indicators as ind


def _eur(sym):
    df = data.laden(sym)
    if df is None or df.empty:
        return None
    return fx.in_eur(df, sym)


def handelsregionen(cfg):
    """Regionen, in denen die Depots handeln (ohne solche, die nur auf der Watchlist stehen)."""
    return [r for r, rc in cfg["regions"].items() if not rc.get("nur_watchlist")]


def laden(cfg, region, uni):
    rc = cfg["regions"][region]
    uc = cfg["universe"]
    data.vorladen(["EURUSD.FOREX", rc["benchmark"], *(rc.get("sector_etfs") or {}).values(),
                   *[u["symbol"] for u in uni if u["region"] == region]])
    try:
        bench = _eur(rc["benchmark"])
    except Exception as e:
        print(f"  Markt-ETF {rc['benchmark']}: {e}")
        bench = None
    if bench is None or len(bench) < 260:
        return None, {}, {}, Counter({"Markt-ETF fehlt": 1})
    bench_d = ind.berechnen(bench)
    etfs = {}
    for sektor, sym in (rc.get("sector_etfs") or {}).items():
        try:
            df = _eur(sym)
            if df is not None and len(df) >= 260:
                etfs[sektor] = (sym, ind.berechnen(df))
        except Exception as e:
            print(f"  Sektor-ETF {sym}: {e}")
    frames, raus = {}, Counter()
    letzter = bench_d.index[-1]
    for u in uni:
        if u["region"] != region:
            continue
        sym = u["symbol"]
        try:
            df = _eur(sym)
        except Exception as e:
            raus["keine Euro-Umrechnung"] += 1
            continue
        if df is None:
            raus["keine Kursdaten"] += 1
            continue
        if len(df) < uc["min_history_days"]:
            raus["zu kurze Historie"] += 1
            continue
        if (letzter - df.index[-1]).days > 5:
            raus["Kurse veraltet"] += 1
            continue
        if (df["volume"].iloc[-20:] <= 0).sum() > 2:
            raus["lückenhafte Daten"] += 1
            continue
        d = ind.berechnen(df)
        if d["close"].iloc[-1] < uc["min_price_eur"]:
            raus["Kurs unter Mindestpreis"] += 1
            continue
        if not d["umsatz20"].iloc[-1] >= rc["min_turnover_eur"]:
            raus["zu wenig Handelsumsatz"] += 1
            continue
        frames[sym] = (u, d)
    return bench_d, etfs, frames, raus
