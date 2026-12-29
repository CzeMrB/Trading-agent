"""Fonds-Meldungen (SEC Formular 13F): was große Investoren zum Vorquartal geändert haben.

Zusatzansicht, ändert nichts an Signalen, Alerts oder Papierdepots. Die Daten sind bis zu 45 Tage alt.
Braucht das Secret SEC_CONTACT (E-Mail-Adresse, verlangt die SEC). Schreibt docs/fonds.json.
"""
import csv, json, os, re, sqlite3, sys, time, urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

LISTE = Path(__file__).with_name("fonds.csv")
ZIEL = Path("docs/fonds.json")
TOP = 10
# Papiere der eigenen Gruppe sind keine Anlageentscheidung und zählen nicht mit.
EIGENE = {"Pershing Square": "PERSHING SQUARE"}


def ohne_eigene(pos, fonds):
    anfang = EIGENE.get(fonds)
    return {k: v for k, v in pos.items() if not (anfang and v[0].upper().startswith(anfang))}


def get(url):
    time.sleep(0.2)   # deutlich unter dem SEC-Limit von 10 Anfragen je Sekunde
    req = urllib.request.Request(url, headers={"User-Agent": f"Trading-agent {os.environ['SEC_CONTACT']}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def tag(e):
    return e.tag.rsplit("}", 1)[-1]


def feld(e, name):
    return next(((x.text or "").strip() for x in e.iter() if tag(x) == name), "")


def lies_tabelle(xml):
    pos = {}
    for t in ET.fromstring(xml).iter():
        if tag(t) != "infoTable":
            continue
        key = (feld(t, "cusip").upper(), feld(t, "putCall").upper(), feld(t, "sshPrnamtType"))
        stueck, wert = float(feld(t, "sshPrnamt") or 0), float(feld(t, "value") or 0)
        if stueck == 0 and wert == 0:     # Leermeldung
            continue
        alt = pos.get(key, (feld(t, "nameOfIssuer"), 0, 0, feld(t, "titleOfClass")))
        pos[key] = (alt[0], alt[1] + stueck, alt[2] + wert, alt[3])
    return pos


def vorquartal(p):
    d = date.fromisoformat(p)
    y, m = (d.year - 1, 12) if d.month == 3 else (d.year, d.month - 3)
    return date(y, m, 31 if m in (3, 12) else 30).isoformat()


def erwartet(heute=None):
    """Letztes Quartal, dessen 13F-Frist (45 Tage nach Quartalsende) schon abgelaufen ist."""
    d = (heute or date.today()) - timedelta(days=46)
    m = (d.month - 1) // 3 * 3
    y, m = (d.year, m) if m else (d.year - 1, 12)
    return date(y, m, 31 if m in (3, 12) else 30).isoformat()


def in_dollar(pos):
    """Manche Fonds melden noch in Tausend Dollar; erkennbar am Kurs je Aktie unter 1."""
    kurse = sorted(v[2] / v[1] for k, v in pos.items() if k[2] == "SH" and not k[1] and v[1])
    if kurse and kurse[len(kurse) // 2] < 1:
        return {k: (v[0], v[1], v[2] * 1000, v[3]) for k, v in pos.items()}
    return pos


def meldung(filings):
    """Alle Meldungen eines Quartals zusammenführen (Korrekturen ersetzen oder ergänzen)."""
    pos = {}
    for _, form, acc, cik in sorted(filings):
        basis = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/"
        namen = [i["name"] for i in json.loads(get(basis + "index.json"))["directory"]["item"]]
        tabellen = [n for n in namen if n.lower().endswith(".xml") and n != "primary_doc.xml"]
        if not tabellen and "primary_doc.xml" not in namen:
            raise RuntimeError("Meldung ohne lesbare XML-Dateien")
        tab = {}
        for n in tabellen:
            tab.update(lies_tabelle(get(basis + n)))
        if form.endswith("/A") and feld(ET.fromstring(get(basis + "primary_doc.xml")), "amendmentType") == "NEW HOLDINGS":
            for k, v in tab.items():
                a = pos.get(k, (v[0], 0, 0, v[3]))
                pos[k] = (a[0], a[1] + v[1], a[2] + v[2], a[3])
        else:
            pos = tab
    return in_dollar(pos)


def norm(name):
    weg = r"\b(INC|CORP|CORPORATION|CO|COMPANY|PLC|LTD|HOLDINGS?|GROUP|CLASS [ABC]|CL [ABC]|DEL|NEW|THE)\b"
    return " ".join(re.sub(weg, " ", re.sub(r"[^A-Z0-9 ]", " ", name.upper())).split())


def bezeichnung(eintrag, *bestaende):
    """Name, bei mehreren Gattungen desselben Emittenten (A/B-Aktien, ETFs) mit Gattung."""
    mehrfach = any(sum(k[1] == "" and v[0] == eintrag[0] for k, v in b.items()) > 1 for b in bestaende)
    return f"{eintrag[0]} ({eintrag[3]})" if mehrfach and eintrag[3] else eintrag[0]


def groesste(neu, watch=()):
    summe = sum(v[2] for v in neu.values()) or 1
    top = sorted(neu.items(), key=lambda kv: -kv[1][2])[:TOP]
    return [{"name": bezeichnung(v, neu), "option": k[1], "wert": v[2], "anteil": v[2] / summe,
             "watch": norm(v[0]) in watch} for k, v in top]


def aenderungen(alt, neu, watch=()):
    """wirkung = gehandelte Stückzahl x Kurs, gemessen am Depot; reine Kursbewegung zählt nicht."""
    summe = {"alt": sum(v[2] for v in alt.values()) or 1, "neu": sum(v[2] for v in neu.values()) or 1}
    out = []
    for k in alt.keys() | neu.keys():
        a, n = alt.get(k), neu.get(k)
        d = None
        if not a:
            was, wirkung = "neu", n[2] / summe["neu"]
        elif not n:
            was, wirkung = "verkauft", -a[2] / summe["alt"]
        else:
            if not a[1] or not n[1] or n[1] == a[1]:
                continue
            d = n[1] / a[1] - 1
            was = "aufgestockt" if d > 0 else "reduziert"
            wirkung = (n[1] - a[1]) * (n[2] / n[1]) / summe["neu"]
        watched = norm((n or a)[0]) in watch
        out.append({"was": was, "name": bezeichnung(n or a, alt, neu), "option": k[1], "stueck": d,
                    "wirkung": wirkung, "anteil": n[2] / summe["neu"] if n else 0, "watch": watched})
    return sorted(out, key=lambda x: (not x["watch"], -abs(x["wirkung"])))


def watchliste():
    """Namen aus Watchlist und Momentum-Depot, für die Markierung."""
    namen = []
    for datei, holen in (("docs/data.json", lambda d: [w["name"] for r in d["regionen"] for w in r["watch"]]),
                         ("docs/momentum_depot.json", lambda d: [p["name"] for p in d["positionen"]])):
        try:
            namen += holen(json.loads(Path(datei).read_text(encoding="utf-8")))
        except (OSError, KeyError, ValueError):
            pass
    return {norm(n) for n in namen}


def fonds_daten(f, watch):
    je, namen = {}, {}
    for cik in map(int, f["cik"].split("+")):   # mehrere Melder, z. B. nach einem Wechsel der Gesellschaft
        sub = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
        namen[cik] = sub["name"]
        r = sub["filings"]["recent"]
        eigene = {}
        for form, acc, per, am in zip(r["form"], r["accessionNumber"], r["reportDate"], r["filingDate"]):
            if form in ("13F-HR", "13F-HR/A"):
                eigene.setdefault(per, []).append((am, form, acc, cik))
        for per, liste in eigene.items():
            je.setdefault(per, liste)            # je Quartal zählt nur ein Melder, nichts doppelt
    neu = max(je)
    alt = vorquartal(neu)
    am, _, acc, cik = min(je[neu])
    basis = "https://www.sec.gov"
    out = {"name": f["name"], "web": f.get("web") or "", "sec_name": namen[cik], "stand": neu, "eingereicht": am, "aktuell": neu >= erwartet(),
           "link_meldung": f"{basis}/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm",
           "link_fonds": f"{basis}/cgi-bin/browse-edgar?action=getcompany&CIK={cik:010d}&type=13F"}
    roh = meldung(je[neu])
    n = ohne_eigene(roh, f["name"])
    if len(n) < len(roh):
        out["ohne_eigene"] = sum(v[2] for v in roh.values()) - sum(v[2] for v in n.values())
    out.update(positionen=len(n), wert=sum(v[2] for v in n.values()), top=groesste(n, watch))
    if alt not in je:
        return {**out, "hinweis": "Kein Vorquartal vorhanden, daher kein Vergleich.", "zeilen": []}
    return {**out, "zeilen": aenderungen(ohne_eigene(meldung(je[alt]), f["name"]), n, watch)}


def lauf():
    if not os.environ.get("SEC_CONTACT"):
        sys.exit("Secret SEC_CONTACT fehlt (E-Mail-Adresse), keine Fonds-Daten geladen.")
    watch, fonds, fehler = watchliste(), [], []
    for f in csv.DictReader(open(LISTE, encoding="utf-8"), delimiter=";"):
        try:
            fonds.append(fonds_daten(f, watch))
            if not fonds[-1]["aktuell"]:
                print(f"::warning::{f['name']}: Stand {fonds[-1]['stand']}, erwartet {erwartet()}")
            print(f"{f['name']}: SEC-Name '{fonds[-1]['sec_name']}', Stand {fonds[-1]['stand']}")
        except Exception as e:
            fehler.append(f["name"])
            print(f"::warning::{f['name']}: {e}")
    if not fonds:
        sys.exit("Kein Fonds geladen, docs/fonds.json bleibt unverändert.")
    ZIEL.write_text(json.dumps({"geladen": date.today().isoformat(), "fehler": fehler, "fonds": fonds},
                               ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    lauf()
