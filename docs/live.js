/* Zwischenstände zu Handelszeiten, nur für die Anzeige. kurse.json und data.json bleiben der Tagesschluss. */
/* Benutzer- und Projektname kommen aus der Seitenadresse (name.github.io/projekt/), damit eine Umbenennung nichts bricht.
   Ohne diese Adresse, etwa lokal, gibt es keine Zwischenstände. */
const liveUrl=(host,pfad)=>{const n=/^([^.]+)\.github\.io$/.exec(host),r=pfad.split('/')[1];return n&&r?`https://raw.githubusercontent.com/${n[1]}/${r}/live/live.json`:null};
const LIVE_URL=typeof location==='undefined'?null:liveUrl(location.hostname,location.pathname);
let LV=null,LVZ='';                     // LVZ: Start des letzten Tageslaufs, ältere Zwischenstände zählen nicht
async function liveHolen(zeit){LVZ=zeit||'';if(!LIVE_URL)return false;const z=await fetch(LIVE_URL+'?'+Date.now()).then(r=>r.ok?r.json():null).catch(()=>null);
 if(!z)return false;const neu=JSON.stringify(z)!==JSON.stringify(LV);LV=z;return neu}
/* [Kurs, Änderung zum Vortag, Handelstag, Abrufzeit] oder null */
function kursJetzt(s,ab=''){for(const m of ['EU','US','WELT']){const b=LV&&LV[m],k=b&&b.zeit>LVZ&&b.k[s];if(k){const tag=k[2]||b.tag;return tag>=ab?[k[0],k[1],tag,b.zeit]:null}}return null}
const liveUhr=z=>new Date(z).toLocaleString('de-DE',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}).replace(',','')+' Uhr';
/* Autodepot: offene Trades vom letzten Schlusskurs auf den Zwischenstand umrechnen */
function autoJetzt(j){const p=j&&j.papier;if(!p)return null;const je={};let plus=0,zeit=null;
 for(const t of j.letzte||[]){const l=t.status==='offen'&&+t.kurs>0&&kursJetzt(t.symbol);if(!l)continue;const d=t.stueck*(l[0]-t.kurs);plus+=d;je[t.symbol+'|'+t.datum]=+t.offen_eur+d;zeit=l[3]}
 return{...p,stand:p.stand+plus,offen:p.offen+plus,je,zeit}}
/* Momentum-Depot: Positionen im Verhältnis Zwischenstand zu Tagesschluss */
function momJetzt(m){if(!m)return m;let plus=0,zeit=null;
 const positionen=m.positionen.map(p=>{const l=p.kurs&&kursJetzt(p.s);if(!l)return p;const f=l[0]/p.kurs;plus+=p.wert*(f-1);zeit=l[3];return{...p,wert:p.wert*f,plus:(1+p.plus)*f-1}});
 return{...m,positionen,wert:m.wert+plus,zeit}}
/* Kürzel der Indizes und Rohstoffe bei TradingView */
const TV_WELT={'^GSPC':'SP:SPX','^GDAXI':'XETR:DAX','EXW1.DE':'XETR:EXW1','^N225':'TVC:NI225','^HSI':'HSI:HSI','000001.SS':'SSE:000001','^NSEI':'NSE:NIFTY','^KS11':'KRX:KOSPI','^TWII':'INDEX:TAIEX','BTC-EUR':'COINBASE:BTCEUR',
 '4GLD.DE':'XETR:4GLD','SI=F':'COMEX:SI1!','PL=F':'NYMEX:PL1!','PA=F':'NYMEX:PA1!','HG=F':'COMEX:HG1!','BZ=F':'NYMEX:BZ1!','CL=F':'NYMEX:CL1!','TTF=F':'NYMEX:TTF1!','KC=F':'ICEUS:KC1!','CC=F':'ICEUS:CC1!','ZS=F':'CBOT:ZS1!','ZW=F':'CBOT:ZW1!','ZC=F':'CBOT:ZC1!','SB=F':'ICEUS:SB1!','CT=F':'ICEUS:CT1!','OJ=F':'ICEUS:OJ1!','LE=F':'CME:LE1!','LBR=F':'CME:LBR1!','ARKK.US':'ARKK'};
