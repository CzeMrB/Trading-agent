import unittest

import pandas as pd
import yaml

from agent import markt, scan, universe, web


class Euro(unittest.TestCase):
    def test_kuerzel(self):
        k = universe._euro_kuerzel
        self.assertEqual(k("Euronext Brussels: ABI", "BR"), "ABI.BR")
        self.assertEqual(k("MT.AS", "PA"), "MT.AS")
        self.assertEqual(k("ACS.MC[2]", "MC"), "ACS.MC")
        self.assertEqual(k("BRK B", "PA"), "BRK-B.PA")
        self.assertIsNone(k("n/a?", "PA"))

    def test_tabelle_nimmt_die_passende_groesse(self):
        ehemalige = pd.DataFrame({"Company": [f"Alt {i}" for i in range(25)], "Ticker": [f"ALT{i}" for i in range(25)]})
        aktuell = pd.DataFrame({"Company": [f"Neu {i}" for i in range(20)], "Ticker symbol": [f"NEU{i}" for i in range(20)]})
        t = universe._euro_tabelle([ehemalige, aktuell], "BR", 20)
        self.assertEqual((len(t), t[0]["symbol"]), (20, "NEU0.BR"))
        self.assertEqual(universe._euro_tabelle([ehemalige], "HE", 60), [])

    def test_depots_handeln_nur_de_und_us(self):
        cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
        self.assertEqual(markt.handelsregionen(cfg), ["DE", "US"])
        self.assertIn("EURO", cfg["regions"])

    def test_neue_region_laedt_listen(self):
        cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
        import datetime as dt
        st = {"universe_aktualisiert": dt.date.today().isoformat()}
        self.assertTrue(universe.faellig(st, cfg, [{"region": "DE"}, {"region": "US"}]))
        self.assertFalse(universe.faellig(st, cfg, [{"region": r} for r in cfg["regions"]]))


class NurWatchlist(unittest.TestCase):
    """Derselbe Ausbruch: in DE ein Alert, in EURO nur ein Platz auf der Watchlist."""

    def lauf(self, region):
        from unittest import mock
        cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
        cfg["fundamentals"]["enabled"] = False
        n = 400
        idx = pd.bdate_range("2025-06-01", periods=n)
        def reihe(steigung):
            c = pd.Series([50 + steigung * i for i in range(n)], index=idx)
            return pd.DataFrame({"open": c, "high": c, "low": c - 1, "close": c, "volume": 1e6})
        from agent import indicators as ind
        frames = {f"A{i}.X": ({"symbol": f"A{i}.X", "name": f"A{i}", "sector": "Technology", "region": region}, ind.berechnen(reihe(.02 + i * .02))) for i in range(5)}
        with mock.patch.object(scan.markt, "laden", return_value=(ind.berechnen(reihe(.03)), {}, frames, {})), \
             mock.patch.object(scan.macro, "bausteine", return_value={}), \
             mock.patch.object(scan.signals, "aktuell", return_value=(["Trendfortsetzung"], ["Ausbruch"], [("Trendfortsetzung", "Ausbruch")])):
            return scan.region_scan(cfg, region, [], {}, lambda f: [])

    def test_alert_nur_in_handelsregionen(self):
        de, euro = self.lauf("DE"), self.lauf("EURO")
        self.assertTrue(de["alerts"])
        self.assertEqual(euro["alerts"], [])
        self.assertEqual([k["symbol"] for k in euro["watch"]], [k["symbol"] for k in de["watch"]])


if __name__ == "__main__":
    unittest.main()
