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
         "alerts": [], "events": [], "errors": []}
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
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Estado do Mundo OSINT</title>
<style>
body{font-family:system-ui,sans-serif;background:#0b1220;color:#e6edf3;margin:0;padding:16px}
h1{font-size:22px;margin:0 0 4px}.sub{color:#8b98a9;font-size:13px;margin-bottom:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));gap:14px}
.card{background:#121c2e;border:1px solid #22314d;border-radius:12px;padding:14px}
.card h2{font-size:15px;margin:0 0 10px;color:#7ee0a3}
a{color:#9ecbff;text-decoration:none}a:hover{text-decoration:underline}
li{margin:6px 0;font-size:14px;line-height:1.35}ul{padding-left:18px;margin:0}
.mag{font-weight:700}.m6{color:#ff7b72}.m5{color:#ffa657}.small{color:#8b98a9;font-size:12px}
table{width:100%;border-collapse:collapse;font-size:14px}td{padding:4px 0}
.up{color:#7ee0a3}.down{color:#ff7b72}.err{color:#ffa657;font-size:12px}
.big{font-size:52px;font-weight:800;line-height:1}.bar{height:10px;background:#22314d;border-radius:6px;overflow:hidden;margin:8px 0}
.bar i{display:block;height:100%;background:linear-gradient(90deg,#7ee0a3,#ffa657,#ff7b72)}
.filters button{background:#1a2942;color:#e6edf3;border:1px solid #2c4066;border-radius:16px;padding:5px 12px;margin:0 4px 8px 0;cursor:pointer}
.filters button.on{background:#2563eb;border-color:#2563eb}
canvas{width:100%;height:auto;background:#0e1830;border-radius:8px}
.legend{font-size:12px;color:#8b98a9;margin-top:6px}
</style></head><body>
<h1>Estado do Mundo OSINT</h1><div class="sub" id="sub">A carregar…</div>
<div class="grid">
<div class="card"><h2>Índice de tensão global</h2><div class="big" id="tindex">–</div>
<div id="tlevel"></div><div class="bar"><i id="tbar" style="width:0%"></i></div><ul id="tparts"></ul>
<p class="small">Índice simples e transparente, calculado só dos dados abaixo. Não é uma previsão.</p></div>
<div class="card" style="grid-column:span 2"><h2>Mapa mundial de eventos</h2>
<canvas id="map" width="960" height="480"></canvas>
<div class="legend"><span style="color:#ffa657">●</span> sismos (tamanho = magnitude) · <span style="color:#ff7b72">●</span> alertas GDACS · <span style="color:#7ee0a3">●</span> eventos naturais NASA EONET</div></div>
<div class="card" style="grid-column:span 2"><h2>Manchetes, últimas 24 h</h2>
<div class="filters" id="filters"></div><ul id="news"></ul></div>
<div class="card"><h2>Sismos M4.5+ (USGS)</h2><ul id="quakes"></ul></div>
<div class="card"><h2>Alertas de desastre (GDACS)</h2><ul id="alerts"></ul></div>
<div class="card"><h2>Eventos naturais (NASA EONET)</h2><ul id="events"></ul></div>
<div class="card"><h2>Mercados e energia</h2><table id="markets"></table></div>
<div class="card"><h2>Vulnerabilidades exploradas (CISA KEV)</h2><ul id="cyber"></ul></div>
</div><p class="err" id="errors"></p>
<script>
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let DATA=null, CAT='Todas';
function drawMap(d){
 const cv=document.getElementById('map'),x=cv.getContext('2d');
 x.fillStyle='#0e1830';x.fillRect(0,0,960,480);
 x.strokeStyle='#22314d';x.lineWidth=1;
 for(let lon=-180;lon<=180;lon+=30){const px=(lon+180)/360*960;x.beginPath();x.moveTo(px,0);x.lineTo(px,480);x.stroke();}
 for(let lat=-60;lat<=90;lat+=30){const py=(90-lat)/180*480;x.beginPath();x.moveTo(0,py);x.lineTo(960,py);x.stroke();}
 const dot=(lat,lon,r,color)=>{if(lat==null||lon==null)return;const px=(lon+180)/360*960,py=(90-lat)/180*480;
  x.fillStyle=color;x.globalAlpha=.85;x.beginPath();x.arc(px,py,r,0,7);x.fill();x.globalAlpha=1;};
 d.events.forEach(e=>dot(e.lat,e.lon,3,'#7ee0a3'));
 d.alerts.forEach(a=>dot(a.lat,a.lon,5,'#ff7b72'));
 d.quakes.forEach(q=>dot(q.lat,q.lon,Math.max(2,(q.mag-4)*3),'#ffa657'));
}
function renderNews(){
 const cats=['Todas',...new Set(DATA.news.map(n=>n.cat))];
 document.getElementById('filters').innerHTML=cats.map(c=>`<button class="${c===CAT?'on':''}" onclick="CAT='${c}';renderNews()">${c}</button>`).join('');
 const list=DATA.news.filter(n=>CAT==='Todas'||n.cat===CAT).slice(0,30);
 document.getElementById('news').innerHTML=list.map(n=>`<li><a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(n.title)}</a> <span class="small">${esc(n.cat)} · ${esc(n.domain||'')} ${esc(n.country||'')}</span></li>`).join('')||'<li>Sem manchetes nesta categoria.</li>';
}
async function load(){
 DATA=await (await fetch('/api')).json();const d=DATA;
 document.getElementById('sub').textContent='Atualizado: '+(d.updated?new Date(d.updated).toLocaleString('pt-PT'):'—')+' · fontes públicas, sem chaves de API · recolha de 30 em 30 minutos no Pi';
 const t=d.tension||{index:0,level:'—',parts:{}};
 document.getElementById('tindex').textContent=t.index;
 document.getElementById('tlevel').textContent='Nível: '+t.level+' (0 a 100)';
 document.getElementById('tbar').style.width=t.index+'%';
 document.getElementById('tparts').innerHTML=Object.entries(t.parts).map(([k,v])=>`<li>${esc(k)}: <b>${v}</b></li>`).join('');
 drawMap(d);renderNews();
 document.getElementById('quakes').innerHTML=d.quakes.slice(0,20).map(q=>`<li><span class="mag ${q.mag>=6?'m6':q.mag>=5?'m5':''}">M${q.mag}</span> <a href="${esc(q.url)}" target="_blank" rel="noopener">${esc(q.place)}</a>${q.tsunami?' <b>TSUNAMI</b>':''} <span class="small">${new Date(q.time).toLocaleString('pt-PT')}</span></li>`).join('')||'<li>Sem sismos registados.</li>';
 document.getElementById('alerts').innerHTML=d.alerts.slice(0,20).map(a=>`<li><span class="${a.level.toLowerCase()==='red'?'m6':'m5'}"><b>${esc(a.level)}</b></span> <a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.title)}</a></li>`).join('')||'<li>Sem alertas.</li>';
 document.getElementById('events').innerHTML=d.events.slice(0,20).map(e=>`<li><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title)}</a> <span class="small">${esc(e.cat)}</span></li>`).join('')||'<li>Sem eventos.</li>';
 document.getElementById('markets').innerHTML=d.markets.map(m=>{const ch=m.open?((m.close-m.open)/m.open*100):null;return `<tr><td>${esc(m.name)}</td><td style="text-align:right">${m.close.toLocaleString('pt-PT')}</td><td style="text-align:right" class="${ch>=0?'up':'down'}">${ch===null?'':(ch>=0?'+':'')+ch.toFixed(2)+'%'}</td></tr>`}).join('')||'<tr><td>Sem dados.</td></tr>';
 document.getElementById('cyber').innerHTML=d.cyber.map(c=>`<li><b>${esc(c.cve)}</b> ${esc(c.vendor)}: ${esc(c.name)}${c.ransomware?' <span class="m6">ransomware</span>':''} <span class="small">${esc(c.added)}</span></li>`).join('')||'<li>Sem dados.</li>';
 document.getElementById('errors').textContent=d.errors.length?('Fontes com falha nesta recolha: '+d.errors.join(' · ')):'';
}
load();setInterval(load,300000);
</script></body></html>"""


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
