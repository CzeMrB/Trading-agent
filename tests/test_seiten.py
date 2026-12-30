import collections
import glob
import os
import re
import shutil
import subprocess
import tempfile
import unittest

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
SEITEN = sorted(os.path.basename(p) for p in glob.glob(os.path.join(DOCS, "*.html")))


def lies(name):
    with open(os.path.join(DOCS, name), encoding="utf-8") as f:
        return f.read()


def gemeinsam(seite):
    """Eingebundene eigene Dateien einer Seite: Name und Versionsnummer."""
    return re.findall(r'(?:src|href)="([\w-]+\.(?:js|css))(?:\?v=(\d+))?"', lies(seite))


def skript(seite):
    """Alles, was auf einer Seite zusammen läuft: gemeinsame Dateien und eigener Teil."""
    teile = [lies(name) for name, _ in gemeinsam(seite) if name.endswith(".js")]
    return "\n".join(teile + re.findall(r"<script>(.*?)</script>", lies(seite), re.S))


class Seiten(unittest.TestCase):
    def test_kein_funktionsname_doppelt(self):
        """Bei zwei gleichnamigen Funktionen gilt im Browser still die letzte, auch über Dateien hinweg."""
        for seite in SEITEN:
            namen = re.findall(r"^(?:async )?function (\w+)", skript(seite), re.M)
            doppelt = [n for n, k in collections.Counter(namen).items() if k > 1]
            self.assertEqual(doppelt, [], seite)

    @unittest.skipUnless(shutil.which("node"), "node fehlt")
    def test_skripte_sind_lesbar(self):
        """Findet Tippfehler und Variablen, die eine Seite und eine gemeinsame Datei beide anlegen."""
        with tempfile.TemporaryDirectory() as ordner:
            for seite in SEITEN:
                pfad = os.path.join(ordner, "seite.js")
                with open(pfad, "w", encoding="utf-8") as f:
                    f.write(skript(seite))
                lauf = subprocess.run(["node", "--check", pfad], capture_output=True, text=True)
                self.assertEqual(lauf.returncode, 0, f"{seite}: {lauf.stderr}")

    def test_gemeinsamer_kopf_und_stil(self):
        for seite in SEITEN:
            namen = [name for name, _ in gemeinsam(seite)]
            self.assertIn("stil.css", namen, seite)
            self.assertIn("kopf.js", namen, seite)

    def test_eine_version_je_datei(self):
        """Browser merken sich gemeinsame Dateien. Nach einer Änderung muss die Nummer auf allen Seiten steigen."""
        je = collections.defaultdict(set)
        for seite in SEITEN:
            for name, version in gemeinsam(seite):
                self.assertTrue(os.path.exists(os.path.join(DOCS, name)), f"{seite}: {name} fehlt")
                self.assertTrue(version, f"{seite}: {name} ohne ?v=")
                je[name].add(version)
        self.assertEqual({n: v for n, v in je.items() if len(v) > 1}, {})
