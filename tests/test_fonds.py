import io
import unittest
import zipfile

from agent import fonds


class Namen(unittest.TestCase):
    APP = {fonds.norm(n): n for n in ("Applied Materials", "Amazon", "SpaceX", "Intercontinental Exchange", "Lilly (Eli)", "Southern Company")}

    def test_name_wie_in_der_app(self):
        for sec, app in (("APPLIED MATLS INC", "Applied Materials"), ("AMAZON COM INC", "Amazon"), ("Space Exploration Techn Corp", "SpaceX"),
                         ("INTERCONTINENTAL EXCHANGE IN", "Intercontinental Exchange"), ("ELI LILLY & CO", "Lilly (Eli)")):
            self.assertEqual(fonds.klarname(sec, self.APP), app)

    def test_unbekannter_name_wird_lesbar(self):
        for sec, klar in (("SOUTHERN COPPER CORP", "Southern Copper"), ("TTM TECHNOLOGIES INC", "TTM Technologies"), ("ISHARES TR", "iShares Trust"),
                          ("SPOTIFY TECHNOLOGY S A", "Spotify Technology"), ("STATE STR SPDR S&P 500 ETF T", "State Street SPDR S&P 500 ETF"),
                          ("X-ENERGY INC", "X-Energy")):
            self.assertEqual(fonds.klarname(sec, self.APP), klar)

    def test_zusatz_nur_wenn_noetig(self):
        a, c = ("ALPHABET INC", 1, 1, "CAP STK CL A"), ("ALPHABET INC", 1, 1, "CAP STK CL C")
        beide = {("1", "", "SH"): a, ("2", "", "SH"): c}
        self.assertEqual(fonds.bezeichnung(a, beide, namen={}), "Alphabet (Class A)")
        self.assertEqual(fonds.bezeichnung(a, {("1", "", "SH"): a}, namen={}), "Alphabet")
        self.assertEqual(fonds.bezeichnung(("RIOT PLATFORMS INC", 1, 1, "NOTE 0.750% 1/1"), {}, namen={}), "Riot Platforms (Anleihe)")

    def test_etf_heisst_nach_seinem_inhalt(self):
        for huelle, gattung, klar in (("ISHARES TR", "RUSSELL 2000 ETF", "iShares Russell 2000 ETF"), ("ISHARES TR", "ISHARES SEMICDTR", "iShares Semiconductor"),
                                      ("ISHARES INC", "MSCI STH KOR ETF", "iShares MSCI South Korea ETF"), ("VANECK ETF TRUST", "SEMICONDUCTR ETF", "VanEck Semiconductor ETF"),
                                      ("GLOBAL X FDS", "GB MSCI AR ETF", "Global X MSCI Argentina ETF"),
                                      ("INVESCO EXCHANGE TRADED FD T", "S&P500 EQL WGT", "Invesco S&P 500 Equal Weight"),
                                      ("STATE STR SPDR S&P 500 ETF T", "TR UNIT", "State Street SPDR S&P 500 ETF")):
            self.assertEqual(fonds.bezeichnung((huelle, 1, 1, gattung), {}, namen={}), klar)


class Euro(unittest.TestCase):
    def test_kurs_am_quartalsende(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("eurofxref-hist.csv", "Date,USD,JPY,\n2026-10-01,1.30,180,\n2026-09-30,1.25,180,\n2026-09-29,1.20,180,\n2026-04-03,N/A,180,\n2026-04-02,1.10,180,\n")
        self.assertEqual(fonds.eurusd(b.getvalue(), "2026-09-30"), 1.25)
        self.assertEqual(fonds.eurusd(b.getvalue(), "2026-04-04"), 1.10)     # Wochenende und Feiertag davor

    def test_betraege(self):
        f = fonds.in_euro({"wert": 2500.0, "ohne_eigene": 500.0, "top": [{"wert": 1250.0, "anteil": .5}]}, 1.25)
        self.assertEqual((f["wert"], f["ohne_eigene"], f["top"][0]), (2000, 400, {"wert": 1000, "anteil": .5}))


if __name__ == "__main__":
    unittest.main()
