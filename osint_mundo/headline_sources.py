"""Independent headline and conflict-volume collection, without extra DOC calls."""
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from .gdelt import GdeltDoc
from .news import RSS_FEEDS, categorize, merge_news, parse_rss, prune_cached_news, safe_url
from .rss_quota import compute_rss_quota
from .source_health import NEWS_REFRESH, TIMELINE_REFRESH, due, number, run_source

# RSS keeps its own two-hour schedule. DOC capacity goes to the daily series first.
DOC_HEADLINE_REFRESH = 6 * 3600
DOC_ARTICLES = 30
DOC_RESERVE = 3600
DOC = "https://api.gdeltproject.org/api/v2/doc/doc?query="
HEADLINES = DOC + quote("(war OR conflict OR crisis OR attack OR protest OR coup OR ceasefire OR earthquake OR flood)") + f"&mode=ArtList&maxrecords={DOC_ARTICLES}&format=json&timespan=24h&sort=DateDesc"
TIMELINE = DOC + quote("(war OR conflict OR attack OR invasion OR ceasefire)") + "&mode=timelinevolraw&timespan=30d&format=json"


def parse_headlines(payload, now):
    rows = payload.get("articles") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("missing headlines")
    reports = []
    for row in rows[:DOC_ARTICLES]:
        if not isinstance(row, dict):
            continue
        title = row.get("title")
        try:
            seen = datetime.strptime(row.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue
        observed = datetime.fromtimestamp(now, timezone.utc)
        if not observed - timedelta(days=1) <= seen <= observed + timedelta(minutes=10):
            continue
        if isinstance(title, str) and title.strip() and safe_url(row.get("url")):
            reports.append({"title": title.strip(), "url": row["url"],
                            "domain": str(row.get("domain") or "")[:200], "country": str(row.get("sourcecountry") or "")[:200],
                            "cat": categorize(title), "published": None,
                            "observed": row.get("seendate"), "collector": "gdelt"})
    if not reports:
        raise ValueError("no usable headlines")
    return merge_news(reports, [])


def parse_timeline(payload, now):
    """Validate a contiguous daily UTC series; never turn missing bins into zero."""
    series = payload.get("timeline") if isinstance(payload, dict) else None
    if not isinstance(series, list) or len(series) != 1 or not isinstance(series[0], dict):
        raise ValueError("invalid timeline")
    rows = series[0].get("data")
    if not isinstance(rows, list) or not 28 <= len(rows) <= 31:
        raise ValueError("incomplete daily timeline")
    bins = {}
    for row in rows:
        stamp = datetime.strptime(row["date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        value, norm = row["value"], row["norm"]
        if (stamp.hour or stamp.minute or stamp.second or stamp.date() in bins
                or not number(value) or not number(norm) or not 0 <= value <= norm or norm <= 0):
            raise ValueError("invalid daily bin")
        bins[stamp.date()] = (value, norm)
    days = sorted(bins)
    today = datetime.fromtimestamp(now, timezone.utc).date()
    if days[-1] not in (today, today - timedelta(days=1)) or any(
            b - a != timedelta(days=1) for a, b in zip(days, days[1:])):
        raise ValueError("stale or discontinuous timeline")
    tot = sum(v for v, _ in bins.values())
    norm = sum(n for _, n in bins.values())
    last7 = [bins[d] for d in days[-7:]]
    return {"articles": tot, "days": len(days), "share": round(tot / norm * 100, 2),
            "share7": round(sum(v for v, _ in last7) / sum(n for _, n in last7) * 100, 2),
            "first_day": days[0].isoformat(), "last_day": days[-1].isoformat()}


def collect_headlines(previous, meta, rss_meta, fetch, clock, errors):
    """Return local results, publishing in the collector's normal locked commit."""
    now = clock()
    gdelt = GdeltDoc(meta, clock=clock)
    endpoints = meta.setdefault("endpoints", {})
    headline = endpoints.setdefault("headlines", {})
    timeline = endpoints.setdefault("timeline", {})
    nc = previous.get("news_conflict_30d") or {}
    # Only migrate known independent successes, never mistake RSS for DOC.
    if nc.get("fetched") and not timeline.get("last_ok"):
        timeline["last_ok"] = nc["fetched"]
    fetched = previous.get("news_fetched") or 0
    if previous.get("news_source") == "gdelt" and fetched and not headline.get("last_ok"):
        headline["last_ok"] = fetched
    stale = prune_cached_news(previous.get("news") or [], fetched, datetime.fromtimestamp(now, timezone.utc))
    news = None
    source = "cache" if stale else "unavailable"
    if gdelt.blocked():
        gdelt.note_skip()
    if not gdelt.blocked():
        # Reserve a slot around the daily series. Never shorten a shared pause.
        series_due = due(timeline, now, TIMELINE_REFRESH)
        articles_due = (due(headline, now, DOC_HEADLINE_REFRESH)
                        and now >= (headline.get("last_attempt") or 0) + DOC_HEADLINE_REFRESH
                        and now >= (meta.get("last_attempt") or 0) + DOC_RESERVE)
        # Repeated malformed series must not starve ArtList forever.
        alternate = (timeline.get("last_error") == "invalid_response"
                     and (timeline.get("last_attempt") or 0) > (headline.get("last_attempt") or 0))
        if series_due and not (alternate and articles_due):
            result = gdelt.get(TIMELINE, endpoint="timeline", parser=lambda p: parse_timeline(p, clock()))
            if result is not None:
                nc = {**result, "fetched": timeline["last_ok"]}
        elif articles_due and (series_due or not due(timeline, now + DOC_RESERVE, TIMELINE_REFRESH)):
            news = gdelt.get(HEADLINES, endpoint="headlines", parser=lambda p: parse_headlines(p, clock()))
            if news:
                fetched, source = headline["last_ok"], "gdelt"
    rss_quota = previous.get("rss_quota") if isinstance(previous.get("rss_quota"), dict) else None
    if not news and (not stale or now - fetched >= NEWS_REFRESH):
        rss, attempted, ok, empty, failed = [], 0, 0, 0, 0
        for url, domain in RSS_FEEDS:
            status = rss_meta.setdefault(domain, {})
            attempted += 1
            rows = run_source(status, domain, lambda: parse_rss(fetch(url, timeout=20), domain),
                              NEWS_REFRESH, NEWS_REFRESH, clock, allow_empty=True)
            if rows:
                rss.extend(rows)
                ok += 1
            elif status.get("last_result") == "empty":
                empty += 1
            elif status.get("last_attempt", 0) >= now and status.get("last_error"):
                failed += 1
                errors.append(f"RSS {domain}: {status['last_error']}")
            else:
                ok += 1  # cache de feed dentro do refresh, sem erro novo
        if rss:
            rss_quota = compute_rss_quota(rss, attempted, ok, empty, failed, clock())
            news, source, fetched = merge_news(rss, stale), "rss", clock()
    return news or stale, source, fetched, nc, gdelt.status(), rss_quota
