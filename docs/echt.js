/* Mein Depot: bildet Positionen eines echten Kontos nach (Wert und Plus/Minus wie beim Broker abgelesen).
   Die Bestände liegen nur in diesem Browser (ta_echt), nichts davon steht im Projekt oder auf einem Server.
   Position: {s: Kürzel, n: Name, ab: Tag, ab dem der Stop gilt, ein: eingesetzter Betrag in €, stk: Stück oder null, wert: Wert beim Eintragen}.
   stk fehlt nur, solange es noch keinen Kurs gibt; dann gilt der eingetragene Wert. */
const ECHT_KEY='ta_echt';
const ECHT_NAMEN={'PPFB.DE':'Gold (iShares ETC)','SPCX.US':'SpaceX','META.US':'Meta Platforms','MSFT.US':'Microsoft','ANT.US':'Anthropic','BTC-EUR':'Bitcoin','SOL-EUR':'Solana'};
const ECHT_TV={'PPFB.DE':'XETR:PPFB','BTC-EUR':'COINBASE:BTCEUR','SOL-EUR':'COINBASE:SOLEUR'};
const echtKrypto=s=>s.endsWith('-EUR');
function echtLesen(){try{const l=JSON.parse(localStorage.getItem(ECHT_KEY)||'[]');return Array.isArray(l)?l:[]}catch(e){return []}}
function echtSchreiben(l){try{localStorage.setItem(ECHT_KEY,JSON.stringify(l));return true}catch(e){alert('Speichern nicht möglich (privater Modus?).');return false}}
/* Wert und Prozent, wie sie beim Broker stehen, in eine Position umrechnen. prozent ist bei Verlust negativ. */
function echtPosition(s,wert,prozent,kurs,stk=0,name=''){if(!(wert>0)||!(prozent>-100))return null;
 return{s,n:name||ECHT_NAMEN[s]||s,wert,ein:wert/(1+prozent/100),stk:stk>0?stk:kurs>0?wert/kurs:null}}
/* Eurokurs: Zwischenstand, sonst letzter Tagesschluss aus echt.json oder kurse.json */
function echtKurs(s,schluss){const a=schluss&&schluss[s],l=typeof kursJetzt==='function'&&kursJetzt(s,a&&a[2]||'');return l&&l[0]>0?l[0]:a&&a[1]>0?a[1]:null}
/* Alle Positionen mit heutigem Wert. Fehlende Stückzahlen werden beim ersten bekannten Kurs festgeschrieben. */
function echtStand(schluss={}){const l=echtLesen();let neu=false,wert=0,ein=0;
 const heute=new Date().toLocaleDateString('sv-SE'),pos=l.map(p=>{const kurs=echtKurs(p.s,schluss);if(!p.ab){p.ab=heute;neu=true}if(!p.stk&&kurs){p.stk=p.wert/kurs;neu=true}
  const w=p.stk&&kurs?p.stk*kurs:p.wert;wert+=w;ein+=p.ein;return{...p,kurs,heute:w}});
 if(neu)echtSchreiben(l);return{pos,wert,ein}}
/* Link zum Übertragen: Der Teil hinter # verlässt den Browser nicht. [[Kürzel, Wert, Prozent, Stück, Name]] */
const echtCode=l=>btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(l.map(p=>[p.s,p.wert,(p.wert/p.ein-1)*100,p.stk||0,p.n,p.ab||'']))))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
function echtAusCode(text){try{const c=String(text).trim().replace(/^.*echt=/,'').replace(/-/g,'+').replace(/_/g,'/'),l=JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(c),z=>z.charCodeAt(0))));
 const out=l.map(([s,wert,pct,stk,n,ab])=>{const p=typeof s==='string'&&echtPosition(s,+wert,+pct,0,+stk,n);if(p&&/^\d{4}-\d\d-\d\d$/.test(ab))p.ab=ab;return p||null});return out.length&&out.every(Boolean)?out:null}catch(e){return null}}
if(typeof module!=='undefined')module.exports={echtPosition,echtStand,echtCode,echtAusCode,echtLesen,echtSchreiben};
