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
    return pd.DataFrame({"close": kurse}, index=pd.to_datetime(tage))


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

    def test_gleicher_wert_unter_zwei_kuerzeln(self):
        with mock.patch.object(live.data, "_yahoo_paket", lambda ys, **kw: {y: y for y in ys}), \
                mock.patch.object(live.time, "sleep"):
            self.assertEqual(live.holen(["SAP.DE", "SAP.XETRA"]), {"SAP.DE": "SAP.DE", "SAP.XETRA": "SAP.DE"})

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
        self.assertFalse(any(live.markt(s) != "EU" for s in neu["EU"]["k"]))


if __name__ == "__main__":
    unittest.main()
