"""Kursdaten, kostenlos über Yahoo Finance (Standard) oder über EODHD (bezahlt, optional).

Yahoo: Kurse werden in Paketen von bis zu 80 Werten pro Abruf geholt. Erstabruf mit voller Historie,
danach täglich nur der letzte Monat, der an den Zwischenspeicher angehängt wird. Wöchentlich oder bei
einem Split wird die Historie neu geladen, damit die Bereinigung um Splits und Dividenden stimmt.
Yahoo ist eine inoffizielle Quelle für den privaten Gebrauch; Abrufe können zeitweise gedrosselt werden.

Symbole im Agenten: SAP.XETRA, AAPL.US, EURUSD.FOREX (werden für Yahoo umgeschrieben).
"""
import datetime as dt
import json
import os
import time

import pandas as pd
import requests

CACHE = os.environ.get("AGENT_CACHE", "cache")
OFFLINE = os.environ.get("AGENT_OFFLINE") == "1"
PROVIDER = "yahoo"           # wird aus config.yaml gesetzt: yahoo oder eodhd
NUR_CACHE = False            # keine Abrufe, nur Zwischenspeicher
LANG = False                 # Backtest: lange Historie ab LANG_START in eigenem Speicher
LANG_START = "2005-01-01"
HIST_TAGE = 3 * 365 + 320       # 3 Jahre Chart plus Vorlauf für den 200-Tage-Schnitt
VOLL_NEU_TAGE = 7
PAKET = 80
SPALTEN = ["open", "high", "low", "close", "volume"]

_session = requests.Session()
_limit = False
_bulk = {}
_meta = None
_gemeldet = False
_geholt = set()


class LimitError(Exception):
    pass


def konfigurieren(cfg):
    global PROVIDER
    PROVIDER = (cfg.get("data") or {}).get("provider", "yahoo")


def schluessel():
    return os.environ.get("EODHD_KEY")


def online():
    if OFFLINE or NUR_CACHE:
        return False
    return PROVIDER == "yahoo" or bool(schluessel())


# ---------- Zwischenspeicher ----------

def _meta_pfad():
    return os.path.join(CACHE, "meta.json")


def _meta_laden():
    global _meta
    if _meta is None:
        try:
            _meta = json.load(open(_meta_pfad()))
        except Exception:
            _meta = {}
    return _meta


def meta_speichern():
    if _meta is not None:
        os.makedirs(CACHE, exist_ok=True)
        json.dump(_meta, open(_meta_pfad(), "w"))


def _pfad(sym):
    return os.path.join(CACHE, "lang" if LANG else "eod", sym.replace("/", "_") + ".csv")


def _mkey(sym):
    return ("lang:" if LANG else "h4:") + sym      # neues Kürzel lädt die längere Historie einmal neu


def _cache_lesen(sym):
    pfad = _pfad(sym)
    if not os.path.exists(pfad):
        return None
    return pd.read_csv(pfad, parse_dates=["date"]).set_index("date").sort_index()


def _cache_schreiben(sym, df):
    pfad = _pfad(sym)
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    df.to_csv(pfad, index_label="date")


def _frisch(sym):
    z = _meta_laden().get(_mkey(sym))
    return bool(z) and (dt.date.today() - dt.date.fromisoformat(z)).days < (30 if LANG else VOLL_NEU_TAGE)


def _start():
    return LANG_START if LANG else (dt.date.today() - dt.timedelta(days=HIST_TAGE)).isoformat()


# ---------- Yahoo ----------

def yahoo_symbol(sym):
    code, ex = sym.rsplit(".", 1) if "." in sym else (sym, "")
    if ex == "XETRA":
        return code + ".DE"
    if ex == "US":
        return code.replace(".", "-")
    if ex == "FOREX":
        return code + "=X"
    return sym


def _norm(sub):
    sub = sub.copy()
    sub.columns = [str(c).lower() for c in sub.columns]
    if "close" not in sub:
        return None
    if "adj close" in sub:
        f = (sub["adj close"] / sub["close"]).fillna(1.0)
        for c in ("open", "high", "low"):
            sub[c] = sub[c] * f
        sub["close"] = sub["adj close"]
    if "volume" not in sub:
        sub["volume"] = 0.0
    sub = sub[SPALTEN].dropna(subset=["close"])
    sub["volume"] = sub["volume"].fillna(0.0)
    idx = pd.to_datetime(sub.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    sub.index = idx.normalize()
    sub.index.name = "date"
    return sub[~sub.index.duplicated(keep="last")]


def _yahoo_paket(ysyms, **kw):
    import yfinance as yf
    df = yf.download(ysyms, interval="1d", auto_adjust=True, group_by="ticker", threads=True,
                     progress=False, **kw)
    out = {}
    if df is None or df.empty:
        return out
    if isinstance(df.columns, pd.MultiIndex):
        oben = set(df.columns.get_level_values(0))
        for y in ysyms:
            if y in oben:
                n = _norm(df[y])
                if n is not None and not n.empty:
                    out[y] = n
    else:
        n = _norm(df)
        if n is not None and not n.empty:
            out[ysyms[0]] = n
    return out


def _yahoo_holen(symbole, voll):
    meta = _meta_laden()
    neu_voll = []
    for i in range(0, len(symbole), PAKET):
        teil = symbole[i:i + PAKET]
        ys = [yahoo_symbol(s) for s in teil]
        kw = {"start": _start()} if voll else {"period": "1mo"}
        try:
            res = _yahoo_paket(ys, **kw)
        except Exception as e:
            print(f"  Yahoo-Abruf fehlgeschlagen ({e.__class__.__name__}: {e})")
            res = {}
        fehlt = 0
        for s, y in zip(teil, ys):
            df = res.get(y)
            if df is None:
                fehlt += 1
                continue
            if voll:
                _cache_schreiben(s, df)
                meta[_mkey(s)] = dt.date.today().isoformat()
                continue
            alt = _cache_lesen(s)
            gemeinsam = alt.index.intersection(df.index) if alt is not None else []
            if alt is None or len(gemeinsam) == 0:
                neu_voll.append(s)
                continue
            t = gemeinsam[0]
            if abs(df.at[t, "close"] / alt.at[t, "close"] - 1) > 0.02:
                neu_voll.append(s)       # Split oder große Ausschüttung: Historie neu laden
                continue
            _cache_schreiben(s, pd.concat([alt[alt.index < df.index[0]], df]))
        if fehlt:
            print(f"  Yahoo: {fehlt} von {len(teil)} Werten ohne Daten in diesem Paket")
        time.sleep(1.0)
    return neu_voll


def vorladen(symbole):
    """Holt alle Werte gesammelt, bevor sie einzeln gelesen werden (nur Yahoo)."""
    symbole = [s for s in dict.fromkeys(symbole) if s and not s.endswith(".INDX") and s not in _geholt]
    _geholt.update(symbole)
    if PROVIDER != "yahoo" or not online() or not symbole:
        return
    voll, teil = [], []
    for s in symbole:
        if _frisch(s) and os.path.exists(_pfad(s)):
            if not LANG:
                teil.append(s)
        else:
            voll.append(s)
    if voll:
        print(f"  Yahoo: volle Historie für {len(voll)} Werte")
        _yahoo_holen(voll, True)
    if teil:
        nachladen = _yahoo_holen(teil, False)
        if nachladen:
            print(f"  Yahoo: {len(nachladen)} Werte wegen Split oder Lücke neu geladen")
            _yahoo_holen(nachladen, True)


# ---------- EODHD (optional, bezahlt) ----------

def get(pfad, **params):
    global _limit
    if PROVIDER != "eodhd" or not online():
        raise RuntimeError("EODHD nicht aktiv")
    if _limit:
        raise LimitError("API-Limit erreicht")
    params.update(api_token=schluessel(), fmt="json")
    r = _session.get(f"https://eodhd.com/api/{pfad}", params=params, timeout=40)
    if r.status_code in (402, 429):
        _limit = True
        raise LimitError(f"EODHD HTTP {r.status_code}: Tageslimit erreicht oder Plan reicht nicht")
    if r.status_code == 403:
        raise LimitError("EODHD HTTP 403: dein Plan umfasst diese Daten nicht")
    r.raise_for_status()
    return r.json()


def _frame(rows):
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    for c in ("open", "high", "low", "close", "adjusted_close", "volume"):
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    f = (df["adjusted_close"] / df["close"]).fillna(1.0)
    for c in ("open", "high", "low"):
        df[c] = df[c] * f
    df["close"] = df["adjusted_close"].fillna(df["close"])
    return df.set_index("date").sort_index()[SPALTEN].dropna()


def _bulk_eodhd(exchange):
    if exchange not in _bulk:
        try:
            rows = get(f"eod-bulk-last-day/{exchange}")
            _bulk[exchange] = {f"{r['code']}.{exchange}": r for r in rows}
        except Exception as e:
            print(f"  Sammelabruf {exchange} nicht möglich: {e}")
            _bulk[exchange] = {}
    return _bulk[exchange]


def _laden_eodhd(sym, cache):
    global _gemeldet
    ex = sym.rsplit(".", 1)[-1]
    try:
        if LANG and _frisch(sym) and cache is not None:
            return cache
        if not LANG and cache is not None and _frisch(sym) and ex not in ("FOREX", "INDX"):
            row = _bulk_eodhd(ex).get(sym)
            if row is None:
                return cache
            neu = _frame([row])
            if neu.empty or neu.index[-1] <= cache.index[-1]:
                return cache
            if abs(neu["close"].iloc[-1] / cache["close"].iloc[-1] - 1) < 0.4:
                cache = pd.concat([cache, neu])
                _cache_schreiben(sym, cache)
                return cache
        df = _frame(get(f"eod/{sym}", period="d", **{"from": _start()}))
        if df.empty:
            return cache
        _cache_schreiben(sym, df)
        _meta_laden()[_mkey(sym)] = dt.date.today().isoformat()
        return df
    except LimitError as e:
        if not _gemeldet:
            print(f"  Hinweis: {e}. Ab hier werden zwischengespeicherte Kurse verwendet.")
            _gemeldet = True
        return cache
    except Exception as e:
        print(f"  Warnung {sym}: {e.__class__.__name__} {e}")
        return cache


# ---------- gemeinsamer Zugang ----------

def laden(sym):
    """Tageskerzen (bereinigt um Splits und Dividenden) oder None."""
    if PROVIDER == "yahoo":
        if online() and sym not in _geholt:
            vorladen([sym])
        return _cache_lesen(sym)
    cache = _cache_lesen(sym)
    if not online():
        return cache
    return _laden_eodhd(sym, cache)
