"""Aktienuniversum: Indexmitglieder von DAX, MDAX, SDAX, S&P 500, Nasdaq-100 und Dow Jones,
dazu die Leitindizes weiterer Euro-Länder (nur für Sektoren und Watchlist).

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
    "NDX.INDX": ["https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies", "https://en.wikipedia.org/wiki/Nasdaq-100"],
    "DJI.INDX": ["https://en.wikipedia.org/wiki/Dow_Jones_Industrial_Average"],
    "GDAXI.INDX": ["https://en.wikipedia.org/wiki/DAX", "https://de.wikipedia.org/wiki/DAX"],
    "MDAXI.INDX": ["https://en.wikipedia.org/wiki/MDAX", "https://de.wikipedia.org/wiki/MDAX"],
    "SDAXI.INDX": ["https://en.wikipedia.org/wiki/SDAX", "https://de.wikipedia.org/wiki/SDAX"],
}
MINDEST = {"GSPC.INDX": 450, "NDX.INDX": 90, "DJI.INDX": 28, "GDAXI.INDX": 35, "MDAXI.INDX": 40, "SDAXI.INDX": 55}

# Euro-Länder: Index -> (Wikipedia-Seite, Yahoo-Endung, übliche Mitgliederzahl)
EURO = {"FCHI.INDX": ("CAC_40", "PA", 40), "AEX.INDX": ("AEX_index", "AS", 25), "FTSEMIB.INDX": ("FTSE_MIB", "MI", 40),
        "IBEX.INDX": ("IBEX_35", "MC", 35), "BEL20.INDX": ("BEL_20", "BR", 20),
        "OMXH25.INDX": ("OMX_Helsinki_25", "HE", 25), "PSI.INDX": ("PSI-20", "LS", 16)}
EURO_ENDUNGEN = ("PA", "AS", "MI", "MC", "BR", "HE", "LS")
# Zweitnotierungen von Aktien, die unter einem anderen Kürzel schon dabei sind
DOPPELT = {"AIR.PA", "STMPA.PA", "STLAP.PA", "MTS.MC"}

# GICS-Sektoren (Wikipedia) auf die Yahoo-Bezeichnungen der Sektor-ETFs in config.yaml
GICS = {"Information Technology": "Technology", "Financials": "Financial Services", "Health Care": "Healthcare",
        "Consumer Discretionary": "Consumer Cyclical", "Consumer Staples": "Consumer Defensive",
        "Materials": "Basic Materials", "Telecommunications": "Communication Services", "Communication Services": "Communication Services",
        "Industrials": "Industrials", "Energy": "Energy", "Utilities": "Utilities", "Real Estate": "Real Estate"}

TICKER_SPALTEN = ("symbol", "ticker", "kürzel", "börsenkürzel", "handelssymbol")
NAME_SPALTEN = ("security", "company", "name", "unternehmen")
SEKTOR_SPALTEN = ("gics sector", "icb industry", "sector", "industry", "prime standard sector", "branche", "sektor")


ZUSATZ = "zusatz.csv"
# Ersatz, falls die Wikipedia-Seite keine Tabelle liefert (Stand 29.12.2026)
DOW = ("AAPL AMGN AMZN AXP BA CAT CRM CSCO CVX DIS GOOGL GS HD HON IBM JNJ JPM KO MCD MMM MRK MSFT NKE NVDA PG "
       "SHW TRV UNH V WMT").split()


def _lesen(pfad):
    if not os.path.exists(pfad):
        return []
    return list(csv.DictReader(open(pfad, encoding="utf-8")))


def laden(pfad="universe.csv"):
    """Indexmitglieder plus eigene Zusatzwerte aus zusatz.csv (bleiben bei jeder Aktualisierung erhalten)."""
    uni = _lesen(pfad)
    da = {u["symbol"] for u in uni}
    for z in _lesen(ZUSATZ):
        if z.get("symbol") and z["symbol"] not in da:
            uni.append({k: z.get(k, "") for k in FELDER} | {"index": z.get("index") or "Zusatz"})
    return uni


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


RECHTSFORM = r"\b(AG|SE|KGAA|KGAA\.?|GMBH|CO\.?|& CO\.?|N\.V\.|S\.A\.|PLC|INC\.?|HOLDING|GROUP|GRUPPE)\b"


UMLAUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})

# Namen, die die Yahoo-Suche erfahrungsgemäß nicht findet (Teil des Namens -> Xetra-Kürzel)
BEKANNT = {"drägerwerk": "DRW3", "dürr": "DUE", "eckert & ziegler": "EUZ", "klöckner & co": "KCO",
           "mlp": "MLP", "südzucker": "SZU", "wüstenrot": "WUW"}


def _such_cache():
    pfad = os.path.join(data.CACHE, "suche.json")
    try:
        return pfad, json.load(open(pfad))
    except Exception:
        return pfad, {}


def _xetra_code(anfrage):
    import yfinance as yf
    quotes = yf.Search(anfrage, max_results=10).quotes or []
    for q in quotes:
        sym = q.get("symbol", "")
        if sym.endswith(".DE") and q.get("quoteType", "EQUITY") == "EQUITY":
            return sym[:-3]
    return None


def _suche_zu_code(begriffe, art):
    """Übersetzt ISINs oder Firmennamen über die Yahoo-Suche in Xetra-Kürzel (zwischengespeichert)."""
    pfad, cache = _such_cache()
    fehlt = []
    for b in begriffe:
        if cache.get(b):
            continue
        code = next((v for k, v in BEKANNT.items() if art == "name" and b.lower().startswith(k)), None)
        if code:
            cache[b] = code
            continue
        kurz = re.sub(r"\s+", " ", re.sub(RECHTSFORM, " ", b.upper())).strip()
        versuche = [b] if art == "isin" else [b, kurz, b.translate(UMLAUT), kurz.translate(UMLAUT),
                                               kurz.split("&")[0].strip().translate(UMLAUT)]
        for v in dict.fromkeys(versuche):
            if not v:
                continue
            try:
                code = _xetra_code(v)
            except Exception as e:
                print(f"    Suche {v}: {e.__class__.__name__}")
            time.sleep(0.3)
            if code:
                break
        cache[b] = code
        if not code:
            fehlt.append(b)
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    json.dump(cache, open(pfad, "w"), ensure_ascii=False)
    if fehlt:
        print(f"    kein Xetra-Kürzel gefunden für: {', '.join(fehlt[:15])}{' …' if len(fehlt) > 15 else ''}")
    return cache


def _nasdaq100():
    r = requests.get("https://api.nasdaq.com/api/quote/list-type/nasdaq100",
                     headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=30)
    r.raise_for_status()
    zeilen = []

    def walk(o):
        if isinstance(o, list) and o and isinstance(o[0], dict) and "symbol" in o[0]:
            zeilen.extend(o)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(r.json())
    out = [{"code": str(z["symbol"]).strip().upper().replace("/", "."),
            "name": re.sub(r"\s+(Common Stock|Class [A-C].*|Ordinary Shares.*|American Depositary.*)$", "",
                           str(z.get("companyName") or z["symbol"])).strip(), "sector": ""}
           for z in zeilen if z.get("symbol")]
    return out if len(out) >= 0.8 * MINDEST["NDX.INDX"] else None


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
            if len(t) < MINDEST[idx]:
                continue
            tc, art = _spalte(t, TICKER_SPALTEN), "ticker"
            if tc is None and region == "DE":
                tc, art = _spalte(t, ("isin",)), "isin"
            if tc is None and region == "DE":
                tc, art = _spalte(t, NAME_SPALTEN), "name"
            if tc is None:
                continue
            rang = {"ticker": 2, "isin": 1, "name": 0}[art]
            if beste is None or (rang, len(t)) > (beste[3], len(beste[0])):
                beste = (t, tc, art, rang)
        if beste is None:
            kopf = [] if groesste is None else [_kopf(c) for c in groesste.columns]
            print(f"    {url}: keine passende Tabelle (größte Tabelle {0 if groesste is None else len(groesste)} "
                  f"Zeilen, Spalten {kopf})")
            continue
        t, tc, art, _ = beste
        nc, sc = _spalte(t, NAME_SPALTEN), _spalte(t, SEKTOR_SPALTEN)
        uebersetzt = {}
        if art != "ticker":
            begriffe = [str(x).strip() for x in t[tc] if pd.notna(x) and str(x).strip()]
            if art == "isin":
                begriffe = [b.upper() for b in begriffe if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", b.upper())]
            print(f"    {url}: {len(begriffe)} {'ISINs' if art == 'isin' else 'Firmennamen'}, "
                  f"Kürzel werden über die Yahoo-Suche ermittelt")
            uebersetzt = _suche_zu_code(begriffe, art)
        out = []
        for _, z in t.iterrows():
            roh = str(z[tc]).strip()
            code = (uebersetzt.get(roh.upper() if art == "isin" else roh) if art != "ticker" else roh.upper())
            if not code:
                continue
            code = re.sub(r"^(XETRA|FWB|NYSE|NASDAQ|NASDAQGS)\s*:\s*", "", code.upper())
            if region == "DE":
                code = re.sub(r"\.[A-Z]{1,5}$", "", code)    # SAP.DE, AIR.PA usw. -> Xetra-Kürzel
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,9}", code):
                continue
            sektor = str(z[sc]).strip() if sc is not None and pd.notna(z[sc]) else ""
            out.append({"code": code, "name": str(z[nc]).strip() if nc is not None else code,
                        "sector": GICS.get(sektor, sektor)})
        if len(out) < 0.8 * MINDEST[idx]:
            print(f"    {url}: nur {len(out)} gültige Kürzel")
            continue
        return out
    if idx == "NDX.INDX":
        try:
            out = _nasdaq100()
            if out:
                print(f"    Nasdaq-100 aus den Nasdaq-Daten: {len(out)} Werte")
                return out
        except Exception as e:
            print(f"    Nasdaq-Daten: {e.__class__.__name__}")
    if idx == "DJI.INDX":
        print("    Dow Jones aus der hinterlegten Liste")
        return [{"code": c, "name": "", "sector": ""} for c in DOW]
    return None


def _euro_kuerzel(roh, ende):
    """Wikipedia-Kürzel in Yahoo-Schreibweise: 'Euronext Brussels: ABI' -> ABI.BR, 'MT.AS' bleibt."""
    k = re.sub(r"\[.*?\]", "", str(roh)).upper().split(":")[-1].strip()
    m = re.fullmatch(r"(.+)\.(%s)" % "|".join(EURO_ENDUNGEN), k)
    if m:
        k, ende = m.groups()
    k = re.sub(r"[ .]+", "-", k.strip(". "))
    return f"{k}.{ende}" if re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,11}", k) else None


def _euro_tabelle(tabellen, ende, soll):
    """Mitgliedertabelle eines Leitindex: Kürzelspalte vorhanden und Zeilenzahl am nächsten am Soll."""
    beste = []
    for t in tabellen:
        if isinstance(t.columns, pd.MultiIndex):
            t.columns = [c[-1] for c in t.columns]
        tc, nc = _spalte(t, TICKER_SPALTEN), _spalte(t, NAME_SPALTEN)
        if tc is None or nc is None:
            continue
        out = {}
        for _, z in t.iterrows():
            sym = _euro_kuerzel(z[tc], ende) if pd.notna(z[tc]) else None
            if sym:
                out[sym] = {"symbol": sym, "name": re.sub(r"\[.*?\]", "", str(z[nc])).strip(), "sector": ""}
        if 0.8 * soll <= len(out) <= 1.3 * soll and (not beste or abs(len(out) - soll) < abs(len(beste) - soll)):
            beste = list(out.values())
    return beste


def _euro(idx):
    if idx == "STOXX50E.INDX":
        from . import start
        return [{"symbol": s, "name": n, "sector": ""} for s, n, _ in start.stoxx() if s.rsplit(".", 1)[-1] in EURO_ENDUNGEN]
    seite, ende, soll = EURO[idx]
    r = requests.get(f"https://en.wikipedia.org/wiki/{seite}", headers={"User-Agent": "Mozilla/5.0 (trading-agent, privat)"}, timeout=30)
    r.raise_for_status()
    return _euro_tabelle(pd.read_html(io.StringIO(r.text)), ende, soll)


def _sektor(sym):
    """Branche laut Yahoo, damit alle Euro-Länder dieselben Bezeichnungen tragen."""
    import yfinance as yf
    try:
        return (yf.Ticker(data.yahoo_symbol(sym)).info or {}).get("sector") or ""
    except Exception as e:
        print(f"    Branche {sym}: {e.__class__.__name__}")
        return ""


def _eodhd(idx):
    js = data.get(f"fundamentals/{idx}")
    comps = js.get("Components") or {}
    comps = comps.values() if isinstance(comps, dict) else comps
    return [{"code": (c.get("Code") or "").strip(), "name": c.get("Name"), "sector": c.get("Sector") or ""}
            for c in comps if c.get("Code")]


def aktualisieren(cfg, pfad="universe.csv"):
    alt = _lesen(pfad)
    alt_sym = {u["symbol"]: u for u in alt}
    neu, ok = {}, set()
    for region, rc in cfg["regions"].items():
        for idx, name in rc["indices"].items():
            try:
                liste = (_euro(idx) if idx == "STOXX50E.INDX" or idx in EURO else
                         _eodhd(idx) if data.PROVIDER == "eodhd" else _wiki(idx, region))
            except Exception as e:
                print(f"  Indexliste {name}: {e}")
                liste = None
            if not liste:
                print(f"  {name}: keine Liste erhalten, bisherige Werte bleiben")
                continue
            ok.add(name)
            for c in liste:
                sym = c.get("symbol") or f"{c['code']}.{rc['exchange']}"
                if sym in DOPPELT:
                    continue
                if sym in neu:
                    if name not in neu[sym]["index"]:
                        neu[sym]["index"] += f"; {name}"
                    continue
                neu[sym] = {"symbol": sym, "name": c["name"] or alt_sym.get(sym, {}).get("name") or c.get("code") or sym, "region": region,
                            "sector": c["sector"] or alt_sym.get(sym, {}).get("sector", ""), "index": name}
            print(f"  {name}: {len(liste)} Werte")
    for u in alt:                                   # Indizes ohne neue Liste behalten
        if u["symbol"] not in neu and not any(i.strip() in ok for i in u["index"].split(";")):
            neu[u["symbol"]] = u
    for sym, u in neu.items():                      # nur neue Werte, danach steht die Branche in universe.csv
        if cfg["regions"].get(u["region"], {}).get("nur_watchlist") and not u["sector"]:
            u["sector"] = _sektor(sym)
            time.sleep(0.2)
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


def faellig(state, cfg, uni=None):
    if uni is not None and set(cfg["regions"]) - {u["region"] for u in uni}:
        return True                                 # neue Region ohne Werte
    zuletzt = state.get("universe_aktualisiert")
    if not zuletzt:
        return True
    return (dt.date.today() - dt.date.fromisoformat(zuletzt)).days >= cfg["universe"]["refresh_days"]


if __name__ == "__main__":
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    aktualisieren(cfg)
