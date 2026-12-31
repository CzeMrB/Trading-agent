import json
import os
import tempfile
import unittest

try:
    import numpy as np
    import pandas as pd
    import yaml
    from agent import indicators, wende
except ImportError:                 # der News-Workflow testet ohne pandas
    raise unittest.SkipTest("pandas fehlt")

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = yaml.safe_load(open(os.path.join(WURZEL, "config.yaml"), encoding="utf-8"))
SPALTEN = ["open", "high", "low", "close", "volume"]


def kurse(saat, n=700):
    z = np.random.default_rng(saat)
    c = 60 * np.exp(np.cumsum(z.normal(0.0003, 0.018, n)))
    o = np.r_[c[0], c[:-1]] * (1 + z.normal(0, 0.004, n))
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * (1 + abs(z.normal(0, 0.007, n))),
                         "low": np.minimum(o, c) * (1 - abs(z.normal(0, 0.007, n))), "close": c,
                         "volume": z.lognormal(13, 0.4, n)}, index=pd.bdate_range("2024-03-01", periods=n))


def boden(danach=()):
    """Zwei Tiefs bei 90, Anstieg auf 110, Rückfall auf 90 mit Hammer, danach die angegebenen Schlusskurse."""
    weg = lambda a, b, n: list(np.linspace(a, b, n, endpoint=False))
    c = weg(100, 104, 280) + weg(104, 90.5, 20) + weg(90.5, 102, 20) + weg(102, 90.5, 20) + weg(90.5, 110, 30) + weg(110, 92, 20)
    d = pd.DataFrame({"open": c, "close": c}, dtype=float)
    d["open"] = d["close"].shift().fillna(100)
    d["high"], d["low"] = d[["open", "close"]].max(axis=1) + 0.4, d[["open", "close"]].min(axis=1) - 0.4
    d.loc[len(d)] = [91.5, 91.9, 92.0, 90.0]                 # Hammer: lange Lunte bis zur Unterstützung
    for x in danach:
        v = d["close"].iloc[-1]
        d.loc[len(d)] = [v, x, max(v, x) + 0.2, min(v, x) - 0.2]
    d["volume"], d.index = 1e6, pd.bdate_range("2024-03-01", periods=len(d))
    return indicators.berechnen(d[SPALTEN])


class Wende(unittest.TestCase):
    def liste(self, d, staerker=0):
        """Eine Aktie unter zehn, staerker: so viele andere liefen besser."""
        andere = {f"S{i}": ({"name": "x"}, indicators.berechnen(self.gerade(d, 0.5 if i < staerker else -0.5))) for i in range(9)}
        markt = pd.Series(100.0, index=d.index)
        return [k for k in wende.kandidaten({"A": ({"name": "A"}, d), **andere}, markt, CFG) if k["symbol"] == "A"]

    @staticmethod
    def gerade(d, steigung):
        c = 100 * np.exp(np.linspace(0, steigung, len(d)))
        return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1e6}, index=d.index)

    def test_hammer_an_der_unterstuetzung(self):
        k, = self.liste(boden())
        self.assertEqual((k["form"], k["bestaetigt"]), ("Hammer", False))
        self.assertAlmostEqual(k["stuetze"], 90.1, delta=0.3)
        self.assertLess(k["stop"], min(k["stuetze"], 90.0))
        self.assertGreater(k["stop"], 87)

    def test_bestaetigung_und_abgang(self):
        self.assertTrue(self.liste(boden([92.5, 95.6]))[0]["bestaetigt"])
        self.assertEqual(self.liste(boden([91, 87, 88])), [])          # Schluss unter der Unterstützung
        self.assertEqual(self.liste(boden([95, 99, 104])), [])           # zu weit gelaufen
        self.assertEqual(self.liste(boden([92, 92.1] * 6)), [])          # Signal zu alt

    def test_widerstand(self):
        d = boden()
        k, = self.liste(d)
        self.assertGreater(k["widerstand"], k["kurs"] if "kurs" in k else float(d["close"].iloc[-1]))
        self.assertAlmostEqual(k["widerstand"], 102.4, delta=0.5)        # das nächste Hoch darüber, nicht das höchste

    def test_relative_staerke(self):
        self.assertEqual(self.liste(boden(), staerker=5), [])

    def test_kein_blick_in_die_zukunft(self):
        """Mit gekürzter Reihe dieselben Signale, und mit Startpunkt nur die späteren."""
        anzahl = 0
        for saat in range(8):
            d = kurse(saat)
            alle = wende.finden(indicators.berechnen(d))
            kurz = wende.finden(indicators.berechnen(d.iloc[:500]))
            spaet = wende.finden(indicators.berechnen(d), 600)
            for s in alle:
                anzahl += len(alle[s])
                self.assertEqual(kurz[s], {i: x for i, x in alle[s].items() if i < 500})
                self.assertEqual(spaet[s], {i: x for i, x in alle[s].items() if i >= 600})
        self.assertGreater(anzahl, 10)

    def test_andere_region_bleibt(self):
        alt = os.getcwd()
        with tempfile.TemporaryDirectory() as ordner:
            os.chdir(ordner)
            os.makedirs("docs")
            try:
                k, = self.liste(boden())
                wende.schreiben({"DE": ("2026-12-30", [k])})
                wende.schreiben({"US": ("2026-12-30", [])})
                with open(wende.PFAD) as f:
                    r = json.load(f)["regionen"]
            finally:
                os.chdir(alt)
        self.assertEqual((r["DE"]["liste"][0]["symbol"], r["US"]["liste"]), ("A", []))


if __name__ == "__main__":
    unittest.main()
