"""Fundamentaldaten (Yahoo kostenlos oder EODHD) als Qualitäts- und Wendesignale (0..10 Punkte).

Qualität: Eigenkapitalrendite, Free Cashflow, Verschuldung
Wende/Wachstum: Gewinn- und Umsatzwachstum, Gewinnbeschleunigung, Margenverbesserung
Erwartungen: letzte Gewinnüberraschung, Schätzungsrevision (90 Tage)
Bewertung: Forward-KGV im Vergleich zum Sektor
Fehlende Felder zählen nicht gegen den Wert; die Punkte werden auf 10 hochgerechnet.
Der Abruf erfolgt nur für Werte, die technisch interessant sind, und wird wöchentlich erneuert.
"""
import datetime as dt
import json
import math
import os
import time

from . import data, fmt


def _num(x):
    try:
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def laden(sym, refresh_tage):
    pfad = os.path.join(data.CACHE, "fund", sym.replace("/", "_") + ".json")
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    alt = None
    if os.path.exists(pfad):
        try:
            alt = json.load(open(pfad))
            if (dt.date.today() - dt.date.fromisoformat(alt["abgerufen"])).days < refresh_tage or not data.online():
                return alt["d"]
        except Exception:
            alt = None
    if not data.online():
        return None
    try:
        js = _yahoo(sym) if data.PROVIDER == "yahoo" else data.get(f"v1.1/fundamentals/{sym}")
        json.dump({"abgerufen": dt.date.today().isoformat(), "d": js}, open(pfad, "w"))
        return js
    except Exception as e:
        print(f"  Fundamentaldaten {sym}: {e}")
        return alt["d"] if alt else None


def _liste(block):
    if isinstance(block, dict):
        items = list(block.values())
    elif isinstance(block, list):
        items = block
    else:
        return []
    items = [x for x in items if isinstance(x, dict) and x.get("date")]
    return sorted(items, key=lambda x: str(x["date"]), reverse=True)


def _trend_jahr(trend):
    funde = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("period") == "0y":
                funde.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(trend)
    if not funde:
        return None, None
    t = sorted(funde, key=lambda x: str(x.get("date", "")), reverse=True)[0]
    return _num(t.get("epsTrendCurrent")), _num(t.get("epsTrend90daysAgo"))


def _yahoo(sym):
    """Sammelt die benötigten Yahoo-Felder in einer speicherbaren Form."""
    import yfinance as yf
    t = yf.Ticker(data.yahoo_symbol(sym))
    out = {"_quelle": "yahoo"}
    felder = ["longName", "shortName", "sector", "industry", "returnOnEquity", "earningsQuarterlyGrowth",
              "revenueGrowth", "ebitda", "forwardPE", "totalDebt", "totalCash", "freeCashflow"]
    try:
        info = t.info or {}
        out["info"] = {k: info.get(k) for k in felder}
    except Exception as e:
        print(f"  Yahoo info {sym}: {e.__class__.__name__}")
        out["info"] = {}
    try:
        ed = t.get_earnings_dates(limit=12)
        out["earnings"] = [{"date": i.strftime("%Y-%m-%d"), "est": _num(r.get("EPS Estimate")),
                            "act": _num(r.get("Reported EPS")), "surprise": _num(r.get("Surprise(%)"))}
                           for i, r in ed.iterrows()] if ed is not None else []
    except Exception:
        out["earnings"] = []
    try:
        q = t.quarterly_income_stmt
        out["inc"] = [{"date": c.strftime("%Y-%m-%d"), "rev": _num(q.at["Total Revenue", c]),
                       "op": _num(q.at["Operating Income", c])} for c in q.columns]
    except Exception:
        out["inc"] = []
    try:
        tr = t.eps_trend
        out["trend"] = {"jetzt": _num(tr.at["0y", "current"]), "vor": _num(tr.at["0y", "90daysAgo"])}
    except Exception:
        out["trend"] = {}
    time.sleep(0.5)
    return out


def _kennzahlen_yahoo(js):
    i = js.get("info") or {}
    heute = dt.date.today().isoformat()
    ern = sorted(js.get("earnings") or [], key=lambda x: x["date"], reverse=True)
    vergangen = [x for x in ern if x["act"] is not None]
    zukunft = [x["date"] for x in ern if x["act"] is None and x["date"] >= heute]
    eps = [x["act"] for x in vergangen]
    beschl = None
    if len(eps) >= 6 and eps[4] and eps[5]:
        beschl = (eps[0] - eps[4]) / abs(eps[4]) > (eps[1] - eps[5]) / abs(eps[5])
    # Letzter Quartalsgewinn je Aktie und der vom selben Quartal des Vorjahres (nicht alle melden vierteljährlich)
    eps_paar = None
    if vergangen:
        tag = dt.date.fromisoformat(vergangen[0]["date"])
        vor = [x["act"] for x in vergangen[1:] if 320 <= (tag - dt.date.fromisoformat(x["date"])).days <= 410]
        if vor:
            eps_paar = (eps[0], vor[0])
    inc = sorted(js.get("inc") or [], key=lambda x: x["date"], reverse=True)
    marge = None
    if len(inc) >= 5 and inc[0]["rev"] and inc[4]["rev"] and inc[0]["op"] is not None and inc[4]["op"] is not None:
        marge = (inc[0]["op"] / inc[0]["rev"], inc[4]["op"] / inc[4]["rev"])
    schuld, kasse = _num(i.get("totalDebt")), _num(i.get("totalCash"))
    tr = js.get("trend") or {}
    return {
        "name": i.get("longName") or i.get("shortName"), "sektor": i.get("sector"), "branche": i.get("industry"),
        "roe": _num(i.get("returnOnEquity")), "eps_wachstum": _num(i.get("earningsQuarterlyGrowth")),
        "umsatz_wachstum": _num(i.get("revenueGrowth")), "ebitda": _num(i.get("ebitda")),
        "fwd_kgv": _num(i.get("forwardPE")), "beschleunigung": beschl, "eps_paar": eps_paar,
        "ueberraschung": vergangen[0]["surprise"] if vergangen else None,
        "trend_jetzt": tr.get("jetzt"), "trend_vor": tr.get("vor"),
        "netto_schuld": schuld - kasse if schuld is not None and kasse is not None else None,
        "fcf": _num(i.get("freeCashflow")), "marge": marge,
        "naechste_zahlen": min(zukunft) if zukunft else None,
    }


def kennzahlen(js):
    if js.get("_quelle") == "yahoo":
        return _kennzahlen_yahoo(js)
    g = js.get("General") or {}
    h = js.get("Highlights") or {}
    val = js.get("Valuation") or {}
    e = js.get("Earnings") or {}
    f = js.get("Financials") or {}
    heute = dt.date.today().isoformat()

    hist = _liste(e.get("History"))
    vergangen = [x for x in hist if _num(x.get("epsActual")) is not None]
    zukunft = [str(x.get("reportDate") or x["date"]) for x in hist
               if _num(x.get("epsActual")) is None and str(x.get("reportDate") or x["date"]) >= heute]
    eps = [_num(x.get("epsActual")) for x in vergangen]

    beschl = None
    if len(eps) >= 6 and eps[4] and eps[5]:
        g0 = (eps[0] - eps[4]) / abs(eps[4])
        g1 = (eps[1] - eps[5]) / abs(eps[5])
        beschl = g0 > g1

    bs = _liste((f.get("Balance_Sheet") or {}).get("quarterly"))
    cf = _liste((f.get("Cash_Flow") or {}).get("quarterly"))
    inc = _liste((f.get("Income_Statement") or {}).get("quarterly"))

    netto_schuld = None
    if bs:
        b = bs[0]
        netto_schuld = _num(b.get("netDebt"))
        if netto_schuld is None:
            schuld = _num(b.get("shortLongTermDebtTotal"))
            kasse = _num(b.get("cashAndShortTermInvestments")) or _num(b.get("cash"))
            if schuld is not None and kasse is not None:
                netto_schuld = schuld - kasse
    fcf = None
    if len(cf) >= 4:
        werte = [_num(x.get("freeCashFlow")) for x in cf[:4]]
        if all(v is not None for v in werte):
            fcf = sum(werte)
    marge = None
    if len(inc) >= 5:
        def m(x):
            u, o = _num(x.get("totalRevenue")), _num(x.get("operatingIncome"))
            return o / u if u and o is not None else None
        m0, m4 = m(inc[0]), m(inc[4])
        if m0 is not None and m4 is not None:
            marge = (m0, m4)

    trend_jetzt, trend_vor = _trend_jahr(e.get("Trend"))
    return {
        "name": g.get("Name"), "sektor": g.get("Sector"), "branche": g.get("Industry"),
        "roe": _num(h.get("ReturnOnEquityTTM")),
        "eps_wachstum": _num(h.get("QuarterlyEarningsGrowthYOY")),
        "umsatz_wachstum": _num(h.get("QuarterlyRevenueGrowthYOY")),
        "ebitda": _num(h.get("EBITDA")),
        "fwd_kgv": _num(val.get("ForwardPE")),
        "beschleunigung": beschl,
        "ueberraschung": _num(vergangen[0].get("surprisePercent")) if vergangen else None,
        "trend_jetzt": trend_jetzt, "trend_vor": trend_vor,
        "netto_schuld": netto_schuld, "fcf": fcf, "marge": marge,
        "naechste_zahlen": min(zukunft) if zukunft else None,
    }


def punkte(m, sektor_kgv=None):
    """Gibt (Punkte 0..10 oder None, Details) zurück."""
    k = []

    def krit(name, ok, text):
        k.append((name, ok, text))

    krit("Eigenkapitalrendite", None if m["roe"] is None else m["roe"] > 0.10,
         f"Eigenkapitalrendite {fmt.pct(m['roe'], 0, False)}")
    krit("Free Cashflow", None if m["fcf"] is None else m["fcf"] > 0, "Free Cashflow der letzten 4 Quartale positiv"
         if (m["fcf"] or 0) > 0 else "Free Cashflow negativ")
    if m["sektor"] == "Financial Services":
        krit("Verschuldung", None, "Verschuldung bei Finanzwerten nicht bewertet")
    elif m["netto_schuld"] is not None and m["netto_schuld"] <= 0:
        krit("Verschuldung", True, "Nettokasse (mehr Geld als Schulden)")
    elif m["netto_schuld"] is not None and m["ebitda"] is not None:
        if m["ebitda"] <= 0:
            krit("Verschuldung", False, "Nettoverschuldung bei negativem EBITDA")
        else:
            quote = m["netto_schuld"] / m["ebitda"]
            krit("Verschuldung", quote < 3, f"Nettoverschuldung {fmt.zahl(quote, 1)}x EBITDA")
    krit("Gewinnwachstum", None if m["eps_wachstum"] is None else m["eps_wachstum"] > 0,
         f"Gewinn {fmt.pct(m['eps_wachstum'], 0)} zum Vorjahresquartal")
    krit("Umsatzwachstum", None if m["umsatz_wachstum"] is None else m["umsatz_wachstum"] > 0,
         f"Umsatz {fmt.pct(m['umsatz_wachstum'], 0)} zum Vorjahresquartal")
    krit("Beschleunigung", m["beschleunigung"], "Gewinnwachstum beschleunigt sich" if m["beschleunigung"]
         else "Gewinnwachstum verlangsamt sich")
    if m["marge"]:
        krit("Marge", m["marge"][0] > m["marge"][1],
             f"operative Marge {fmt.pct(m['marge'][0], 1, False)} nach {fmt.pct(m['marge'][1], 1, False)} im Vorjahresquartal")
    krit("Überraschung", None if m["ueberraschung"] is None else m["ueberraschung"] > 0,
         f"letzte Gewinnüberraschung {fmt.zahl(m['ueberraschung'], 1)} %")
    if m["trend_jetzt"] is not None and m["trend_vor"] is not None:
        krit("Schätzungen", m["trend_jetzt"] > m["trend_vor"],
             "Gewinnschätzungen fürs laufende Jahr steigen" if m["trend_jetzt"] > m["trend_vor"]
             else "Gewinnschätzungen fürs laufende Jahr sinken")
    if m["fwd_kgv"] is not None and sektor_kgv:
        krit("Bewertung", 0 < m["fwd_kgv"] <= 1.3 * sektor_kgv,
             f"Forward-KGV {fmt.zahl(m['fwd_kgv'], 1)} (Sektor-Median {fmt.zahl(sektor_kgv, 1)})")

    bewertet = [x for x in k if x[1] is not None]
    if len(bewertet) < 5:
        return None, ["zu wenige Fundamentaldaten"]
    score = round(10 * sum(1 for x in bewertet if x[1]) / len(bewertet), 1)
    details = [("+ " if ok else "– ") + text for _, ok, text in bewertet]
    return score, details
