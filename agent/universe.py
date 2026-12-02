"""Aktienuniversum: Indexmitglieder von DAX, MDAX, SDAX, S&P 500, Nasdaq-100 und Dow Jones.

Kostenlos aus den Wikipedia-Listen (Standard) oder über EODHD-Fundamentaldaten (bezahlt).
Wird wöchentlich erneuert. Liefert eine Quelle nichts, bleiben die bisherigen Werte dieses Index erhalten.
"""
import csv
import datetime as dt
import io
import json
import os
import re
import time

import pandas as pd
import requests
import yaml

from . import data

FELDER = ["symbol", "name", "region", "sector", "index"]

WIKI = {
    "GSPC.INDX": ["https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"],
    "NDX.INDX": ["https://en.wikipedia.org/wiki/Nasdaq-100"],
    "DJI.INDX": ["https://en.wikipedia.org/wiki/Dow_Jones_Industrial_Average"],
    "GDAXI.INDX": ["https://en.wikipedia.org/wiki/DAX", "https://de.wikipedia.org/wiki/DAX"],
    "MDAXI.INDX": ["https://en.wikipedia.org/wiki/MDAX", "https://de.wikipedia.org/wiki/MDAX"],
    "SDAXI.INDX": ["https://en.wikipedia.org/wiki/SDAX", "https://de.wikipedia.org/wiki/SDAX"],
}
MINDEST = {"GSPC.INDX": 450, "NDX.INDX": 90, "DJI.INDX": 28, "GDAXI.INDX": 35, "MDAXI.INDX": 40, "SDAXI.INDX": 55}

# GICS-Sektoren (Wikipedia) auf die Yahoo-Bezeichnungen der Sektor-ETFs in config.yaml
GICS = {"Information Technology": "Technology", "Financials": "Financial Services", "Health Care": "Healthcare",
        "Consumer Discretionary": "Consumer Cyclical", "Consumer Staples": "Consumer Defensive",
        "Materials": "Basic Materials", "Communication Services": "Communication Services",
        "Industrials": "Industrials", "Energy": "Energy", "Utilities": "Utilities", "Real Estate": "Real Estate"}

TICKER_SPALTEN = ("symbol", "ticker", "kürzel", "börsenkürzel", "handelssymbol")
NAME_SPALTEN = ("security", "company", "name", "unternehmen")
SEKTOR_SPALTEN = ("gics sector", "sector", "industry", "prime standard sector", "branche", "sektor")


def laden(pfad="universe.csv"):
    return list(csv.DictReader(open(pfad, encoding="utf-8")))


def _kopf(c):
    """Spaltenkopf ohne Fußnoten wie [12] und ohne Zusatzzeichen, klein geschrieben."""
    c = re.sub(r"\[.*?\]", "", str(c))
    return re.sub(r"\s+", " ", c).strip().lower()


def _spalte(df, namen):
    for c in df.columns:
        k = _kopf(c)
        if k in namen or any(k.startswith(n) for n in namen):
            return c
    return None


def _isin_cache():
    pfad = f"{data.CACHE}/isin.json"
    try:
        return pfad, json.load(open(pfad))
    except Exception:
        return pfad, {}


def _isin_zu_code(isins):
    """Übersetzt ISINs über die Yahoo-Suche in Xetra-Kürzel (zwischengespeichert)."""
    import yfinance as yf
    pfad, cache = _isin_cache()
    for isin in isins:
        if isin in cache:
            continue
        code = None
        try:
            quotes = yf.Search(isin, max_results=8).quotes or []
            for q in quotes:
                sym = q.get("symbol", "")
                if sym.endswith(".DE"):
                    code = sym[:-3]
                    break
        except Exception as e:
            print(f"    ISIN {isin}: {e.__class__.__name__}")
        cache[isin] = code
        time.sleep(0.3)
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    json.dump(cache, open(pfad, "w"))
    return cache


def _wiki(idx, region):
    for url in WIKI[idx]:
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (trading-agent, privat)"}, timeout=30)
            r.raise_for_status()
            tabellen = pd.read_html(io.StringIO(r.text))
        except Exception as e:
            print(f"    {url}: {e.__class__.__name__}")
            continue
        beste, groesste = None, None
        for t in tabellen:
            if isinstance(t.columns, pd.MultiIndex):
                t.columns = [c[-1] for c in t.columns]
            if groesste is None or len(t) > len(groesste):
                groesste = t
            tc = _spalte(t, TICKER_SPALTEN)
            art = "ticker"
            if tc is None and region == "DE":
                tc, art = _spalte(t, ("isin",)), "isin"
            if tc is None or len(t) < MINDEST[idx]:
                continue
            if beste is None or len(t) > len(beste[0]):
                beste = (t, tc, art)
        if beste is None:
            kopf = [] if groesste is None else [_kopf(c) for c in groesste.columns]
            print(f"    {url}: keine passende Tabelle (größte Tabelle {0 if groesste is None else len(groesste)} "
                  f"Zeilen, Spalten {kopf})")
            continue
        t, tc, art = beste
        nc, sc = _spalte(t, NAME_SPALTEN), _spalte(t, SEKTOR_SPALTEN)
        uebersetzt = {}
        if art == "isin":
            isins = [str(x).strip().upper() for x in t[tc] if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", str(x).strip().upper())]
            print(f"    {url}: {len(isins)} ISINs, Kürzel werden über Yahoo gesucht")
            uebersetzt = _isin_zu_code(isins)
        out = []
        for _, z in t.iterrows():
            roh = str(z[tc]).strip().upper()
            code = uebersetzt.get(roh) if art == "isin" else roh
            if not code:
                continue
            code = re.sub(r"^(XETRA|FWB|NYSE|NASDAQ|NASDAQGS)\s*:\s*", "", code)
            if region == "DE":
                code = re.sub(r"\.(DE|F|XETRA)$", "", code)
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,9}", code):
                continue
            sektor = str(z[sc]).strip() if sc is not None and pd.notna(z[sc]) else ""
            out.append({"code": code, "name": str(z[nc]).strip() if nc is not None else code,
                        "sector": GICS.get(sektor, sektor)})
        if len(out) < 0.8 * MINDEST[idx]:
            print(f"    {url}: nur {len(out)} gültige Kürzel")
            continue
        return out
    return None


def _eodhd(idx):
    js = data.get(f"fundamentals/{idx}")
    comps = js.get("Components") or {}
    comps = comps.values() if isinstance(comps, dict) else comps
    return [{"code": (c.get("Code") or "").strip(), "name": c.get("Name"), "sector": c.get("Sector") or ""}
            for c in comps if c.get("Code")]


def aktualisieren(cfg, pfad="universe.csv"):
    alt = laden(pfad)
    alt_sym = {u["symbol"]: u for u in alt}
    neu, ok = {}, set()
    for region, rc in cfg["regions"].items():
        for idx, name in rc["indices"].items():
            try:
                liste = _eodhd(idx) if data.PROVIDER == "eodhd" else _wiki(idx, region)
            except Exception as e:
                print(f"  Indexliste {name}: {e}")
                liste = None
            if not liste:
                print(f"  {name}: keine Liste erhalten, bisherige Werte bleiben")
                continue
            ok.add(name)
            for c in liste:
                sym = f"{c['code']}.{rc['exchange']}"
                if sym in neu:
                    if name not in neu[sym]["index"]:
                        neu[sym]["index"] += f"; {name}"
                    continue
                neu[sym] = {"symbol": sym, "name": c["name"] or c["code"], "region": region,
                            "sector": c["sector"] or alt_sym.get(sym, {}).get("sector", ""), "index": name}
            print(f"  {name}: {len(liste)} Werte")
    for u in alt:                                   # Indizes ohne neue Liste behalten
        if u["symbol"] not in neu and not any(i.strip() in ok for i in u["index"].split(";")):
            neu[u["symbol"]] = u
    if not ok:
        print("  Keine Indexliste erhalten, universe.csv bleibt unverändert.")
        return False
    with open(pfad, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FELDER)
        w.writeheader()
        for u in sorted(neu.values(), key=lambda x: (x["region"], x["symbol"])):
            w.writerow({k: u.get(k, "") for k in FELDER})
    print(f"  universe.csv: {len(neu)} Werte")
    return True


def faellig(state, cfg):
    zuletzt = state.get("universe_aktualisiert")
    if not zuletzt:
        return True
    return (dt.date.today() - dt.date.fromisoformat(zuletzt)).days >= cfg["universe"]["refresh_days"]


if __name__ == "__main__":
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    aktualisieren(cfg)
