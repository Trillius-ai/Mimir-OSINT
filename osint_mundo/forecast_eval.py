"""Conservative evaluation of prospective forecasts and calibration summaries."""
import math
from datetime import datetime, timedelta, timezone

MODEL_VERSION = 2
# Fase 34: probabilidades/baselines mudam (prior empírico Beta +
# shrinkage; sismo por janelas empíricas; prior do índice sob degradação
# declarada) e a resolução passa a usar observação arquivada perto do
# vencimento. Cada tópico afectado sobe de versão: coortes antigas não
# são misturadas nem reescritas. quota30 aposentada fica em v2.
TOPIC_MODEL_VERSIONS = {
    "tensao7": 4, "composto7": 4, "sismo7": 4,
    "petroleo7": 3, "pais1": 3, "guerra7": 3, "drawdown7": 3,
    "quota30": 2, "quotarss7": 2,
}
RESOLUTION_OBSERVATION_TOLERANCE_HOURS = 12
RESOLUTION_PROCESSING_GRACE_HOURS = 72


def model_version_for(topic):
    return TOPIC_MODEL_VERSIONS.get(topic, MODEL_VERSION)


def timestamp(raw):
    if not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, OverflowError):
        return None


def finite(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def daily_index_prior(rows, now, formula_version):
    """At most one value per UTC day; earlier complete/degraded observations.

    Fase 34: exigir cobertura 100% fazia daily_n=0 para sempre enquanto
    a news GDELT estivesse stale, apesar do gate de degradação declarada
    (cobertura >=90, sem indisponíveis, stale só news) já aceitar esse
    índice para emitir/resolver. O prior usa o mesmo gate; linhas legacy
    sem unavailable/degraded são aceites só nesse subconjunto declarado.
    """
    latest = {}
    for row in rows:
        t = timestamp(row.get("t"))
        value = row.get("index_observed", row.get("index"))
        stale = set(row.get("stale") or [])
        coverage = row.get("coverage")
        coverage = 100 if coverage is None else coverage
        degraded_ok = (finite(coverage) and not row.get("unavailable")
                       and ((coverage == 100 and not stale)
                            or (90 <= coverage < 100 and stale == {"news"})))
        if (t is None or t >= now or t.date() >= now.date()
                or row.get("v") != formula_version or not finite(value)
                or not degraded_ok):
            continue
        if t.date() not in latest or t > latest[t.date()][0]:
            latest[t.date()] = (t, value)
    return [v for _, v in sorted(latest.values())]


def earthquake_observation(quakes, collected_at, complete):
    """Only dated events from a current USGS batch count as evidence."""
    end = timestamp(collected_at)
    events = set()
    for q in quakes:
        t = timestamp(q.get("time"))
        if end and t and end - timedelta(days=1) <= t <= end and finite(q.get("mag")) and q["mag"] >= 6:
            events.add(t.isoformat())
    return {"m6_times": sorted(events), "quake_complete": bool(complete), "quake_observed": collected_at}


def seismic_outcome(forecast, observations):
    """1 for a timed event in (issue, deadline]; 0 only for full feed coverage.

    Complete rolling 24-hour USGS snapshots must cover the entire interval.
    An incomplete feed may supply positive evidence, never negative evidence.
    """
    start = timestamp(forecast.get("created"))
    end = timestamp(forecast.get("resolve_at"))
    if start is None or end is None or end <= start:
        return None
    windows = []
    for row in observations:
        observed = timestamp(row.get("quake_observed"))
        if observed is None or observed < start or observed > end + timedelta(hours=RESOLUTION_PROCESSING_GRACE_HOURS):
            continue
        for raw in row.get("m6_times") or []:
            event = timestamp(raw)
            if event and start < event <= end and event <= observed:
                return 1
        if row.get("quake_complete") is True:
            windows.append((observed - timedelta(days=1), observed))
    covered = start
    for a, b in sorted(windows):
        if a <= covered:
            covered = max(covered, b)
            if covered >= end:
                return 0
    return None


MIN_DESCRIPTIVE_WINDOWS = 30
# Phase 28: a Brier/skill claim needs outcome diversity, not just windows.
# Thirty resolved windows that all happened (or all did not) say nothing
# about discrimination, so skill abstains until both outcomes are present
# in minimally countable numbers. "Reviewable" only means a human may
# judge the cohort (e.g. the precision check-in); it never auto-validates.
MIN_DESCRIPTIVE_EACH_OUTCOME = 5
MIN_REVIEWABLE_WINDOWS = 100
MIN_REVIEWABLE_EACH_OUTCOME = 10
EVALUATION_VERSION = 9  # fase 34: resolução arquivada auditável
# Fase 29: log loss com clip declarado. Sem clip, uma probabilidade 0/1
# errada daria infinito e uma única janela dominaria a média; o epsilon
# faz parte da definição da métrica e é exposto em cada bloco.
LOG_LOSS_EPSILON = 1e-6
SHADOW_VERSION = 1
SHADOW_METHOD = "ensemble_mean"
THRESHOLDS = {
    "descriptive_windows": MIN_DESCRIPTIVE_WINDOWS,
    "descriptive_each_outcome": MIN_DESCRIPTIVE_EACH_OUTCOME,
    "reviewable_windows": MIN_REVIEWABLE_WINDOWS,
    "reviewable_each_outcome": MIN_REVIEWABLE_EACH_OUTCOME,
}


def _window(f):
    """Use actual UTC timestamps; reject contradictory declared horizons."""
    start, end = timestamp(f.get("created")), timestamp(f.get("resolve_at"))
    if start is None or end is None or end <= start:
        return None
    seconds = (end - start).total_seconds()
    declared = f.get("horizon_days")
    if declared is not None and (not finite(declared) or abs(declared - seconds / 86400) > 1e-10):
        return None
    return start, end, seconds


def _identity(f, window):
    fid = f.get("id")
    model, formula = f.get("model_version"), f.get("formula_version")
    if (not isinstance(fid, str) or not fid or "-" not in fid
            or type(model) is not int or model <= 0 or type(formula) is not int or formula <= 0):
        return None
    topic = fid.split("-", 1)[0]
    # Country-selected questions describe different targets. Do not mix them.
    target = f.get("country") if topic == "pais1" else ""
    if not isinstance(target, str) or (topic == "pais1" and not target):
        return None
    if not topic:
        return None
    question = f.get("question", "")
    if not isinstance(question, str):
        return None
    return model, formula, topic, target, question.strip(), window[2]


def _outcome_status(f, window, as_of):
    outcome = f.get("outcome")
    if f.get("indeterminate"):
        return "indeterminate" if outcome is None else "invalid"
    if outcome is None:
        return "overdue" if as_of > window[1] + timedelta(hours=RESOLUTION_PROCESSING_GRACE_HOURS) else "open"
    if type(outcome) is not int or outcome not in (0, 1):
        return "invalid"
    resolved = timestamp(f.get("resolved_at"))
    if resolved is None:
        return "unverified"
    if not window[1] <= resolved <= min(as_of, window[1] + timedelta(hours=RESOLUTION_PROCESSING_GRACE_HOURS)):
        return "invalid"
    observed = timestamp(f.get("resolution_observation_at"))
    if observed is not None:
        tolerance = timedelta(hours=RESOLUTION_OBSERVATION_TOLERANCE_HOURS)
        if not window[1] - tolerance <= observed <= window[1] + tolerance:
            return "invalid"
    elif resolved > window[1] + timedelta(hours=2):
        # Legacy sem observação arquivada só era válido na graça antiga.
        return "invalid"
    return "resolved"


def _wilson(positive, n):
    """Illustrative binomial 95% interval; serial dependence may invalidate it."""
    if not n:
        return None
    z = 1.959963984540054
    p = positive / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0, centre - half), 4), round(min(1, centre + half), 4)]


def _log_loss(prob, outcome):
    clipped = min(1 - LOG_LOSS_EPSILON, max(LOG_LOSS_EPSILON, prob))
    return -(outcome * math.log(clipped) + (1 - outcome) * math.log(1 - clipped))


def _verdict(n, positives, baseline_total):
    """Abstain / descriptive / reviewable from non-overlapping windows only."""
    negatives = n - positives
    reasons = []
    if n < MIN_DESCRIPTIVE_WINDOWS:
        reasons.append("windows")
    if positives < MIN_DESCRIPTIVE_EACH_OUTCOME:
        reasons.append("positives")
    if negatives < MIN_DESCRIPTIVE_EACH_OUTCOME:
        reasons.append("negatives")
    if n and baseline_total <= 0:
        reasons.append("baseline_zero_error")
    if reasons:
        verdict = "abstain"
    elif n >= MIN_REVIEWABLE_WINDOWS and min(positives, negatives) >= MIN_REVIEWABLE_EACH_OUTCOME:
        verdict = "reviewable"
    else:
        verdict = "descriptive"
    return verdict, reasons, {
        "windows": max(0, MIN_DESCRIPTIVE_WINDOWS - n),
        "positives": max(0, MIN_DESCRIPTIVE_EACH_OUTCOME - positives),
        "negatives": max(0, MIN_DESCRIPTIVE_EACH_OUTCOME - negatives),
    }


def _summarize(rows, as_of, nonoverlap=False):
    counts = dict.fromkeys(("resolved", "open", "overdue", "indeterminate", "unverified", "invalid"), 0)
    total, baseline = 0.0, 0.0
    log_total, baseline_log_total = 0.0, 0.0
    positives = 0
    prob_sum = 0.0
    deltas = []
    bins = [[0, 0.0, 0] for _ in range(5)]
    for f, window in rows:
        status = _outcome_status(f, window, as_of)
        counts[status] += 1
        if status != "resolved":
            continue
        p, base, outcome = f["prob"], f["baseline"], f["outcome"]
        total += (p - outcome) ** 2
        baseline += (base - outcome) ** 2
        log_total += _log_loss(p, outcome)
        baseline_log_total += _log_loss(base, outcome)
        deltas.append((p - outcome) ** 2 - (base - outcome) ** 2)
        positives += outcome
        prob_sum += p
        b = bins[min(4, int(p * 5))]
        b[0] += 1
        b[1] += p
        b[2] += outcome
    n = counts["resolved"]
    verdict, reasons, remaining = _verdict(n, positives, baseline) if nonoverlap else ("abstain", ["overlapping"], None)
    descriptive = verdict in ("descriptive", "reviewable")
    # Paired per-window delta interval: illustrative only. Adjacent windows
    # can still be serially dependent, so this never proves superiority.
    delta_ci = None
    if descriptive and n >= 2:
        mean = sum(deltas) / n
        var = sum((d - mean) ** 2 for d in deltas) / (n - 1)
        half = 1.959963984540054 * math.sqrt(var / n)
        delta_ci = [round(mean - half, 4), round(mean + half, 4)]
    ece = (sum(b[0] / n * abs(b[1] / b[0] - b[2] / b[0]) for b in bins if b[0])
           if descriptive and n else None)
    # Fase 29: denominador de resolução apenas reportado, nunca um gate.
    # due conta só janelas já vencidas com desfecho conhecido ou perdido;
    # janelas abertas ainda não são sucesso nem falha de resolução.
    due = counts["resolved"] + counts["indeterminate"] + counts["overdue"]
    return {**counts, "issued": len(rows), "due": due,
            "resolution_rate": round(counts["resolved"] / due, 4) if due else None,
            "positives": positives, "negatives": n - positives,
            "base_rate": round(positives / n, 4) if n else None,
            "mean_probability": round(prob_sum / n, 4) if n else None,
            "calibration_in_the_large": round(prob_sum / n - positives / n, 4) if n else None,
            "brier": round(total / n, 4) if n else None,
            "baseline": round(baseline / n, 4) if n else None,
            "log_loss": round(log_total / n, 4) if n else None,
            "baseline_log_loss": round(baseline_log_total / n, 4) if n else None,
            "log_loss_n": n, "log_loss_epsilon": LOG_LOSS_EPSILON,
            "brier_delta": round((total - baseline) / n, 4) if n else None,
            "brier_delta_ci95_illustrative": delta_ci,
            "expected_calibration_error": round(ece, 4) if ece is not None else None,
            "skill": round(1 - total / baseline, 4) if descriptive and baseline > 0 else None,
            "verdict": verdict, "abstain_reasons": reasons if verdict == "abstain" else [],
            "remaining_to_descriptive": remaining,
            "sample": verdict if descriptive else "limited",
            "bins": [{"range": [i / 5, (i + 1) / 5], "n": b[0],
                      "mean_probability": round(b[1] / b[0], 4) if b[0] else None,
                      "observed_rate": round(b[2] / b[0], 4) if b[0] else None,
                      **({"observed_rate_wilson95": _wilson(b[2], b[0])} if nonoverlap else {})}
                     for i, b in enumerate(bins)]}


def _shadow_summary(rows, as_of):
    """Shadow pré-registado nas mesmas janelas não sobrepostas da coorte.

    Só entram janelas resolvidas com shadow_version/shadow_probs válidos;
    legacy sem shadow contribui n=0 e métricas None, nunca zero. O
    veredicto é do subconjunto shadow sozinho (limiares da fase 28:
    janelas e diversidade de resultados); não há skill shadow, por isso
    um modelo perfeito não bloqueia o delta emparelhado, que continua
    definido. Shadow idêntico ao modelo (ex.: sismo, prob=baseline) não
    tem delta: distinct_n=0 devolve None com razão "identical", não 0.
    """
    n = distinct_n = positives = invalid_n = 0
    shadow_total = model_total = 0.0
    shadow_log_total = model_log_total = 0.0
    deltas = []
    for f, window in rows:
        if _outcome_status(f, window, as_of) != "resolved":
            continue
        probs = f.get("shadow_probs")
        shadow = probs.get(SHADOW_METHOD) if isinstance(probs, dict) else None
        if f.get("shadow_version") != SHADOW_VERSION or not finite(shadow) or not 0 <= shadow <= 1:
            # Ausência legacy não é inválido; shadow presente mas partido é.
            if "shadow_probs" in f or "shadow_version" in f:
                invalid_n += 1
            continue
        outcome = f["outcome"]
        n += 1
        positives += outcome
        distinct_n += shadow != f["prob"]
        shadow_total += (shadow - outcome) ** 2
        model_total += (f["prob"] - outcome) ** 2
        shadow_log_total += _log_loss(shadow, outcome)
        model_log_total += _log_loss(f["prob"], outcome)
        deltas.append((shadow - outcome) ** 2 - (f["prob"] - outcome) ** 2)
    # baseline_total=1: sem rácio de skill, o gate baseline_zero_error da
    # fase 28 não se aplica ao delta; janelas/resultados aplicam-se.
    verdict, reasons, remaining = _verdict(n, positives, 1)
    if n == 0:
        reasons = ["no_shadow", *reasons]
    elif distinct_n == 0:
        verdict = "abstain"
        reasons = ["identical", *reasons]
    descriptive = verdict in ("descriptive", "reviewable")
    delta = round(sum(deltas) / n, 4) if n and distinct_n else None
    delta_ci = None
    if descriptive and delta is not None and n >= 2:
        mean = sum(deltas) / n
        var = sum((d - mean) ** 2 for d in deltas) / (n - 1)
        half = 1.959963984540054 * math.sqrt(var / n)
        delta_ci = [round(mean - half, 4), round(mean + half, 4)]
    return {"shadow_version": SHADOW_VERSION, "method": SHADOW_METHOD,
            "n": n, "distinct_n": distinct_n, "invalid_n": invalid_n,
            "positives": positives, "negatives": n - positives,
            "brier": round(shadow_total / n, 4) if n else None,
            "model_brier": round(model_total / n, 4) if n else None,
            "log_loss": round(shadow_log_total / n, 4) if n else None,
            "model_log_loss": round(model_log_total / n, 4) if n else None,
            "log_loss_n": n, "log_loss_epsilon": LOG_LOSS_EPSILON,
            "brier_delta": delta,
            "brier_delta_ci95_illustrative": delta_ci,
            "verdict": verdict,
            "abstain_reasons": reasons if verdict == "abstain" else [],
            "remaining_to_descriptive": remaining,
            "validated": False}


def _nonoverlapping(rows):
    """Greedy chronological selection on issuance windows, never outcomes.

    Open/indeterminate/unverified windows occupy their full interval too.
    This avoids choosing a different forecast merely because it resolved.
    Adjacent intervals are allowed; independence is still not established.
    """
    chosen = []
    end = None
    for f, window in sorted(rows, key=lambda row: (row[1][0], row[1][1], row[0]["id"])):
        if end is None or window[0] >= end:
            chosen.append((f, window))
            end = window[1]
    return chosen


def calibration(forecasts, as_of=None):
    """Prospective cohort review; never pool Brier across incompatible questions."""
    as_of = as_of or datetime.now(timezone.utc)
    by_id, conflicts = {}, set()
    legacy_count, excluded = 0, 0
    for f in forecasts:
        if not isinstance(f, dict):
            excluded += 1
            continue
        fid = f.get("id")
        topic = fid.split("-", 1)[0] if isinstance(fid, str) and "-" in fid else ""
        legacy_count += f.get("model_version") != model_version_for(topic)
        if not isinstance(fid, str) or not fid:
            excluded += 1
            continue
        if fid in by_id and by_id[fid] != f:
            conflicts.add(fid)
        else:
            by_id[fid] = f
    cohorts = {}
    for fid, f in by_id.items():
        if fid in conflicts:
            continue
        window = _window(f)
        key = _identity(f, window) if window else None
        p, base = f.get("prob"), f.get("baseline")
        if key is None or window[0] > as_of or not finite(p) or not finite(base) or not 0 <= p <= 1 or not 0 <= base <= 1:
            excluded += 1
            continue
        cohorts.setdefault(key, []).append((f, window))
    summaries, current_topics = [], {}
    for (model, formula, topic, target, question, seconds), rows in sorted(cohorts.items()):
        selected = _nonoverlapping(rows)
        paired = _summarize(selected, as_of, nonoverlap=True)
        paired["excluded_overlap"] = len(rows) - len(selected)
        paired["shadow"] = _shadow_summary(selected, as_of)
        summary = {**_summarize(rows, as_of), "model_version": model, "formula_version": formula,
                   "topic": topic, "target": target or None, "question": question or None,
                   "horizon_days": seconds / 86400,
                   "sample": paired["sample"], "verdict": paired["verdict"],
                   "abstain_reasons": paired["abstain_reasons"],
                   "remaining_to_descriptive": paired["remaining_to_descriptive"],
                   "non_overlapping": paired, "shadow": paired["shadow"],
                   "validated": False}
        summaries.append(summary)
        if model == model_version_for(topic):
            current_topics.setdefault(topic, []).append(summary)
    # Backward-compatible topic view: retain counts, but do not pool unlike cohorts.
    groups = {}
    for topic, entries in current_topics.items():
        if len(entries) == 1:
            groups[topic] = entries[0]
        else:
            counts = {key: sum(entry[key] for entry in entries) for key in
                      ("resolved", "open", "overdue", "indeterminate", "unverified", "invalid", "issued")}
            due = counts["resolved"] + counts["indeterminate"] + counts["overdue"]
            groups[topic] = {**counts, "brier": None, "baseline": None, "skill": None,
                             "log_loss": None, "baseline_log_loss": None, "log_loss_n": 0,
                             "log_loss_epsilon": LOG_LOSS_EPSILON, "due": due,
                             "resolution_rate": round(counts["resolved"] / due, 4) if due else None,
                             "shadow": None,
                             "bins": [], "sample": "limited", "verdict": "abstain",
                             "abstain_reasons": ["mixed_cohorts"], "mixed_cohorts": True,
                             "cohort_count": len(entries), "validated": False}
    verdicts = dict.fromkeys(("abstain", "descriptive", "reviewable"), 0)
    for summary in summaries:
        verdicts[summary["verdict"]] += 1
        # Fase 32: relógio honesto — dias mínimos até descritivo se cada
        # janela não sobreposta resolver e houver diversidade; não é
        # promessa de precisão nem de data (resultados podem não variar).
        remaining = (summary.get("remaining_to_descriptive") or {}).get("windows") or 0
        horizon = summary.get("horizon_days") or 0
        summary["precision_clock"] = {
            "remaining_windows": remaining, "horizon_days": horizon,
            "min_days_to_descriptive": round(remaining * horizon, 1) if remaining else 0,
            "needs_outcome_diversity": bool(
                (summary.get("remaining_to_descriptive") or {}).get("positives")
                or (summary.get("remaining_to_descriptive") or {}).get("negatives")),
            "validated": False}
    return {"model_version": MODEL_VERSION, "model_versions": dict(TOPIC_MODEL_VERSIONS),
            "evaluation_version": EVALUATION_VERSION,
            "groups": groups, "cohorts": summaries, "legacy_count": legacy_count,
            "as_of": as_of.isoformat(),
            "excluded_records": excluded + len(conflicts), "conflicting_ids": len(conflicts),
            "minimum_descriptive_windows": MIN_DESCRIPTIVE_WINDOWS,
            "thresholds": THRESHOLDS, "verdict_counts": verdicts,
            "log_loss_epsilon": LOG_LOSS_EPSILON,
            "shadow_version": SHADOW_VERSION, "shadow_method": SHADOW_METHOD,
            "validated": False, "interval_assumption": "binomial independence not established",
            "selection": "chronological_nonoverlap_including_unresolved"}
