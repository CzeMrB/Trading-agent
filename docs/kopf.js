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
document.currentScript.insertAdjacentHTML('beforebegin',`<header class="kopf"><a class="logo" href="./" aria-label="Lynkeus, Startseite"><b>LYNKEUS</b><em>Er sah, was unter der Oberfläche lag.</em></a><a class="stimmung" href="app.html#liste"></a><button class="licht" onclick="ansicht()" aria-label="Helle oder dunkle Ansicht" title="Hell oder dunkel"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="10" cy="10" r="8"/><path d="M10 2a8 8 0 0 1 0 16z" fill="currentColor"/></svg></button></header><nav class="menue" aria-label="Hauptmenü">${[['News','news.html'],['Depots','app.html#depots'],['Watchlist','app.html#liste'],['Fonds','fonds.html']].map(([n,u])=>`<a href="${u}">${n}</a>`).join('')}</nav>`);
function aktiv(name){document.querySelectorAll('.menue a').forEach(a=>{const an=a.textContent===name;a.classList.toggle('an',an);an?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current')})}
aktiv(seite);farben();

/* Stimmung: Bär und Bulle in der Mitte des Kopfs, am Handy klein neben dem Logo. Der Wert (0 bis 100) kommt aus agent/stimmung.py.
   Ab 60 ist der Bulle schwarz, unter 40 der Bär, dazwischen beide. Der rote Punkt steht näher beim stärkeren Tier.
   Eigene Zeichnung, beide Tiere schauen nach rechts und stehen auf y=126. */
const BAER='<path d="M10 66C10 50 20 38 36 32C54 26 74 28 92 29C104 25 116 19 128 19C137 19 144 22 150 26C151 20 155 17 159 18C163 19 165 23 165 28C172 31 177 36 181 41C186 43 192 45 194 49C195 53 192 57 187 58C181 60 174 63 167 64C161 67 156 71 152 77C150 86 151 95 153 104L156 115C160 117 163 120 163 126H139C137 118 135 109 132 100C129 105 127 109 127 113L128 117C131 119 133 122 133 126H112C110 116 108 106 105 96C95 99 84 99 75 96C74 101 75 106 77 111L79 116C83 118 85 121 85 126H61C59 119 57 112 54 105C51 108 50 111 50 115C53 118 55 121 55 126H31C31 118 30 109 25 101C16 93 10 81 10 66Z"/><path class="ritz" d="M120 34C114 46 116 62 124 74M44 48C36 60 38 76 50 88M150 40C146 48 146 56 150 62"/>';
const BULLE='<path d="M17 39C24 33 36 33 48 35C66 38 84 36 98 28C108 21 118 15 129 16C140 17 148 24 155 31C157 26 160 23 165 22C173 21 180 16 183 7C188 18 184 29 173 33C177 38 180 45 183 53C186 59 190 64 189 70C188 76 181 79 175 77C169 74 163 72 158 70C155 77 152 84 148 90C147 97 148 104 148 111L152 122L152 126H139L137 113C136 106 134 100 131 95C128 100 127 106 127 112L129 122V126H116L115 112C114 104 113 98 110 93C98 97 86 96 74 91C71 96 70 100 71 105L75 114L77 126H65L61 113C58 108 56 104 55 99C52 103 49 106 48 109L50 119L52 126H40L36 111C35 107 35 104 34 100C27 92 20 82 18 70C16 60 15 50 16 45C11 51 10 60 10 70C10 78 9 86 5 93C2 86 3 79 5 72C6 60 8 46 17 39Z"/><path class="ritz" d="M112 30C108 42 110 56 118 68M126 88C120 82 116 76 114 70M40 48C36 58 38 72 48 82M157 44C154 50 154 57 158 63"/>';
function tiere(v,klein){const bu=v>=60,ba=v<40,t=(d,x,s,links,blass)=>`<g${blass?' class="blass"':''} transform="translate(${x} ${-126*s}) scale(${links?-s:s} ${s})">${d}</g>`;
 return !klein?t(BAER,-142,.5,0,bu)+t(BULLE,142,.5,1,ba)+`<circle cx="${((v-50)*.68).toFixed(1)}" cy="-8" r="5"/>`:bu?t(BULLE,27,.28,1):ba?t(BAER,-28,.28):t(BAER,-32,.16)+t(BULLE,32,.16,1)}
const bild=(x,b,h,f)=>`<svg viewBox="${x} ${-h} ${b} ${h}" width="${b}" height="${h}" aria-hidden="true">${f}</svg>`;
/* VIX als Skala, auf der die Tiere stehen. Links Panik unter dem Bären, rechts ruhig unter dem Bullen. */
const VIX=[['ruhig',20],['nervös',30],['Angst',40],['Panik',1/0]],vixWort=v=>VIX.find(x=>v<x[1])[0];
function skala(v){const x=a=>(135-(Math.max(10,Math.min(50,a))-10)*6.75).toFixed(1);let t='';
 for(let a=10;a<=50;a++)t+=`<path d="M${x(a)} 0V${a%10?a%5?-3.5:-6:-9}" stroke-width="${a%10?.8:1.3}"/>`;
 return `<path class="rand" d="M-142 0V-25Q-142 -29 -138 -29H138Q142 -29 142 -25V0"/><g class="striche">${t}</g>${VIX.map(([n],i)=>`<text x="${x(15+10*i)}" y="-15"${n===vixWort(v)?'':' class="grau"'}>${n}</text>`).join('')}<path class="zeiger" d="M${x(v)-4.5} 0L${x(v)} -13L${+x(v)+4.5} 0Z"/><text x="-150" y="-6" class="vor">VIX</text><text x="150" y="-6" class="nach">${nf(v,1)}</text>`}
/* Zeichnet Tiere und Skala, auch nach jedem Zwischenstand (live.js). Der gilt nur, wenn er neuer ist als der Tageslauf. Ohne VIX stehen die Tiere direkt auf der Linie. */
let SM=null;const mitSkala=matchMedia('(min-width:1000px)');
function stimmungZeichnen(){const s=SM;if(!s||s.wert==null)return;const el=$('.stimmung'),n={DE:'Deutschland',US:'USA'},wort=s.wert>=60?'Bulle':s.wert<40?'Bär':'Gemischt',[vk,vt0]=s.vix||[null,''],lj=window.kursJetzt&&kursJetzt('^VIX',vt0),l=lj&&(lj[2]>vt0||lj[3]>s.stand.replace(' ','T'))?lj:null,v=l?l[0]:vk;
 el.innerHTML=`<span class="gross">${v!=null&&mitSkala.matches?bild(-190,380,98,`<g transform="translate(0 -30) scale(.97)">${tiere(s.wert)}</g>`+skala(v)):bild(-146,292,66,tiere(s.wert))}</span><span class="mini">${bild(-37,74,34,tiere(s.wert,true))}</span><em>${wort}</em>`;
 const vt=v==null?'':`VIX ${nf(v,1)}, ${vixWort(v)}, Stand ${l?uhr(l[3])+'.':kurz(vt0)}`;
 el.title=`Stimmung: ${wort}, ${s.wert} von 100. Marktlage ${Object.entries(s.teile).map(([k,v])=>`${n[k]||k} ${v}`).join(', ')}.${s.woche==null?'':` Vor einer Woche ${s.woche} von 100.`} ${vt}`.trim();el.setAttribute('aria-label',el.title);
 const h=$('.vix');if(h){h.hidden=v==null;h.innerHTML=v==null?'':bild(-179,364,31,skala(v)+'<path class="rand" d="M-142 0H142"/>');h.title=vt;h.setAttribute('role','img');h.setAttribute('aria-label',vt)}}
mitSkala.addEventListener('change',stimmungZeichnen);document.addEventListener('DOMContentLoaded',stimmungZeichnen);
hole('stimmung.json').then(s=>{SM=s;stimmungZeichnen()});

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
