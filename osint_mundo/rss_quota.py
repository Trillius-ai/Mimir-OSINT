"""Quota RSS auditável (fase 31): alternativa sem registo à timeline GDELT.

Denominador = manchetes RSS únicas (título normalizado) das últimas 24 h,
antes do cap de exibição. Cópias exactas entre domínios contam uma vez no
denominador e ficam registadas em duplicate_copies/domains. Sem amostra
mínima, share=None (ausência nunca é zero).
"""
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
