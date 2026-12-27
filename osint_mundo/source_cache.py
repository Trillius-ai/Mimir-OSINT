"""Cache de cortesia declarada para fontes lentas (fase 30).

KEV (catálogo completo), IODA e EONET eram pedidos a cada recolha de
30 min. Passam a ser reutilizados dentro de um TTL declarado por fonte,
com idade e contadores hit/miss visíveis no estado (``source_cache``).
Cache nunca esconde stale: fora do TTL a fonte é pedida outra vez; se o
pedido falhar, o componente fica stale como antes e as features de
contexto devolvem None. Idade desconhecida (sem fetched_at) nunca é
tratada como fresca.
"""
import math
from datetime import datetime, timezone

# TTLs de cortesia: KEV muda poucas vezes por dia (catálogo completo é o
# pedido mais pesado); IODA/EONET são resumos horários na prática.
CACHE_TTL_SECONDS = {"kev": 6 * 3600, "ioda": 3600, "eonet": 3600}


def _epoch(value):
    """Epoch (float) ou ISO-8601 -> epoch; ausência/inválido -> None."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    if isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return dt.timestamp() if dt.tzinfo else None
    return None


def cache_age_hours(fetched_at, now_ts):
    epoch = _epoch(fetched_at)
    if epoch is None or not isinstance(now_ts, (int, float)):
        return None
    return round(max(0.0, now_ts - epoch) / 3600, 3)


def cache_fresh(source, fetched_at, now_ts):
    """True só com idade conhecida dentro do TTL declarado da fonte."""
    age = cache_age_hours(fetched_at, now_ts)
    ttl = CACHE_TTL_SECONDS.get(source)
    return age is not None and ttl is not None and age * 3600 <= ttl


def record_cache(state, source, hit, fetched_at, now_ts):
    """Contadores hit/miss + idade/TTL declarados, persistidos no estado."""
    caches = state.get("source_cache")
    if not isinstance(caches, dict):
        caches = state["source_cache"] = {}
    entry = caches.get(source)
    if not isinstance(entry, dict):
        entry = caches[source] = {"hits": 0, "misses": 0}
    entry["hits" if hit else "misses"] = entry.get("hits" if hit else "misses", 0) + 1
    entry["ttl_hours"] = CACHE_TTL_SECONDS[source] / 3600
    entry["age_hours"] = cache_age_hours(fetched_at, now_ts)
    epoch = _epoch(fetched_at)
    entry["fetched_at"] = (datetime.fromtimestamp(epoch, timezone.utc).isoformat()
                           if epoch is not None else None)
    entry["status"] = "hit" if hit else "miss"
    return entry
