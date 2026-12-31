import csv
import os
import tempfile
import unittest

from agent import branchen


class Branchen(unittest.TestCase):
    def test_jede_yahoo_branche_steht_nur_einmal(self):
        alle = [b for liste in branchen.GRUPPEN.values() for b in liste.split("|")]
        self.assertEqual(len(alle), len(set(alle)))
        self.assertTrue(set(branchen.SONDER.values()) | set(branchen.SEKTOR.values()) <= set(branchen.GRUPPEN))

    def test_gruppe(self):
        b = branchen.laden()
        for sym, soll in {"BMW.XETRA": "Auto", "BMW.DE": "Auto", "PG.US": "Nahrung & Haushalt", "TSLA.US": "Auto",
                          "AMZN.US": "Handel", "NVDA.US": "Halbleiter", "TLX.XETRA": "Versicherungen",
                          "ENR.XETRA": "Energie & Versorger", "V.US": "Banken & Finanzen", "7203.T": "Auto"}.items():
            self.assertEqual(branchen.gruppe(sym, b), soll, sym)
        self.assertEqual(branchen.gruppe("NEU.US", b, "Consumer Defensive"), "Nahrung & Haushalt")
        self.assertEqual(branchen.gruppe("NEU.US", b), "Sonstige")

    def test_nur_neue_werden_geholt(self):
        rufe = []

        def abruf(y):
            rufe.append(y)
            if y == "KAPUTT":
                raise ValueError
            return {"SAP.DE": "Software - Application"}.get(y, "")
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "b.csv")
            for _ in range(2):
                b = branchen.ergaenzen(["SAP.XETRA", "SAP.DE", "KAPUTT.US", "LEER.US"], p, abruf, 0)
            self.assertEqual(rufe, ["SAP.DE", "KAPUTT", "LEER", "KAPUTT", "LEER"])
            self.assertEqual(b, {"SAP.DE": "Software - Application"})
            self.assertEqual(len(list(csv.DictReader(open(p, encoding="utf-8")))), 1)


if __name__ == "__main__":
    unittest.main()
