import datetime as dt
import json
import os
import tempfile
import unittest
from unittest import mock

from agent import stimmung


def zeit(text):
    return dt.datetime.fromisoformat(text + "+00:00")


class Stimmung(unittest.TestCase):
    def test_durchschnitt_und_vorwoche(self):
        tage = [["2026-12-21", {"DE": 71, "US": 82}], ["2026-12-23", {"DE": 68, "US": 90}], ["2026-12-29", {"DE": 80, "US": 91}]]
        s = stimmung.fortschreiben(tage, {"DE": 79, "US": 91}, zeit("2026-12-30 18:12"))
        self.assertEqual((s["wert"], s["woche"]), (85, 79))
        self.assertEqual(s["tage"][-1], ["2026-12-30", {"DE": 79, "US": 91}])

    def test_lauf_nach_mitternacht_zaehlt_zum_vortag(self):
        erst = stimmung.fortschreiben([], {"DE": 79, "US": 91}, zeit("2026-12-30 18:12"))
        dann = stimmung.fortschreiben(erst["tage"], {"DE": 79, "US": 68}, zeit("2026-12-31 00:20"))
        self.assertEqual(dann["tage"], [["2026-12-30", {"DE": 79, "US": 68}]])
        self.assertEqual((dann["wert"], dann["woche"]), (74, None))

    def test_verlauf_bleibt_kurz(self):
        tage = [[(dt.date(2025, 1, 1) + dt.timedelta(days=i)).isoformat(), {"DE": 50}] for i in range(400)]
        self.assertEqual(len(stimmung.fortschreiben(tage, {"DE": 50}, zeit("2026-12-30 18:12"))["tage"]), stimmung.TAGE)

    def test_vix_ueberlebt_den_naechsten_scan(self):
        lage = [{"region": "DE", "regime": {"score": 79}}, {"region": "EURO", "regime": {"score": 10}, "nur_watchlist": True}]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(stimmung, "PFAD", os.path.join(d, "stimmung.json")):
            stimmung.vix(15.4, "2026-12-30")                    # ohne Datei passiert nichts
            self.assertFalse(os.path.exists(stimmung.PFAD))
            stimmung.schreiben(lage)
            stimmung.vix(15.432, dt.date(2026, 12, 30))
            stimmung.schreiben(lage)
            s = json.load(open(stimmung.PFAD))
        self.assertEqual((s["vix"], s["wert"], s["teile"]), ([15.43, "2026-12-30"], 79, {"DE": 79}))


if __name__ == "__main__":
    unittest.main()
