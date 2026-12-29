"""Backfill historico seguro, separado do live (fase 40, sombra).

Principio central: uma feature retrospectiva so pode usar observacoes
cujo ``available_at`` (quando o valor era conhecivel na versao usada)
seja <= instante de emissao. O outcome pode ser conhecido depois, mas
fica registado com ``resolution_available_at``. Revisoes posteriores
nunca reescrevem features antigas: entram como observacoes novas com
``available_at`` proprio. Coortes backfill sao rotuladas e nunca
misturadas com coortes live/prospetivas.

Este modulo e puro (sem rede, sem estado global) para poder ser
testado isolado e ligado depois a collectores historicos por fonte.
"""
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone

from .market_assets import MARKET_ASSETS

VERSION = 3  # fase 44: cobertura backfill dos 10 activos de mercado
COHORT_KIND = "backfill_walk_forward"
MIN_WINDOWS = 30
MIN_EACH_OUTCOME = 5
MIN_ADJUDICATED = 20

# Matriz de viabilidade por fonte. ``available_at`` e a semantica que
# cada colector historico tem de provar; sem ela a observacao nao
# entra em features (pode entrar como outcome datado, com caveat).
SOURCE_FEASIBILITY = {
    "headline_archive_local": dict(
        depth="desde o inicio do arquivo local (dez/2026)",
        available_at="observed/ingested do arquivo; published nao chega",
        revision_risk="baixo: arquivo guarda revisoes/sightings",
        leakage_control="feature so com available_at<=emissao; sem "
                        "backfill anterior ao arquivo",
        cohort="backfill_headlines"),
    "gdelt_doc": dict(
        depth="DOC ~3 meses artigos; timeline ate ~1 ano; raw/BigQuery "
              "mais antigo fora de ambito sem registo",
        available_at="seendate (quando GDELT viu, nao publicacao)",
        revision_risk="medio: cobertura/query mudam; rate limit forte",
        leakage_control="janelas curtas, cache, query fixa versionada, "
                        "denominador timelinevol declarado",
        cohort="backfill_gdelt"),
    "ucdp_candidate": dict(
        depth="GED anual desde 1989; Candidate mensal recente",
        available_at="data de extraccao/release da versao usada, nunca "
                     "a data do evento",
        revision_risk="alto no Candidate: eventos entram/saem/revisam",
        leakage_control="so versoes com release<=emissao; GED final "
                        "nunca como feature do passado",
        cohort="backfill_ucdp"),
    "usgs_fdsn": dict(
        depth="catalogo historico longo, M6+ global",
        available_at="updated da revisao; origin time e o evento",
        revision_risk="medio: magnitude/local revistos, merges/deletes",
        leakage_control="snapshot datado; feature usa contagens com "
                        "available_at<=emissao ou caveat de revisao",
        cohort="backfill_usgs"),
    "markets_yahoo": dict(
        depth="series diarias longas (nao oficial)",
        available_at="fecho da sessao; ajustes posteriores possiveis",
        revision_risk="medio: splits/dividendos/ajustes, fonte nao oficial",
        leakage_control="closes nao ajustados quando possivel; emissao "
                        "apos fecho; outcome sessao posterior",
        cohort="backfill_markets"),
    "omie_day_ahead": dict(
        depth="ficheiros diarios historicos PT/ES",
        available_at="emissao do leilao day-ahead (vespera)",
        revision_risk="baixo: preco de leilao publicado",
        leakage_control="emissao so apos publicacao; entrega e outcome",
        cohort="backfill_energy"),
    "fact_check": dict(
        depth="arquivos ClaimReview/RSS por verificador",
        available_at="publicacao da verificacao = adjudicacao",
        revision_risk="medio: veredicto pode ser corrigido depois",
        leakage_control="cotacao as-of so conta adjudicacoes com "
                        "adjudicated_at<=cutoff; claim anterior",
        cohort="backfill_source_rating"),
}


def parse_ts(raw):
    if not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo else None


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def observation(source, event_at, available_at, value, *,
                dataset_version=None, provenance_url=None,
                fetched_at=None, complete=None):
    """Observacao historica validada ou None (nunca timestamp inventado)."""
    event, available = parse_ts(event_at), parse_ts(available_at)
    if not source or event is None or available is None or not _finite(value):
        return None
    if available < event:
        return None  # conhecivel antes do evento: so previsao/leilao
        # legitimo deve usar event_at=publicacao e outcome separado.
    record = {
        "source": source,
        "event_at": event.isoformat(),
        "available_at": available.isoformat(),
        "value": value,
        "dataset_version": dataset_version,
        "provenance_url": provenance_url,
        "fetched_at": fetched_at,
        "complete": complete,
    }
    record["record_hash"] = hashlib.sha256(
        json.dumps(record, sort_keys=True).encode()).hexdigest()
    return record


def usable_for_feature(obs, issued_at):
    """True apenas se o valor era conhecivel no instante de emissao."""
    issued = parse_ts(issued_at)
    if issued is None or not isinstance(obs, dict):
        return False
    available, event = parse_ts(obs.get("available_at")), parse_ts(obs.get("event_at"))
    return bool(available and event and available <= issued and event <= issued)


def _clamp(p):
    return round(min(0.97, max(0.03, p)), 4)


def _brier(rows, key):
    return round(sum((r[key] - r["outcome"]) ** 2 for r in rows) / len(rows), 4) if rows else None


def _log_loss(rows, key):
    if not rows:
        return None
    total = 0.0
    for row in rows:
        p = min(0.999, max(0.001, row[key]))
        total += -(row["outcome"] * math.log(p)
                   + (1 - row["outcome"]) * math.log(1 - p))
    return round(total / len(rows), 4)


def summarize(rows):
    resolved = [r for r in rows if r.get("outcome") in (0, 1)]
    positives = sum(r["outcome"] for r in resolved)
    negatives = len(resolved) - positives
    reasons = []
    if len(resolved) < MIN_WINDOWS:
        reasons.append("windows")
    if positives < MIN_EACH_OUTCOME:
        reasons.append("positives")
    if negatives < MIN_EACH_OUTCOME:
        reasons.append("negatives")
    return {
        "issued": len(rows), "resolved": len(resolved),
        "indeterminate": len(rows) - len(resolved),
        "positives": positives, "negatives": negatives,
        "brier": _brier(resolved, "prob"),
        "baseline_brier": _brier(resolved, "baseline"),
        "log_loss": _log_loss(resolved, "prob"),
        "baseline_log_loss": _log_loss(resolved, "baseline"),
        "brier_delta": (round(_brier(resolved, "prob")
                              - _brier(resolved, "baseline"), 4)
                        if resolved else None),
        "log_loss_delta": (round(_log_loss(resolved, "prob")
                                 - _log_loss(resolved, "baseline"), 4)
                           if resolved else None),
        "verdict": "abstain" if reasons else "descriptive_backfill_only",
        "abstain_reasons": reasons,
        "validated": False,
        "note": "backfill nao valida precisao live; coorte separada",
    }


def walk_forward(topic, observations, issue_times, horizon_days,
                 feature_fn, outcome_fn):
    """Emissoes nao sobrepostas; feature_fn ve so passado conhecivel.

    feature_fn(history, issued_at) -> (prob, baseline, features) ou None
    para bloquear. outcome_fn(future_events, issued_at, deadline) ->
    (outcome|None, resolution_available_at|None, reason|None), onde
    future_events sao observacoes com event_at em (emissao, deadline].
    Cobertura incompleta deve devolver outcome None (indeterminado),
    nunca zero por ausencia.
    """
    obs = [o for o in observations if isinstance(o, dict)
           and parse_ts(o.get("event_at")) and parse_ts(o.get("available_at"))]
    rows, occupied_until = [], None
    for raw_issue in sorted(issue_times):
        issued = parse_ts(raw_issue)
        if issued is None or (occupied_until and issued < occupied_until):
            continue
        deadline = issued + timedelta(days=horizon_days)
        occupied_until = deadline
        history = [o for o in obs if usable_for_feature(o, issued.isoformat())]
        built = feature_fn(history, issued)
        if built is None:
            rows.append({"id": f"{topic}-bf-{issued.date()}", "topic": topic,
                         "cohort_kind": COHORT_KIND, "status": "blocked",
                         "created": issued.isoformat(),
                         "resolve_at": deadline.isoformat(), "outcome": None,
                         "prob": None, "baseline": None, "features": {}})
            continue
        prob, baseline, features = built
        future = [o for o in obs
                  if issued < parse_ts(o["event_at"]) <= deadline]
        outcome, resolution_available, reason = outcome_fn(future, issued, deadline)
        if outcome not in (0, 1):
            outcome, reason = None, reason or "indeterminate_coverage"
        rows.append({
            "id": f"{topic}-bf-{issued.date()}", "topic": topic,
            "cohort_kind": COHORT_KIND, "status": "issued",
            "created": issued.isoformat(), "resolve_at": deadline.isoformat(),
            "horizon_days": horizon_days,
            "prob": _clamp(prob), "baseline": _clamp(baseline),
            "features": features, "outcome": outcome,
            "resolution_available_at": resolution_available,
            "resolution_reason": reason if outcome is None else None,
            "history_n": len(history),
            "history_max_available_at": max(
                (o["available_at"] for o in history), default=None),
        })
    return {"topic": topic, "cohort_kind": COHORT_KIND,
            "rows": rows, "summary": summarize(
                [r for r in rows if r["status"] == "issued"])}


def daily_series_walk_forward(topic, daily, horizon_days, prob_fn,
                              outcome_fn, min_history_days=30):
    """Conveniencia para series diarias [{date, value, available_at}].

    Emite em cada dia elegivel mas so mantem janelas nao sobrepostas.
    prob_fn(history_values) -> (prob, baseline, features).
    outcome_fn(future_values, history_values) -> outcome|None.
    """
    obs = []
    for row in daily:
        date = row.get("date")
        record = observation(topic, f"{date}T00:00:00+00:00",
                             row.get("available_at") or f"{date}T23:59:59+00:00",
                             row.get("value"),
                             dataset_version=row.get("dataset_version"),
                             provenance_url=row.get("provenance_url"),
                             fetched_at=row.get("fetched_at"),
                             complete=row.get("complete"))
        if record:
            obs.append(record)
    issues = [o["available_at"] for o in obs]

    def feature(history, issued):
        values = [o["value"] for o in history]
        if len(values) < min_history_days:
            return None
        return prob_fn(values)

    def outcome(future, issued, deadline):
        values = [o["value"] for o in future]
        if len(values) < horizon_days or any(o.get("complete") is False for o in future):
            return None, None, "incomplete_future_coverage"
        try:
            result = outcome_fn(values, [o["value"] for o in obs if usable_for_feature(o, issued.isoformat())])
        except TypeError:
            result = outcome_fn(values)
        available = max((o["available_at"] for o in future), default=None)
        return result, available, None

    return walk_forward(topic, obs, issues, horizon_days, feature, outcome)


def session_series_walk_forward(topic, sessions, horizon_sessions, prob_fn,
                                outcome_fn, min_history_sessions=30):
    """Walk-forward por sessoes de mercado (fase 41).

    Emite no fecho da sessao i, resolve na sessao i+horizon (5 sessoes
    ~ 7 dias de calendario), janelas nao sobrepostas em sessoes.
    outcome_fn(future_values, history_values) -> outcome|None; menos
    de horizon sessoes futuras, sessao incompleta ou buraco >10 dias
    de calendario = indeterminado, nunca zero.
    """
    obs = []
    for row in sessions:
        record = observation(
            topic, f"{row.get('date')}T00:00:00+00:00",
            row.get("available_at") or f"{row.get('date')}T23:59:59+00:00",
            row.get("value"), dataset_version=row.get("dataset_version"),
            provenance_url=row.get("provenance_url"),
            fetched_at=row.get("fetched_at"), complete=row.get("complete"))
        if record:
            obs.append(record)
    obs.sort(key=lambda o: o["event_at"])
    rows, index = [], 0
    while index < len(obs):
        history = obs[:index + 1]
        issued = parse_ts(obs[index]["available_at"])
        if len(history) < min_history_sessions:
            index += 1
            continue
        built = prob_fn([o["value"] for o in history])
        future = obs[index + 1:index + 1 + horizon_sessions]
        deadline = (parse_ts(future[-1]["available_at"]) if future
                    else issued + timedelta(days=7))
        if built is None:
            rows.append({"id": f"{topic}-bf-{obs[index]['event_at'][:10]}",
                         "topic": topic, "cohort_kind": COHORT_KIND,
                         "status": "blocked", "created": issued.isoformat(),
                         "resolve_at": deadline.isoformat(), "outcome": None,
                         "prob": None, "baseline": None, "features": {}})
            index += horizon_sessions
            continue
        prob, baseline, features = built
        gaps = [(parse_ts(b["event_at"]) - parse_ts(a["event_at"])).days
                for a, b in zip([obs[index]] + future, future)]
        if (len(future) < horizon_sessions
                or any(o.get("complete") is False for o in future)
                or any(gap > 10 for gap in gaps)):
            outcome, reason = None, "incomplete_future_sessions"
        else:
            outcome = outcome_fn([o["value"] for o in future],
                                 [o["value"] for o in history])
            reason = None if outcome in (0, 1) else "indeterminate_coverage"
            if outcome not in (0, 1):
                outcome = None
        rows.append({
            "id": f"{topic}-bf-{obs[index]['event_at'][:10]}", "topic": topic,
            "cohort_kind": COHORT_KIND, "status": "issued",
            "created": issued.isoformat(), "resolve_at": deadline.isoformat(),
            "horizon_sessions": horizon_sessions,
            "horizon_calendar_days": (deadline - issued).days,
            "prob": _clamp(prob), "baseline": _clamp(baseline),
            "features": features, "outcome": outcome,
            "resolution_available_at": (future[-1]["available_at"]
                                        if outcome is not None else None),
            "resolution_reason": reason,
            "history_n": len(history),
            "history_max_available_at": max(o["available_at"] for o in history),
            "future_sessions_n": len(future)})
        index += horizon_sessions
    return {"topic": topic, "cohort_kind": COHORT_KIND, "rows": rows,
            "summary": summarize([r for r in rows if r["status"] == "issued"])}


def empirical_session_baseline(values, outcome_fn, horizon_sessions=5,
                               prior=0.3, strength=10):
    """Baseline empirica as-of: janelas passadas nao sobrepostas cuja
    resolucao ja era conhecivel a emissao, Beta(prior, strength)."""
    outcomes = []
    index = 0
    while index + horizon_sessions < len(values):
        result = outcome_fn(values[index + 1:index + 1 + horizon_sessions],
                            values[:index + 1])
        if result in (0, 1):
            outcomes.append(result)
        index += horizon_sessions
    baseline = (sum(outcomes) + prior * strength) / (len(outcomes) + strength)
    return baseline, {"baseline_windows_n": len(outcomes),
                      "baseline_windows_yes": sum(outcomes),
                      "baseline_prior": prior, "baseline_strength": strength,
                      "baseline_method": "empirical_nonoverlap_sessions_beta"}


def source_rating_as_of(adjudications, cutoff):
    """Cotacao historica as-of: so adjudicacoes conheciveis no cutoff.

    Cada registo: source, topic, claim_at, adjudicated_at, outcome
    (accurate/inaccurate/unresolved), correction_at opcional.
    Fact-check publicado depois do cutoff nao conta para esse cutoff,
    mesmo que a alegacao seja antiga.
    """
    cut = parse_ts(cutoff)
    if cut is None:
        return None
    groups, excluded = {}, {"future_adjudication": 0, "invalid": 0}
    for row in adjudications or []:
        if not isinstance(row, dict):
            excluded["invalid"] += 1
            continue
        claim, adjudicated = parse_ts(row.get("claim_at")), parse_ts(row.get("adjudicated_at"))
        if (not row.get("source") or claim is None or adjudicated is None
                or claim > adjudicated
                or row.get("outcome") not in ("accurate", "inaccurate", "unresolved")):
            excluded["invalid"] += 1
            continue
        if adjudicated > cut:
            excluded["future_adjudication"] += 1
            continue
        key = (row["source"], row.get("topic") or "all")
        group = groups.setdefault(key, {"accurate": 0, "inaccurate": 0,
                                        "unresolved": 0, "corrections": 0})
        group[row["outcome"]] += 1
        correction = parse_ts(row.get("correction_at"))
        if correction and adjudicated <= correction <= cut:
            group["corrections"] += 1
    sources = []
    for (source, topic), counts in sorted(groups.items()):
        resolved = counts["accurate"] + counts["inaccurate"]
        sources.append({
            "source": source, "topic": topic, **counts,
            "resolved": resolved,
            "accuracy_raw": round(counts["accurate"] / resolved, 4) if resolved else None,
            "accuracy_shrunk": (round((counts["accurate"] + 5) / (resolved + 10), 4)
                                if resolved else None),
            "state": "insuficiente" if resolved < MIN_ADJUDICATED else "observacao",
            "excluded": False,
        })
    return {"version": VERSION, "cohort_kind": "backfill_source_rating",
            "as_of": cut.isoformat(), "sources": sources,
            "denominators": {"groups_n": len(sources),
                             "resolved_n": sum(s["resolved"] for s in sources),
                             "sufficient_n": sum(s["resolved"] >= MIN_ADJUDICATED
                                                 for s in sources),
                             **excluded},
            "automatic_exclusion": False, "validated": False}


def _complete_daily(backfill, field):
    """Serie calendario completa a partir do snapshot 180d existente.

    Linhas em falta sao zero apenas dentro da janela declarada e para
    contagens de catalogo consultado por inteiro (USGS/CISA); fora da
    janela nao se inventa dia nenhum.
    """
    if not isinstance(backfill, dict):
        return []
    start, end = parse_ts(str(backfill.get("from")) + "T00:00:00+00:00"), parse_ts(str(backfill.get("to")) + "T00:00:00+00:00")
    if start is None or end is None or end < start:
        return []
    by_date = {r.get("date"): r for r in backfill.get("daily") or [] if isinstance(r, dict)}
    rows, day = [], start
    while day <= end:
        raw = by_date.get(day.date().isoformat()) or {}
        value = raw.get(field, 0)
        rows.append({"date": day.date().isoformat(),
                     "value": value if _finite(value) else 0,
                     "available_at": day.date().isoformat() + "T23:59:59+00:00",
                     "complete": True,
                     "dataset_version": backfill.get("fetched_at"),
                     "provenance_url": ("https://earthquake.usgs.gov/fdsnws/event/1/query"
                                        if field == "m6" else
                                        "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"),
                     "fetched_at": backfill.get("fetched_at")})
        day += timedelta(days=1)
    return rows


def _rate_probability(values):
    """Baseline taxa longa; modelo taxa 30d encolhida 50% p/ baseline."""
    mean = sum(values) / len(values)
    baseline = 1 - math.exp(-7 * mean)
    recent = values[-30:]
    recent_p = 1 - math.exp(-7 * sum(recent) / len(recent))
    return (0.5 * recent_p + 0.5 * baseline, baseline,
            {"history_days": len(values), "history_events": sum(values),
             "recent30_events": sum(recent),
             "method": "poisson_rate_recent30_shrunk50"})


COHORT_META = {
    "sismo7": {
        "question": "Pelo menos um sismo M6+ no mundo nos próximos 7 dias?",
        "live_equivalent": "sismo7", "alignment": "same_question_different_model",
        "model": "poisson_rate_recent30_shrunk50",
        "baseline": "poisson_long_rate"},
    "kev7": {
        "question": "Pelo menos uma entrada CISA KEV nos próximos 7 dias?",
        "live_equivalent": None, "alignment": "research_only_no_live_equivalent",
        "model": "poisson_rate_recent30_shrunk50",
        "baseline": "poisson_long_rate"},
    "petroleo7": {
        "question": "Petróleo WTI sobe mais de 3% em 5 sessões (~7 dias)?",
        "live_equivalent": "petroleo7",
        "alignment": "same_question_session_horizon",
        "model": "volatility_shrunk50_to_empirical_baseline",
        "baseline": "empirical_nonoverlap_sessions_beta"},
    "drawdown7": {
        "question": "Drawdown do S&P 500 (pico 6 meses) além de 15% em 5 sessões?",
        "live_equivalent": "drawdown7",
        "alignment": "partial_single_index_vs_live_average_indices",
        "model": "volatility_shrunk50_to_empirical_baseline",
        "baseline": "empirical_nonoverlap_sessions_beta"},
    "energia7": {
        "question": "Preço OMIE PT atinge 1,5x mediana 90d nos próximos 7 dias?",
        "live_equivalent": None, "alignment": "research_only_no_live_equivalent",
        "model": "recent30_vs_median90_shrunk",
        "baseline": "fixed_prior_0.15_labelled"},
}


def update_historical_backfill(state, now):
    """Publica state['historical_backfill'] sombra, sem tocar live.

    Importa o snapshot historico ja recolhido (USGS M6/CISA KEV,
    180 dias) e corre walk-forward nao sobreposto. Caveat declarado:
    available_at diario e fim do dia do evento; revisoes posteriores
    do catalogo nao sao reconstruiveis a partir do snapshot, por isso
    validated=false e coortes separadas.
    """
    backfill = state.get("backfill") if isinstance(state.get("backfill"), dict) else {}
    cohorts = {}
    for topic, field in (("sismo7", "m6"), ("kev7", "kev")):
        daily = _complete_daily(backfill, field)
        result = daily_series_walk_forward(
            topic, daily, 7, _rate_probability,
            lambda future, history=None: int(sum(future) > 0), min_history_days=30)
        cohorts[topic] = {"summary": result["summary"],
                          "rows": result["rows"][-30:],
                          "daily_n": len(daily), "unit": "calendar_days",
                          **COHORT_META[topic],
                          "from": daily[0]["date"] if daily else None,
                          "to": daily[-1]["date"] if daily else None}
    imported = state.get("historical_import") if isinstance(state.get("historical_import"), dict) else {}
    imported_sources = imported.get("sources") or {}
    def imported_daily(source, field):
        item = imported_sources.get(source) or {}
        provenance = item.get("provenance") if isinstance(item.get("provenance"), dict) else {}
        rows = []
        for row in item.get("daily") or []:
            if isinstance(row, dict) and _finite(row.get(field)):
                rows.append({
                    "date": row.get("date"), "value": row[field],
                    "available_at": row.get("available_at")
                    or str(row.get("date")) + "T23:59:59+00:00",
                    "complete": row.get("complete", True),
                    "dataset_version": row.get("dataset_version")
                    or provenance.get("dataset_version"),
                    "provenance_url": row.get("provenance_url")
                    or provenance.get("url"),
                    "fetched_at": item.get("fetched_at")})
        return rows
    def oil_outcome(future, history):
        # Live: WTI > +3% no vencimento (nao maximo intra-janela).
        return int(future[-1] > 1.03 * history[-1])

    def drawdown_outcome(future, history):
        # Parcial: limiar live 15%, mas so S&P vs media de indices live.
        peak = max(history[-126:] + future)
        return int(peak > 0 and (peak - future[-1]) / peak > 0.15)

    def price_probability(outcome, prior):
        def build(values):
            returns = [abs(values[i] / values[i - 1] - 1)
                       for i in range(1, len(values)) if values[i - 1]]
            vol = sum(returns[-30:]) / max(1, len(returns[-30:]))
            baseline, base_features = empirical_session_baseline(
                values, outcome, 5, prior=prior)
            raw = min(0.6, max(0.03, baseline + vol * 4))
            model = 0.5 * raw + 0.5 * baseline
            return model, baseline, {
                "history_sessions": len(values),
                "mean_abs_return30": round(vol, 5),
                "raw_probability": round(raw, 4),
                "method": "volatility_shrunk50_to_empirical_baseline",
                **base_features}
        return build

    for topic, source, outcome, prior in (
            ("drawdown7", "markets_spx", drawdown_outcome, 0.2),
            ("petroleo7", "markets_wti", oil_outcome, 0.3)):
        daily = imported_daily(source, "close")
        if len(daily) >= 60:
            result = session_series_walk_forward(
                topic, daily, 5, price_probability(outcome, prior), outcome,
                min_history_sessions=30)
            cohorts[topic] = {"summary": result["summary"],
                              "rows": result["rows"][-30:],
                              "daily_n": len(daily), "unit": "sessions",
                              "horizon_sessions": 5, **COHORT_META[topic],
                              "from": daily[0]["date"], "to": daily[-1]["date"]}
    energy = imported_daily("omie_pt", "pt_avg")
    if len(energy) >= 60:
        def energy_probability(values):
            ordered = sorted(values[-90:])
            median = ordered[len(ordered)//2]
            recent = sum(values[-30:]) / len(values[-30:])
            baseline = 0.15
            model = min(0.6, max(0.03, baseline + (recent / median - 1) * 0.5)) if median else baseline
            return model, baseline, {"history_days": len(values), "median90": median,
                                     "method": "recent30_vs_median90_shrunk"}
        result = daily_series_walk_forward(
            "energia7", energy, 7, energy_probability,
            lambda future, history: int(max(future) >= 1.5 * sorted(history[-90:])[len(history[-90:])//2]),
            min_history_days=30)
        cohorts["energia7"] = {"summary": result["summary"], "rows": result["rows"][-30:],
                               "daily_n": len(energy), "unit": "calendar_days",
                               **COHORT_META["energia7"],
                               "from": energy[0]["date"], "to": energy[-1]["date"]}
    # Sismo/KEV preferem janela importada 365d quando completa.
    for topic, source, field in (("sismo7", "usgs_m6", "m6"), ("kev7", "cisa_kev", "kev")):
        daily = imported_daily(source, field)
        if len(daily) >= 300:
            result = daily_series_walk_forward(topic, daily, 7, _rate_probability,
                                               lambda future, history=None: int(sum(future) > 0),
                                               min_history_days=30)
            cohorts[topic] = {"summary": result["summary"], "rows": result["rows"][-30:],
                              "daily_n": len(daily), "unit": "calendar_days",
                              **COHORT_META[topic],
                              "from": daily[0]["date"], "to": daily[-1]["date"]}
    adjudications = []
    reputation = state.get("source_reputation")
    if isinstance(reputation, dict):
        adjudications = reputation.get("adjudications") or []
    rating = source_rating_as_of(adjudications, now.isoformat())
    # Fase 44: denominador explicito do stock market -- quantos dos 10
    # activos do grafico/live tem backfill, com sessoes observadas vs
    # esperadas por activo. Coortes so onde ha pergunta definida
    # (drawdown7/petroleo7); os restantes sao cobertura, nao previsao.
    market_assets = {}
    for asset in MARKET_ASSETS:
        item = imported_sources.get(asset.source) or {}
        market_assets[asset.key] = {
            "name": asset.name, "symbol": asset.symbol,
            "source": asset.source, "unit": asset.unit,
            "status": item.get("status") or "missing",
            "observed_days": item.get("observed_days"),
            "expected_days": item.get("expected_days"),
            "coverage": item.get("coverage"),
            "provenance": item.get("provenance"),
            "cohort": {"spx": "drawdown7", "wti": "petroleo7"}.get(asset.key)}
    market_backfill = {
        "assets_n": len(MARKET_ASSETS),
        "complete_n": sum(a["status"] == "complete"
                          for a in market_assets.values()),
        "missing": [a["name"] for a in market_assets.values()
                    if a["status"] != "complete"],
        "observed_total": sum(a["observed_days"] or 0
                              for a in market_assets.values()),
        "expected_total": sum(a["expected_days"] or 0
                              for a in market_assets.values()),
        "assets": market_assets,
        "cohorts_defined": ["drawdown7", "petroleo7"],
        "note": "cobertura ultimo ano por activo; coorte so com pergunta "
                "definida, restantes nao geram previsao"}
    result = {
        "version": VERSION, "shadow": True, "validated": False,
        "cohort_kind": COHORT_KIND, "alerts": False,
        "affects_index": False, "affects_forecasts": False,
        "affects_escalation": False, "automatic_exclusion": False,
        "snapshot_fetched_at": backfill.get("fetched_at"),
        "window_days": backfill.get("window_days"),
        "revision_caveat": "USGS dia atrasado ate max(updated) actual; "
                           "revisoes intermédias/merges/deletes e magnitude "
                           "as-of nao reconstruidos; Yahoo snapshot actual",
        "cohorts": cohorts,
        "source_rating_as_of": rating,
        "feasibility": SOURCE_FEASIBILITY,
        "import_status": imported.get("status"),
        "market_backfill": market_backfill,
        "import_coverage": {
            name: {"status": item.get("status"), "unit": item.get("unit"),
                   "schema_version": item.get("schema_version"),
                   "observed_days": item.get("observed_days"),
                   "expected_days": item.get("expected_days"),
                   "coverage": item.get("coverage"),
                   "missing_n": len(item.get("missing") or []),
                   "events_n": len(item.get("events") or []),
                   "provenance": item.get("provenance")}
            for name, item in imported_sources.items()},
        "deferred_sources": {
            "gdelt_timeline": "breaker/orcamento existentes; nao contornado",
            "ucdp_candidate": "agregado actual retrospectivo; sem versoes as-of",
            "headlines_local": "arquivo local desde dez/2026; sem RSS antigo inventado",
            "fact_check": "so adjudicacoes datadas fornecidas"},
        "denominators": {
            "cohorts_n": len(cohorts),
            "resolved_n": sum(c["summary"]["resolved"] for c in cohorts.values()),
            "indeterminate_n": sum(c["summary"]["indeterminate"] for c in cohorts.values()),
            "daily_n": max((c["daily_n"] for c in cohorts.values()), default=0),
            "adjudicated_resolved_n": (rating or {}).get("denominators", {}).get("resolved_n", 0),
        },
    }
    state["historical_backfill"] = result
    return result
