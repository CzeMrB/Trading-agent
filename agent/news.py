"""News-Seite: Schlagzeilen aus freien Feeds und Insiderkäufe aus SEC-Meldungen. Nur Anzeige, keine Signale.

Gespeichert werden nur Überschrift, Quelle, Zeit und Link, keine Artikeltexte. Quellen, deren Feed die
öffentliche Wiedergabe oder den automatischen Abruf verbietet, stehen nur als Link auf der Seite (LINKS).
Schreibt docs/news.json. Fällt eine Quelle aus, bleiben ihre letzten Meldungen stehen.
"""
import datetime as dt
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ZIEL = Path("docs/news.json")
JE_RUBRIK = 12
UTC = dt.timezone.utc

ORF = "https://rss.orf.at/news.xml"
ORF_THEMEN = {"ORF": {"Ausland", "Inland"}, "ORF Wirtschaft": {"Wirtschaft"}}   # Ressort steht im Feed

# Rubrik: (Quelle, Feed, höchstens so viele Meldungen, höchstens so viele Tage alt)
FEEDS = {
    "global": [("ORF", ORF, 12, 2)],
    "wirtschaft": [("ORF Wirtschaft", ORF, 8, 2),
                   ("EZB", "https://www.ecb.europa.eu/rss/press.html", 2, 14),
                   ("Fed", "https://www.federalreserve.gov/feeds/press_all.xml", 2, 14)],
    "tech": [("Techmeme", "https://www.techmeme.com/feed.xml", 5, 2),
             ("The Stack", "https://www.thestack.technology/rss/", 3, 7),
             ("TechCrunch", "https://techcrunch.com/feed/", 3, 3),
             ("404 Media", "https://www.404media.co/rss/", 2, 10)],
    "labore": [("OpenAI", "https://openai.com/news/rss.xml", 4, 21),
               ("Google DeepMind", "https://deepmind.google/blog/rss.xml", 4, 21),
               ("Mistral", "https://mistral.ai/news/rss", 3, 30)],
    "startups": [("Trending Topics", "https://www.trendingtopics.eu/feed/", 5, 5),
                 ("brutkasten", "https://brutkasten.com/feed", 4, 5),
                 ("EU-Startups", "https://www.eu-startups.com/feed/", 4, 7)],
    "wissen": [("SemiAnalysis", "https://newsletter.semianalysis.com/feed", 2, 45),
               ("Net Interest", "https://www.netinterest.co/feed", 2, 45),
               ("Stratechery", "https://stratechery.com/feed/", 2, 30),
               ("Aswath Damodaran", "https://aswathdamodaran.blogspot.com/feeds/posts/default", 1, 90),
               ("Krebs on Security", "https://krebsonsecurity.com/feed/", 2, 30),
               ("Hacker News", "https://news.ycombinator.com/rss", 3, 2),
               ("Abnormal Returns", "https://abnormalreturns.com/feed/", 1, 5)],
    # nur die neueste Ausgabe
    "newsletter": [("a16z", "https://www.a16z.news/feed", 1, 180)],
}
LINKS = {
    "global": [("Axios", "https://www.axios.com", "Kurze Meldungen aus den USA"),
               ("Reuters", "https://www.reuters.com", "Weltnachrichten"),
               ("Bloomberg", "https://www.bloomberg.com", "Märkte und Wirtschaft")],
    "wirtschaft": [("finanzen.net", "https://www.finanzen.net/news/", "Börse und Aktien"),
                   ("Seeking Alpha", "https://seekingalpha.com/market-news", "Aktien-News und Analysen"),
                   ("Der Standard", "https://www.derstandard.at/wirtschaft", "Wirtschaft aus Österreich")],
    "labore": [("Anthropic", "https://www.anthropic.com/news", "Neues zu Claude"),
               ("Meta AI", "https://ai.meta.com/blog/", "Forschung und Modelle"),
               ("xAI", "https://x.ai/news", "Neues zu Grok")],
    "insider": [("InsiderScreener", "https://www.insiderscreener.com/en/markets/de", "Insiderkäufe Deutschland")],
}
TITEL = {"global": "Breaking & Global", "wirtschaft": "Wirtschaft & Börse", "tech": "Tech", "labore": "KI-Labore",
         "startups": "Startups Europa", "wissen": "Insider-Wissen", "newsletter": "Newsletter", "insider": "Insiderkäufe"}
DEUTSCH = {"der", "die", "das", "und", "ist", "mit", "für", "von", "ein", "eine", "im", "auf", "den", "zu", "nicht", "wird"}
ENGLISCH = {"the", "and", "is", "with", "for", "of", "a", "an", "in", "on", "to", "from", "are", "its", "by", "has"}
FUELL = DEUTSCH | ENGLISCH | {"as", "at", "it", "new", "how", "why", "what", "after", "that", "this", "says", "will",
                              "year", "review", "week", "bei", "nach", "aus", "wie", "sich", "auch", "neue", "über", "vor", "des", "dem"}


def get(url, agent="Lynkeus-Newsreader/1.0"):
    req = urllib.request.Request(url, headers={"User-Agent": agent})
    with urllib.request.urlopen(req, timeout=30) as r:
        roh = r.read()
    return gzip.decompress(roh) if roh[:2] == b"\x1f\x8b" else roh     # manche Server packen ungefragt


def feed(url):
    try:
        return get(url)
    except urllib.error.HTTPError:
        raise
    except OSError:                                 # Zeitüberschreitung: ein zweiter Versuch
        time.sleep(3)
        return get(url)


def name(e):
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def text(e, *namen):
    for n in namen:
        for k in e:
            if name(k) == n and "".join(k.itertext()).strip():
                return " ".join("".join(k.itertext()).split())
    return ""


def zeit(s):
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(UTC)


def adresse(e):
    for k in e:
        if name(k) == "link":
            if k.get("href") and k.get("rel", "alternate") == "alternate":
                return k.get("href")
            if (k.text or "").strip():
                return k.text.strip()
    return ""


def lies(xml, quelle):
    """RSS, RDF und Atom zu Meldungen. Ohne Titel, Datum oder Webadresse fällt ein Eintrag weg."""
    import html
    out = []
    for e in ET.fromstring(xml.strip()).iter():
        if name(e) not in ("item", "entry"):
            continue
        t, url = html.unescape(text(e, "title")), adresse(e)
        d = zeit(text(e, "pubDate", "published", "date", "updated"))
        if not t or not d or not re.match(r"https?://", url):
            continue
        b = text(e, "description", "summary")
        out.append({"t": t, "u": url, "q": quelle, "z": d.isoformat(timespec="seconds"), "_r": text(e, "subject"),
                    "_b": re.sub(r"<[^>]+>", " ", b)[:400],
                    "_l": html.unescape(next(iter(re.findall(r'href="(https?://[^"]+)"', b, re.I)), ""))})   # erster Link im Text
    return out


def deutsch(m):
    w = re.findall(r"[a-zäöüß]+", (m["t"] + " " + m["_b"]).lower())
    return sum(x in DEUTSCH for x in w) >= sum(x in ENGLISCH for x in w)


def ohne(m):
    return {k: v for k, v in m.items() if k[0] != "_"}


def auswahl(liste, quelle, hoechstens, tage, jetzt):
    return [ohne(m) for m in sieb(liste, quelle, hoechstens, tage, jetzt)]


def sieb(liste, quelle, hoechstens, tage, jetzt):
    ab = (jetzt - dt.timedelta(days=tage)).isoformat(timespec="seconds")
    bis = (jetzt + dt.timedelta(hours=1)).isoformat(timespec="seconds")
    l = [m for m in liste if ab <= m["z"] <= bis]
    if quelle in ORF_THEMEN:
        l = [m for m in l if m["_r"] in ORF_THEMEN[quelle]]
    if quelle == "Trending Topics":                 # jeder Artikel steht deutsch und englisch im Feed
        l = [m for m in l if deutsch(m)]
    if quelle != "Hacker News":                     # dort ist die Reihenfolge die Rangliste
        l.sort(key=lambda m: m["z"], reverse=True)
    return l[:hoechstens]


def worte(titel):
    w = re.findall(r"[\wäöüß]+", re.sub(r"\([^)]*\)\s*$", "", titel).lower().replace("’", "'").replace("'s", ""))
    return {x[:-1] if len(x) > 4 and x.endswith("s") else x for x in w if len(x) > 2 and x not in FUELL and not x.isdigit()}


def gleich(a, b):
    if a["q"] == b["q"]:
        return False
    x, y = worte(a["t"]), worte(b["t"])
    n, klein = len(x & y), min(len(x), len(y)) or 1
    return n >= 4 and n / klein >= .5 or n >= 3 and n / klein >= .6


def zusammen(liste):
    """Dasselbe Thema aus mehreren Quellen: die erste Quelle der Rubrik führt, die anderen hängen an."""
    out = []
    for m in liste:
        da = next((o for o in out if gleich(o, m)), None)
        if da:
            da.setdefault("auch", []).append({"q": m["q"], "u": m["u"]})
        else:
            out.append(dict(m))
    return sorted(out, key=lambda m: m["z"], reverse=True)


# --- Insiderkäufe: SEC Formular 4, nur echte Käufe an der Börse (Code P) ---
SEC = "https://www.sec.gov"
MIN_EUR = 25_000


def sec(url):
    time.sleep(0.2)                                 # unter dem SEC-Limit von 10 Anfragen je Sekunde
    return get(url, f"Trading-agent {os.environ['SEC_CONTACT']}")


def wert(e, pfad):
    k = e.find(pfad)
    return (k.text or "").strip() if k is not None else ""


def kauf(txt, eurusd):
    """Eine Form-4-Meldung. None, wenn kein Kauf darin steht."""
    m = re.search(r"<ownershipDocument>.*?</ownershipDocument>", txt, re.S)
    if not m:
        return None
    x = ET.fromstring(m.group(0))
    stueck = usd = 0.0
    tag = ""
    for t in x.iter("nonDerivativeTransaction"):
        if wert(t, "transactionCoding/transactionCode") != "P":
            continue
        n = float(wert(t, "transactionAmounts/transactionShares/value") or 0)
        p = float(wert(t, "transactionAmounts/transactionPricePerShare/value") or 0)
        stueck, usd = stueck + n, usd + n * p
        tag = max(tag, wert(t, "transactionDate/value")[:10])
    if not usd or usd / eurusd < MIN_EUR:
        return None
    o = x.find("reportingOwner")
    rolle = wert(o, "reportingOwnerRelationship/officerTitle")
    if not rolle:
        ja = lambda f: wert(o, "reportingOwnerRelationship/" + f).lower() in ("1", "true")
        rolle = "Verwaltungsrat" if ja("isDirector") else "Großaktionär" if ja("isTenPercentOwner") else ""
    return {"d": tag, "cik": wert(x, "issuer/issuerCik").lstrip("0"), "wer": wert(o, "reportingOwnerId/rptOwnerName"), "rolle": rolle,
            "stueck": round(stueck), "eur": round(usd / eurusd)}


def insider(alt, heute):
    """Neue Tageslisten der SEC lesen. Merkt sich erledigte Tage, damit nichts doppelt geladen wird."""
    kurs = re.search(rb"currency='USD' rate='([\d.]+)'", get("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"))
    if not kurs:
        raise RuntimeError("EUR/USD-Kurs fehlt")
    eurusd = float(kurs.group(1))
    karten = json.loads(Path("docs/start.json").read_text(encoding="utf-8"))["karten"]
    namen = {a["s"][:-3].replace(".", "-"): (a["n"], a["s"]) for l in karten.values() for a in l if a["s"].endswith(".US")}
    cik = {}
    for z in json.loads(sec(SEC + "/files/company_tickers.json")).values():
        if z["ticker"] in namen:                    # mehrere Aktiengattungen: die erste ist die wichtigste
            cik.setdefault(str(z["cik_str"]), namen[z["ticker"]])
    if not cik:
        raise RuntimeError("keine US-Aktien zum Abgleich")
    tage, liste = set(alt.get("tage", [])), {k["u"]: k for k in alt.get("liste", [])}
    ende = time.monotonic() + int(os.environ.get("INSIDER_SEKUNDEN", 480))                   # der erste Lauf holt drei Wochen nach, notfalls in Etappen
    for i in range(1, 22):
        if time.monotonic() > ende:
            break
        d = heute - dt.timedelta(days=i)
        if d.isoformat() in tage or d.weekday() > 4:
            continue
        try:
            idx = sec(f"{SEC}/Archives/edgar/daily-index/{d.year}/QTR{(d.month + 2) // 3}/master.{d:%Y%m%d}.idx")
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):                # Feiertag oder Liste noch nicht da
                continue
            raise
        fertig = True
        for z in idx.decode("latin-1").splitlines():
            if time.monotonic() > ende:
                fertig = False                      # Tag beim nächsten Lauf noch einmal lesen
                break
            f = z.split("|")
            if len(f) != 5 or f[2] != "4" or f[0] not in cik:
                continue
            u = f"{SEC}/Archives/{f[4].strip()}"
            try:
                k = kauf(sec(u).decode("utf-8", "replace"), eurusd)
            except (OSError, ET.ParseError, ValueError) as e:
                print(f"::warning::Insider {f[4]}: {e}")
                continue
            if k and k["cik"] in cik:              # die Liste nennt auch den Käufer, der selbst Index-Mitglied sein kann
                liste[u] = {**k, "firma": cik[k["cik"]][0], "u": u.replace(".txt", "-index.htm")}
        if fertig:
            tage.add(d.isoformat())
    ab = (heute - dt.timedelta(days=30)).isoformat()
    neu = {k["u"]: {**k, "s": cik.get(k["cik"], ("", ""))[1]} for k in liste.values() if k["d"] >= ab}
    return {"tage": sorted(t for t in tage if t >= ab),
            "liste": sorted(neu.values(), key=lambda k: (k["d"], k["eur"]), reverse=True)[:40]}


def lauf(jetzt=None):
    jetzt = jetzt or dt.datetime.now(UTC)
    try:
        alt = json.loads(ZIEL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        alt = {}
    quellen, fehler, geladen, alle, kandidaten = {}, [], 0, {}, []
    for rubrik, feeds in FEEDS.items():
        for q, url, n, tage in feeds:
            try:
                roh = lies(feed(url), q)
                if not roh:
                    raise ValueError("keine Einträge")
                quellen[q] = auswahl(roh, q, n, tage, jetzt)
                geladen += 1
                if rubrik != "newsletter":
                    alle[q] = [m for m in roh if q not in ORF_THEMEN or m["_r"] in ORF_THEMEN[q]]
                if q in ORF_THEMEN:
                    print("Ressorts:", sorted({m["_r"] for m in roh}))
                print(f"{rubrik:10} {q}: {len(roh)} im Feed, {len(quellen[q])} gezeigt")
            except Exception as e:
                fehler.append(q)
                quellen[q] = alt.get("quellen", {}).get(q, [])
                print(f"::warning::{q}: {e.__class__.__name__}: {e}")
                roh = quellen[q]
            if rubrik != "newsletter":              # die KI sieht mehr, als am Ende gezeigt wird
                kandidaten += [{**m, "_rubrik": rubrik} for m in (sieb(roh, q, 2 * n + 4, tage, jetzt) if roh is not quellen[q] else roh)]
    if not geladen:
        sys.exit("Keine Quelle geladen, docs/news.json bleibt unverändert.")
    th = alt.get("themen", {})
    from agent import themen
    try:
        th = themen.themen(alle, th, jetzt)
    except Exception as e:                          # die übrige Seite hängt nicht davon ab
        print(f"::warning::Themen: {e.__class__.__name__}: {e}")
    geprueft = themen.rubriken(kandidaten)
    ins = alt.get("insider", {})
    if os.environ.get("SEC_CONTACT"):
        try:
            ins = insider(ins, jetzt.date())
            print(f"Insiderkäufe: {len(ins['liste'])} aus {len(ins['tage'])} Tagen")
        except Exception as e:
            fehler.append("SEC")
            print(f"::warning::SEC: {e.__class__.__name__}: {e}")
    else:
        fehler.append("SEC")
        print("::warning::Secret SEC_CONTACT fehlt, keine Insiderkäufe geladen.")
    rubriken = [{"id": r, "titel": t,
                 "links": [{"q": q, "u": u, "was": w} for q, u, w in LINKS.get(r, [])],
                 "meldungen": geprueft[r] if r in geprueft else
                 zusammen([m for q, *_ in FEEDS.get(r, []) for m in quellen[q]])[:JE_RUBRIK]}
                for r, t in TITEL.items()]
    ZIEL.write_text(json.dumps({"stand": jetzt.isoformat(timespec="seconds"), "fehler": fehler, "geprueft": bool(geprueft), "rubriken": rubriken,
                                "insider": ins, "themen": th, "quellen": quellen}, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8")
    from agent import aktien
    try:
        aktien.lauf(alle, jetzt)
    except Exception as e:                          # eigener Reiter, eigene Datei
        print(f"::warning::Aktien: {e.__class__.__name__}: {e}")


if __name__ == "__main__":
    lauf()
