/* Gemeinsam für alle Seiten: Kopf mit Menü, helle und dunkle Ansicht, Zahlen, kleine Kurslinien, deutsche Namen.
   Steht als erstes Element in <main>: <script src="kopf.js" data-seite="News"></script> */
const $=s=>document.querySelector(s),css=v=>getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
/* Zahlen: Komma, echtes Minus. Die Farbe richtet sich nach dem, was dasteht, eine Null bleibt also neutral. */
const nf=(x,n=2)=>{if(x==null||x===''||isNaN(x))return '–';const s=Math.abs(x).toLocaleString('de-DE',{minimumFractionDigits:n,maximumFractionDigits:n});return (x<0&&/[1-9]/.test(s)?'−':'')+s};
const eur=(x,n=2)=>x==null||x===''||isNaN(x)?'–':nf(x,n)+'\u00a0€',mitPlus=s=>/^[^−–]*[1-9]/.test(s)?'+'+s:s;
const pc=(x,n=1)=>x==null||x===''||isNaN(x)?'–':mitPlus(nf(100*x,n))+'\u00a0%';
const farbe=s=>s[0]==='+'?'up':s[0]==='−'?'dn':'',bunt=s=>`<span class="${farbe(s)}">${s}</span>`;
const pz=(x,n=1)=>bunt(pc(x,n)),gv=x=>bunt(x==null||x===''||isNaN(x)?'–':mitPlus(eur(+x)));
const dat=d=>String(d||'').slice(0,10).split('-').reverse().join('.'),kurz=d=>d.slice(8,10)+'.'+d.slice(5,7)+'.';
/* Zeitpunkt in Ortszeit, auch aus "2026-12-29 18:12 UTC" der Tagesläufe */
const zeitpunkt=z=>new Date(String(z).replace(' UTC','Z').replace(' ','T'));
const uhr=z=>zeitpunkt(z).toLocaleString('de-DE',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'})+' Uhr';
const hole=f=>fetch(f+'?'+Date.now()).then(r=>r.ok?r.json():null).catch(()=>null);
const platz=(n,h,luecke=8)=>Array(n).fill(`<span class="lade" style="height:${h}px;margin-bottom:${luecke}px"></span>`).join('');
const leer=(titel,text='')=>`<div class="leer"><b>${titel}</b>${text?`<span>${text}</span>`:''}</div>`;

/* Hell und dunkel. Seiten mit Zeichnungen hängen neuZeichnen ein. */
const seite=document.currentScript.dataset.seite||'';
const dunkel=()=>{const t=document.documentElement.dataset.theme;return t?t==='dark':matchMedia('(prefers-color-scheme:dark)').matches};
function farben(){let m=$('meta[name=theme-color]');if(!m){m=document.createElement('meta');m.name='theme-color';document.head.append(m)}m.content=css('--bg');if(window.neuZeichnen)neuZeichnen()}
function ansicht(){const t=dunkel()?'light':'dark';document.documentElement.dataset.theme=t;try{localStorage.setItem('ta_theme',t)}catch(e){}farben()}
try{const t=localStorage.getItem('ta_theme');if(t)document.documentElement.dataset.theme=t}catch(e){}
matchMedia('(prefers-color-scheme:dark)').addEventListener('change',farben);
document.currentScript.insertAdjacentHTML('beforebegin',`<header class="kopf"><a class="logo" href="./" aria-label="Lynkeus, Startseite"><b>LYNKEUS</b><em>Er sah, was unter der Oberfläche lag.</em></a><button class="licht" onclick="ansicht()" aria-label="Helle oder dunkle Ansicht" title="Hell oder dunkel"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="8"/><path d="M10 2a8 8 0 0 1 0 16z" fill="currentColor"/></svg></button></header><nav class="menue" aria-label="Hauptmenü">${[['News','news.html'],['Depots','app.html#depots'],['Watchlist','app.html#liste'],['Fonds','fonds.html']].map(([n,u])=>`<a href="${u}">${n}</a>`).join('')}</nav>`);
function aktiv(name){document.querySelectorAll('.menue a').forEach(a=>{const an=a.textContent===name;a.classList.toggle('an',an);an?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current')})}
aktiv(seite);farben();

/* Kleine Kurslinie mit Punkt am letzten Wert, bei Bedarf mit gestricheltem Startwert */
function linie(cv,werte,start){const r=devicePixelRatio||1,w=cv.clientWidth,h=cv.clientHeight;if(!w||werte.length<2)return;cv.width=w*r;cv.height=h*r;const g=cv.getContext('2d');g.scale(r,r);
 const alle=start==null?werte:[...werte,start],lo=Math.min(...alle),hi=Math.max(...alle),y=v=>hi===lo?h/2:h-3-(v-lo)/(hi-lo)*(h-6),x=i=>1+i/(werte.length-1)*(w-5);
 if(start!=null){g.strokeStyle=css('--mut');g.setLineDash([3,3]);g.beginPath();g.moveTo(0,y(start));g.lineTo(w,y(start));g.stroke();g.setLineDash([])}
 g.strokeStyle=g.fillStyle=css('--fg');g.lineWidth=1.4;g.lineJoin='round';g.beginPath();werte.forEach((v,i)=>i?g.lineTo(x(i),y(v)):g.moveTo(x(i),y(v)));g.stroke();g.beginPath();g.arc(x(werte.length-1),y(werte.at(-1)),2,0,7);g.fill()}

/* Firmennamen ohne Rechtsform, Branchen auf Deutsch. Unbekannte Branchen bleiben, wie sie sind. */
const kn=n=>{let a;n=String(n).replace(/( Compan(y|ies))? \(The\)$/,'').replace(/^(\w+) \(Eli\)$/,'Eli $1').replace(/( Inc\.| Corporation)? \(Class ([A-C])\)$/,' $2');do{a=n;n=n.replace(/[ ,]+(AG & Co\. KGaA|SE & Co\. KGaA|& Co\. KGaA|KGaA|AG|SE|Holding|Stiftung|Inc\.?|Incorporated|Corporation|Corp\.?|plc|N\.V\.|S\.A\.)$/,'')}while(n!==a);return n};
/* Namen aus Meldungen an die SEC stehen oft ganz in Großbuchstaben */
const lesbar=n=>/[a-z]/.test(n)?String(n):String(n).toLowerCase().replace(/(^|[ .&-])([a-z])/g,(x,a,b)=>a+b.toUpperCase()).replace(/\b(Llc|Lp|Usa)\b/g,x=>x.toUpperCase());
const BRANCHEN={'academic publishing':'Verlag','aerospace & defence':'Luftfahrt & Rüstung','agriculture, biotechnology':'Agrar & Biotechnik',airlines:'Fluglinien','airport operator':'Flughafen',apparel:'Mode',automotive:'Auto',banking:'Banken','basic materials':'Grundstoffe',biotech:'Biotechnik',biotechnology:'Biotechnik','car rental':'Autovermietung',chemicals:'Chemie',chemistry:'Chemie','clothing, accessories':'Mode','communication services':'Kommunikation','computer hardware':'Computer',conglomerate:'Mischkonzern',construction:'Bau','construction equipment':'Baumaschinen','construction materials':'Baustoffe','consumer cyclical':'Konsum','consumer defensive':'Basiskonsum','consumer goods':'Konsumgüter',cosmetics:'Kosmetik',defence:'Rüstung','delivery service':'Lieferdienst',distribution:'Großhandel','e-commerce':'Onlinehandel','electrical engineering':'Elektrotechnik',energy:'Energie','energy technology':'Energietechnik',engineering:'Maschinenbau','engineering, medical technology':'Medizintechnik','financial services':'Finanzen','food processing':'Nahrungsmittel','handling equipment':'Fördertechnik',healthcare:'Gesundheit',holding:'Beteiligungen','holding, retail':'Handel',industrials:'Industrie',industry:'Industrie','information security':'IT-Sicherheit',insurance:'Versicherung','intralogistics, mechanical engineering':'Fördertechnik','investment management':'Vermögensverwaltung','iron and steel':'Stahl',it:'IT','it and consulting':'IT & Beratung','it services':'IT','leisure-events':'Veranstaltungen',logistics:'Logistik',machinery:'Maschinenbau',manufacturing:'Industrie','meal kit':'Kochboxen','mechanical engineering':'Maschinenbau',media:'Medien','medical equipment':'Medizintechnik','medical technology':'Medizintechnik',metals:'Metalle','mining (fertilizer and salt)':'Bergbau',packaging:'Verpackung','personnel and training services':'Personal & Weiterbildung',pharmaceuticals:'Pharma',pharmacy:'Apotheken',printing:'Druck','private equity':'Beteiligungen','rail infrastructure':'Bahntechnik','real estate':'Immobilien','renewable energy':'Erneuerbare Energie','semiconductor industry':'Halbleiter',semiconductors:'Halbleiter','solar energy':'Solarenergie',sports:'Sport','sports equipment':'Sportartikel','steel and metal distribution':'Stahlhandel',technology:'Technik',telecommunication:'Telekommunikation','telecommunications equipment':'Netztechnik',tourism:'Reisen',utilities:'Versorger','waste management':'Entsorgung','wind energy':'Windenergie'};
const br=s=>BRANCHEN[String(s||'').toLowerCase()]||s||'';
