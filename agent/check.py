"""Prüflauf: zeigt für einzelne Werte, was EODHD liefert und wie der Agent es liest.

Aufruf: python -m agent.check AAPL.US SAP.XETRA
"""
import sys

import yaml

from . import data, fundamentals, fx, indicators as ind, signals
from .fmt import eur


def main(symbole):
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    data.konfigurieren(cfg)
    print(f"Datenquelle: {data.PROVIDER}")
    f = fx.eurusd()
    print(f"EUR/USD: {'fehlt' if f is None else f'{f.iloc[-1]:.4f} am {f.index[-1]:%Y-%m-%d}'}")
    for sym in symbole:
        print(f"\n=== {sym} ===")
        print(f"  Yahoo-Symbol: {data.yahoo_symbol(sym)}" if data.PROVIDER == "yahoo" else "")
        df = data.laden(sym)
        if df is None:
            print("  keine Kursdaten")
            continue
        df = fx.in_eur(df, sym)
        d = ind.berechnen(df)
        print(f"  {len(d)} Tage bis {d.index[-1]:%Y-%m-%d}, Schluss {eur(d['close'].iloc[-1])}, "
              f"Umsatz Ø20 {eur(d['umsatz20'].iloc[-1], 0)}")
        aktiv, trig, treffer = signals.aktuell(d)
        print(f"  Setups: {aktiv or '–'}  Auslöser: {trig or '–'}  Paare: {treffer or '–'}")
        js = fundamentals.laden(sym, 0)
        if not js:
            print("  Fundamentaldaten: keine")
            continue
        print(f"  Abschnitte: {', '.join(js.keys())}")
        m = fundamentals.kennzahlen(js)
        for k, v in m.items():
            print(f"    {k}: {v if v is not None else 'FEHLT'}")
        score, details = fundamentals.punkte(m)
        print(f"  Punkte ohne Bewertungsvergleich: {score}")
        for z in details:
            print(f"    {z}")
    data.meta_speichern()


if __name__ == "__main__":
    main(sys.argv[1:] or ["AAPL.US", "SAP.XETRA"])
