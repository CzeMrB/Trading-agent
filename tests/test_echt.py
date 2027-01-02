"""Rechnung des echten Depots (docs/echt.js), mit erfundenen Zahlen."""
import os
import shutil
import subprocess
import unittest

JS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "echt.js")

PROBE = """
const ablage={};global.localStorage={getItem:k=>ablage[k]??null,setItem:(k,v)=>{ablage[k]=v}};
const e=require(process.argv[1]),ok=(a,b)=>{if(Math.abs(a-b)>1e-6)throw new Error(a+' != '+b)};
const plus=e.echtPosition('MSFT.US',120,20,60),minus=e.echtPosition('SOL-EUR',50,-50,0);
ok(plus.ein,100);ok(plus.stk,2);ok(minus.ein,100);if(minus.stk!==null)throw new Error('Stück ohne Kurs');
e.echtSchreiben([plus,minus]);
let m=e.echtStand({'MSFT.US':['Microsoft',66]});ok(m.wert,132+50);ok(m.ein,200);
m=e.echtStand({'MSFT.US':['Microsoft',66],'SOL-EUR':['Solana',25,'2027-01-02']});ok(m.wert,182);ok(e.echtLesen()[1].stk,2);
const zurueck=e.echtAusCode('https://x.github.io/y/app.html#echt='+e.echtCode(e.echtLesen()));
ok(zurueck[0].ein,100);if(!/^\d{4}-/.test(zurueck[0].ab))throw new Error('Stichtag fehlt');ok(e.echtAusCode('echt='+e.echtCode(e.echtLesen())).length,2);ok(zurueck[1].stk,2);ok(zurueck[1].ein,100);
if(e.echtAusCode('kaputt')!==null||e.echtPosition('A',0,5,1)!==null)throw new Error('Unsinn angenommen');
"""


class Echt(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node fehlt")
    def test_rechnung(self):
        lauf = subprocess.run(["node", "-e", PROBE, JS], capture_output=True, text=True)
        self.assertEqual(lauf.returncode, 0, lauf.stderr)


if __name__ == "__main__":
    unittest.main()
