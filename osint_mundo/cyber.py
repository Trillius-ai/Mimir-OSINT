"""Pressão ciber mensurável: KEV, incidentes verificados, alegações.

Sem inventar impacto: cada linha é rotulada alegado/confirmado e com
confiança. Alegações de criminosos (ransomware.live) nunca são somadas
como incidentes confirmados; dinheiro só aparece quando a fonte o
divulga. IA/quântico é painel mensal de marcos verificáveis, sem pontos
diários de hype.
"""
import json
import math
import re
import statistics
import time
import urllib.request
from datetime import date, timedelta

from .fetch import fetch_json
from .operations import observe, origin

CRITICAL_ACTIVITIES = {"Financial Services", "Healthcare", "Energy & Utilities",
                       "Government & Defense", "Transportation", "Technology"}
# SIC críticos: banca/seguros 60-67, telecom 48, utilities 49, saúde 80.
CRITICAL_SIC = ("48", "49", "60", "61", "62", "63", "64", "65", "66", "67", "80")


def _soft(x, scale):
    return 1 - math.exp(-max(0.0, x) / scale) if scale else 0.0


def kev_stats(vulns, today=None):
    """Série completa KEV: novos 7/30d vs mediana semanal de 90 dias."""
    today = today or date.today()
    added = []
    for v in vulns or []:
        try:
            added.append((date.fromisoformat(v.get("dateAdded", "")), v))
        except ValueError:
            continue
    new7 = [v for d, v in added if 0 <= (today - d).days < 7]
    new30 = [v for d, v in added if 0 <= (today - d).days < 30]
    # Semanas completas anteriores à atual, dentro de 90 dias: baseline.
    weekly = []
    for w in range(1, 13):
        lo, hi = today - timedelta(days=7 * (w + 1)), today - timedelta(days=7 * w)
        weekly.append(sum(1 for d, _ in added if lo <= d < hi))
    baseline_week = statistics.median(weekly) if weekly else 0
    ratio = len(new7) / baseline_week if baseline_week else (1.0 if not new7 else 2.0)
    ransomware30 = sum(1 for v in new30
                       if v.get("knownRansomwareCampaignUse") == "Known")
    # Ratio 1 (semana normal) -> ~1 de 2 pontos; saturação suave, sem
    # "3 CVEs = máximo" do top-10 antigo.
    points = 2 * ratio / (1 + ratio)
    if new30:
        points = min(2.0, points + 0.3 * ransomware30 / len(new30))
    recent = sorted(added, key=lambda x: x[0], reverse=True)[:10]
    return {
        "total": len(added), "new7": len(new7), "new30": len(new30),
        "baseline_week": baseline_week, "ratio": round(ratio, 2),
        "ransomware30": ransomware30, "points": round(points, 2),
        "recent": [{"cve": v.get("cveID"), "name": v.get("vulnerabilityName"),
                    "vendor": v.get("vendorProject"), "added": v.get("dateAdded"),
                    "ransomware": v.get("knownRansomwareCampaignUse") == "Known"}
                   for _, v in recent],
    }


def parse_sec_hits(payload):
    """8-K Item 1.05: incidente material declarado pela própria empresa."""
    rows = []
    for hit in ((payload or {}).get("hits") or {}).get("hits") or []:
        src = hit.get("_source") or {}
        names = src.get("display_names") or []
        name = re.sub(r"\s*\(CIK.*$", "", names[0]) if names else "?"
        sics = [str(s) for s in src.get("sics") or []]
        critical = any(s.startswith(CRITICAL_SIC) for s in sics)
        rows.append({"company": name.title(), "date": src.get("file_date"),
                     "critical": critical, "status": "confirmado",
                     "source": "SEC 8-K Item 1.05", "confidence": "alta",
                     "sector": "crítico" if critical else "cotada EUA"})
    # Deduplicar empresa+data (exhibits do mesmo filing).
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: r["date"] or "", reverse=True):
        key = (r["company"].lower(), r["date"])
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def sec_points(incidents):
    weighted = sum(2.0 if r["critical"] else 1.0 for r in incidents)
    return round(3 * _soft(weighted, 4), 2)


def parse_ransomware_range(text, today=None):
    """Primeiros ~2 MB de posts.json (ordenado desc): ~35 dias.

    Alegações de grupos criminosos: rotuladas, deduplicadas, nunca
    tratadas como incidentes confirmados.
    """
    today = today or date.today()
    objs = re.findall(
        r'"post_title":\s*"(.*?)".*?"group_name":\s*"(.*?)".*?'
        r'"discovered":\s*"(\d{4}-\d{2}-\d{2}).*?"country":\s*"(.*?)".*?'
        r'"activity":\s*"(.*?)"', text or "", re.S)
    seen, rows = set(), []
    for title, group, discovered, country, activity in objs:
        key = (title.lower(), group.lower())
        if key in seen:
            continue
        seen.add(key)
        try:
            age = (today - date.fromisoformat(discovered)).days
        except ValueError:
            continue
        rows.append({"victim": title, "group": group, "date": discovered,
                     "country": country, "activity": activity, "age": age,
                     "critical": activity in CRITICAL_ACTIVITIES,
                     "status": "alegado", "source": "ransomware.live",
                     "confidence": "baixa"})
    crit7 = [r for r in rows if r["critical"] and 0 <= r["age"] < 7]
    crit30 = [r for r in rows if r["critical"] and 0 <= r["age"] < 30]
    prior = [r for r in rows if r["critical"] and 7 <= r["age"] < 30]
    baseline7 = len(prior) / (23 / 7) if prior else 0
    ratio = len(crit7) / baseline7 if baseline7 else 1.0
    fin30 = sum(1 for r in crit30 if r["activity"] == "Financial Services")
    points = round(2 * ratio / (1 + ratio), 2) if crit30 else 0.0
    return {"critical7": len(crit7), "critical30": len(crit30),
            "financial30": fin30, "baseline7": round(baseline7, 1),
            "ratio": round(ratio, 2), "points": points,
            "recent": [{k: r[k] for k in ("victim", "group", "date", "country",
                                           "activity", "status", "source",
                                           "confidence")}
                       for r in crit30[:10]]}


def ioda_points(ioda):
    """Disrupção observada com outlier limitado (log), máx. 1,5."""
    total = 0.0
    for row in ioda or []:
        score = row.get("score") or 0
        if score > 50000:
            total += min(2.0, math.log10(score / 50000 + 1))
    return round(1.5 * _soft(total, 2), 2)


def ai_points(ai):
    """Fraude IA verificada 90d: contagem, sem somar perdas incomparáveis."""
    n = (ai or {}).get("confirmed90") or 0
    return round(1.5 * _soft(n, 3), 2)


# Painel mensal IA/quântico: marcos verificáveis revistos à mão, com
# critérios de mudança material. Não entra no índice diário.
AI_QUANTUM_PANEL = {
    "reviewed": "2026-12-17",
    "quantum": [
        {"item": "Padrões PQC finais", "value": "FIPS 203/204/205 (ago 2024)",
         "source": "NIST", "confidence": "alta"},
        {"item": "Transição NIST", "value": "deprecar vulnerável após 2030, proibir após 2035",
         "source": "NIST IR 8547", "confidence": "alta"},
        {"item": "Critério material", "value": "qubits lógicos úteis sem post-selection, erro lógico/operação, recursos RSA-2048 revistos por pares",
         "source": "critério Mimir", "confidence": "—"},
        {"item": "Risco acionável", "value": "colher agora/decifrar depois: medir migração PQC híbrida, não prever data",
         "source": "NIST/ENISA", "confidence": "alta"},
    ],
    "ai_criteria": "Só incidentes confirmados de fraude/deepfake com fonte; "
                   "perdas só quando divulgadas e comparáveis; lançamentos "
                   "de modelos não contam como impacto.",
}


def _fetch_range(url, nbytes=2_097_152, timeout=30):
    req = urllib.request.Request(url, headers={
        "Range": f"bytes=0-{nbytes - 1}", "User-Agent": "Mimir-OSINT/1.0"})
    with observe("http", origin(url)) as operation:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return operation.payload(r.read(nbytes).decode("utf-8", "ignore"))


def collect_cyber_panel(state, errors, now_ts=None):
    """SEC + ransomware + IA com cache (6h/6h/24h) no estado."""
    now_ts = now_ts or time.time()
    panel = dict(state.get("cyber_panel") or {})
    today = date.today()
    if now_ts - panel.get("sec_fetched", 0) > 6 * 3600:
        try:
            start = (today - timedelta(days=30)).isoformat()
            url = ("https://efts.sec.gov/LATEST/search-index?q="
                   "%22Item%201.05%20Material%20Cybersecurity%20Incidents%22"
                   f"&forms=8-K&dateRange=custom&startdt={start}"
                   f"&enddt={today.isoformat()}")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mimir-OSINT research contact@example.com"})
            with observe("http", origin(url)) as operation:
                with urllib.request.urlopen(req, timeout=30) as r:
                    payload = operation.payload(json.loads(r.read()))
            panel["sec"] = parse_sec_hits(payload)[:15]
            panel["sec_fetched"] = now_ts
        except Exception as e:
            errors.append(f"SEC EDGAR: {e}")
    if now_ts - panel.get("ransom_fetched", 0) > 6 * 3600:
        try:
            panel["ransomware"] = parse_ransomware_range(
                _fetch_range("https://data.ransomware.live/posts.json"), today)
            panel["ransom_fetched"] = now_ts
        except Exception as e:
            errors.append(f"ransomware.live: {e}")
    if now_ts - panel.get("ai_fetched", 0) > 24 * 3600:
        try:
            year = today.year
            d = fetch_json(
                "https://impact.netarx.com/api/incidents?ai=Confirmed%20AI-enabled"
                f"&yearFrom={year - 1}&sort=date_desc&limit=50"
                "&fields=slug,title,date,loss_usd,sector,confidence", timeout=25)
            rows = []
            for r in d.get("results") or []:
                try:
                    y, m = int(str(r["date"])[:4]), int(str(r["date"])[5:7] or 1)
                    age_days = (today - date(y, m, 1)).days
                except (ValueError, KeyError):
                    continue
                if age_days <= 90:
                    rows.append({**r, "status": "confirmado",
                                 "source": "Netarx AI incidents (CC BY 4.0)",
                                 "confidence": r.get("confidence") or "média"})
            panel["ai"] = {"confirmed90": len(rows), "recent": rows[:8]}
            panel["ai_fetched"] = now_ts
        except Exception as e:
            errors.append(f"AI incidents: {e}")
    panel["ai_quantum"] = AI_QUANTUM_PANEL
    return panel


def cyber_points(kev, panel, ioda):
    """Pressão ciber 0-10: 3 verificados + 2 KEV + 2 alegações + 1,5
    disrupção + 1,5 fraude IA. Devolve (pontos, detalhe auditável)."""
    sec = (panel or {}).get("sec") or []
    ransom = (panel or {}).get("ransomware") or {}
    ai = (panel or {}).get("ai") or {}
    detail = {
        "sec30": len(sec), "sec_critical30": sum(1 for r in sec if r["critical"]),
        "sec_pts": sec_points(sec), "kev_new7": (kev or {}).get("new7"),
        "kev_baseline_week": (kev or {}).get("baseline_week"),
        "kev_ratio": (kev or {}).get("ratio"), "kev_pts": (kev or {}).get("points", 0),
        "ransom_critical7": ransom.get("critical7"),
        "ransom_financial30": ransom.get("financial30"),
        "ransom_ratio": ransom.get("ratio"), "ransom_pts": ransom.get("points", 0),
        "ioda_pts": ioda_points(ioda), "ai_confirmed90": ai.get("confirmed90"),
        "ai_pts": ai_points(ai),
    }
    total = min(10.0, detail["sec_pts"] + detail["kev_pts"] + detail["ransom_pts"]
                + detail["ioda_pts"] + detail["ai_pts"])
    return round(total, 2), detail
