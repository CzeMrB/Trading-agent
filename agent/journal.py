"""Journal: jeder Alert wird mit Plan gespeichert und danach automatisch nachverfolgt.

Kauf zur Eröffnung des nächsten Handelstags. Ausstieg am Stop, am Ziel oder nach max_hold_days
zum Schlusskurs. Berührt ein Tag Stop und Ziel, zählt vorsichtig der Stop. Ergebnis in R.
"""
import os

import pandas as pd

PFAD = "data/journal.csv"
SPALTEN = ["datum", "region", "symbol", "name", "setup", "ausloeser", "note", "regime", "einstieg_plan",
           "stop", "ziel", "stueck", "status", "einstieg", "ausstieg_datum", "ausstieg", "r"]
ABGESCHLOSSEN = ("Stop", "Ziel", "Zeit")


def laden():
    if os.path.exists(PFAD):
        return pd.read_csv(PFAD, dtype={"datum": str, "ausstieg_datum": str})
    return pd.DataFrame(columns=SPALTEN)


def speichern(df):
    os.makedirs(os.path.dirname(PFAD), exist_ok=True)
    df[SPALTEN].to_csv(PFAD, index=False)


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


def aktualisieren(df, frames, max_tage):
    for i, z in df[df["status"] == "offen"].iterrows():
        d = frames.get(z["symbol"])
        if d is None:
            continue
        ab = d.index.searchsorted(pd.Timestamp(z["datum"]), side="right")
        if ab >= len(d):
            continue
        einstieg = d["open"].iloc[ab]
        if einstieg <= z["stop"]:
            df.loc[i, ["status", "einstieg"]] = ["verworfen (Lücke unter Stop)", einstieg]
            continue
        df.loc[i, "einstieg"] = einstieg
        res = simulieren(d, ab, z["stop"], z["ziel"], max_tage)
        if res:
            j, preis, grund = res
            df.loc[i, ["status", "ausstieg_datum", "ausstieg", "r"]] = [
                grund, d.index[j].strftime("%Y-%m-%d"), preis, (preis - einstieg) / (einstieg - z["stop"])]
    return df


def statistik(trades, nach=("setup", "ausloeser")):
    t = trades[trades["status"].isin(ABGESCHLOSSEN)] if "status" in trades else trades
    if t.empty:
        return []
    out = []
    for key, g in t.groupby(list(nach)):
        key = key if isinstance(key, tuple) else (key,)
        r = g["r"].astype(float)
        out.append({"gruppe": " + ".join(key), "n": int(len(r)), "treffer": float((r > 0).mean()),
                    "r_schnitt": float(r.mean()), "r_summe": float(r.sum())})
    r = t["r"].astype(float)
    out.append({"gruppe": "Gesamt", "n": int(len(r)), "treffer": float((r > 0).mean()),
                "r_schnitt": float(r.mean()), "r_summe": float(r.sum())})
    return out
