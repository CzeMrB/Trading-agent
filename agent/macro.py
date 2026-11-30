"""Makro-Check mit frei verfügbaren FRED-Daten (kein Schlüssel nötig). Aktuell US-Fokus."""
import io

import pandas as pd
import requests


def _fred(serie):
    r = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}", timeout=30)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    return pd.to_numeric(df.iloc[:, 1], errors="coerce").dropna()


def score():
    """Vier Kriterien. Rückgabe {'score', 'max', 'details'} oder None, wenn nichts abrufbar."""
    punkte, geprüft, details = 0, 0, []

    def kriterium(serie, test, text):
        nonlocal punkte, geprüft
        try:
            ok, wert = test(_fred(serie))
        except Exception as e:
            details.append(f"{text}: nicht abrufbar ({e.__class__.__name__})")
            return
        geprüft += 1
        punkte += int(ok)
        details.append(f"{'ja' if ok else 'nein'} – {text} ({wert})")

    kriterium("T10Y2Y", lambda s: (s.iloc[-1] > 0, f"{s.iloc[-1]:.2f}"), "Zinskurve 10J minus 2J positiv")
    kriterium("VIXCLS", lambda s: (s.iloc[-1] < 25 and s.iloc[-1] <= s.iloc[-20:].mean(), f"VIX {s.iloc[-1]:.1f}"),
              "Volatilität unter 25 und nicht steigend")
    kriterium("NFCI", lambda s: (s.iloc[-1] < 0, f"{s.iloc[-1]:.2f}"), "Finanzierungsbedingungen locker")
    kriterium("BAMLH0A0HYM2", lambda s: (s.iloc[-1] < s.iloc[-250:].median(), f"{s.iloc[-1]:.2f}"),
              "Kreditaufschläge unter Jahresmedian")
    if geprüft == 0:
        return None
    return {"score": punkte, "max": geprüft, "details": details}
