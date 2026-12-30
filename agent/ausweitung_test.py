"""Nur Test: Was bringt die Regel des Autodepots außerhalb von DE und US? Ändert nichts am täglichen Scan.

Nimmt die Regeln aus config.yaml unverändert (region_test aus agent/backtest.py) und rechnet weitere
Regionen in Euro. Kosten in drei Stufen, weil Spanne und Steuern dort höher sind als bei DE und US.
Grenze zwischen Entwicklung und Prüfung wie im bestehenden Backtest (10.02.2021).
"""
import copy
import io
import json
import re
import time

import numpy as np
import pandas as pd
import requests
import yaml

from . import backtest, data, depot, fundamentals, fx, momentum_test, signals, start, universe

GRENZE = pd.Timestamp("2021-02-10")
W = "https://en.wikipedia.org/wiki/"
SEITEN = {  # Region: [(Seite, Yahoo-Endung, Mindestzahl)]
    "EURO": [("CAC_40", "PA", 35), ("AEX_index", "AS", 20), ("FTSE_MIB", "MI", 35), ("IBEX_35", "MC", 30),
             ("BEL_20", "BR", 15), ("OMX_Helsinki_25", "HE", 20), ("Austrian_Traded_Index", "VI", 15), ("PSI-20", "LS", 12)],
    "EUROPA_REST": [("FTSE_100_Index", "L", 90), ("Swiss_Market_Index", "SW", 18), ("OMX_Stockholm_30", "ST", 25),
                    ("OMX_Copenhagen_25", "CO", 20)],
    "HK": [("Hang_Seng_Index", "HK", 50)],
    "INDIEN": [("NIFTY_50", "NS", 45)],
}
BENCH = {"EURO": "EXW1.DE", "EUROPA_REST": "EXSA.DE", "JAPAN": "^N225", "HK": "^HSI", "INDIEN": "^NSEI", "KR_TW": "^KS11"}
WAEHRUNG = {"L": "GBP", "SW": "CHF", "ST": "SEK", "CO": "DKK", "T": "JPY", "HK": "HKD", "NS": "INR", "KS": "KRW", "TW": "TWD",
            "^N225": "JPY", "^HSI": "HKD", "^NSEI": "INR", "^KS11": "KRW"}
SEKTOR = {"Technik": "Technology", "Gesundheit": "Healthcare", "Finanzen": "Financial Services", "Immobilien": "Real Estate",
          "Versorger & Energie": "Energy", "Rohstoffe & Chemie": "Basic Materials", "Industrie": "Industrials",
          "Kommunikation & Medien": "Communication Services", "Konsum": "Consumer Cyclical", "Sonstige": ""}


def holen(seite):
    r = requests.get(W + seite, headers={"User-Agent": "Mozilla/5.0 (trading-agent, privat)"}, timeout=30)
    r.raise_for_status()
    return r.text


def kuerzel(roh, ende):
    k = re.sub(r"\[.*?\]", "", str(roh)).strip().upper().split(":")[-1].strip()
    if ende == "HK":
        z = re.sub(r"\D", "", k)
        return z.zfill(4) + ".HK" if z else None
    m = re.fullmatch(r"(.+)\.(PA|AS|MI|MC|BR|HE|VI|LS|L|SW|ST|CO|NS|DE)", k)
    if m:
        k, ende = m.groups()
    k = re.sub(r"[ .]", "-", k.rstrip("."))
    return f"{k}.{ende}" if re.fullmatch(r"[A-Z0-9&-]{1,14}", k) else None


def liste(seite, ende, mindest):
    beste = []
    for t in pd.read_html(io.StringIO(holen(seite))):
        if isinstance(t.columns, pd.MultiIndex):
            t.columns = [c[-1] for c in t.columns]
        tc = universe._spalte(t, universe.TICKER_SPALTEN)
        if tc is None or len(t) < mindest * 0.8:
            continue
        nc, sc = universe._spalte(t, universe.NAME_SPALTEN), universe._spalte(t, universe.SEKTOR_SPALTEN)
        out = [(kuerzel(z[tc], ende), str(z[nc]) if nc is not None else "", str(z[sc]) if sc is not None else "")
               for _, z in t.iterrows()]
        out = [x for x in out if x[0]]
        if len(out) > len(beste) and len(out) < 2.5 * mindest:
            beste = out
    return beste


def zusammenstellen(uni):
    da = {data.yahoo_symbol(u["symbol"]) for u in uni}
    neu = []

    def dazu(region, zeilen):
        for s, n, b in zeilen:
            if s and s not in da:
                da.add(s)
                neu.append({"symbol": s, "name": n, "region": region, "sector": SEKTOR.get(start.branche(b), ""), "index": region})

    try:
        dazu("EURO", [x for x in start.stoxx() if not x[0].endswith(".DE")])
    except Exception as e:
        print("Euro Stoxx 50:", e)
    for region, seiten in SEITEN.items():
        for seite, ende, mindest in seiten:
            try:
                l = liste(seite, ende, mindest)
                dazu(region, l)
                print(f"LISTE {seite}: {len(l)} Werte, z. B. {[x[0] for x in l[:4]]}")
            except Exception as e:
                print(f"LISTE {seite}: {e.__class__.__name__} {e}")
    try:
        codes = sorted(set(re.findall(r"(?:TYO|TSE|TYO:\s*</?[^>]*>)[^0-9]{0,200}?(\d{3}[0-9A])\b", holen("Nikkei_225"))))
        dazu("JAPAN", [(c + ".T", "", "") for c in codes])
        print(f"LISTE Nikkei 225: {len(codes)}")
    except Exception as e:
        print("LISTE Nikkei:", e)
    asien = [(t.split(":")[0], t.split(":")[1], g) for g, z in start.ASIEN.items() for t in z.split()]
    for ende, region in (("T", "JAPAN"), ("HK", "HK"), ("NS", "INDIEN"), ("KS", "KR_TW"), ("TW", "KR_TW")):
        dazu(region, [x for x in asien if x[0].endswith("." + ende)])
    return neu


_kurse = {}


def in_eur(df, sym):
    """Ersatz für fx.in_eur mit allen Währungen und Entfernen offensichtlicher Datenfehler."""
    if df is None:
        return None
    med = df["close"].rolling(7, center=True, min_periods=3).median()
    df = df[(df["close"] / med).between(0.4, 2.5)]
    w = "USD" if sym.endswith(".US") else WAEHRUNG.get(sym, WAEHRUNG.get(sym.rsplit(".", 1)[-1]))
    if not w:
        return df
    if w not in _kurse:
        k = data.laden("EURUSD.FOREX" if w == "USD" else f"EUR{w}=X")
        k = k["close"]
        m = k.rolling(11, center=True, min_periods=3).median()
        _kurse[w] = k[(k / m).between(0.9, 1.1)]
    k = _kurse[w]
    f = k.reindex(df.index.union(k.index)).ffill().reindex(df.index)
    out = df.copy()
    for c in ("open", "high", "low", "close"):
        out[c] = out[c] / f / (100 if w == "GBP" else 1)
    return out.dropna()


def neue_kosten(kand, slip, gebuehr=1.0, alt=0.0005):
    out = []
    for k in kand:
        n, e = k["stueck"], k["einstieg"]
        p = (k["netto"] + 2 * gebuehr + n * e * (1 + alt)) / (n * (1 - alt))
        netto = n * (p - e) - 2 * gebuehr - n * (e + p) * slip
        pnl = k["pnl"].copy()
        pnl.iloc[-1] = netto
        out.append({**k, "netto": netto, "r": netto / (n * (e - k["start_stop"])), "pnl": pnl})
    return out


def stat(kand):
    r = np.array([k["r"] for k in kand])
    if len(r) < 2:
        return f"{len(r)} Trades"
    return (f"{len(r)} Trades, Treffer {100 * (r > 0).mean():.0f} %, Ø {r.mean():+.3f}R ± {r.std(ddof=1) / len(r) ** .5:.3f}, "
            f"Median {np.median(r):+.2f}, ohne beste 3: {np.sort(r)[:-3].mean() if len(r) > 5 else float('nan'):+.3f}")


def main():
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    signals.aktivieren(cfg)
    data.LANG = True
    fx.in_eur = in_eur
    uni = universe.laden()
    uni += zusammenstellen(uni)
    for r, b in BENCH.items():
        cfg["regions"][r] = {"benchmark": b, "indices": {}, "exchange": "", "min_turnover_eur": 1000000, "sector_etfs": {}}
    kand, frames = {}, {}
    from . import markt
    echt = markt.laden

    def merken(c, region, u):
        t = time.time()
        res = echt(c, region, u)
        frames[region] = res
        print(f"KURSE {region}: {len(res[2])} von {sum(x['region'] == region for x in u)} nutzbar, raus {dict(res[3])}, {time.time() - t:.0f} s")
        return res

    markt.laden = merken
    data.vorladen([f"EUR{w}=X" for w in set(WAEHRUNG.values())])
    for region in cfg["regions"]:
        kand[region] = []
        t = time.time()
        try:
            backtest.region_test(copy.deepcopy(cfg), region, uni, kand[region])
        except Exception as e:
            print(f"FEHLER {region}: {e.__class__.__name__} {e}")
        print(f"DAUER {region}: {time.time() - t:.0f} s")
    print()
    for region, k in kand.items():
        for slip in (0.0005, 0.0015, 0.003):
            x = neue_kosten(k, slip)
            print(f"ERGEBNIS {region} Kosten {100 * slip:.2f} %: gesamt {stat(x)}")
            print(f"ERGEBNIS {region}    bis 2021: {stat([a for a in x if a['datum'] < GRENZE])}")
            print(f"ERGEBNIS {region}    ab 2021:  {stat([a for a in x if a['datum'] >= GRENZE])}")
    print()
    basis = kand["DE"] + kand["US"]
    for slip in (0.0005, 0.0015, 0.003):
        for titel, dazu in (("DE+US", []), ("+EURO", ["EURO"]), ("+ganz Europa", ["EURO", "EUROPA_REST"]),
                            ("+Europa+Asien", ["EURO", "EUROPA_REST", "JAPAN", "HK", "INDIEN", "KR_TW"])):
            alle = basis + [a for r in dazu for a in neue_kosten(kand[r], slip)]
            for z in backtest.depot_vergleich(alle, cfg, GRENZE):
                if z["gruppe"].startswith("mit Limit"):
                    print(f"DEPOT {titel} (neue Regionen {100 * slip:.2f} %): {backtest.depot_zeile(z)}")
    print()
    # Momentum-Depot mit größerem Universum
    for titel, regs in (("DE+US", ["DE", "US"]), ("+EURO", ["DE", "US", "EURO"]), ("+ganz Europa", ["DE", "US", "EURO", "EUROPA_REST"]),
                        ("nur Europa mit DE", ["DE", "EURO", "EUROPA_REST"]), ("+Europa+Asien", list(cfg["regions"]))):
        opens, closes, ueber = {}, {}, {}
        for r in regs:
            b, _, fr, _ = frames[r]
            if b is None:
                continue
            stark = b["close"] > b["sma200"]
            for s, (u, d) in fr.items():
                opens[s], closes[s] = d["open"], d["close"]
                ueber[s] = stark.reindex(d.index.union(stark.index)).ffill().reindex(d.index)
        roh = pd.DataFrame(closes).sort_index()
        # Nur Tage, an denen ein Großteil handelt, sonst entstehen Lücken durch unterschiedliche Feiertage
        roh = roh[roh.notna().sum(axis=1) > 0.2 * roh.notna().sum(axis=1).rolling(20, min_periods=1).max()]
        oeff, schluss = pd.DataFrame(opens).reindex(roh.index), roh.ffill()
        hand = roh.notna() | roh.shift(1).notna() | roh.shift(2).notna()
        ok = pd.DataFrame(ueber).reindex(roh.index).ffill().fillna(False).astype(bool)
        punkte = (schluss.shift(21) / schluss.shift(252) - 1).where(hand)
        monat = pd.Series(roh.index, index=roh.index).groupby([roh.index.year, roh.index.month]).max()
        tage = {t for t in set(monat.iloc[:-1]) if t >= pd.Timestamp("2005-11-20")}
        reihe, orders, spitze = momentum_test.simulieren(oeff, schluss, punkte, ok, tage, 20, 5000, 1.0, 0.0005)
        gleich = (1 + roh.pct_change(fill_method=None).clip(-0.9, 3).mean(axis=1)).cumprod()
        for ab in momentum_test.AB:
            a, g = momentum_test.kennzahlen(reihe, pd.Timestamp(ab)), momentum_test.kennzahlen(gleich, pd.Timestamp(ab))
            print(f"MOMENTUM {titel} ab {ab[:4]}: {100 * a['pro_jahr']:.1f} % p.a., Rückgang {100 * a['rueckgang']:.0f} %; "
                  f"alle Aktien gleich: {100 * g['pro_jahr']:.1f} % p.a.")
        neu = [s for s in spitze if s.rsplit(".", 1)[-1] not in ("US", "XETRA")]
        print(f"MOMENTUM {titel}: heute {len(neu)} von 20 aus neuen Regionen: {neu}")
    print()
    data.LANG = False
    for r in cfg["regions"]:
        syms = list(frames[r][2])[::max(1, len(frames[r][2]) // 8)][:8]
        gut, pkt = 0, []
        for s in syms:
            try:
                m = fundamentals.kennzahlen(fundamentals._yahoo(s))
                p, det = fundamentals.punkte(m, None)
                gut += p is not None
                pkt.append((s, p, m.get("naechste_zahlen")))
            except Exception as e:
                pkt.append((s, e.__class__.__name__, None))
        print(f"FUNDAMENTAL {r}: {gut} von {len(syms)}: {pkt}")


if __name__ == "__main__":
    main()
