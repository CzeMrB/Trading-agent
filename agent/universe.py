"""Aktienuniversum: Indexmitglieder von DAX, MDAX, SDAX, S&P 500, Nasdaq-100 und Dow Jones.

Kostenlos aus den Wikipedia-Listen (Standard) oder über EODHD-Fundamentaldaten (bezahlt).
Wird wöchentlich erneuert. Liefert eine Quelle nichts, bleiben die bisherigen Werte dieses Index erhalten.
"""
import csv
import datetime as dt
import io
import re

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

TICKER_SPALTEN = ("symbol", "ticker", "ticker symbol", "kürzel", "börsenkürzel")
NAME_SPALTEN = ("security", "company", "name", "unternehmen")
SEKTOR_SPALTEN = ("gics sector", "sector", "industry", "prime standard sector", "branche", "sektor")


def laden(pfad="universe.csv"):
    return list(csv.DictReader(open(pfad, encoding="utf-8")))


def _spalte(df, namen):
    for c in df.columns:
        if str(c).strip().lower() in namen:
            return c
    return None


def _wiki(idx, region):
    for url in WIKI[idx]:
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (trading-agent, privat)"}, timeout=30)
            r.raise_for_status()
            tabellen = pd.read_html(io.StringIO(r.text))
        except Exception as e:
            print(f"    {url}: {e.__class__.__name__}")
            continue
        beste = None
        for t in tabellen:
            if isinstance(t.columns, pd.MultiIndex):
                t.columns = [c[-1] for c in t.columns]
            tc = _spalte(t, TICKER_SPALTEN)
            if tc is None:
                continue
            if beste is None or len(t) > len(beste[0]):
                beste = (t, tc)
        if beste is None or len(beste[0]) < MINDEST[idx]:
            print(f"    {url}: keine passende Tabelle ({0 if beste is None else len(beste[0])} Zeilen)")
            continue
        t, tc = beste
        nc, sc = _spalte(t, NAME_SPALTEN), _spalte(t, SEKTOR_SPALTEN)
        out = []
        for _, z in t.iterrows():
            code = str(z[tc]).strip().upper()
            code = re.sub(r"^(XETRA|FWB|NYSE|NASDAQ)\s*:\s*", "", code)
            if region == "DE":
                code = re.sub(r"\.(DE|F|XETRA)$", "", code)
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,9}", code):
                continue
            sektor = str(z[sc]).strip() if sc is not None and pd.notna(z[sc]) else ""
            out.append({"code": code, "name": str(z[nc]).strip() if nc is not None else code,
                        "sector": GICS.get(sektor, sektor)})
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
