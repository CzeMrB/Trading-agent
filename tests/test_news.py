"""python -m unittest discover tests"""
import datetime as dt
import unittest

from agent import news

JETZT = dt.datetime(2026, 12, 30, 10, tzinfo=dt.timezone.utc)
RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Nordex-Aktie gesucht &amp;amp; gefragt</title><link>https://a.example/1</link><pubDate>Tue, 29 Dec 2026 13:26:00 +0100</pubDate></item>
<item><title>GNW-News: Shufti</title><link>https://a.example/2</link><pubDate>Tue, 29 Dec 2026 13:35:00 +0100</pubDate></item>
<item><title>Alt</title><link>https://a.example/3</link><pubDate>Tue, 01 Dec 2026 13:35:00 +0100</pubDate></item>
<item><title>Boese</title><link>javascript:alert(1)</link><pubDate>Tue, 29 Dec 2026 13:35:00 +0100</pubDate></item>
</channel></rss>"""
RDF = b"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<item><title>Gaspreis</title><link>https://orf.at/1</link><dc:date>2026-12-29T14:50:56+01:00</dc:date></item></rdf:RDF>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Test</title><published>2026-12-04T10:00:00Z</published>
<link rel="replies" href="https://b.example/k"/><link rel="alternate" href="https://b.example/1"/></entry></feed>"""
FORM4 = """<XML><ownershipDocument><issuer><issuerCik>0000123</issuerCik><issuerName>X INC</issuerName><issuerTradingSymbol>X</issuerTradingSymbol></issuer>
<reportingOwner><reportingOwnerId><rptOwnerName>DOE J</rptOwnerName></reportingOwnerId><reportingOwnerRelationship><isDirector>1</isDirector></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-12-28</value></transactionDate><transactionCoding><transactionCode>%s</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>1000</value></transactionShares><transactionPricePerShare><value>120</value></transactionPricePerShare></transactionAmounts>
</nonDerivativeTransaction></nonDerivativeTable></ownershipDocument></XML>"""


def m(t, q, b=""):
    return {"t": t, "q": q, "u": "https://x.example/" + q, "z": "2026-12-29T10:00:00+00:00", "_b": b, "_r": ""}


class News(unittest.TestCase):
    def test_feeds(self):
        l = news.auswahl(news.lies(RSS, "finanzen.net"), "finanzen.net", 8, 2, JETZT)
        self.assertEqual([x["t"] for x in l], ["Nordex-Aktie gesucht & gefragt"])
        self.assertEqual(news.lies(RDF, "ORF")[0]["z"], "2026-12-29T13:50:56+00:00")
        self.assertEqual(news.lies(ATOM, "D")[0]["u"], "https://b.example/1")

    def test_nur_deutsch(self):
        l = [m("Break-In at Google: Hackers Steal Code", "Trending Topics", "The code of the models is in the hands of hackers."),
             m("Einbruch bei Google: Hacker stehlen Code", "Trending Topics", "Der Code der Modelle ist in den Händen von Hackern.")]
        self.assertEqual([x["t"][:8] for x in news.auswahl(l, "Trending Topics", 5, 5, JETZT)], ["Einbruch"])

    def test_doppelte(self):
        l = news.zusammen([m("Google says hackers stole Gemini model code (A B/Reuters)", "Techmeme"),
                           m("Hackers make off with Google's Gemini model code in Christmas attack", "The Stack"),
                           m("OpenAI plays it cool on open weights", "TechCrunch")])
        self.assertEqual(len(l), 2)
        self.assertFalse(news.gleich(m("Net Interest 2026 Year in Review", "A"), m("The 2026 Stratechery Year in Review", "B")))
        self.assertEqual(l[0]["auch"][0]["q"], "The Stack")

    def test_insider(self):
        k = news.kauf(FORM4 % "P", 1.2)
        self.assertEqual((k["eur"], k["stueck"], k["rolle"], k["d"], k["cik"]), (100000, 1000, "Verwaltungsrat", "2026-12-28", "123"))
        self.assertIsNone(news.kauf(FORM4 % "S", 1.2))


if __name__ == "__main__":
    unittest.main()
