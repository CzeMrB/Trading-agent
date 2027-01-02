"""Daten für die Startseite: globale Marktlage und Heatmap. Nur Anzeige, keine Signale.

Heatmap: Tagesänderung in der Heimatwährung, Kästchengröße nach Handelsumsatz der letzten 20 Tage
(Börsenwerte gibt es kostenlos nicht zuverlässig).
"""
import io
import json
import os
import re

import pandas as pd
import requests
import yaml

from . import branchen, data, fx as agent_fx, handel, indicators, universe, web, wende
from . import stimmung as kopf

GLOBAL = [ ("S&P 500", "^GSPC", "", "Index"), ("DAX", "^GDAXI", "", "Index"),
          ("Euro Stoxx 50", "EXW1.DE", "€", "ETF"), ("Nikkei · Japan", "^N225", "", "Index"),
          ("Hang Seng · Hongkong", "^HSI", "", "Index"), ("Shanghai · China", "000001.SS", "", "Index"),
          ("Nifty 50 · Indien", "^NSEI", "", "Index"), ("Kospi · Südkorea", "^KS11", "", "Index"),
          ("Taiex · Taiwan", "^TWII", "", "Index"),
          ("Bitcoin", "BTC-EUR", "€", "")]
# Name, Symbol, Zusatz, notiert in US-Dollar
ROHSTOFFE = [("Gold", "4GLD.DE", "je Gramm", False), ("Silber", "SI=F", "je Unze", True),
             ("Platin", "PL=F", "je Unze", True), ("Palladium", "PA=F", "je Unze", True),
             ("Kupfer", "HG=F", "je Pfund", True),
             ("Öl Brent", "BZ=F", "je Fass", True), ("Öl WTI", "CL=F", "je Fass", True),
             ("Erdgas Europa", "TTF=F", "je MWh", False),
             ("Kaffee", "KC=F", "je Pfund", True), ("Kakao", "CC=F", "je Tonne", True),
             ("Soja", "ZS=F", "je Scheffel", True), ("Weizen", "ZW=F", "je Scheffel", True),
             ("Mais", "ZC=F", "je Scheffel", True), ("Zucker", "SB=F", "je Pfund", True),
             ("Baumwolle", "CT=F", "je Pfund", True), ("Orangensaft", "OJ=F", "je Pfund", True),
             ("Lebendrind", "LE=F", "je Pfund", True), ("Holz", "LBR=F", "je 1000 Brettfuß", True)]
CENT = {"KC=F", "ZS=F", "ZW=F", "ZC=F", "SB=F", "CT=F", "OJ=F", "LE=F"}     # an der Börse in US-Cent notiert
INDIZES = ["DAX", "MDAX", "SDAX", "S&P 500", "Dow Jones", "Nasdaq-100"]      # aus dem Aktienuniversum
STOXX_URL = "https://en.wikipedia.org/wiki/EURO_STOXX_50"

# Asien: eigene Auswahl großer Aktien, kein Index. Kürzel wie bei Yahoo.
# Nur fürs echte Depot auf der Seite (docs/echt.js): Werte, die in keinem Index stehen. Ändert keine Signale.
ECHT = [("Gold (iShares ETC)", "PPFB.DE"), ("Bitcoin", "BTC-EUR"), ("Solana", "SOL-EUR")]
# Chart für „Mein Depot“: Welche Werte dort liegen, weiß nur der Browser. Deshalb gibt es ihn für die großen Werte.
CHART_INDIZES = {"DAX", "Dow Jones", "Nasdaq-100"}
ASIEN = {
    "Technik": "2330.TW:TSMC 2317.TW:Foxconn 2454.TW:MediaTek 005930.KS:Samsung 000660.KS:SK-Hynix 6758.T:Sony "
               "8035.T:Tokyo-Electron 6857.T:Advantest 6861.T:Keyence INFY.NS:Infosys TCS.NS:TCS 1810.HK:Xiaomi",
    "Kommunikation & Medien": "0700.HK:Tencent 035420.KS:Naver 9984.T:SoftBank 9432.T:NTT 0941.HK:China-Mobile "
                              "BHARTIARTL.NS:Bharti-Airtel 7974.T:Nintendo",
    "Konsum": "9988.HK:Alibaba 3690.HK:Meituan 9618.HK:JD.com 7203.T:Toyota 7267.T:Honda 005380.KS:Hyundai "
              "1211.HK:BYD 9983.T:Fast-Retailing HINDUNILVR.NS:Hindustan-Unilever ITC.NS:ITC",
    "Finanzen": "8306.T:Mitsubishi-UFJ 8316.T:Sumitomo-Mitsui 1398.HK:ICBC 0939.HK:China-Construction-Bank "
                "2318.HK:Ping-An 1299.HK:AIA HDFCBANK.NS:HDFC-Bank ICICIBANK.NS:ICICI-Bank 2881.TW:Fubon",
    "Industrie": "6501.T:Hitachi 8058.T:Mitsubishi-Corp 7011.T:Mitsubishi-Heavy 6098.T:Recruit LT.NS:Larsen-Toubro",
    "Gesundheit": "4502.T:Takeda 4568.T:Daiichi-Sankyo 207940.KS:Samsung-Biologics SUNPHARMA.NS:Sun-Pharma",
    "Versorger & Energie": "RELIANCE.NS:Reliance 0883.HK:CNOOC 0857.HK:PetroChina 373220.KS:LG-Energy",
}
# Umrechnung des Handelsumsatzes in US-Dollar, damit die Kästchen vergleichbar sind
DEVISEN = {"T": "JPY=X", "HK": "HKD=X", "KS": "KRW=X", "TW": "TWD=X", "NS": "INR=X"}
BRANCHEN = [("Technik", r"tech|software|semicon|\bIT\b|information|computer"),
            ("Gesundheit", r"health|pharm|biotech|medical"),
            ("Finanzen", r"financ|bank|insur|invest|equity|holding"),
            ("Immobilien", r"real estate"),
            ("Versorger & Energie", r"utilit|energy|solar|wind"),
            ("Rohstoffe & Chemie", r"material|chemi|steel|metal|mining|packag"),
            ("Kommunikation & Medien", r"communication|media|publishing"),
            ("Industrie", r"industr|aero|defen|machin|engineer|constr|logistic|airline|airport|rail|handling|waste|manufactur|personnel|distribut|conglom|electrical|printing|delivery"),
            ("Konsum", r"consumer|auto|apparel|cloth|cosmet|food|sport|leisure|tourism|retail|commerce|meal|car rental|agri")]


def branche(sektor):
    for name, muster in BRANCHEN:
        if re.search(muster, sektor or "", re.I):
            return name
    return "Sonstige"


def reihe(sym):
    df = data.laden(sym)
    if df is None or len(df) < 2:
        return None
    return df


def rohstoff_eur(df, sym, kurs_usd):
    """In US-Dollar oder US-Cent notierte Kerzen mit dem Tageskurs in Euro umrechnen."""
    f = kurs_usd["close"].reindex(df.index.union(kurs_usd.index)).ffill().bfill().reindex(df.index)
    df = df.copy()
    for spalte in ("open", "high", "low", "close"):
        df[spalte] = df[spalte] / f / (100 if sym in CENT else 1)
    return df


def karte_eintrag(sym, name, gruppe, faktor=1.0, eur=None):
    df = reihe(sym)
    if df is None:
        return None
    c = df["close"]
    umsatz = float((c * df["volume"]).iloc[-20:].mean()) * faktor
    if not umsatz > 0:
        return None
    kurz = sym.rsplit(".", 1)[0]
    e = {"s": sym, "k": kurz, "n": name or kurz, "b": gruppe,
         "t": round(float(c.iloc[-1] / c.iloc[-2] - 1), 4), "g": round(umsatz / 1e6, 2),
         "d": str(df.index[-1].date())}
    # Woche, Monat und Jahr für die Heatmap: 5, 21 und 252 Handelstage, wie auf den Karten der globalen Lage.
    # w1, m1 und j1 enden einen Tag früher, damit die Seite einen Zwischenstand vom nächsten Handelstag anhängen kann.
    for feld, tage in (("w", 5), ("w1", 4), ("m", 21), ("m1", 20), ("j", 252), ("j1", 251)):
        if len(c) > tage:
            e[feld] = round(float(c.iloc[-1] / c.iloc[-1 - tage] - 1), 4)
    if eur:                                     # Kurs in Euro, nur für Werte, die nicht in kurse.json stehen
        e["e"] = round(float(c.iloc[-1]) * eur, 2)
    return e


def stoxx():
    """Mitglieder des Euro Stoxx 50 aus Wikipedia: (Yahoo-Kürzel, Name, Branche)."""
    r = requests.get(STOXX_URL, headers={"User-Agent": "Mozilla/5.0 (trading-agent, privat)"}, timeout=30)
    r.raise_for_status()
    for t in pd.read_html(io.StringIO(r.text)):
        spalten = {str(c).lower(): c for c in t.columns}
        if "ticker" in spalten and "name" in spalten and len(t) >= 45:
            sektor = next((spalten[k] for k in spalten if "sector" in k or "industry" in k), None)
            return [(str(z[spalten["ticker"]]).strip(), str(z[spalten["name"]]).strip(),
                     branche(str(z[sektor]) if sektor is not None else "")) for _, z in t.iterrows()]
    raise ValueError("keine passende Tabelle")


def werte(name, c, einheit, zusatz, datum):
    return {"name": name, "kurs": float(c.iloc[-1]), "einheit": einheit, "zusatz": zusatz,
            "tag": float(c.iloc[-1] / c.iloc[-2] - 1), "monat": float(c.iloc[-1] / c.iloc[-22] - 1),
            "datum": str(datum), "linie": [round(float(x), 3) for x in c.iloc[-60:]]}


STIMMUNG = ("ARKK", "ARKK.US", "€", "Fonds von Cathie Wood")
VIX = "^VIX"                                    # Skala im Kopf der Seite


def markt(df, name, einheit):
    """Chart und Kennzahlen für die Detailansicht eines Index, Rohstoffs oder Fonds."""
    d = indicators.berechnen(df[["open", "high", "low", "close", "volume"]].dropna(subset=["open", "high", "low", "close"]).fillna(0))
    c = d["close"]
    weg = lambda n: web._p(c.iloc[-1] / c.iloc[-1 - n] - 1) if len(c) > n else None
    return {"name": name, "einheit": einheit, "kurs": web._p(c.iloc[-1], 2), "datum": str(d.index[-1].date()),
            "tag": weg(1), "monat": weg(21), "jahr": weg(252),
            "hoch": web._p(c.iloc[-1] / c.iloc[-252:].max() - 1),
            "sma50": web._p(c.iloc[-1] / d["sma50"].iloc[-1] - 1),
            "sma200": web._p(c.iloc[-1] / d["sma200"].iloc[-1] - 1),
            "rsi": web._p(d["rsi"].iloc[-1], 0),
            "punkte": round(100 * float(indicators.trend01(d).iloc[-1])), "chart": web._chart(d)}


def lang_schreiben(sym, df):
    """Kerzen für die 3-Jahres-Ansicht, je Wert eine Datei, die erst beim Antippen geladen wird."""
    d = df[["open", "high", "low", "close", "volume"]].dropna(subset=["open", "high", "low", "close"]).fillna(0)
    d = d[d.index >= d.index[-1] - pd.Timedelta(days=3 * 365 + 320)]
    out = {"d": [x.strftime("%Y-%m-%d") for x in d.index], **{c: [web._p(v) for v in d[c]] for c in d.columns}}
    name = re.sub(r"[^A-Za-z0-9.-]", "_", sym)
    os.makedirs("docs/lang", exist_ok=True)
    json.dump(out, open(f"docs/lang/{name}.json", "w", encoding="utf-8"), separators=(",", ":"), allow_nan=False)


def aktien_lang():
    """3-Jahres-Kerzen der Watchlist-Aktien, die auf der Seite einen Chart haben, in Euro."""
    try:
        regionen = json.load(open(web.PFAD, encoding="utf-8"))["regionen"]
    except Exception:
        return
    liste = [w for r in regionen for w in r.get("watch", []) if w.get("chart")]
    try:
        liste += [w for r in json.load(open(wende.PFAD, encoding="utf-8"))["regionen"].values() for w in r["liste"]]
    except (OSError, ValueError, KeyError):
        pass
    for w in {w["symbol"]: w for w in liste}.values():
        try:
            df = reihe(w["symbol"])
            if df is not None:
                lang_schreiben(w["symbol"], agent_fx.in_eur(df, w["symbol"]))
        except Exception as e:
            print(f"  {w['symbol']}: keine langen Daten ({e.__class__.__name__}: {e})")


def depot_lang(uni):
    """Lange Kerzen in Euro für „Mein Depot“."""
    namen = [u["symbol"] for u in uni if CHART_INDIZES & {t.strip() for t in (u.get("index") or "").split(";")}]
    for sym in namen + [s for _, s in ECHT]:
        try:
            df = reihe(sym)
            if df is not None:
                lang_schreiben(sym, agent_fx.in_eur(df, sym))
        except Exception as e:
            print(f"  {sym}: keine langen Daten ({e.__class__.__name__}: {e})")


def lauf():
    zeit = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ")     # die Seite vergleicht damit das Alter der Zwischenstände
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    uni = universe.laden()
    try:
        europa = stoxx()
    except Exception as e:
        print(f"Euro Stoxx 50 nicht geladen: {e.__class__.__name__} {e}")
        europa = []
    asien = [(t.split(":")[0], t.split(":")[1].replace("-", " "), g) for g, z in ASIEN.items() for t in z.split()]
    data.vorladen([g[1] for g in GLOBAL] + [g[1] for g in ROHSTOFFE] + ["EURUSD=X", STIMMUNG[1], VIX, *DEVISEN.values(), *[s for _, s in ECHT]]
                  + [u["symbol"] for u in uni] + [x[0] for x in europa + asien])
    welt, rohstoffe, maerkte = [], [], {}
    for name, sym, einheit, zusatz in GLOBAL:
        df = reihe(sym)
        if df is not None:
            welt.append({**werte(name, df["close"], einheit, zusatz, df.index[-1].date()), "id": sym})
            maerkte[sym] = markt(df, name, einheit)
            lang_schreiben(sym, df)
    kurs_usd = reihe("EURUSD=X")
    for name, sym, zusatz, in_usd in ROHSTOFFE:
        df = reihe(sym)
        if df is None:                          # einzelne Terminkontrakte fallen im Sammelabruf aus
            try:
                import yfinance as yf
                df = data._norm(yf.Ticker(sym).history(period="5y", auto_adjust=True))
                if df is None or len(df) < 30:
                    print(f"  {sym}: zu wenig Daten ({0 if df is None else len(df)})")
                    df = None
            except Exception as e:
                print(f"  {sym}: {e.__class__.__name__}: {e}")
                df = None
        if df is None and sym == "CC=F":        # Ersatz: börsengehandelter Kakao-Fonds in London
            df = reihe("COCO.L")
            if df is not None:
                zusatz = "Fonds-Anteil"
        if df is None or (in_usd and kurs_usd is None):
            continue
        if in_usd:
            df = rohstoff_eur(df, sym, kurs_usd)
        rohstoffe.append({**werte(name, df["close"].dropna(), "€", zusatz, df.index[-1].date()), "id": sym})
        maerkte[sym] = markt(df, name, "€")
        lang_schreiben(sym, df)
    stimmung = None
    df = reihe(STIMMUNG[1])
    if df is not None and kurs_usd is not None:
        name, sym, einheit, zusatz = STIMMUNG
        df = rohstoff_eur(df, sym, kurs_usd)
        maerkte[sym] = markt(df, name, einheit)
        lang_schreiben(sym, df)
        stimmung = {**werte(name, df["close"], einheit, zusatz, df.index[-1].date()), "id": sym,
                    "sma50": maerkte[sym]["sma50"]}
    df = reihe(VIX)
    if df is not None:
        kopf.vix(float(df["close"].iloc[-1]), df.index[-1].date())

    karten = {i: [] for i in INDIZES}
    im_index = [u for u in uni if any(t.strip() in karten for t in (u.get("index") or "").split(";"))]
    try:
        yb = branchen.ergaenzen([u["symbol"] for u in im_index] + [x[0] for x in europa] + [x[0] for x in asien])
    except Exception as e:
        print(f"  Branchen nicht ergänzt ({e.__class__.__name__}: {e})")
        yb = branchen.laden()
    for u in uni:
        teile = [t.strip() for t in (u.get("index") or "").split(";")]
        if any(t in karten for t in teile):
            e = karte_eintrag(u["symbol"], u.get("name"), branchen.gruppe(u["symbol"], yb, u.get("sector")))
            for t in teile:
                if e and t in karten:
                    karten[t].append(e)
    karten["Euro Stoxx 50"] = [e for e in (karte_eintrag(s, n, branchen.gruppe(s, yb)) for s, n, _ in europa) if e]
    devisen = {}
    for ende, sym in DEVISEN.items():
        df = reihe(sym)
        if df is not None:
            devisen[ende] = 1 / float(df["close"].iloc[-1])
    # Eurokurs nur für die Anzeige: Asien bleibt aus kurse.json heraus, damit es nicht im manuellen Depot auftaucht
    eur = {k: v / float(kurs_usd["close"].iloc[-1]) for k, v in devisen.items()} if kurs_usd is not None else {}
    karten["Asien"] = [e for e in (karte_eintrag(s, n, branchen.gruppe(s, yb), devisen[s.rsplit(".", 1)[1]], eur.get(s.rsplit(".", 1)[1]))
                                   for s, n, _ in asien if s.rsplit(".", 1)[1] in devisen) if e]
    depot_lang(uni)
    aktien_lang()
    data.meta_speichern()
    # Letzte Kurse in Euro für das manuelle Depot
    kurse = {}
    for sym, name in [(u["symbol"], u.get("name")) for u in uni] + [(x[0], x[1]) for x in europa]:
        df = reihe(sym)
        if df is None:
            continue
        k = float(df["close"].iloc[-1])
        if sym.endswith(".US"):
            if kurs_usd is None:
                continue
            k /= float(kurs_usd["close"].iloc[-1])
        elif sym.rsplit(".", 1)[-1] not in ("XETRA", "DE", "PA", "AS", "BR", "LS", "MI", "MC", "HE", "IR"):
            continue
        kurse[sym] = [name or sym, round(k, 2)]
    echt = {}
    for name, sym in ECHT:
        df = reihe(sym)
        if df is not None:
            echt[sym] = [name, round(float(df["close"].iloc[-1]), 2), str(df.index[-1].date())]
    for datei, inhalt in (("docs/maerkte.json", maerkte), ("docs/kurse.json", kurse), ("docs/echt.json", echt)):
        json.dump(inhalt, open(datei, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    try:
        handel.lauf(cfg, uni, europa, reihe)
    except Exception as e:
        print(f"::warning::Daten fürs manuelle Depot fehlgeschlagen ({e.__class__.__name__}: {e})")
    json.dump({"zeit": zeit, "stimmung": stimmung, "welt": welt, "rohstoffe": rohstoffe, "karten": {k: v for k, v in karten.items() if v}},
              open("docs/start.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("Startseite: " + ", ".join(f"{k} {len(v)}" for k, v in karten.items())
          + f", {len(welt)} globale Werte, {len(rohstoffe)} Rohstoffe")
    fehlt = [s for s, _, _ in asien + europa if not any(e["s"] == s for e in karten["Asien"] + karten["Euro Stoxx 50"])]
    if fehlt:
        print("Ohne Daten: " + " ".join(fehlt))


if __name__ == "__main__":
    lauf()
