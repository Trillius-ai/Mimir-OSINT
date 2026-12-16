#!/usr/bin/env python3
"""Estado do Mundo OSINT no Pi: fontes públicas, sem chaves de API."""
import json
import os
import re
import threading
import time
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CACHE_FILE = "/data/cache.json"
state = {"updated": None, "quakes": [], "news": [], "markets": [], "cyber": [],
         "alerts": [], "events": [], "errors": [], "history": []}
lock = threading.Lock()
CATS = {
    "Conflito": r"war|conflict|attack|missile|drone|ceasefire|invasion|troops|bomb|airstrike|guerra|ataque",
    "Política": r"election|president|government|minister|parliament|coup|summit|sanction|elei|governo",
    "Desastre": r"earthquake|flood|storm|hurricane|wildfire|tsunami|volcano|drought|sismo|incêndio|cheia",
    "Economia": r"oil|gas|market|inflation|trade|tariff|bank|petróleo|mercado|inflação",
    "Humanitário": r"refugee|famine|aid|hunger|displaced|humanitarian|refugiado|fome|ajuda",
}


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "osint-mundo/2.0 (uso pessoal)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def fetch_json(url, timeout=25):
    return json.loads(fetch(url, timeout))


def categorize(title):
    for cat, pat in CATS.items():
        if re.search(pat, title, re.I):
            return cat
    return "Geral"


def collect():
    errors = []
    quakes, news, markets, cyber, alerts, events = [], [], [], [], [], []
    try:
        d = fetch_json("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson")
        for f in d.get("features", [])[:40]:
            p, c = f["properties"], f["geometry"]["coordinates"]
            quakes.append({"mag": p["mag"], "place": p["place"], "lat": c[1], "lon": c[0],
                           "time": datetime.fromtimestamp(p["time"] / 1000, timezone.utc).isoformat(),
                           "url": p["url"], "tsunami": bool(p.get("tsunami"))})
    except Exception as e:
        errors.append(f"USGS: {e}")
    try:
        q = "(war OR conflict OR crisis OR attack OR protest OR coup OR ceasefire OR earthquake OR flood)"
        d = fetch_json("https://api.gdeltproject.org/api/v2/doc/doc?query=" + urllib.request.quote(q)
                       + "&mode=ArtList&maxrecords=60&format=json&timespan=24h&sort=DateDesc", timeout=40)
        seen = set()
        for a in d.get("articles", []):
            t = (a.get("title") or "").strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                news.append({"title": t, "url": a.get("url"), "domain": a.get("domain"),
                             "country": a.get("sourcecountry") or "", "cat": categorize(t)})
    except Exception as e:
        errors.append(f"GDELT: {e}")
    if len(news) < 10:
        for feed, domain in [("https://www.aljazeera.com/xml/rss/all.xml", "aljazeera.com"),
                             ("https://news.un.org/feed/subscribe/en/news/all/rss.xml", "news.un.org"),
                             ("https://feeds.bbci.co.uk/news/world/rss.xml", "bbc.com")]:
            try:
                xml = fetch(feed, timeout=20)
                for item in re.findall(r"<item>(.*?)</item>", xml, re.S)[:20]:
                    t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, re.S)
                    link = re.search(r"<link>(.*?)</link>", item, re.S)
                    if t and link:
                        title = re.sub(r"<[^>]+>", "", t.group(1)).strip()
                        news.append({"title": title, "url": link.group(1).strip(),
                                     "domain": domain, "country": "", "cat": categorize(title)})
            except Exception as e:
                errors.append(f"RSS {domain}: {e}")
    news = news[:60]
    try:
        xml = fetch("https://www.gdacs.org/xml/rss.xml", timeout=25)
        for item in re.findall(r"<item>(.*?)</item>", xml, re.S)[:25]:
            t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, re.S)
            link = re.search(r"<link>(.*?)</link>", item, re.S)
            lat = re.search(r"<geo:lat>(.*?)</geo:lat>", item)
            lon = re.search(r"<geo:long>(.*?)</geo:long>", item)
            level = re.search(r"<gdacs:alertlevel>(.*?)</gdacs:alertlevel>", item)
            if t:
                alerts.append({"title": re.sub(r"<[^>]+>", "", t.group(1)).strip(),
                               "url": link.group(1).strip() if link else "",
                               "level": level.group(1) if level else "",
                               "lat": float(lat.group(1)) if lat else None,
                               "lon": float(lon.group(1)) if lon else None})
    except Exception as e:
        errors.append(f"GDACS: {e}")
    try:
        d = fetch_json("https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=30", timeout=30)
        for ev in d.get("events", []):
            geo = (ev.get("geometry") or [{}])[-1]
            coords = geo.get("coordinates") or [None, None]
            if isinstance(coords[0], list):
                coords = coords[0]
            events.append({"title": ev["title"], "cat": ev["categories"][0]["title"],
                           "lon": coords[0], "lat": coords[1], "url": ev.get("link", "")})
    except Exception as e:
        errors.append(f"EONET: {e}")
    for symbol, name in [("^GSPC", "S&P 500"), ("^DJI", "Dow Jones"), ("^IXIC", "Nasdaq"),
                         ("CL=F", "Petróleo WTI"), ("GC=F", "Ouro"), ("EURUSD=X", "EUR/USD"),
                         ("BTC-USD", "Bitcoin")]:
        try:
            d = fetch_json("https://query1.finance.yahoo.com/v8/finance/chart/"
                           + urllib.request.quote(symbol) + "?range=1d&interval=1d", timeout=15)
            meta = d["chart"]["result"][0]["meta"]
            markets.append({"name": name, "close": meta["regularMarketPrice"],
                            "open": meta.get("chartPreviousClose") or meta.get("previousClose")})
        except Exception as e:
            errors.append(f"Mercados {name}: {e}")
    try:
        d = fetch_json("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", timeout=30)
        for v in sorted(d.get("vulnerabilities", []), key=lambda v: v.get("dateAdded", ""), reverse=True)[:10]:
            cyber.append({"cve": v["cveID"], "name": v["vulnerabilityName"], "vendor": v["vendorProject"],
                          "added": v["dateAdded"], "ransomware": v.get("knownRansomwareCampaignUse") == "Known"})
    except Exception as e:
        errors.append(f"CISA: {e}")
    # Índice de tensão transparente, 0 a 100
    conflict = sum(1 for n in news if n["cat"] == "Conflito")
    strong = sum(1 for q in quakes if q["mag"] >= 6)
    orange_red = sum(1 for a in alerts if a["level"].lower() in ("orange", "red"))
    drops = []
    for m in markets[:3]:
        if m["open"]:
            drops.append(max(0.0, -(m["close"] - m["open"]) / m["open"] * 100))
    parts = {
        "Conflitos nas manchetes": min(35, conflict * 1.6),
        "Desastres e alertas": min(30, strong * 8 + orange_red * 4 + len(events) * 0.3),
        "Mercados em queda": min(20, (sum(drops) / len(drops) if drops else 0) * 8),
        "Cibersegurança": min(15, sum(1 for c in cyber if c["ransomware"]) * 3 + len(cyber) * 0.5),
    }
    index = round(sum(parts.values()))
    level = "Baixo" if index < 25 else "Moderado" if index < 45 else "Elevado" if index < 65 else "Severo"
    with lock:
        for key, val in [("quakes", quakes), ("news", news), ("markets", markets),
                         ("cyber", cyber), ("alerts", alerts), ("events", events)]:
            if val:
                state[key] = val
        state["tension"] = {"index": index, "level": level, "parts": {k: round(v, 1) for k, v in parts.items()}}
        state["errors"] = errors
        hist = state.get("history") or []
        hist.append({"t": datetime.now(timezone.utc).isoformat(), "index": index})
        state["history"] = hist[-500:]
        state["updated"] = datetime.now(timezone.utc).isoformat()
        try:
            os.makedirs("/data", exist_ok=True)
            with open(CACHE_FILE, "w") as f:
                json.dump(state, f)
        except OSError:
            pass


def loop():
    try:
        with open(CACHE_FILE) as f:
            state.update(json.load(f))
    except Exception:
        pass
    while True:
        try:
            collect()
        except Exception:
            pass
        time.sleep(1800)


PAGE = r"""<!doctype html><html lang="pt"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#020806">
<title>ESTADO DO MUNDO // OSINT</title>
<style>
:root{--bg:#020806;--panel:#04120c;--panel2:#061a10;--line:#0f3d26;--txt:#c8f7d8;--mut:#5f9c78;--acc:#00ff88;--cyan:#00e5ff;--warn:#ffb300;--bad:#ff3355}
*{box-sizing:border-box}
body{font-family:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--bg);color:var(--txt);margin:0;padding:0 14px 36px;
background-image:radial-gradient(900px 420px at 50% -8%,rgba(0,255,136,.14),transparent 60%),repeating-linear-gradient(0deg,rgba(0,255,136,.025) 0 1px,transparent 1px 3px)}
.wrap{max-width:1320px;margin:0 auto}
header{position:sticky;top:0;z-index:9;background:rgba(2,8,6,.92);backdrop-filter:blur(6px);border-bottom:1px solid var(--line);padding:14px 0 0}
h1{font-size:22px;margin:0;letter-spacing:2px;color:var(--acc);text-shadow:0 0 12px rgba(0,255,136,.65)}
h1 .cur{animation:blink 1.1s steps(1) infinite}
@keyframes blink{50%{opacity:0}}
.sub{color:var(--mut);font-size:12px;margin:5px 0 12px}
.headrow{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}
.refresh{background:transparent;color:var(--acc);border:1px solid var(--acc);border-radius:4px;padding:10px 16px;font:inherit;font-size:13px;cursor:pointer;min-height:44px;box-shadow:0 0 10px rgba(0,255,136,.25) inset}
.refresh:hover{background:rgba(0,255,136,.12)}
.tabs{display:flex;gap:4px;overflow-x:auto;scrollbar-width:none}
.tabs button{flex:0 0 auto;background:transparent;color:var(--mut);border:1px solid transparent;border-bottom:0;border-radius:6px 6px 0 0;padding:11px 18px;font:inherit;font-size:13px;letter-spacing:1px;cursor:pointer;min-height:46px;text-transform:uppercase}
.tabs button.on{color:var(--acc);background:var(--panel);border-color:var(--line);box-shadow:0 -4px 14px rgba(0,255,136,.18)}
.panel{display:none;padding-top:16px}.panel.on{display:block}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:14px}
.stat{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:12px;clip-path:polygon(0 0,calc(100% - 14px) 0,100% 14px,100% 100%,0 100%)}
.stat b{display:block;font-size:26px;color:var(--acc);text-shadow:0 0 10px rgba(0,255,136,.5)}
.stat span{color:var(--mut);font-size:11px;text-transform:uppercase;letter-spacing:1px}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.card{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:6px;padding:16px;min-width:0;box-shadow:0 0 18px rgba(0,255,136,.06)}
.card h2{font-size:13px;margin:0 0 12px;color:var(--cyan);letter-spacing:2px;text-transform:uppercase}
.card h2::before{content:"▸ ";color:var(--acc)}
.span2{grid-column:span 2}.span3{grid-column:span 3}
a{color:#8affc1;text-decoration:none}a:hover{color:var(--cyan);text-shadow:0 0 8px rgba(0,229,255,.6)}
li{margin:8px 0;font-size:13.5px;line-height:1.45;overflow-wrap:anywhere}ul{padding-left:16px;margin:0}
.mag{font-weight:700}.m6{color:var(--bad)}.m5{color:var(--warn)}.small{color:var(--mut);font-size:11.5px}
table{width:100%;border-collapse:collapse;font-size:14px}td{padding:7px 0;border-bottom:1px dashed var(--line)}
.up{color:var(--acc)}.down{color:var(--bad)}.err{color:var(--warn);font-size:12px}
.big{font-size:64px;font-weight:800;line-height:1;color:var(--acc);text-shadow:0 0 22px rgba(0,255,136,.7)}
.bar{height:12px;background:#03240f;border:1px solid var(--line);border-radius:3px;overflow:hidden;margin:12px 0}
.bar i{display:block;height:100%;background:repeating-linear-gradient(90deg,var(--acc) 0 10px,#00c96a 10px 12px);box-shadow:0 0 14px rgba(0,255,136,.8);transition:width .6s}
.filters{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}
.filters button{background:transparent;color:var(--mut);border:1px solid var(--line);border-radius:3px;padding:8px 14px;cursor:pointer;font:inherit;font-size:12.5px;min-height:40px;text-transform:uppercase;letter-spacing:1px}
.filters button.on{background:rgba(0,255,136,.15);color:var(--acc);border-color:var(--acc)}
input[type=search]{width:100%;padding:12px 14px;border-radius:4px;border:1px solid var(--line);background:#02100a;color:var(--txt);font:inherit;font-size:15px;margin-bottom:12px}
input[type=search]:focus{outline:1px solid var(--acc)}
canvas{width:100%;height:auto;display:block;border-radius:4px;background:#02100a;border:1px solid var(--line)}
.legend{font-size:12px;color:var(--mut);margin-top:8px}
@media (max-width:1000px){.grid{grid-template-columns:repeat(2,1fr)}.span3{grid-column:span 2}}
@media (max-width:640px){
 body{padding:0 9px 26px}h1{font-size:16px}
 .grid{grid-template-columns:1fr}.span2,.span3{grid-column:span 1}
 .stats{grid-template-columns:repeat(2,1fr)}.big{font-size:48px}
 .tabs button{padding:11px 12px;font-size:12px}.refresh{width:100%}
 li{font-size:14px}
}
</style></head><body><div class="wrap">
<header>
<div class="headrow"><div><h1>&gt; ESTADO_DO_MUNDO // OSINT<span class="cur">_</span></h1><div class="sub" id="sub">A ligar às fontes…</div></div>
<button class="refresh" onclick="load()">[ ATUALIZAR ]</button></div>
<div class="tabs" id="tabs">
<button data-tab="geral" class="on" onclick="tab('geral')">Visão geral</button>
<button data-tab="noticias" onclick="tab('noticias')">Manchetes</button>
<button data-tab="desastres" onclick="tab('desastres')">Desastres</button>
<button data-tab="mercados" onclick="tab('mercados')">Mercados</button>
<button data-tab="ciber" onclick="tab('ciber')">Cibersegurança</button>
</div></header>

<section class="panel on" id="panel-geral">
<div class="stats" id="stats"></div>
<div class="grid">
<div class="card"><h2>Índice de tensão global</h2><div class="big" id="tindex">--</div>
<div id="tlevel"></div><div class="bar"><i id="tbar" style="width:0%"></i></div><ul id="tparts"></ul>
<canvas id="spark" width="600" height="90" style="margin-top:12px"></canvas>
<p class="small">Evolução do índice nas recolhas guardadas. Índice transparente, calculado só dos dados recolhidos. Não é uma previsão.</p></div>
<div class="card span2"><h2>Mapa mundial de eventos</h2>
<canvas id="map" width="960" height="480"></canvas>
<div class="legend"><span style="color:#ffb300">●</span> sismos (tamanho = magnitude) · <span style="color:#ff3355">●</span> alertas GDACS · <span style="color:#00ff88">●</span> eventos naturais NASA EONET</div></div>
</div></section>

<section class="panel" id="panel-noticias">
<div class="card"><h2>Manchetes // últimas 24 h</h2>
<input type="search" id="q" placeholder="> pesquisar manchetes…" oninput="renderNews()">
<div class="filters" id="filters"></div><ul id="news"></ul></div>
</section>

<section class="panel" id="panel-desastres">
<div class="grid">
<div class="card"><h2>Sismos M4.5+ // USGS</h2><ul id="quakes"></ul></div>
<div class="card"><h2>Alertas // GDACS</h2><ul id="alerts"></ul></div>
<div class="card"><h2>Eventos naturais // NASA EONET</h2><ul id="events"></ul></div>
</div></section>

<section class="panel" id="panel-mercados">
<div class="grid"><div class="card span2"><h2>Mercados e energia</h2><table id="markets"></table></div></div>
</section>

<section class="panel" id="panel-ciber">
<div class="card"><h2>Vulnerabilidades exploradas // CISA KEV</h2><ul id="cyber"></ul></div>
</section>

<p class="err" id="errors"></p>
</div>
<script>
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let DATA=null,CAT='Todas';
function tab(id){
 document.querySelectorAll('.tabs button').forEach(b=>b.classList.toggle('on',b.dataset.tab===id));
 document.querySelectorAll('.panel').forEach(p=>p.classList.toggle('on',p.id==='panel-'+id));
 location.hash=id;window.scrollTo({top:0});
}
function rel(iso){if(!iso)return'—';const m=Math.round((Date.now()-new Date(iso))/60000);
 return m<1?'agora mesmo':m<60?`há ${m} min`:m<1440?`há ${Math.round(m/60)} h`:`há ${Math.round(m/1440)} dias`;}
function drawMap(d){
 const cv=document.getElementById('map'),x=cv.getContext('2d'),W=cv.width,H=cv.height;
 x.fillStyle='#02100a';x.fillRect(0,0,W,H);x.strokeStyle='rgba(0,255,136,.16)';
 for(let lon=-180;lon<=180;lon+=30){const px=(lon+180)/360*W;x.beginPath();x.moveTo(px,0);x.lineTo(px,H);x.stroke();}
 for(let lat=-60;lat<=90;lat+=30){const py=(90-lat)/180*H;x.beginPath();x.moveTo(0,py);x.lineTo(W,py);x.stroke();}
 const dot=(lat,lon,r,color)=>{if(lat==null||lon==null)return;const px=(lon+180)/360*W,py=(90-lat)/180*H;
  x.fillStyle=color;x.shadowColor=color;x.shadowBlur=9;x.globalAlpha=.9;x.beginPath();x.arc(px,py,r,0,7);x.fill();x.shadowBlur=0;x.globalAlpha=1;};
 d.events.forEach(e=>dot(e.lat,e.lon,3,'#00ff88'));
 d.alerts.forEach(a=>dot(a.lat,a.lon,5,'#ff3355'));
 d.quakes.forEach(q=>dot(q.lat,q.lon,Math.max(2,(q.mag-4)*3),'#ffb300'));
}
function drawSpark(hist){
 const cv=document.getElementById('spark'),x=cv.getContext('2d');x.clearRect(0,0,600,90);
 if(!hist||hist.length<2){x.fillStyle='#5f9c78';x.font='13px monospace';x.fillText('> histórico a começar…',6,48);return;}
 const vals=hist.map(h=>h.index),mx=Math.max(60,...vals),mn=Math.min(0,...vals);
 x.strokeStyle='#00ff88';x.lineWidth=2.5;x.shadowColor='#00ff88';x.shadowBlur=8;x.beginPath();
 vals.forEach((v,i)=>{const px=i/(vals.length-1)*590+5,py=84-(v-mn)/(mx-mn)*76;i?x.lineTo(px,py):x.moveTo(px,py);});
 x.stroke();
}
function renderNews(){
 const cats=['Todas',...new Set(DATA.news.map(n=>n.cat))];
 document.getElementById('filters').innerHTML=cats.map(c=>`<button class="${c===CAT?'on':''}" onclick="CAT='${c}';renderNews()">${c}</button>`).join('');
 const q=(document.getElementById('q').value||'').toLowerCase();
 const list=DATA.news.filter(n=>(CAT==='Todas'||n.cat===CAT)&&(!q||n.title.toLowerCase().includes(q))).slice(0,40);
 document.getElementById('news').innerHTML=list.map(n=>`<li><a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(n.title)}</a> <span class="small">[${esc(n.cat)} · ${esc(n.domain||'')} ${esc(n.country||'')}]</span></li>`).join('')||'<li>Sem manchetes para este filtro.</li>';
}
async function load(){
 try{DATA=await (await fetch('/api')).json();}catch(e){document.getElementById('sub').textContent='> sem ligação ao Pi. A tentar outra vez…';return;}
 const d=DATA;
 document.getElementById('sub').textContent=`> atualizado ${rel(d.updated)} · ${d.updated?new Date(d.updated).toLocaleString('pt-PT'):'—'} · fontes públicas · recolha 30/30 min no Pi`;
 const strong=d.quakes.filter(q=>q.mag>=6).length;
 const red=d.alerts.filter(a=>['orange','red'].includes((a.level||'').toLowerCase())).length;
 const conflict=d.news.filter(n=>n.cat==='Conflito').length;
 document.getElementById('stats').innerHTML=[
  [d.tension?d.tension.index:'--','Índice de tensão'],[conflict,'Manchetes de conflito'],
  [d.quakes.length,'Sismos M4.5+'],[strong,'Sismos M6+'],
  [red,'Alertas laranja/vermelho'],[d.events.length,'Eventos naturais']]
  .map(([v,l])=>`<div class="stat"><b>${v}</b><span>${l}</span></div>`).join('');
 const t=d.tension||{index:0,level:'—',parts:{}};
 document.getElementById('tindex').textContent=t.index;
 document.getElementById('tlevel').textContent='NÍVEL: '+t.level.toUpperCase()+' // 0-100';
 document.getElementById('tbar').style.width=t.index+'%';
 document.getElementById('tparts').innerHTML=Object.entries(t.parts).map(([k,v])=>`<li>${esc(k)}: <b>${v}</b></li>`).join('');
 drawSpark(d.history);drawMap(d);renderNews();
 document.getElementById('quakes').innerHTML=d.quakes.slice(0,25).map(q=>`<li><span class="mag ${q.mag>=6?'m6':q.mag>=5?'m5':''}">M${q.mag}</span> <a href="${esc(q.url)}" target="_blank" rel="noopener">${esc(q.place)}</a>${q.tsunami?' <b class="m6">TSUNAMI</b>':''} <span class="small">${rel(q.time)}</span></li>`).join('')||'<li>Sem sismos registados.</li>';
 document.getElementById('alerts').innerHTML=d.alerts.slice(0,25).map(a=>`<li><span class="${(a.level||'').toLowerCase()==='red'?'m6':'m5'}"><b>${esc((a.level||'').toUpperCase())}</b></span> <a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.title)}</a></li>`).join('')||'<li>Sem alertas.</li>';
 document.getElementById('events').innerHTML=d.events.slice(0,25).map(e=>`<li><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title)}</a> <span class="small">[${esc(e.cat)}]</span></li>`).join('')||'<li>Sem eventos.</li>';
 document.getElementById('markets').innerHTML=d.markets.map(m=>{const ch=m.open?((m.close-m.open)/m.open*100):null;return `<tr><td>${esc(m.name)}</td><td style="text-align:right">${m.close.toLocaleString('pt-PT')}</td><td style="text-align:right" class="${ch>=0?'up':'down'}">${ch===null?'':(ch>=0?'▲ +':'▼ ')+ch.toFixed(2)+'%'}</td></tr>`}).join('')||'<tr><td>Sem dados.</td></tr>';
 document.getElementById('cyber').innerHTML=d.cyber.map(c=>`<li><b>${esc(c.cve)}</b> ${esc(c.vendor)}: ${esc(c.name)}${c.ransomware?' <span class="m6">[RANSOMWARE]</span>':''} <span class="small">${esc(c.added)}</span></li>`).join('')||'<li>Sem dados.</li>';
 document.getElementById('errors').textContent=d.errors.length?('> fontes com falha: '+d.errors.join(' · ')):'';
}
const start=(location.hash||'').slice(1);
if(['geral','noticias','desastres','mercados','ciber'].includes(start))tab(start);
load();setInterval(load,300000);
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api":
            with lock:
                body = json.dumps(state).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        elif self.path in ("/", "/index.html"):
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        else:
            self.send_response(404)
            body = b"not found"
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    threading.Thread(target=loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
