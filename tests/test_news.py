"""python -m unittest discover tests"""
import datetime as dt
import unittest
from unittest import mock

from agent import aktien, news, themen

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
        l = news.auswahl(news.lies(RSS, "X"), "X", 8, 2, JETZT)
        self.assertEqual([x["t"] for x in l], ["GNW-News: Shufti", "Nordex-Aktie gesucht & gefragt"])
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

    def test_themen(self):
        t = m("Filing: SK Hynix plans to buy machines (M A/Bloomberg)", "Techmeme")
        t["_l"] = "https://www.bloomberg.com/1"
        p = themen.pool({"Techmeme": [t], "ORF": [m("Huawei warnt vor Chip-Engpässen", "ORF")]}, JETZT)
        self.assertEqual((p[0]["t"], p[0]["u"], p[0]["q"]), ("Filing: SK Hynix plans to buy machines", "https://www.bloomberg.com/1", "bloomberg.com"))

    def test_ki_antwort(self):
        p = [{"t": f"T{i}", "u": f"https://s{i}.example/", "q": f"s{i}.example", "z": "", "_b": "", "_top": False} for i in range(7)]
        a = [{"titel": "Eins", "nummern": [0, 1, 99]}, {"titel": "Doppelt", "nummern": [1]}, {"titel": "Siehe http://x", "nummern": [2]}] \
            + [{"titel": f"N{i}", "nummern": [i]} for i in range(3, 7)]
        l = themen.pruefe(a, p)
        self.assertEqual([x["t"] for x in l], ["Eins", "N3", "N4", "N5", "N6"])
        self.assertEqual((l[0]["u"], l[0]["auch"]), ("https://s0.example/", [{"q": "s1.example", "u": "https://s1.example/"}]))
        self.assertEqual([x["t"] for x in themen.pruefe(a, p, {3, 4})], ["N3", "N4"])
        p[2]["q"] = p[1]["q"]                       # dieselbe Seite steht nur einmal unter "auch bei"
        a[0]["nummern"] = [0, 1, 2]
        self.assertEqual([x["u"] for x in themen.pruefe(a, p)[0]["auch"]], ["https://s1.example/"])

    def test_rubriken(self):
        k = [{**m(f"T{i}", "ORF" if i < 6 else "TechCrunch"), "u": f"https://x.example/{i}", "_rubrik": "wirtschaft" if i < 6 else "tech"} for i in range(12)]
        antwort = {r: [] for r in themen.RUBRIKEN} | {"global": [{"titel": "G", "nummern": [7]}], "wirtschaft": [{"titel": "falsch", "nummern": [8]}],
                                                       "tech": [{"titel": f"Ü{i}", "nummern": [i]} for i in range(12)]}
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "x"}), mock.patch.object(themen, "frage", return_value=antwort):
            self.assertEqual(themen.rubriken(k), {})   # zu wenige Meldungen: lieber ungeprüft zeigen
            antwort["wirtschaft"] = [{"titel": f"W{i}", "nummern": [i]} for i in range(6)]
            g = themen.rubriken(k)
        self.assertEqual((len(g["tech"]), len(g["wirtschaft"]), g["global"][0]["t"], g["labore"]), (6, 6, "G", []))
        self.assertFalse(any(x[0] == "_" for x in g["tech"][0]))

    def test_shownotes(self):
        x = b"""<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>Folge #1</title><pubDate>Tue, 29 Dec 2026 23:05:00 GMT</pubDate>
<content:encoded><![CDATA[<p>Hallo</p><p>Chip-Gesetz tritt in Kraft - <a href="https://ctvnews.ca/1">ctvnews.ca</a></p>]]></content:encoded></item></channel></rss>"""
        self.assertEqual(themen.folge(x, JETZT)["punkte"], ["Chip-Gesetz tritt in Kraft - ctvnews.ca"])
        self.assertIsNone(themen.folge(x, JETZT + dt.timedelta(days=9)))

    def test_aktien_zuordnung(self):
        l = aktien.firmen()
        wer, voll = aktien.finder(l), aktien.emittent(l)
        self.assertEqual([f["n"] for f in wer("Google and Siemens Energy sign deal, Apple watches")], ["Alphabet", "Siemens Energy", "Apple"])
        self.assertEqual(voll("Siemens Energy AG, München")["n"], "Siemens Energy")
        self.assertIn("MRK.XETRA", voll("Merck KGaA, Darmstadt")["s"])
        self.assertIsNone(voll("Sixtus Werke AG"))
        self.assertEqual(sorted(voll("SAP SE, Walldorf")["s"]), ["SAP.DE", "SAP.XETRA"])

    def test_achtk(self):
        t, b = aktien.achtk("ITEM INFORMATION:\t\tResults of Operations\nITEM INFORMATION: Financial Statements and Exhibits\n<DOCUMENT>\n<TYPE>8-K\n<TEXT><p>Cover"
                            "</p><b>Item 2.02</b> Results &amp; more</TEXT></DOCUMENT><DOCUMENT>\n<TYPE>EX-99.1\n<TEXT><p>Sales up 8%</p></TEXT></DOCUMENT>")
        self.assertEqual((t, b), ("Results of Operations", "Item 2.02 Results & more … Sales up 8%"))

    def test_eqs(self):
        x = """<rss xmlns:atom="http://www.w3.org/2005/Atom"><channel><atom:link rel="next" href="https://ir-api.eqs.com/x?page=2"/><item><title>Sixt hebt Prognose an</title>
<guid>1</guid><link>https://www.eqs-news.com/news/corporate-news/a/1_</link><pubDate>Tue, 29 Dec 2026 16:50:03 +0100</pubDate>
<content><![CDATA[<table><tr><td>Sprache:</td><td>Deutsch</td></tr><tr><td>Unternehmen:</td><td>Sixt SE</td></tr></table>]]></content></item></channel></rss>"""
        l, weiter = aktien.eqs_seite(x.encode())
        self.assertEqual((l[0]["_firma"], l[0]["_de"], weiter), ("Sixt SE", True, "https://ir-api.eqs.com/x?page=2"))

    def test_aktien_antwort(self):
        p = [({"n": "Sixt", "land": "EU", "s": ["SIX2.XETRA"]}, [m("a", "EQS"), m("b", "ORF")], "")]
        l = aktien.pruefe([{"firma": 0, "text": "Gut.", "meldungen": [{"nummer": 1, "titel": "B"}, {"nummer": 7, "titel": "X"}]},
                           {"firma": 3, "text": "Fremd.", "meldungen": [{"nummer": 0, "titel": "A"}]}], p)
        self.assertEqual([(f["n"], t, [x["t"] for x in ml]) for f, t, ml in l], [("Sixt", "Gut.", ["B"])])
        self.assertNotIn("_b", l[0][2][0])
        self.assertEqual(aktien.nur_euro("Oracle leiht rund 16 Milliarden bei Broadcom. Die Schulden steigen.", "Kredit"), "Kredit. Die Schulden steigen.")
        self.assertEqual(aktien.nur_euro("Der Kauf kostet 3 Mrd. Euro und 5 Millionen Aktien.", "X"), "Der Kauf kostet 3 Mrd. Euro und 5 Millionen Aktien.")
        self.assertEqual(aktien.nur_euro("Kosten: 3 Mrd. Dollar.", "Kauf"), "Kauf.")

    def test_sec_laufend(self):
        x = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>8-K - X INC (0000123) (Filer)</title><updated>2026-12-29T17:28:42-05:00</updated>
<link rel="alternate" href="https://www.sec.gov/Archives/edgar/data/123/000000012326000001/0000000123-26-000001-index.htm"/></entry></feed>"""
        self.assertEqual(aktien.aktuelle(x)[0][:2], ("123", "edgar/data/123/0000000123-26-000001.txt"))


if __name__ == "__main__":
    unittest.main()
