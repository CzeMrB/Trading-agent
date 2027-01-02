/* Signale: nachziehender Stop für „Mein Depot“, sein Backtest, die Liste aller Kauf- und Verkaufssignale und der Hinweis beim Öffnen.
   Regeln wie in den anderen Depots (agent/plan.py und agent/journal.py). Bei „Mein Depot“ wird nie etwas verkauft, es gibt nur ein Signal.
   Braucht depot.js, echt.js und live.js. */
const sgDatei=s=>'lang/'+s.replace(/[^A-Za-z0-9.-]/g,'_')+'.json';
function sgAtr(c){const a=[];c.close.forEach((x,i)=>{const tr=i?Math.max(c.high[i]-c.low[i],Math.abs(c.high[i]-c.close[i-1]),Math.abs(c.low[i]-c.close[i-1])):c.high[0]-c.low[0];a.push(i?a[i-1]+(tr-a[i-1])/14:tr)});return a}
/* Erster Stop am Schluss von Tag k */
function sgStart(c,atr,k,g){const x=c.close[k];let stop=Math.max(x-g.stop_atr*atr[k],Math.min(...c.low.slice(Math.max(0,k-9),k+1))-.25*atr[k]);return x-stop<atr[k]?x-atr[k]:stop}
/* Stop einer Position ab dem Tag `ab`. live: {d,kurs}, zählt nur, wenn neuer als die letzte Kerze.
   Rückgabe {stop, signal: null oder {d, kurs: Stop, der erreicht wurde}} oder null ohne Kursdaten. */
function sgStop(c,ab,g,live){const n=c.d.length;let i=c.d.findIndex(d=>d>=ab);if(i<0)i=n;if(i<2)return null;
 const atr=sgAtr(c);let stop=sgStart(c,atr,i-1,g),hoch=0;
 for(;i<n;i++){if(c.d[i]===ab){if(c.close[i]<=stop)return{stop,signal:{d:c.d[i],kurs:stop}}}   // am ersten Tag zählt nur der Schluss
  else if(c.low[i]<=stop)return{stop,signal:{d:c.d[i],kurs:stop}};
  hoch=Math.max(hoch,c.close[i]);stop=Math.max(stop,hoch-g.trail_atr*atr[i])}
 return{stop,signal:live&&live.d>c.d[n-1]&&live.d>=ab&&live.kurs<=stop?{d:live.d,kurs:stop}:null}}
/* Backtest: Halten gegen nachziehenden Stop. Beide starten investiert. Nach einem Verkauf wird erst beim nächsten Ausbruch
   (Schluss über dem 20-Tage-Hoch, 1,5-faches Volumen) zur nächsten Eröffnung wieder gekauft. kosten: Anteil je Kauf oder Verkauf. */
function sgBacktest(c,g,kosten){const n=c.d.length,s=21;if(n<s+40)return null;
 const atr=sgAtr(c),wert={halten:[],stop:[]},start=c.close[s-1];let bar=0,stk=(1-kosten)/start,stop=sgStart(c,atr,s-1,g),hoch=0,kauf=null,verkaeufe=0;
 for(let i=s;i<n;i++){
  if(kauf!=null){const o=c.open[i];if(o>kauf){stk=bar*(1-kosten)/o;bar=0;stop=kauf;hoch=0}kauf=null}
  if(stk&&(c.open[i]<=stop||c.low[i]<=stop)){bar=stk*Math.min(c.open[i],stop)*(1-kosten);stk=0;verkaeufe++}
  else if(stk){hoch=Math.max(hoch,c.close[i]);stop=Math.max(stop,hoch-g.trail_atr*atr[i])}
  if(!stk){const h=Math.max(...c.high.slice(i-20,i)),v=c.volume.slice(i-20,i).reduce((a,x)=>a+x,0)/20;if(c.close[i]>h&&c.volume[i]>=1.5*v)kauf=sgStart(c,atr,i,g)}
  wert.stop.push(bar+stk*c.close[i]);wert.halten.push(c.close[i]/start*(1-kosten))}
 const aus=w=>{let max=1,ab=0;for(const x of w){max=Math.max(max,x);ab=Math.min(ab,x/max-1)}return{ergebnis:w[w.length-1]-1,rueckgang:ab}};
 return{von:c.d[s],bis:c.d[n-1],halten:aus(wert.halten),stop:{...aus(wert.stop),verkaeufe,investiert:!!stk}}}
/* Stops aller Positionen in „Mein Depot“: [{p, s: Ergebnis von sgStop oder null}] */
async function sgMein(){await mdBereit;const l=echtLesen();if(!l.length||!MH)return[];
 let lv=typeof LV!=='undefined'&&LV;if(!lv&&LIVE_URL)lv=await mdHolen(LIVE_URL+'?'+Date.now());
 const live=s=>{for(const m of ['EU','US','WELT']){const k=lv&&lv[m]&&lv[m].k[s];if(k)return{d:k[2]||lv[m].tag,kurs:k[0]}}return null};
 return Promise.all(l.map(async p=>{const c=await mdHolen(sgDatei(p.s));return{p,s:c&&p.ab?sgStop(c,p.ab,MH.regeln,live(p.s)):null}}))}
/* Alle Signale, neueste zuerst. quellen: {data, momentum, wende, mein: Ergebnis von sgMein, manuell, trendwechsel: Buchungen} */
function sgListe(q){const l=[],plus=(d,art,depot,name,text,link)=>l.push({d,art,depot,name,text,link}),e=x=>Number(x).toLocaleString('de-DE',{minimumFractionDigits:2,maximumFractionDigits:2})+' €';
 for(const{p,s}of q.mein||[])if(s&&s.signal)plus(s.signal.d,'verkauf','Mein Depot',p.n,`Stop bei ${e(s.signal.kurs)} erreicht. Verkauft wird nichts, das entscheidest du.`,'app.html#e='+encodeURIComponent(p.s));
 for(const t of (q.data&&q.data.journal&&q.data.journal.letzte)||[]){if(String(t.status).startsWith('verworfen'))continue;
  plus(t.datum,'kauf','Autodepot',t.name,`Kaufsignal (${t.ausloeser}), Einstieg ${e(t.einstieg||t.einstieg_plan)}, Stop ${e(t.stop)}.`,'app.html#auto');
  if(t.ausstieg_datum)plus(t.ausstieg_datum,'verkauf','Autodepot',t.name,`Am Stop verkauft zu ${e(t.ausstieg)}.`,'app.html#auto')}
 for(const x of (q.momentum&&q.momentum.protokoll)||[]){for(const n of x.gekauft||[])plus(x.datum,'kauf','Momentum-Depot',n,'Gekauft bei der Umschichtung.','app.html#momentum');
  for(const n of x.verkauft||[])plus(x.datum,'verkauf','Momentum-Depot',n,x.grund==='Stop'?'Am Stop verkauft.':'Verkauft bei der Umschichtung.','app.html#momentum')}
 for(const r of Object.values((q.wende&&q.wende.regionen)||{}))for(const w of r.liste)plus(w.signaltag,'kauf','Umkehr-Watchlist',w.name,`Dreht an der Unterstützung (${e(w.stuetze)}), Stop ${e(w.stop)}. Du entscheidest.`,'app.html#u='+encodeURIComponent(w.symbol));
 for(const[liste,depot,link]of [[q.manuell,'Manuelles Depot','app.html#manuell'],[q.trendwechsel,'Trendwechsel-Depot','app.html#wende']])for(const t of liste||[])
  plus(t.d,t.art,depot,t.n,`${t.art==='kauf'?'Gekauft':t.auto?'Automatisch am Stop verkauft':'Verkauft'} zu ${e(t.kurs)}.`,link);
 return l.sort((a,b)=>b.d.localeCompare(a.d)||(a.art==='verkauf'?-1:1))}
/* Hinweis beim Öffnen: neue Verkaufssignale in „Mein Depot“ und automatische Verkäufe der letzten 14 Tage */
async function sgHinweis(){const mein=await sgMein();await mdBereit;const neu=[];
 let gesehen=[];try{gesehen=JSON.parse(localStorage.getItem('ta_gesehen'))||[]}catch(e){}
 const ab=new Date(Date.now()-14*864e5).toLocaleDateString('sv-SE'),dazu=(key,text)=>{if(!gesehen.includes(key))neu.push({key,text})};
 for(const{p,s}of mein)if(s&&s.signal)dazu(`echt|${p.s}|${p.ab}|${s.signal.d}`,`<b>${mdEsc(p.n)}</b> · Mein Depot: Stop bei ${mdZahl(s.signal.kurs)} € am ${mdTag(s.signal.d)} erreicht`);
 for(const dp in MD_KEY)for(const t of mdLesen(dp))if(t.auto&&t.d>=ab)dazu(`${dp}|${t.s}|${t.d}`,`<b>${mdEsc(t.n)}</b> · ${dp==='wende'?'Trendwechsel-Depot':'Manuelles Depot'}: am ${mdTag(t.d)} am Stop verkauft`);
 if(!neu.length||document.querySelector('.md-o'))return;
 const o=document.createElement('div');o.className='md-o';
 o.innerHTML=`<div class="md-f" role="alertdialog" aria-label="Verkaufssignal"><b><span class="punkt"></span>${neu.length===1?'Verkaufssignal':neu.length+' Verkaufssignale'}</b>${neu.map(x=>`<p style="margin:10px 0 0">${x.text}</p>`).join('')}<div><button type="button" class="md-k">Verstanden</button><a class="md-k md-ja" href="news.html#signale">Alle Signale</a></div></div>`;
 document.body.appendChild(o);const weg=()=>{try{localStorage.setItem('ta_gesehen',JSON.stringify([...gesehen,...neu.map(x=>x.key)].slice(-200)))}catch(e){}o.remove()};
 o.querySelector('button').onclick=weg;o.querySelector('a').addEventListener('click',weg)}
if(typeof document!=='undefined')document.addEventListener('DOMContentLoaded',sgHinweis);
if(typeof module!=='undefined')module.exports={sgStop,sgBacktest,sgListe,sgAtr};
