/* Manuelles Depot: nur ein Merkzettel im Browser dieses Geräts, keine echten Orders. */
const MD_KEY='ta_manuell',MD_GEB=1;
const mdEsc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const mdZahl=x=>Number(x).toLocaleString('de-DE',{minimumFractionDigits:2,maximumFractionDigits:2});
function mdLesen(){try{const l=JSON.parse(localStorage.getItem(MD_KEY)||'[]');return Array.isArray(l)?l:[]}catch(e){return []}}
function mdSchreiben(l){try{localStorage.setItem(MD_KEY,JSON.stringify(l));return true}catch(e){alert('Speichern nicht möglich (privater Modus?).');return false}}
function mdStand(liste=mdLesen()){const pos={};let real=0;
 for(const t of liste){const p=pos[t.s]||(pos[t.s]={s:t.s,n:t.n,stk:0,kosten:0});
  if(t.art==='kauf'){p.stk+=t.stk;p.kosten+=t.stk*t.kurs+MD_GEB}
  else{const q=Math.min(t.stk,p.stk);if(!q)continue;const schnitt=p.kosten/p.stk;real+=q*t.kurs-MD_GEB-schnitt*q;p.kosten-=schnitt*q;p.stk-=q}}
 return{offen:Object.values(pos).filter(p=>p.stk>1e-9),real}}
function mdKnoepfe(s,n,kurs){const d=`data-s="${mdEsc(s)}" data-n="${mdEsc(n)}" data-k="${kurs}"`,hat=mdStand().offen.find(p=>p.s===s);
 return `<button class="md-k" ${d} onclick="mdHandel(this,'kauf')">Kaufen</button>${hat?`<button class="md-k" ${d} onclick="mdHandel(this,'verkauf')">Verkaufen (${hat.stk})</button>`:''}`}
function mdHandel(b,art){const{s,n,k}=b.dataset,hat=mdStand().offen.find(p=>p.s===s),o=document.createElement('div');o.className='md-o';
 o.innerHTML=`<form class="md-f"><b>${art==='kauf'?'Kaufen':'Verkaufen'}: ${mdEsc(n)}</b><label>Stückzahl<input name="stk" inputmode="decimal" required value="${art==='verkauf'&&hat?hat.stk:''}"></label><label>Kurs in €<input name="kurs" inputmode="decimal" required value="${(+k).toFixed(2).replace('.',',')}"></label><small>Vorausgefüllt ist der letzte Schlusskurs, kein Live-Kurs. Gebühr ${MD_GEB} € wird mitgerechnet. Es wird keine echte Order ausgelöst.</small><p class="md-e"></p><div><button type="button" class="md-k">Abbrechen</button><button class="md-k md-ja">Speichern</button></div></form>`;
 document.body.appendChild(o);const f=o.querySelector('form'),zahl=v=>Number(String(v).trim().replace(',','.'));
 f.querySelector('[type=button]').onclick=()=>o.remove();
 f.onsubmit=e=>{e.preventDefault();const stk=zahl(f.stk.value),kurs=zahl(f.kurs.value),fehler=t=>f.querySelector('.md-e').textContent=t;
  if(!(stk>0)||!(kurs>0))return fehler('Bitte Stückzahl und Kurs als Zahl eingeben.');
  if(art==='verkauf'&&(!hat||stk>hat.stk+1e-9))return fehler('So viele Stück hast du nicht.');
  const l=mdLesen();l.push({d:new Date().toLocaleDateString('sv-SE'),art,s,n,stk,kurs});if(!mdSchreiben(l))return;o.remove();if(window.nachHandel)window.nachHandel()}}
function mdSichern(){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(mdLesen())],{type:'application/json'}));a.download='lynkeus-depot.json';a.click()}
function mdLaden(inp){const file=inp.files[0];if(!file)return;file.text().then(t=>{const l=JSON.parse(t);
 if(!Array.isArray(l)||!l.every(x=>x.s&&(x.art==='kauf'||x.art==='verkauf')&&x.stk>0&&x.kurs>0))throw 0;
 if(confirm('Die Sicherung ersetzt das manuelle Depot auf diesem Gerät. Weiter?')&&mdSchreiben(l)&&window.nachHandel)window.nachHandel()}).catch(()=>alert('Diese Datei ist keine gültige Sicherung.'))}
function mdLoeschen(){const l=mdLesen();if(!l.length)return;const t=l[l.length-1];
 if(confirm(`Letzten Eintrag löschen: ${t.art} ${t.stk} × ${t.n}?`)){l.pop();if(mdSchreiben(l)&&window.nachHandel)window.nachHandel()}}
document.head.insertAdjacentHTML('beforeend','<style>.md-k{font:inherit;font-size:14px;background:var(--card);color:var(--fg);border:1px solid var(--fg);border-radius:99px;padding:6px 14px;margin:8px 6px 0 0;cursor:pointer}.md-ja{background:var(--fg);color:var(--bg)}.md-o{position:fixed;inset:0;background:#0009;display:flex;align-items:flex-start;justify-content:center;padding:12vh 16px;z-index:9}.md-f{background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:14px;padding:16px;width:100%;max-width:360px;font:15px/1.4 system-ui}.md-f label{display:block;margin-top:10px;font-size:13px}.md-f input{display:block;width:100%;font-size:18px;padding:8px;margin-top:3px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--fg)}.md-f small{display:block;margin-top:8px;opacity:.7}.md-e{color:#dc2626;margin:6px 0 0}</style>');
