"""Stop, Backtest und Signalliste (docs/signale.js), mit erfundenen Zahlen."""
import os
import shutil
import subprocess
import unittest

JS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "signale.js")

PROBE = """
const s=require(process.argv[1]),g={stop_atr:2.5,trail_atr:3};
const wahr=(x,t)=>{if(!x)throw new Error(t)};
const kerzen=k=>({d:k.map((_,i)=>new Date(Date.UTC(2026,0,1+i)).toISOString().slice(0,10)),open:k,high:k.map(x=>x+1),low:k.map(x=>x-1),close:k,volume:k.map(()=>100)});
const hoch=kerzen(Array.from({length:80},(_,i)=>100+i));
let a=s.sgStop(hoch,hoch.d[30],g);wahr(!a.signal&&a.stop>170&&a.stop<179,'Stop zieht nach '+a.stop);
wahr(s.sgStop(hoch,'2027-01-01',g,{d:'2027-01-02',kurs:1}).signal,'Zwischenstand unter Stop');
const fall=kerzen([...Array.from({length:60},(_,i)=>100+i),...Array.from({length:40},(_,i)=>159-3*i)]);
a=s.sgStop(fall,fall.d[30],g);wahr(a.signal&&a.signal.d>fall.d[59],'Verkaufssignal');
const t=s.sgBacktest(fall,g,0);wahr(t.stop.verkaeufe===1&&t.stop.ergebnis>t.halten.ergebnis,'Stop schützt');
wahr(s.sgBacktest(kerzen([1,2,3]),g,0)===null,'zu kurz');
const l=s.sgListe({manuell:[{d:'2026-01-02',art:'kauf',n:'A',kurs:1}],mein:[{p:{s:'A',n:'A'},s:a}]});wahr(l.length===2&&l[0].depot==='Mein Depot','Liste');
"""


class Signale(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node fehlt")
    def test_rechnung(self):
        lauf = subprocess.run(["node", "-e", PROBE, JS], capture_output=True, text=True)
        self.assertEqual(lauf.returncode, 0, lauf.stderr)


if __name__ == "__main__":
    unittest.main()
