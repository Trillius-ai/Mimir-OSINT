"""Preenchimento retroativo de 180 dias a partir dos arquivos públicos.

Fase 30: o backfill deixou de ficar congelado para sempre no primeiro
valor (em produção estava parado em 2026-12-15). Refresca quando a
janela tem mais de 30 dias, com janela e denominador declarados:
``m6_per_day = m6_total / window_days`` (dias de calendário da janela,
não dias com alguma linha — o denominador antigo subestimava a janela
e sobrestimava a taxa). A mudança de definição sobe a coorte do sismo7
(model_version 3). Se o USGS falhar, o backfill antigo fica intacto e
o estado da tentativa fica registado; nunca se substitui por zeros.
"""
from datetime import datetime, timedelta, timezone

from .fetch import fetch_json
from .state import state

WINDOW_DAYS = 180
REFRESH_AFTER_DAYS = 30


def _parse_date(value):
    try:
        return datetime.fromisoformat(str(value)).date()
    except (ValueError, TypeError):
        return None


def backfill_due(existing, today):
    """True sem backfill, legacy sem janela declarada, ou >30 dias.

    O legacy (sem window_days/fetched_at, ex.: congelado até
    2026-12-15) refresca já: a definição da taxa mudou na fase 30 e
    emitir a coorte nova com o denominador antigo seria falso.
    """
    if not isinstance(existing, dict) or not existing:
        return True
    if not existing.get("window_days") or not existing.get("fetched_at"):
        return True
    fetched = existing.get("fetched_at")
    if isinstance(fetched, str) and fetched:
        try:
            fetched_date = datetime.fromisoformat(fetched.replace("Z", "+00:00")).date()
        except ValueError:
            fetched_date = None
        if fetched_date is not None:
            return (today - fetched_date).days > REFRESH_AFTER_DAYS
    # Legacy sem fetched_at: a idade mede-se pelo fim da janela.
    end = _parse_date(existing.get("to"))
    return end is None or (today - end).days > REFRESH_AFTER_DAYS


def backfill(now=None, fetch=fetch_json):
    """180 dias: USGS, mercados e CISA têm arquivo público.

    GDELT histórico fica pendente enquanto a API limitar pedidos.
    Devolve True se refrescou, False se não era devido ou falhou.
    """
    now = now or datetime.now(timezone.utc)
    today = now.date()
    if not backfill_due(state.get("backfill"), today):
        return False
    status = state.get("backfill_status") or {}
    if status.get("status") == "usgs_failed_kept_previous":
        try:
            attempted = datetime.fromisoformat(str(status.get("attempted_at")).replace("Z", "+00:00"))
            if attempted.tzinfo and now - attempted < timedelta(hours=24):
                return False  # backoff: não martelar o USGS a cada ciclo
        except ValueError:
            pass
    daily = {}

    def day(d):
        return daily.setdefault(d, {"date": d, "m6": 0, "quakes45": 0, "kev": 0, "spx_chg": None})

    end = today
    start = end - timedelta(days=WINDOW_DAYS - 1)
    try:
        d = fetch("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
                  f"&starttime={start}&endtime={end + timedelta(days=1)}"
                  "&minmagnitude=4.5&limit=20000", timeout=60)
        for f in d.get("features", []):
            dt = datetime.fromtimestamp(f["properties"]["time"] / 1000, timezone.utc).date()
            if not start <= dt <= end:
                continue
            day(dt.isoformat())["quakes45"] += 1
            if f["properties"]["mag"] >= 6:
                day(dt.isoformat())["m6"] += 1
    except Exception as e:
        # Sem USGS não há taxa nova: manter o antigo, registar tentativa.
        state.setdefault("errors", []).append(f"Backfill USGS: {e}")
        state["backfill_status"] = {"attempted_at": now.isoformat(),
                                    "status": "usgs_failed_kept_previous"}
        return False
    try:
        d = fetch("https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?range=6mo&interval=1d", timeout=30)
        r = d["chart"]["result"][0]
        closes = r["indicators"]["quote"][0]["close"]
        prev = None
        for ts, close in zip(r["timestamp"], closes):
            if close is None:
                continue
            dt = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
            if prev:
                day(dt)["spx_chg"] = round((close - prev) / prev * 100, 3)
            prev = close
    except Exception as e:
        state.setdefault("errors", []).append(f"Backfill mercados: {e}")
    try:
        d = fetch("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", timeout=30)
        for v in d.get("vulnerabilities", []):
            if v.get("dateAdded"):
                day(v["dateAdded"])["kev"] += 1
    except Exception as e:
        state.setdefault("errors", []).append(f"Backfill CISA: {e}")
    rows = [daily[k] for k in sorted(daily) if start.isoformat() <= k <= end.isoformat()]
    m6_total = sum(r["m6"] for r in rows)
    state["backfill"] = {
        "days": WINDOW_DAYS, "window_days": WINDOW_DAYS,
        "from": start.isoformat(), "to": end.isoformat(),
        "m6_total": m6_total,
        "m6_per_day": round(m6_total / WINDOW_DAYS, 3),
        "rate_denominator_days": WINDOW_DAYS,
        "fetched_at": now.isoformat(),
        "refresh_after_days": REFRESH_AFTER_DAYS,
        "daily": rows}
    state["backfill_status"] = {"attempted_at": now.isoformat(), "status": "refreshed",
                                "window_days": WINDOW_DAYS, "m6_total": m6_total,
                                "m6_per_day": state["backfill"]["m6_per_day"]}
    return True
