import datetime as dt
import json
import os
import shutil
import subprocess
import tempfile
import unittest

try:
    import numpy as np
    import pandas as pd
    import yaml
    from agent import depot, handel, indicators, journal, plan
except ImportError:                 # der News-Workflow testet ohne pandas
    raise unittest.SkipTest("pandas fehlt")

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = yaml.safe_load(open(os.path.join(WURZEL, "config.yaml"), encoding="utf-8"))


def kurse(saat, n=400, start=60.0):
    z = np.random.default_rng(saat)
    c = start * np.exp(np.cumsum(z.normal(0.0008, 0.02, n)))
    o = c * np.exp(z.normal(0, 0.008, n))
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.008, "low": np.minimum(o, c) * 0.992,
                         "close": c, "volume": 1e6}, index=pd.bdate_range("2025-06-02", periods=n))


def node(code, daten):
    code = f"const M=require({json.dumps(os.path.join(WURZEL, 'docs/depot.js'))});" \
           f"const E=JSON.parse(require('fs').readFileSync(0));{code}"
    p = subprocess.run(["node", "-e", code], input=json.dumps(daten), capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


class Daten(unittest.TestCase):
    def setUp(self):
        self.alt = os.getcwd()
        self.dir = tempfile.TemporaryDirectory()
        os.chdir(self.dir.name)
        os.makedirs("docs")

    def tearDown(self):
        os.chdir(self.alt)
        self.dir.cleanup()

    def lauf(self, df, jetzt, sym="SAP.XETRA"):
        handel.schreiben(CFG, {sym: ("DE", "Software")}, lambda s: df, {"DE": [1.0, "stark"]}, jetzt)
        return json.load(open("docs/handel.json"))

    def test_nur_fertige_kerzen_und_fortlaufend(self):
        df = kurse(1)
        d = lambda i, h: dt.datetime.combine(df.index[i].date(), dt.time(h), dt.timezone.utc)
        self.assertEqual(self.lauf(df.iloc[:-5], d(-6, 10))["werte"]["SAP.XETRA"][2], str(df.index[-7].date()))
        self.assertFalse(os.path.exists("docs/tage"))
        h = self.lauf(df.iloc[:-3], d(-4, 20))
        self.assertEqual(h["nr"], 1)
        k = json.load(open("docs/tage/1.json"))["SAP.XETRA"]
        self.assertEqual([x[0] for x in k], [str(t.date()) for t in df.index[-6:-3]])
        self.assertEqual(self.lauf(df.iloc[:-3], d(-4, 21))["nr"], 1)       # nichts Neues, keine Datei

    def test_split(self):
        df = kurse(2)
        d = lambda i: dt.datetime.combine(df.index[i].date(), dt.time(20), dt.timezone.utc)
        self.lauf(df.iloc[:-1], d(-2))
        halb = df.copy()
        halb[["open", "high", "low", "close"]] /= 2
        self.lauf(halb, d(-1))
        k = json.load(open("docs/tage/1.json"))["SAP.XETRA"]
        self.assertAlmostEqual(k[0][6], 0.5, places=4)


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class Browser(unittest.TestCase):
    def test_wie_das_autodepot(self):
        """Stückzahl, Stop, Ausstieg und Preis im Browser gleich plan.py und journal.py."""
        faelle, soll = [], []
        for saat in range(150):
            d = indicators.berechnen(kurse(saat))
            i = 230 + saat % 40
            z = d.iloc[i].copy()
            p = plan.erstellen(z, CFG, 1.0)
            if p["stueck"] < 1:
                continue
            ab = i + 1
            res = journal.simulieren(d, ab, p["stop"], 0, None, 3.0)
            soll.append([p["stueck"], p["stop"], res and [str(d.index[res[0]].date()), res[1]],
                         journal.aktueller_stop(d, ab, p["stop"], 3.0)])
            faelle.append({"werte": ["DE", "", "", z["close"], z["atr"], z["tief10"]], "kurs": z["close"],
                           "tag": str(d.index[ab].date()),
                           "k": [[str(t.date()), *(float(x[c]) for c in ("open", "high", "low", "close", "atr"))]
                                 for t, x in d.iloc[ab:].iterrows()]})
        ist = node("""const out=E.f.map(x=>{M.setzen({nr:0,regeln:E.g,faktor:{DE:[1,'stark']},werte:{A:x.werte}});
            const p=M.mdPlan('A',x.kurs,[]),r={stop:p.stop,start:p.stop,hoch:0,tage:0,nr:0,tag:x.tag,ganz:true,sek:''};
            const l=[{d:x.tag,art:'kauf',s:'A',n:'A',stk:p.stk,kurs:x.kurs,kos:1,r}],dat={};x.k.forEach((k,i)=>dat[i+1]={A:[k]});
            M.mdNachfuehren(l,dat,x.k.length);const v=l[1];return[p.stk,p.stop,v?[v.d,v.kurs]:null,r.stop]});
            console.log(JSON.stringify(out))""", {"f": faelle, "g": handel.regeln(CFG)})
        self.assertGreater(len(soll), 100)
        gruende = set()
        for a, b in zip(soll, ist):
            self.assertEqual(a[0], b[0])
            self.assertAlmostEqual(a[1], b[1], places=6)
            self.assertEqual(bool(a[2]), bool(b[2]))
            gruende.add(bool(a[2]))
            if a[2]:
                self.assertEqual(a[2][0], b[2][0])
                self.assertAlmostEqual(a[2][1], b[2][1], places=6)
            else:
                self.assertAlmostEqual(a[3], b[3], places=6)
        self.assertIn(True, gruende)

    def test_limits_wie_depot_py(self):
        z = np.random.default_rng(5)
        faelle, soll = [], []
        for _ in range(300):
            pos = [{"sektor": str(z.choice(["A", "B", "C"])), "stk": int(z.integers(1, 12)), "ein": 50.0,
                    "stop": float(z.uniform(44, 52))} for _ in range(int(z.integers(0, 9)))]
            offen = [{"sektor": p["sektor"], "risiko": p["stk"] * max(0, p["ein"] - p["stop"]), "wert": p["stk"] * p["ein"]} for p in pos]
            soll.append(depot.pruefen(offen, "A", 10 * 5.0, CFG, 10 * 50.0) is None)
            faelle.append(pos)
        ist = node("""M.setzen({nr:0,regeln:E.g,faktor:{DE:[1,'stark']},werte:{X:['DE','A','',50,2,0]}});
            console.log(JSON.stringify(E.f.map(l=>{const p=M.mdPlan('X',50,l.map((p,i)=>({art:'kauf',s:'P'+i,n:'',stk:p.stk,kurs:p.ein,r:{stop:p.stop,sek:p.sektor}})));return[!p.grund,p.stk,p.r]})))""",
                   {"f": faelle, "g": handel.regeln(CFG)})
        self.assertEqual(soll, [x[0] for x in ist])
        self.assertTrue(any(soll) and not all(soll))
        self.assertTrue(all(x[1:] == [10, 5] for x in ist if x[0]))

    def test_ziel_ist_nur_ein_hinweis(self):
        """Trendwechsel-Depot: Am Widerstand wird nicht verkauft, nur vermerkt. Ein Split rechnet das Ziel mit um."""
        aus = node("""M.setzen({nr:0,regeln:E.g,faktor:{DE:[1,'']},werte:{}});
            const r={stop:90,start:90,hoch:0,tage:0,nr:0,tag:'2026-12-30',ganz:true,sek:'',ziel:110};
            const l=[{d:'2026-12-30',art:'kauf',s:'A',n:'A',stk:4,kurs:100,r}];
            M.mdNachfuehren(l,{1:{A:[['2026-12-30',100,109,99,108,2]]},2:{A:[['2026-12-31',108,112,107,111,2]]},
              3:{A:[['2027-01-04',55,56,54,55,1,.5]]}},3);console.log(JSON.stringify([l,M.mdAmWiderstand(l).map(p=>p.s)]))""", {"g": handel.regeln(CFG)})
        aus, warnt = aus
        self.assertEqual(warnt, ["A"])
        self.assertEqual(len(aus), 1)
        self.assertEqual((aus[0]["r"]["erreicht"], aus[0]["r"]["ziel"]), ("2026-12-31", 55))

    def test_buchungen(self):
        """Alte Einträge ohne Stop bleiben unberührt, Kauftag, Split und Löschen eines automatischen Verkaufs."""
        aus = node("""M.setzen({nr:0,regeln:E.g,faktor:{DE:[1,'']},werte:{}});const r=o=>({stop:90,start:90,hoch:0,tage:0,nr:0,tag:'2026-12-30',ganz:false,sek:'',...o});
            const lauf=(l,...k)=>{const d={};k.forEach((x,i)=>d[i+1]={A:[x]});M.mdNachfuehren(l,d,k.length);return l};
            const kauf=x=>({d:'2026-12-30',art:'kauf',s:'A',n:'A',stk:4,kurs:100,...x});
            const alt=lauf([kauf()],['2026-12-30',50,50,1,1,2]);
            const tief=lauf([kauf({r:r()})],['2026-12-30',100,101,80,99,2]);
            const schluss=lauf([kauf({r:r()})],['2026-12-30',100,101,80,85,2]);
            const split=lauf([kauf({r:r()})],['2026-12-30',100,101,99,100,2],['2026-12-31',50,51,49,50,1,.5]);
            const luecke=lauf([kauf({r:r()})],['2026-12-30',100,101,99,100,20],['2026-12-31',70,71,69,70,2]);
            const vor=kauf({s:'B'});
            console.log(JSON.stringify({alt,tief:tief.length,schluss:schluss[1],split,luecke:luecke[1],geloescht:M.mdOhneLetzten([vor,...luecke])}))""",
                   {"g": handel.regeln(CFG)})
        self.assertEqual(aus["alt"], [{"d": "2026-12-30", "art": "kauf", "s": "A", "n": "A", "stk": 4, "kurs": 100}])
        self.assertEqual(aus["tief"], 1)
        self.assertEqual(aus["schluss"]["kurs"], 90)
        self.assertEqual((len(aus["split"]), aus["split"][0]["stk"], aus["split"][0]["kurs"], aus["split"][0]["r"]["stop"]), (1, 8, 50, 47))
        self.assertEqual((aus["luecke"]["kurs"], aus["luecke"]["d"]), (70, "2026-12-31"))
        self.assertEqual([x["s"] for x in aus["geloescht"]], ["B"])


if __name__ == "__main__":
    unittest.main()
