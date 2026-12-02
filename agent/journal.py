"""Journal und Papierdepot: jeder Alert wird wie ein echter Trade nachverfolgt, ohne echtes Geld.

Kauf zur Eröffnung des nächsten Handelstags. Ausstieg am Stop, am Ziel oder nach max_hold_days
zum Schlusskurs. Berührt ein Tag Stop und Ziel, zählt vorsichtig der Stop.
Kosten: Ordergebühr je Kauf und Verkauf (Trade Republic 1 €) plus Spread/Schlupf in Prozent.
Ergebnis in Euro nach Kosten und in R (Gewinn nach Kosten geteilt durch das geplante Risiko).
"""
import os

import pandas as pd

PFAD = "data/journal.csv"
SPALTEN = ["datum", "region", "symbol", "name", "setup", "ausloeser", "note", "regime", "einstieg_plan",
           "stop", "ziel", "stueck", "status", "einstieg", "ausstieg_datum", "ausstieg", "r",
           "gewinn_eur", "kosten_eur", "kurs", "offen_eur"]
ABGESCHLOSSEN = ("Stop", "Ziel", "Zeit")
TEXT = ("datum", "region", "symbol", "name", "setup", "ausloeser", "note", "status", "ausstieg_datum")


def kosten_cfg(cfg):
    c = (cfg or {}).get("costs") or {}
    return float(c.get("fee_eur", 1.0)), float(c.get("slippage_pct", 0.1)) / 100


def kosten(stueck, einstieg, ausstieg, cfg):
    gebuehr, schlupf = kosten_cfg(cfg)
    return 2 * gebuehr + stueck * (einstieg + ausstieg) * schlupf


def laden():
    if os.path.exists(PFAD):
        df = pd.read_csv(PFAD, dtype={k: str for k in TEXT})
    else:
        df = pd.DataFrame(columns=SPALTEN)
    for c in SPALTEN:
        if c not in df:
            df[c] = None
    for c in SPALTEN:
        df[c] = df[c].astype(object if c in TEXT else float)
    return df[SPALTEN]


def speichern(df):
    os.makedirs(os.path.dirname(PFAD), exist_ok=True)
    df[SPALTEN].to_csv(PFAD, index=False)


def neu(df, zeilen):
    if not zeilen:
        return df
    return pd.concat([df, pd.DataFrame(zeilen, columns=SPALTEN).astype(df.dtypes.to_dict())], ignore_index=True)


def simulieren(d, ab, stop, ziel, max_tage):
    """Ab Index `ab` (Kauftag). Rückgabe (index, preis, grund) oder None, wenn noch offen."""
    ende = min(len(d), ab + max_tage)
    for j in range(ab, ende):
        o, h, l = d["open"].iloc[j], d["high"].iloc[j], d["low"].iloc[j]
        if o <= stop:
            return j, o, "Stop"
        if l <= stop:
            return j, stop, "Stop"
        if o >= ziel:
            return j, o, "Ziel"
        if h >= ziel:
            return j, ziel, "Ziel"
    if ab + max_tage <= len(d):
        return ende - 1, d["close"].iloc[ende - 1], "Zeit"
    return None


def aktualisieren(df, frames, max_tage, cfg=None):
    for i, z in df[df["status"] == "offen"].iterrows():
        d = frames.get(z["symbol"])
        if d is None:
            continue
        ab = d.index.searchsorted(pd.Timestamp(z["datum"]), side="right")
        if ab >= len(d):
            continue
        einstieg = float(d["open"].iloc[ab])
        if einstieg <= z["stop"]:
            df.loc[i, ["status", "einstieg"]] = ["verworfen (Lücke unter Stop)", einstieg]
            continue
        df.loc[i, "einstieg"] = einstieg
        stueck = float(z["stueck"] or 0)
        res = simulieren(d, ab, z["stop"], z["ziel"], max_tage)
        if res:
            j, preis, grund = res
            k = kosten(stueck, einstieg, preis, cfg)
            gewinn = stueck * (preis - einstieg) - k
            risiko = stueck * (einstieg - z["stop"])
            df.loc[i, ["status", "ausstieg_datum", "ausstieg", "gewinn_eur", "kosten_eur", "r", "kurs", "offen_eur"]] = [
                grund, d.index[j].strftime("%Y-%m-%d"), preis, gewinn, k,
                gewinn / risiko if risiko > 0 else (preis - einstieg) / (einstieg - z["stop"]), preis, 0.0]
        else:
            kurs = float(d["close"].iloc[-1])
            df.loc[i, ["kurs", "offen_eur"]] = [kurs, stueck * (kurs - einstieg) - kosten(stueck, einstieg, kurs, cfg)]
    return df


def papierdepot(df, start):
    zu = df[df["status"].isin(ABGESCHLOSSEN)]
    offen = df[df["status"] == "offen"]
    realisiert = float(zu["gewinn_eur"].fillna(0).sum())
    schwebend = float(offen["offen_eur"].fillna(0).sum())
    return {"start": start, "realisiert": realisiert, "offen": schwebend, "stand": start + realisiert + schwebend,
            "trades_zu": int(len(zu)), "trades_offen": int(len(offen)),
            "investiert": float((offen["stueck"].fillna(0) * offen["einstieg"].fillna(offen["einstieg_plan"])).sum())}


def statistik(trades, nach=("setup", "ausloeser")):
    t = trades[trades["status"].isin(ABGESCHLOSSEN)] if "status" in trades else trades
    if t.empty:
        return []
    out = []

    def zeile(name, g):
        r = g["r"].astype(float)
        z = {"gruppe": name, "n": int(len(r)), "treffer": float((r > 0).mean()),
             "r_schnitt": float(r.mean()), "r_summe": float(r.sum())}
        if "gewinn_eur" in g:
            z["eur"] = float(g["gewinn_eur"].fillna(0).sum())
        return z

    for key, g in t.groupby(list(nach)):
        key = key if isinstance(key, tuple) else (key,)
        out.append(zeile(" + ".join(str(k) for k in key), g))
    out.append(zeile("Gesamt", t))
    return out
