"""Quota RSS auditável (fase 31): alternativa sem registo à timeline GDELT.

Denominador = manchetes RSS únicas (título normalizado) das últimas 24 h,
antes do cap de exibição. Cópias exactas entre domínios contam uma vez no
denominador e ficam registadas em duplicate_copies/domains. Sem amostra
mínima, share=None (ausência nunca é zero).
"""
import re
from collections import Counter
from datetime import datetime, timezone

from .news import title_key

MIN_DENOMINATOR = 20
MIN_DOMAINS = 3
MAX_AGE_HOURS = 6.0


def compute_rss_quota(rows, feeds_attempted, feeds_ok, feeds_empty, feeds_error, now_ts):
    seen, domains, conflict_domains = {}, Counter(), Counter()
    duplicates = 0
    for row in rows or []:
        if not isinstance(row, dict) or row.get("collector") != "rss":
            continue
        key = title_key(row.get("title"))
        domain = str(row.get("domain") or "")
        if not key or not domain:
            continue
        if key in seen:
            duplicates += 1
            continue
        seen[key] = row
        domains[domain] += 1
        if row.get("cat") == "Conflito":
            conflict_domains[domain] += 1
    total = len(seen)
    # Diagnóstico fase 34, sem mudar share/denominador v1: títulos quase
    # iguais (Jaccard de tokens >=0,85) podem ser republicação/sindicação
    # que a igualdade exacta não apanha. effective_denominator é só
    # leitura de fiabilidade; quotarss7 continua definido sobre v1.
    clusters = []
    for key in seen:
        tokens = {t for t in re.findall(r"[^\W_]+", key, flags=re.UNICODE) if len(t) >= 3}
        if not tokens:
            clusters.append(tokens)
            continue
        for cluster in clusters:
            union = tokens | cluster
            if union and len(tokens & cluster) / len(union) >= 0.85:
                cluster |= tokens
                break
        else:
            clusters.append(set(tokens))
    near_duplicate_copies = total - len(clusters) if total else None
    conflict = sum(conflict_domains.values())
    sufficient = total >= MIN_DENOMINATOR and len(domains) >= MIN_DOMAINS
    return {
        "share": round(conflict / total * 100, 2) if sufficient else None,
        "conflict_n": conflict if total else None,
        "denominator": total if total else None,
        "domains": len(domains) if domains else None,
        "domain_counts": dict(sorted(domains.items())),
        "conflict_domain_counts": dict(sorted(conflict_domains.items())),
        "top_domain_share": round(max(domains.values()) / total, 3) if total else None,
        "duplicate_copies": duplicates,
        "near_duplicate_copies": near_duplicate_copies,
        "effective_denominator": len(clusters) if total else None,
        "near_duplicate_method": "title_token_jaccard_ge_0.85_diagnostic_v1",
        "feeds_attempted": feeds_attempted, "feeds_ok": feeds_ok,
        "feeds_empty": feeds_empty, "feeds_error": feeds_error,
        "window_hours": 24, "min_denominator": MIN_DENOMINATOR,
        "min_domains": MIN_DOMAINS, "sufficient": sufficient,
        "fetched_at": datetime.fromtimestamp(now_ts, timezone.utc).isoformat(),
        "method": "rss_unique_titles_24h_v1",
    }


def rss_quota_fresh(quota, now_ts):
    if not isinstance(quota, dict) or not quota.get("sufficient"):
        return False
    try:
        fetched = datetime.fromisoformat(str(quota.get("fetched_at")).replace("Z", "+00:00"))
        age_h = (now_ts - fetched.timestamp()) / 3600
    except (ValueError, TypeError, OverflowError):
        return False
    return 0 <= age_h <= MAX_AGE_HOURS and isinstance(quota.get("share"), (int, float))
