import collections
import glob
import os
import re
import unittest

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")


class Seiten(unittest.TestCase):
    def test_kein_funktionsname_doppelt(self):
        """Bei zwei gleichnamigen Funktionen gilt im Browser still die letzte."""
        for pfad in glob.glob(os.path.join(DOCS, "*.html")):
            namen = re.findall(r"^(?:async )?function (\w+)", open(pfad, encoding="utf-8").read(), re.M)
            doppelt = [n for n, k in collections.Counter(namen).items() if k > 1]
            self.assertEqual(doppelt, [], os.path.basename(pfad))
