import datetime as dt
import json
import os
import tempfile
import unittest
from unittest import mock

try:
    import pandas as pd
    from agent import live
except ImportError:                 # der News-Workflow testet ohne pandas
    raise unittest.SkipTest("pandas fehlt")

UTC = dt.timezone.utc


def kerzen(tage, kurse):
    return pd.DataFrame({s: kurse for s in ("open", "high", "low", "close")}, index=pd.to_datetime(tage))


class Live(unittest.TestCase):
    def test_fenster(self):
        t = lambda *a: set(live.offen(dt.datetime(*a, tzinfo=UTC)))
        self.assertEqual(t(2026, 12, 30, 7, 50), set())
        self.assertEqual(t(2026, 12, 30, 10, 0), {"EU"})
        self.assertEqual(t(2026, 12, 30, 15, 0), {"EU", "US"})
        self.assertEqual(t(2026, 12, 30, 21, 18), {"US"})
        self.assertEqual(t(2026, 7, 1, 7, 20), {"EU"})          # Sommerzeit
        self.assertEqual(t(2027, 1, 2, 12, 0), set())           # Samstag

    def test_eintrag(self):
        tag = dt.date(2026, 12, 30)
        df = kerzen(["2026-12-29", "2026-12-30"], [100.0, 110.0])
        self.assertEqual(live.eintrag(df, tag), [110.0, 0.1])
        self.assertEqual(live.eintrag(df, tag, 1.1), [100.0, 0.1])
        self.assertIsNone(live.eintrag(df, dt.date(2026, 12, 31)))   # Feiertag: kein neuer Kurs

    def test_vix_darf_stark_springen(self):
        self.assertEqual(live.vix(kerzen(["2026-12-29", "2026-12-30"], [16.0, 40.0])), [40.0, 1.5, "2026-12-30"])
        self.assertIsNone(live.vix(kerzen(["2026-12-29", "2026-12-30"], [16.0, 0.0])))
        self.assertIsNone(live.vix(None))

    def test_gleicher_wert_unter_zwei_kuerzeln(self):
        with mock.patch.object(live.data, "_yahoo_paket", lambda ys, **kw: {y: y for y in ys}), \
                mock.patch.object(live.time, "sleep"):
            self.assertEqual(live.holen(["SAP.DE", "SAP.XETRA"]), {"SAP.DE": "SAP.DE", "SAP.XETRA": "SAP.DE"})

    def test_welt_in_euro_und_mit_schutz(self):
        voll = lambda k: kerzen(["2026-12-29", "2026-12-30"], k)
        kurse = {"^GDAXI": voll([26000.0, 26260.0]), "KC=F": voll([300.0, 330.0]), "SI=F": voll([1.0, 1.0])}
        w = live.welt(kurse, voll([1.2, 1.1]), {"^GDAXI": 26000, "KC=F": 2.5, "SI=F": 60})
        self.assertEqual(w, {"^GDAXI": [26260.0, 0.01, "2026-12-30"], "KC=F": [3.0, 0.2, "2026-12-30"]})

    def test_fehlende_werte_einzeln_nachholen(self):
        df = kerzen(["2026-12-29", "2026-12-30"], [1.0, 2.0])
        yf = mock.Mock()
        yf.Ticker.return_value.history.return_value = df
        kurse = {"CL=F": df}
        with mock.patch.dict("sys.modules", yfinance=yf):
            live.nachholen(["CL=F", "SI=F"], kurse)
        yf.Ticker.assert_called_once_with("SI=F")
        self.assertEqual(kurse["SI=F"]["close"].iloc[-1], 2.0)

    def test_heatmap_woche_monat_und_jahr(self):
        df = kerzen(pd.bdate_range("2026-11-02", periods=30), [100.0] * 8 + [80.0] * 16 + [90.0] + [100.0] * 4 + [110.0])
        df["volume"] = 1e6
        with mock.patch.object(live.start, "reihe", lambda s: df):
            e = live.start.karte_eintrag("SAP.XETRA", "SAP", "Technik")
            self.assertEqual([e[k] for k in ("t", "w", "w1", "m", "m1")], [0.1, 0.2222, 0.1, 0.375, 0.375])
            self.assertNotIn("j", e)
            df = kerzen(pd.bdate_range("2025-11-03", periods=253), [50.0, 80.0] + [100.0] * 251)
            df["volume"] = 1e6
            e = live.start.karte_eintrag("SAP.XETRA", "SAP", "Technik")
            self.assertEqual([e[k] for k in ("j", "j1")], [1.0, 0.25])
            df = df.iloc[-4:]
            self.assertNotIn("w", live.start.karte_eintrag("SAP.XETRA", "SAP", "Technik"))

    def test_nachholen_mit_laengerem_zeitraum(self):
        voll = kerzen(pd.bdate_range("2026-12-28", periods=3), [1.0, 2.0, 3.0])
        kurse, rufe = {"GC=F": voll, "HG=F": voll.iloc[-1:]}, []

        def abruf(s, zeitraum):
            rufe.append((s, zeitraum))
            return voll if zeitraum == "5y" or s == "HG=F" else None
        live.nachholen(["GC=F", "HG=F", "SI=F"], kurse, abruf)
        self.assertEqual(rufe, [("HG=F", "1mo"), ("SI=F", "1mo"), ("SI=F", "5y")])
        self.assertEqual([len(kurse[s]) for s in ("GC=F", "HG=F", "SI=F")], [3, 3, 3])

    def test_us_stand_bleibt_wenn_nur_europa_offen(self):
        alt = {"US": {"zeit": "x", "tag": "2026-12-29", "k": {"AAPL.US": [1, 0]}}}
        with tempfile.TemporaryDirectory() as d:
            pfad = os.path.join(d, "live.json")
            json.dump(alt, open(pfad, "w"))
            holen = lambda s: {x: kerzen(["2026-12-29", "2026-12-30"], [100.0, 101.0]) for x in s}
            with mock.patch.object(live, "holen", holen):
                live.lauf(pfad, dt.datetime(2026, 12, 30, 10, 0, tzinfo=UTC))
            neu = json.load(open(pfad))
        self.assertEqual(neu["US"], alt["US"])
        self.assertEqual(neu["EU"]["k"]["ALV.XETRA"], [101.0, 0.01])
        self.assertEqual(neu["WELT"]["k"]["^VIX"], [101.0, 0.01, "2026-12-30"])
        self.assertFalse(any(live.markt(s) != "EU" for s in neu["EU"]["k"]))


if __name__ == "__main__":
    unittest.main()
