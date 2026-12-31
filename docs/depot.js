/* Depots von Hand, manuelles Depot und Trendwechsel-Depot: Aktie und Kaufzeitpunkt wählt der Nutzer, alles andere läuft nach den Regeln des Autodepots
   (Stückzahl aus dem Risiko, Limits, nachgezogener Stop, automatischer Verkauf). Nur Papier, keine echten Orders.
   Im Trendwechsel-Depot kommen der erste Stop (unter der Unterstützung) und das Ziel (Widerstand) aus der Umkehr-Watchlist
   (agent/wende.py). Am Ziel wird nicht automatisch verkauft, die Seite weist nur darauf hin.
   Die Buchungen liegen in diesem Browser. Regeln und Kerzen kommen aus handel.json und tage/N.json (agent/handel.py).
   Buchung: {d,art,s,n,stk,kurs}. Käufe nach den Regeln tragen dazu kos (Kosten) und r, den Stand der Position:
   {stop, hoch: höchster Schluss, nr: letzte verarbeitete Datei, tag: Kauftag an der Börse, ganz: vor Eröffnung gekauft,
    tage: gehaltene Handelstage, start: erster Stop, sek: Branche}. */
const MD_KEY={manuell:'ta_manuell',wende:'ta_wende'},MD_NAME={manuell:'manuelle Depot',wende:'Trendwechsel-Depot'},MD_GEB=1;   // dp in den Funktionen: welches Depot
let MH=null;                                     // handel.json
const mdEsc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const mdZahl=x=>Number(x).toLocaleString('de-DE',{minimumFractionDigits:2,maximumFractionDigits:2});
const mdStk=x=>Number(x).toLocaleString('de-DE',{maximumFractionDigits:3});
const mdTag=d=>String(d).split('-').reverse().join('.');
function mdLesen(dp='manuell'){try{const l=JSON.parse(localStorage.getItem(MD_KEY[dp])||'[]');return Array.isArray(l)?l:[]}catch(e){return []}}
function mdSchreiben(l,dp='manuell'){try{localStorage.setItem(MD_KEY[dp],JSON.stringify(l));return true}catch(e){alert('Speichern nicht möglich (privater Modus?).');return false}}
const mdKosten=(stk,kurs)=>MH?MH.regeln.gebuehr+stk*kurs*MH.regeln.schlupf:MD_GEB;
/* Offene Positionen und realisiertes Ergebnis. r ist der Stand der Regeln am jüngsten Kauf, der einen trägt. */
function mdStand(liste=mdLesen()){const pos={};let real=0,zu=0;
 for(const t of liste){const p=pos[t.s]||(pos[t.s]={s:t.s,n:t.n,stk:0,kosten:0,einkauf:0,r:null}),k=t.kos??MD_GEB;
  if(t.art==='kauf'){p.stk+=t.stk;p.kosten+=t.stk*t.kurs+k;p.einkauf+=t.stk*t.kurs;if(t.r)p.r=t.r}
  else{const q=Math.min(t.stk,p.stk);if(!q)continue;const teil=q/p.stk;real+=q*t.kurs-k-p.kosten*teil;p.kosten-=p.kosten*teil;p.einkauf-=p.einkauf*teil;p.stk-=q;
   if(p.stk<1e-9){delete pos[t.s];zu++}}}
 return{offen:Object.values(pos),real,zu}}
/* SAP.DE (Euro Stoxx) und SAP.XETRA (DAX) sind dieselbe Aktie */
const mdKern=s=>s.replace(/\.DE$/,'.XETRA');
const mdBranche=p=>p.r?p.r.sek:MH&&MH.werte[p.s]?MH.werte[p.s][1]:'';
const mdRisiko=p=>p.r?p.stk*Math.max(0,p.einkauf/p.stk-p.r.stop):0;
/* Aktueller Eurokurs: Zwischenstand, sonst letzter Tagesschluss */
function mdKurs(s,sonst){const l=window.kursJetzt&&window.kursJetzt(s);return l&&l[0]>0?l[0]:sonst??(MH&&MH.werte[s]?MH.werte[s][3]:null)}
/* Summen wie beim Autodepot: Startbetrag + realisiert + offen, jeweils nach Kosten */
function mdSumme(schluss={},dp='manuell'){const m=mdStand(mdLesen(dp)),start=MH?MH.regeln.depot:null;let wert=0,offen=0,einkauf=0,risiko=0;
 for(const p of m.offen){const k=mdKurs(p.s,schluss[p.s]&&schluss[p.s][1])??p.einkauf/p.stk,w=p.stk*k;wert+=w;offen+=w-p.kosten-mdKosten(p.stk,k);einkauf+=p.einkauf;risiko+=mdRisiko(p)}
 return{...m,start,wert,schwebend:offen,einkauf,risiko,stand:start==null?null:start+m.real+offen}}
/* Erster Stop wie in agent/plan.py */
function mdStop(s,kurs){const[,,,,atr,tief]=MH.werte[s];let stop=Math.max(kurs-MH.regeln.stop_atr*atr,tief-.25*atr);return kurs-stop<atr?kurs-atr:stop}
/* Handelsplan für einen Kauf: {stk,stop,risiko,wert} oder {grund}. fest: vorgegebener erster Stop unter der Unterstützung */
function mdPlan(s,kurs,liste=mdLesen(),fest=0){if(!MH)return{grund:'Die Handelsdaten sind noch nicht geladen. Bitte in einem Moment nochmal versuchen.'};
 const g=MH.regeln,w=MH.werte[s],e=x=>mdZahl(x)+' €';if(!w)return{grund:'Für diesen Wert fehlen Kursdaten, deshalb lässt sich kein Stop berechnen.'};
 const[f,stufe]=MH.faktor[w[0]]||[1,''];if(!f)return{grund:`Marktlage ${w[0]}: ${stufe}. Nach den Regeln ist das Risiko dann null, also kein Kauf.`};
 const offen=mdStand(liste).offen,hat=offen.find(p=>p.s===s),alt=hat&&hat.r;
 if(alt&&kurs<=alt.stop)return{grund:`Der Kurs liegt am oder unter dem Stop deiner Position (${e(alt.stop)}).`};
 if(fest&&kurs<=fest)return{grund:`Der Kurs liegt am oder unter dem Stop (${e(fest)}). Die Unterstützung hat nicht gehalten.`};
 const stop=Math.max(fest||mdStop(s,kurs),alt?alt.stop:0),r=kurs-stop;if(!(stop>0))return{grund:'Die Aktie schwankt für diesen Kurs zu stark, der Stop läge unter null.'};
 const budget=g.depot*g.risiko/100*f,drin=offen.filter(p=>mdKern(p.s)===mdKern(s)).reduce((x,p)=>x+p.einkauf,0),platz=g.depot*g.position/100-drin;
 const nachRisiko=Math.floor(budget/r),nachWert=Math.floor(platz/kurs),stk=Math.min(nachRisiko,nachWert);
 if(stk<1)return{grund:nachWert<1?(drin?`Je Aktie sind höchstens ${e(g.depot*g.position/100)} erlaubt, ${e(drin)} stecken schon darin.`:`Ein Stück kostet mehr als die erlaubten ${mdZahl(g.position)} % des Depots (${e(g.depot*g.position/100)}).`)
  :`Das Risiko von ${e(budget)} je Trade reicht bei ${e(r)} Abstand zum Stop nicht für ein Stück.`};
 const risiko=stk*r,wert=stk*kurs,sek=w[1],grenze=(ist,neu,pz)=>pz&&ist+neu>g.depot*pz/100+1e-9,summe=(l,fn)=>l.reduce((x,p)=>x+fn(p),0),gleich=sek?offen.filter(p=>mdBranche(p)===sek):[];
 if(grenze(summe(offen,mdRisiko),risiko,g.gesamt))return{grund:`Depotlimit: ${e(summe(offen,mdRisiko))} Risiko offen, dieser Kauf brächte ${e(risiko)} dazu, höchstens ${e(g.depot*g.gesamt/100)}.`};
 if(sek&&grenze(summe(gleich,mdRisiko),risiko,g.branche))return{grund:`Limit Branche ${sek}: ${e(summe(gleich,mdRisiko))} Risiko offen, dieser Kauf brächte ${e(risiko)} dazu, höchstens ${e(g.depot*g.branche/100)}.`};
 if(sek&&grenze(summe(gleich,p=>p.einkauf),wert,g.branche_wert))return{grund:`Limit Branche ${sek}: ${e(summe(gleich,p=>p.einkauf))} investiert, dieser Kauf brächte ${e(wert)} dazu, höchstens ${e(g.depot*g.branche_wert/100)}.`};
 return{stk,stop,r,risiko,wert,sek,faktor:f,stufe,begrenzt:nachWert<nachRisiko}}
/* Tag und Uhrzeit an der Börse des Werts */
function mdBoerse(s,jetzt=new Date()){const us=s.endsWith('.US'),t=jetzt.toLocaleString('sv-SE',{timeZone:us?'America/New_York':'Europe/Berlin'});
 return{tag:t.slice(0,10),ganz:t.slice(11,16)<(us?'09:30':'09:00')}}
function mdRegelStand(s,stop,alt,ziel){const b=mdBoerse(s),z=ziel||alt&&alt.ziel;return{...(z?{ziel:z}:{}),stop,start:stop,hoch:alt?alt.hoch:0,tage:alt?alt.tage:0,nr:MH.nr,tag:b.tag,ganz:b.ganz,sek:MH.werte[s][1]}}
/* Eine Tageskerze [Tag,O,H,T,S,ATR,Split] auf eine Position anwenden, wie journal.simulieren. Rückgabe Verkauf oder null. */
function mdKerze(r,k,g){const[tag,o,h,l,c,atr]=k;if(tag<r.tag)return null;
 const kauftag=tag===r.tag&&!r.ganz,art=r.stop>r.start?'Stop nachgezogen':'Stop';
 // Am Kauftag ist unbekannt, ob das Tief vor oder nach dem Kauf lag. Ein Schluss unter dem Stop liegt sicher danach.
 if(kauftag){if(c<=r.stop)return{d:tag,kurs:r.stop,auto:art}}
 else if(o<=r.stop)return{d:tag,kurs:o,auto:art};
 else if(l<=r.stop)return{d:tag,kurs:r.stop,auto:art};
 if(r.ziel&&!kauftag&&!r.erreicht&&h>=r.ziel)r.erreicht=tag;   // nur ein Hinweis, verkauft wird von Hand
 r.tage++;r.hoch=Math.max(r.hoch,c);r.stop=Math.max(r.stop,r.hoch-g.trail_atr*atr);
 return null}   // keine Grenze für die Haltedauer, Gewinner laufen
/* Neue Kerzendateien der Reihe nach verarbeiten. dateien: {Nummer: Inhalt} */
function mdNachfuehren(liste,dateien,bis){let neu=false;
 for(const p of mdStand(liste).offen){const r=p.r;if(!r)continue;let stk=p.stk,aus=null;
  while(r.nr<bis&&dateien[r.nr+1]&&!aus){r.nr++;neu=true;
   for(const k of dateien[r.nr][p.s]||[]){
    if(k[6]&&k[0]>r.tag){const f=k[6];for(const x of ['stop','start','hoch','ziel'])if(r[x])r[x]*=f;stk/=f;for(const t of liste)if(t.s===p.s){t.stk/=f;t.kurs*=f}}
    if(aus=mdKerze(r,k,MH.regeln))break}}
  if(aus)liste.push({d:aus.d,art:'verkauf',s:p.s,n:p.n,stk,kurs:aus.kurs,kos:mdKosten(stk,aus.kurs),auto:aus.auto})}
 return neu}
async function mdHolen(f){try{const r=await fetch(f);return r.ok?await r.json():null}catch(e){return null}}
let mdZeit=0;
async function mdLaden1(){const h=await mdHolen('handel.json?'+Date.now());if(!h||!h.regeln)return;MH=h;mdZeit=Date.now();
 const ab=Math.min(h.nr,...Object.keys(MD_KEY).flatMap(dp=>mdStand(mdLesen(dp)).offen).filter(p=>p.r).map(p=>p.r.nr)),nrn=[];for(let i=ab+1;i<=h.nr;i++)nrn.push(i);
 const dateien={};await Promise.all(nrn.map(async i=>{const x=await mdHolen(`tage/${i}.json`);if(x)dateien[i]=x}));
 for(const dp in MD_KEY){const l=mdLesen(dp);if(mdNachfuehren(l,dateien,h.nr))mdSchreiben(l,dp)}if(window.nachStops)window.nachStops()}
let mdBereit=typeof document==='undefined'?null:mdLaden1();
// Offen gelassene Seite: beim Zurückkehren neue Tagesdaten holen
if(typeof document!=='undefined')document.addEventListener('visibilitychange',()=>{if(!document.hidden&&Date.now()-mdZeit>18e5)mdBereit=mdLaden1()});
/* Im Trendwechsel-Depot gibt es „Kaufen“ nur mit Stop, also nur für Aktien der Umkehr-Watchlist */
/* Warnungen im Trendwechsel-Depot: offene Positionen, deren Widerstand erreicht ist. Verkauft wird dabei nichts. */
const mdAmWiderstand=(liste=mdLesen('wende'))=>mdStand(liste).offen.filter(p=>p.r&&p.r.ziel&&(p.r.erreicht||mdKurs(p.s)>=p.r.ziel));
const mdWarnungen=()=>mdAmWiderstand().map(p=>`<a class="meldung" style="text-decoration:none" href="app.html#wende"><b><span class="punkt"></span>${mdEsc(p.n)}: Widerstand ${mdZahl(p.r.ziel)} € erreicht</b><span class="mut">Trendwechsel-Depot, der Trade läuft weiter</span></a>`).join('');
function mdKnoepfe(s,n,kurs,dp='manuell',stop=0,ziel=0){const d=`data-s="${mdEsc(s)}" data-n="${mdEsc(n)}" data-k="${kurs}" data-dp="${dp}" data-stop="${stop}" data-ziel="${ziel}"`,hat=mdStand(mdLesen(dp)).offen.find(p=>p.s===s);
 return `${dp==='manuell'||stop?`<button class="md-k" ${d} onclick="mdHandel(this,'kauf')">Kaufen</button>`:''}${hat?`<button class="md-k" ${d} onclick="mdHandel(this,'verkauf')">Verkaufen (${mdStk(hat.stk)})</button>`:''}`}
async function mdHandel(b,art){const{s,n,k,dp}=b.dataset,fest=+b.dataset.stop,ziel=+b.dataset.ziel;b.disabled=true;await mdBereit;b.disabled=false;
 const kauf=art==='kauf',hat=mdStand(mdLesen(dp)).offen.find(p=>p.s===s),o=document.createElement('div');o.className='md-o';
 o.innerHTML=`<form class="md-f"><b>${kauf?'Kaufen':'Verkaufen'}: ${mdEsc(n)}</b>${kauf?'':`<label>Stückzahl<input name="stk" inputmode="decimal" required value="${hat?String(hat.stk).replace('.',','):''}"></label>`}<label>Kurs in €<input name="kurs" inputmode="decimal" required value="${mdKurs(s,+k).toFixed(2).replace('.',',')}"></label>${kauf?'<div class="md-p"></div>':''}<small>Vorausgefüllt ist der letzte bekannte Kurs, kein Live-Kurs. Kosten werden mitgerechnet. Es wird keine echte Order ausgelöst.</small><p class="md-e"></p><div><button type="button" class="md-k">Abbrechen</button><button class="md-k md-ja">${kauf?'Kaufen':'Verkaufen'}</button></div></form>`;
 document.body.appendChild(o);const f=o.querySelector('form'),zahl=v=>Number(String(v).trim().replace(',','.')),ja=f.querySelector('.md-ja'),fehler=t=>f.querySelector('.md-e').textContent=t;
 const zeigen=()=>{const kurs=zahl(f.kurs.value),p=kurs>0?mdPlan(s,kurs,mdLesen(dp),fest):{grund:'Bitte einen Kurs als Zahl eingeben.'};ja.disabled=!!p.grund;
  f.querySelector('.md-p').innerHTML=p.grund?`<p class="md-e">${mdEsc(p.grund)}</p>`:`<table><tr><td>Stückzahl</td><td>${p.stk} Stück = ${mdZahl(p.wert)} €</td></tr><tr><td>Stop</td><td>${mdZahl(p.stop)} € (−${mdZahl(100*p.r/kurs)} %)</td></tr><tr><td>Risiko bis zum Stop</td><td>${mdZahl(p.risiko)} €</td></tr>${ziel>kurs?`<tr><td>Widerstand</td><td>${mdZahl(ziel)} € (+${mdZahl(100*(ziel/kurs-1))} %)</td></tr><tr><td>Chance je Risiko</td><td>${mdZahl((ziel-kurs)/p.r)} zu 1</td></tr>`:''}</table>${p.begrenzt?`<small>Begrenzt durch höchstens ${MH.regeln.position} % des Depots je Aktie.</small>`:''}${p.faktor<1?`<small>Marktlage ${mdEsc(p.stufe)}: Risiko mal ${mdZahl(p.faktor)}.</small>`:''}<small>Der Stop wird nach jedem Börsenschluss nachgezogen, der Verkauf am Stop wird automatisch verbucht.</small>`};
 if(kauf){zeigen();f.kurs.oninput=zeigen}
 f.querySelector('[type=button]').onclick=()=>o.remove();
 f.onsubmit=e=>{e.preventDefault();const kurs=zahl(f.kurs.value),l=mdLesen(dp),jetzt=mdStand(l).offen.find(p=>p.s===s),d=new Date().toLocaleDateString('sv-SE');if(!(kurs>0))return fehler('Bitte einen Kurs als Zahl eingeben.');
  if(kauf){const p=mdPlan(s,kurs,l,fest);if(p.grund)return zeigen();l.push({d,art,s,n,stk:p.stk,kurs,kos:mdKosten(p.stk,kurs),r:mdRegelStand(s,p.stop,jetzt&&jetzt.r,ziel)})}
  else{const stk=zahl(f.stk.value);if(!(stk>0))return fehler('Bitte Stückzahl als Zahl eingeben.');if(!jetzt||stk>jetzt.stk+1e-9)return fehler('So viele Stück hast du nicht.');l.push({d,art,s,n,stk,kurs,kos:mdKosten(stk,kurs)})}
  if(!mdSchreiben(l,dp))return;o.remove();if(window.nachHandel)window.nachHandel()}}
/* Ältere Käufe ohne Stop unter die Regeln stellen: Stop ab heute, nicht rückwirkend */
function mdStopSetzen(s){const l=mdLesen(),p=mdStand(l).offen.find(x=>x.s===s);if(!p||p.r||!MH||!MH.werte[s])return;const stop=mdStop(s,mdKurs(s));if(!(stop>0))return;
 if(!confirm(`${p.n}: Stop bei ${mdZahl(stop)} € setzen? Er wird ab jetzt nachgezogen, der Verkauf am Stop wird automatisch verbucht.`))return;
 for(let i=l.length-1;i>=0;i--)if(l[i].s===s&&l[i].art==='kauf'){l[i].r=mdRegelStand(s,stop);break}
 if(mdSchreiben(l)&&window.nachHandel)window.nachHandel()}
function mdSichern(dp='manuell'){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(mdLesen(dp))],{type:'application/json'}));a.download=dp==='manuell'?'lynkeus-depot.json':'lynkeus-trendwechsel.json';a.click()}
function mdLaden(inp,dp='manuell'){const file=inp.files[0];if(!file)return;file.text().then(async t=>{const l=JSON.parse(t);
 if(!Array.isArray(l)||!l.every(x=>x.s&&(x.art==='kauf'||x.art==='verkauf')&&x.stk>0&&x.kurs>0))throw 0;
 if(confirm(`Die Sicherung ersetzt das ${MD_NAME[dp]} auf diesem Gerät. Weiter?`)&&mdSchreiben(l,dp)){await mdLaden1();if(window.nachHandel)window.nachHandel()}}).catch(()=>alert('Diese Datei ist keine gültige Sicherung.'))}
/* Nach einem automatischen Verkauf wird der ganze Trade gelöscht, sonst käme der Verkauf sofort wieder */
function mdOhneLetzten(l){const t=l[l.length-1];if(!t.auto)return l.slice(0,-1);
 let stk=0,ab=0;l.forEach((x,i)=>{if(x.s!==t.s)return;if(stk<1e-9)ab=i;stk+=x.art==='kauf'?x.stk:-Math.min(x.stk,stk)});return l.filter((x,i)=>x.s!==t.s||i<ab)}
function mdLoeschen(dp='manuell'){const l=mdLesen(dp);if(!l.length)return;const t=l[l.length-1];
 if(confirm(t.auto?`${t.n} wurde automatisch verkauft. Den ganzen Trade samt Kauf löschen?`:`Letzten Eintrag löschen: ${t.art==='kauf'?'Kauf':'Verkauf'} ${mdStk(t.stk)} × ${t.n}?`)&&mdSchreiben(mdOhneLetzten(l),dp)&&window.nachHandel)window.nachHandel()}
if(typeof module!=='undefined')module.exports={mdAmWiderstand,mdPlan,mdStand,mdStop,mdKerze,mdNachfuehren,mdOhneLetzten,mdBoerse,setzen:h=>{MH=h}};
