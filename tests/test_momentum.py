import json
import os
import tempfile
import unittest
from unittest import mock

try:
    import numpy as np
    import pandas as pd
    import yaml
    from agent import indicators, momentum, momentum_test
except ImportError:                 # der News-Workflow testet ohne pandas
    raise unittest.SkipTest("pandas fehlt")

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = yaml.safe_load(open(os.path.join(WURZEL, "config.yaml"), encoding="utf-8"))
MC = CFG["momentum"]
SEKTOREN = ["Technology", "Healthcare", "Energy", "Utilities", "Industrials"]


def kurse(saat, trend, streuung, n=620):
    z = np.random.default_rng(saat)
    c = 60 * np.exp(np.cumsum(z.normal(trend, streuung, n)))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.004, "low": np.minimum(o, c) * 0.996, "close": c,
                         "volume": 1e7}, index=pd.bdate_range("2025-01-01", periods=n))


class Regeln(unittest.TestCase):
    def test_branchen(self):
        for text, soll in {"Mechanical engineering": "Industrials", "Software": "Technology", "IT": "Technology", "Holding": "",
                           "Consumer Cyclical": "Consumer Cyclical", "Real estate": "Real Estate", "": "", None: "",
                           "Communication Services": "Communication Services", "Energy technology": "Industrials"}.items():
            self.assertEqual(momentum.branche(text), soll, text)

    def test_auswahl_haelt_branchengrenze(self):
        rang = [f"T{i}" for i in range(30)] + [f"E{i}" for i in range(30)]
        ziel = momentum.auswahl(rang, lambda s: s[0], MC)
        self.assertEqual(ziel, [f"T{i}" for i in range(5)] + [f"E{i}" for i in range(5)])
        self.assertEqual(momentum.auswahl(rang, lambda s: s[0], MC, lambda s: s != "T0")[0], "T1")

    def test_betraege(self):
        ziel = [f"{b}{i}" for b in "ABCD" for i in range(5)]
        vola = {s: 0.01 if s[1] == "0" else 0.03 for s in ziel}
        e = momentum.betraege(ziel, {}, vola, 5000, lambda s: s[0], MC)
        self.assertAlmostEqual(e["A0"], 500)                              # Deckel je Aktie
        self.assertLess(e["A1"], 250)
        self.assertLessEqual(sum(e.values()), 5000 + 1e-6)
        # A ist durch Kursgewinne schon über einem Viertel: kein Nachkauf, aber auch kein Verkauf
        e = momentum.betraege(ziel, {"A0": 1500}, vola, 3500, lambda s: s[0], MC)
        self.assertFalse([s for s in e if s[0] == "A"])

    def test_qualitaet(self):
        m = lambda paar=None, w=None, j=None, v=None: {"eps_paar": paar, "eps_wachstum": w, "trend_jetzt": j, "trend_vor": v}
        self.assertTrue(momentum.qualitaet(m((2, 1), None, 5, 4)))
        self.assertFalse(momentum.qualitaet(m((2, 1), None, 4, 5)))
        self.assertFalse(momentum.qualitaet(m((-1, -2), None, 5, 4)))    # kleinerer Verlust ist kein Gewinnwachstum
        self.assertTrue(momentum.qualitaet(m(w=0.2)))
        self.assertIsNone(momentum.qualitaet(m()))
        self.assertIsNone(momentum.qualitaet(None))
        p = momentum.Pruefer(True, {"X"}, 7)
        p.ergebnis = {"X": None, "Y": None, "Z": True}
        self.assertEqual((p("X"), p("Y"), p("Z"), p.ausfall()), (True, False, True, True))


class Lauf(unittest.TestCase):
    """Tag für Tag gebucht muss dasselbe herauskommen wie im Test über die ganze Zeit."""

    def test_lauf_wie_test(self):
        roh = {f"S{i}": kurse(i, 0.0012 - 0.00003 * i, 0.012 + 0.0008 * (i % 9)) for i in range(40)}
        etf = kurse(99, 0.001, 0.002)
        uni = [{"symbol": s, "name": s, "region": "US", "sector": SEKTOREN[i % 5]} for i, s in enumerate(roh)]
        tage = etf.index
        start = tage[400]
        cfg = {**CFG, "momentum": {**MC, "start": str(start.date()), "qualitaet": True, "stop_atr": 5}}
        gut = {"eps_paar": (2, 1), "eps_wachstum": None, "trend_jetzt": 2, "trend_vor": 1}
        meldungen = []
        alt = os.getcwd()
        with tempfile.TemporaryDirectory() as ordner:
            os.chdir(ordner)
            try:
                os.makedirs("data"), os.makedirs("docs")
                yaml.safe_dump(cfg, open("config.yaml", "w"))
                for bis in range(400, 510):
                    def laden(c, region, u):
                        schnitt = lambda d: indicators.berechnen(d.iloc[:bis + 1])
                        return schnitt(etf), {}, {x["symbol"]: (x, voll[x["symbol"]].iloc[:bis + 1]) for x in uni}, {}
                    voll = getattr(self, "voll", None) or {s: indicators.berechnen(d) for s, d in roh.items()}
                    self.voll = voll
                    with mock.patch.object(momentum.markt, "laden", laden), \
                            mock.patch.object(momentum.markt, "handelsregionen", lambda c: ["US"]), \
                            mock.patch.object(momentum.universe, "laden", lambda: uni), \
                            mock.patch.object(momentum.fundamentals, "laden", lambda s, r: {"x": 1}), \
                            mock.patch.object(momentum.fundamentals, "kennzahlen", lambda js: gut), \
                            mock.patch.object(momentum.alert, "senden", meldungen.append), \
                            mock.patch("builtins.print"):
                        momentum.lauf()
                seite = json.load(open("docs/momentum_depot.json"))
                stand = json.load(open("data/momentum.json"))
            finally:
                os.chdir(alt)

        k = {x: pd.DataFrame({s: d[x] for s, d in self.voll.items()}).iloc[:510] for x in ("open", "high", "low", "close", "atr")}
        k["atr_voll"] = k["atr"]
        c = k["close"]
        punkte = c.shift(21) / c.shift(252) - 1
        monat = pd.Series(c.index, index=c.index).groupby([c.index.year, c.index.month]).max()
        stichtage = {t for t in monat.iloc[:-1] if t >= start}
        rang = {t: list(punkte.loc[t].sort_values(ascending=False).index) for t in stichtage}
        wert, orders, klumpen, _, am_stop = momentum_test.simulieren_regeln(
            k, rang, stichtage, c.pct_change().rolling(MC["vola_tage"]).std(),
            {u["symbol"]: u["sector"] for u in uni}, cfg["momentum"], 5, 5000, 1.0, 0.0005)
        self.assertGreater(am_stop, 3)
        self.assertEqual(seite["orders"], orders)
        self.assertAlmostEqual(seite["wert"], wert.iloc[-1], places=4)
        for z in seite["verlauf"]:
            self.assertAlmostEqual(z["wert"], wert[z["d"]], delta=0.01)
        self.assertEqual(len([p for p in stand["protokoll"] if p.get("grund") == "Stop"]),
                         len([m for m in meldungen if "Am Stop" in m]))
        self.assertTrue(all(p["stop"] < p["kurs"] and p["branche"] for p in seite["positionen"]))
        self.assertGreaterEqual(stand["kasse"], 0)


if __name__ == "__main__":
    unittest.main()
