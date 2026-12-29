"""Cotacao de fontes em sombra (fase 39).

Registo canonico das fontes de manchetes actuais e cartao
multidimensional por fonte: precisao adjudicada (shrinkage beta +
intervalo de Wilson), correccoes documentadas, primariedade,
independencia (cluster), frescura operacional e duplicacao.

Sombra estrita: nao altera indice, previsoes, escalada nem alertas;
nao exclui nem reduz peso de fonte nenhuma; evidencia nunca e
apagada. Sem adjudicacoes suficientes o estado e "insuficiente" e a
precisao e None -- ausencia nunca e zero nem 100%.
"""
import math
from collections import Counter
from datetime import datetime, timezone

VERSION = 1
MIN_ADJUDICATED = 20
PRIOR_STRENGTH = 10.0
PRIOR_MEAN = 0.5
WILSON_Z = 1.96
STALE_HOURS = 6.0

# Registo canonico: proprietario/tipo/topicos/idioma/afiliacao
# declarada/cluster de independencia/primariedade. Afiliacao estatal
# declarada nao e falsidade; fonte oficial e primaria para "o que
# declarou", nao necessariamente para "o que aconteceu".
REGISTRY = {
    "aljazeera.com": dict(
        name="Al Jazeera", owner="Al Jazeera Media Network",
        kind="broadcaster", topics=["world", "conflict"], language="en",
        affiliation="state_funded_qatar", cluster="al-jazeera",
        primacy="secondary"),
    "news.un.org": dict(
        name="UN News", owner="United Nations",
        kind="intergovernmental", topics=["world", "humanitarian"],
        language="en", affiliation="intergovernmental", cluster="un",
        primacy="primary_official"),
    "bbc.com": dict(
        name="BBC", owner="BBC (public broadcaster, UK)",
        kind="public_broadcaster", topics=["world", "conflict"],
        language="en", affiliation="public_uk", cluster="bbc",
        primacy="secondary"),
    "theguardian.com": dict(
        name="The Guardian", owner="Guardian Media Group (Scott Trust)",
        kind="commercial", topics=["world", "politics"], language="en",
        affiliation="independent_trust", cluster="guardian",
        primacy="secondary"),
    "elpais.com": dict(
        name="El Pais", owner="Grupo Prisa",
        kind="commercial", topics=["world", "politics"], language="es",
        affiliation="commercial_es", cluster="prisa",
        primacy="secondary"),
    "rtp.pt": dict(
        name="RTP", owner="RTP (public broadcaster, PT)",
        kind="public_broadcaster", topics=["portugal", "world"],
        language="pt", affiliation="public_pt", cluster="rtp",
        primacy="secondary"),
    "jornaldenegocios.pt": dict(
        name="Jornal de Negocios", owner="Cofina Media",
        kind="commercial", topics=["economy", "portugal"], language="pt",
        affiliation="commercial_pt", cluster="cofina",
        primacy="secondary"),
    "ecb.europa.eu": dict(
        name="ECB", owner="European Central Bank",
        kind="central_bank", topics=["economy", "euro_area"],
        language="en", affiliation="eu_institution", cluster="ecb",
        primacy="primary_official"),
    "federalreserve.gov": dict(
        name="Federal Reserve", owner="US Federal Reserve",
        kind="central_bank", topics=["economy", "us"], language="en",
        affiliation="us_official", cluster="federal-reserve",
        primacy="primary_official"),
    "who.int": dict(
        name="WHO", owner="World Health Organization",
        kind="intergovernmental", topics=["health", "world"],
        language="en", affiliation="intergovernmental", cluster="who",
        primacy="primary_official"),
    "ec.europa.eu": dict(
        name="European Commission", owner="European Commission",
        kind="eu_institution", topics=["europe", "politics"],
        language="en", affiliation="eu_institution",
        cluster="european-commission", primacy="primary_official"),
    "gdelt": dict(
        name="GDELT DOC", owner="GDELT Project",
        kind="aggregator", topics=["world", "conflict"], language="multi",
        affiliation="aggregator", cluster="gdelt-doc",
        primacy="aggregator"),
}


def wilson_interval(successes, n, z=WILSON_Z):
    """Intervalo de Wilson; None sem amostra (nunca 0/100 definitivos)."""
    if not n or n < 0 or successes < 0 or successes > n:
        return None
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def shrunk_accuracy(accurate, resolved):
    """Precisao com shrinkage beta para o prior; None sem resolvidas."""
    if not resolved:
        return None
    return round((accurate + PRIOR_MEAN * PRIOR_STRENGTH)
                 / (resolved + PRIOR_STRENGTH), 4)


def _count(value):
    return value if isinstance(value, int) and value >= 0 else 0


def _freshness(status, now_ts):
    if not isinstance(status, dict):
        return dict(last_result=None, last_error=None, age_hours=None,
                    stale=None)
    last_ok = status.get("last_ok")
    age = None
    if isinstance(last_ok, (int, float)) and last_ok > 0:
        age = round(max(0.0, (now_ts - last_ok) / 3600), 2)
    return dict(last_result=status.get("last_result"),
                last_error=status.get("last_error"),
                age_hours=age,
                stale=(age > STALE_HOURS) if age is not None else None)


def rate_sources(news, rss_status=None, adjudications=None, now_ts=None):
    """Cartao sombra por fonte registada/observada, com denominadores.

    adjudications: dict dominio -> {accurate, inaccurate, unresolved,
    documented_corrections} (formato de reputation.py), opcional.
    """
    now_ts = now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    rss_status = rss_status if isinstance(rss_status, dict) else {}
    adjudications = adjudications if isinstance(adjudications, dict) else {}
    headlines, duplicates, categories = Counter(), Counter(), {}
    unregistered = Counter()
    for row in news or []:
        if not isinstance(row, dict):
            continue
        domain = str(row.get("domain") or "")
        if not domain:
            continue
        if domain not in REGISTRY:
            unregistered[domain] += 1
            continue
        headlines[domain] += 1
        duplicates[domain] += _count(row.get("duplicate_title_count"))
        cat = str(row.get("cat") or "")
        if cat:
            categories.setdefault(domain, Counter())[cat] += 1
    sources = []
    for domain, meta in sorted(REGISTRY.items()):
        adj = adjudications.get(domain) or {}
        accurate = _count(adj.get("accurate"))
        inaccurate = _count(adj.get("inaccurate"))
        unresolved = _count(adj.get("unresolved"))
        corrections = _count(adj.get("documented_corrections"))
        resolved = accurate + inaccurate
        fresh = _freshness(rss_status.get(domain), now_ts)
        n_head = headlines.get(domain, 0)
        n_dup = duplicates.get(domain, 0)
        flags = []
        if resolved < MIN_ADJUDICATED:
            flags.append("adjudicacoes_insuficientes")
        if fresh["stale"]:
            flags.append("stale")
        if fresh["last_error"]:
            flags.append("erro_operacional")
        interval = wilson_interval(accurate, resolved)
        if interval and resolved >= MIN_ADJUDICATED and interval[0] < 0.5:
            flags.append("precisao_baixa")
        if inaccurate and not corrections:
            flags.append("erros_sem_correccao_documentada")
        state = ("insuficiente" if resolved < MIN_ADJUDICATED
                 else "observacao" if flags else "normal")
        sources.append(dict(
            domain=domain, **meta,
            headlines_n=n_head,
            duplicate_title_copies=n_dup,
            duplicate_share=(round(n_dup / (n_head + n_dup), 3)
                             if n_head + n_dup else None),
            observed_topics=[c for c, _ in
                             categories.get(domain, Counter()).most_common(3)],
            adjudicated=dict(accurate=accurate, inaccurate=inaccurate,
                             unresolved=unresolved, resolved=resolved,
                             documented_corrections=corrections,
                             corrected_fraction=(round(corrections / inaccurate, 3)
                                                 if inaccurate else None)),
            accuracy_raw=(round(accurate / resolved, 4) if resolved else None),
            accuracy_shrunk=shrunk_accuracy(accurate, resolved),
            wilson95=interval,
            freshness=fresh,
            state=state, flags=flags,
            excluded=False, weight_reduced=False))
    adjudicated_n = sum(1 for s in sources
                        if s["adjudicated"]["resolved"] >= MIN_ADJUDICATED)
    return dict(
        version=VERSION, shadow=True, affects_index=False,
        affects_forecasts=False, affects_escalation=False,
        affects_alerts=False, automatic_exclusion=False,
        evidence_preserved=True, factual_verification=False,
        min_adjudicated=MIN_ADJUDICATED,
        denominators=dict(
            registry_n=len(REGISTRY),
            observed_n=sum(1 for s in sources if s["headlines_n"]),
            headlines_n=sum(headlines.values()),
            duplicate_title_copies=sum(duplicates.values()),
            clusters_n=len({s["cluster"] for s in sources
                            if s["headlines_n"]}),
            adjudicated_sources_n=adjudicated_n,
            unregistered_domains_n=len(unregistered),
            unregistered_headlines_n=sum(unregistered.values())),
        states=dict(Counter(s["state"] for s in sources)),
        sources=sources,
        unregistered=[dict(domain=d, headlines_n=n, state="insuficiente",
                           excluded=False)
                      for d, n in sorted(unregistered.items())])


def update_source_rating(state, now):
    """Publica state['source_rating'] em sombra; nao toca em mais nada."""
    adjudications = None
    reputation = state.get("source_reputation")
    if isinstance(reputation, dict) and isinstance(reputation.get("sources"), dict):
        adjudications = reputation["sources"]
    result = rate_sources(state.get("news") or [],
                          state.get("rss_status") or {},
                          adjudications,
                          now.timestamp())
    result["as_of"] = now.isoformat()
    state["source_rating"] = result
    return result
