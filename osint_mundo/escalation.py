"""Fase 36: cadeia de escalada militar actor -> alvo, em modo sombra.

Liga precursores relatados em manchetes ja recolhidas (ameacas, diplomacia,
bloqueio, movimentos navais/aereos, tankers, reconhecimento, exercicios,
logistica, medico e busca/salvamento) ao outcome strike do mesmo par
actor/alvo. Nao cria fontes, alertas nem limiares de notificacao; nao altera
o indice de tensao. A probabilidade e declarada nao calibrada e o veredicto
fica abstain ate existirem janelas resolvidas suficientes. Ausencia de
manchete nunca e tratada como zero: sem cobertura suficiente, o outcome
expirado fica indeterminado.
"""
import hashlib
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone

VERSION = 1
HORIZON_DAYS = 7
BASELINE = 0.02
HALF_LIFE_DAYS = 7.0
CHAIN_WINDOW_DAYS = 30
EVENT_WEIGHTS = {
    "threat": 8.0,
    "diplomatic": 5.0,
    "blockade": 14.0,
    "naval": 12.0,
    "air": 12.0,
    "tanker": 16.0,
    "recon": 10.0,
    "exercise": 8.0,
    "logistics": 10.0,
    "medical": 12.0,
    "sar": 14.0,
    "strike": 0.0,  # outcome, nunca precursor do proprio score
}
# Ordem de especificidade: um tanker nao deve cair em air generico, um
# hospital ship nao deve cair em naval generico, strike vence tudo.
EVENT_PATTERNS = (
    ("strike", r"\b(airstrikes?|air strikes?|bomb(?:s|ed|ing)?|missile strikes?|"
               r"launched (?:an? )?(?:attack|strike)|attacked|struck|ataques? aereos?|"
               r"bombarde\w*|atingiu|atacou)\b"),
    ("tanker", r"\b((?:aerial |air )?refuel\w*|tankers?|kc-?135|kc-?46|"
               r"reabastec\w* aereo)\b"),
    ("sar", r"\b(search and rescue|rescue aircraft|hc-?130j|busca e salvamento|"
            r"salvamento)\b"),
    ("medical", r"\b(hospital ship|medical (?:ship|support|evacuation)|"
                r"navio[- ]hospital|apoio medico)\b"),
    ("recon", r"\b(reconnaissance|surveillance flights?|spy (?:plane|aircraft|flights?)|"
              r"reconhecimento|voos? de vigilancia)\b"),
    ("exercise", r"\b(military exercises?|training exercises?|amphibious training|"
                 r"exercicios? militares?|treino anfibio)\b"),
    ("blockade", r"\b(blockade|oil embargo|fuel embargo|bloqueio|embargo)\b"),
    ("naval", r"\b(warships?|naval (?:buildup|deployment|forces?|base)|destroyers?|"
              r"aircraft carriers?|submarines?|navios? de guerra|forcas navais)\b"),
    ("air", r"\b(fighter jets?|bombers?|military aircraft|air force deployment|"
            r"cacas?|bombardeiros?|aeronaves militares)\b"),
    ("logistics", r"\b(deploy(?:s|ed|ing|ment)? (?:troops|forces|hundreds|thousands)|"
                  r"troop buildup|military buildup|additional forces|"
                  r"reforcos militares|concentracao militar)\b"),
    ("diplomatic", r"\b(severed diplomatic|expel\w* diplomats?|ultimatum|"
                   r"ruptura diplomatica|expuls\w* diplomaticos)\b"),
    ("threat", r"\b(threaten\w*|threats? of (?:military|attack)|warn\w* of (?:attack|war)|"
               r"military action (?:against|may)|ameac\w*|ameacas?)\b"),
)
# Aliases EN/PT. Nomes de lideres/orgaos contam como actor estatal apenas
# quando aparecem no titulo; sem actor/alvo explicitos nao se inventa ligacao.
ACTORS = {
    "United States": r"united states|u\.s\.a?\.?|usa|us|american|pentagon|trump|"
                     r"southern command|estados unidos|norte[- ]americano",
    "Cuba": r"cuba|cuban|havana|cubano",
    "Russia": r"russia|russian|moscow|russia|russo|moscovo",
    "Ukraine": r"ukraine|ukrainian|kyiv|kiev|ucrania|ucraniano",
    "China": r"china|chinese|beijing|chines|pequim",
    "Taiwan": r"taiwan|taiwanese|taipei",
    "Iran": r"iran|iranian|tehran|irao|iraniano|teerao",
    "Israel": r"israel|israeli|israelita",
    "North Korea": r"north korea|north korean|pyongyang|coreia do norte",
    "South Korea": r"south korea|south korean|seoul|coreia do sul",
    "Venezuela": r"venezuela|venezuelan|caracas|venezuelano",
    "NATO": r"nato|otan",
    "India": r"india|indian|new delhi",
    "Pakistan": r"pakistan|pakistani|islamabad|paquistao",
    "Turkey": r"turkey|turkish|ankara|turquia|turco",
    "United Kingdom": r"united kingdom|britain|british|london|reino unido|britanico",
    "France": r"france|french|paris|franca|frances",
    "Germany": r"germany|german|berlin|alemanha|alemao",
    "Poland": r"poland|polish|warsaw|polonia|polaco",
    "Japan": r"japan|japanese|tokyo|japao|japones",
    "Philippines": r"philippines|philippine|manila|filipinas",
    "Yemen": r"yemen|yemeni|houthi|iemen",
    "Lebanon": r"lebanon|lebanese|beirut|libano",
    "Syria": r"syria|syrian|damascus|siria",
}
_ACTOR_RES = {name: re.compile(r"\b(?:" + pat + r")\b", re.I)
              for name, pat in ACTORS.items()}
_EVENT_RES = tuple((kind, re.compile(pat, re.I)) for kind, pat in EVENT_PATTERNS)
_STOP = {"the", "a", "an", "of", "to", "in", "on", "near", "against", "says",
         "say", "after", "before", "with", "for", "and", "de", "da", "do",
         "em", "para", "contra", "perto"}


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", str(text or ""))
                   if not unicodedata.combining(c)).casefold()


def _parse_ts(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value:
        return None
    try:
        if re.fullmatch(r"\d{8}T\d{6}Z", value):
            return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def classify(title):
    """Tipos presentes no titulo, por especificidade; [] se nenhum."""
    folded = _fold(title)
    return [kind for kind, pattern in _EVENT_RES if pattern.search(folded)]


def actor_target(title):
    """(actor, target) explicitos no titulo ou (None, None).

    Primeira mencao = actor, primeira mencao distinta posterior = alvo.
    E uma heuristica declarada: manchetes sem os dois lados ficam fora da
    cadeia e contam no denominador de nao ligados.
    """
    folded = _fold(title)
    mentions = []
    for name, pattern in _ACTOR_RES.items():
        match = pattern.search(folded)
        if match:
            mentions.append((match.start(), name))
    mentions.sort()
    if len({name for _, name in mentions}) < 2:
        return None, None
    actor = mentions[0][1]
    target = next(name for _, name in mentions if name != actor)
    return actor, target


def _tokens(title):
    return {t for t in re.findall(r"[a-z0-9]+", _fold(title))
            if t not in _STOP and len(t) > 1}


def _similar(a, b):
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / len(ta | tb) >= 0.85


def extract_events(headlines, now=None, clamp_future=True):
    """Eventos tipificados de manchetes; denominadores incluidos."""
    now = now or datetime.now(timezone.utc)
    events, scanned, typed, unlinked = [], 0, 0, 0
    for row in headlines or []:
        if not isinstance(row, dict):
            continue
        refs = [row, *(row.get("alternate_reports") or [])]
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        scanned += 1
        kinds = classify(title)
        if not kinds:
            continue
        typed += 1
        actor, target = actor_target(title)
        if not actor:
            unlinked += 1
            continue
        ts = (_parse_ts(row.get("published")) or _parse_ts(row.get("observed"))
              or now)
        if clamp_future and ts > now + timedelta(minutes=10):
            ts = now
        sources = []
        for ref in refs:
            if isinstance(ref, dict) and ref.get("url"):
                sources.append({"title": str(ref.get("title") or title)[:500],
                                "url": ref["url"],
                                "domain": str(ref.get("domain") or "")[:200]})
        events.append({
            "actor": actor, "target": target, "kind": kinds[0],
            "kinds": kinds, "title": title[:500], "ts": ts.isoformat(),
            "sources": sources[:9],
            "domains": sorted({s["domain"] for s in sources if s["domain"]}),
        })
    return events, {"headlines_scanned": scanned, "typed": typed,
                    "unlinked": unlinked, "linked": len(events)}


def dedupe_events(events):
    """Funde relatos near-duplicate do mesmo par/tipo em 72 h.

    Mantem o relato mais antigo como ancora temporal, junta fontes/dominios
    e conta relatos; republicacao nao multiplica o score como evento novo.
    """
    merged = []
    for event in sorted(events or [], key=lambda e: e.get("ts") or ""):
        ts = _parse_ts(event.get("ts"))
        found = None
        for kept in merged:
            if (kept["actor"], kept["target"], kept["kind"]) != \
                    (event["actor"], event["target"], event["kind"]):
                continue
            kept_ts = _parse_ts(kept["ts"])
            if ts and kept_ts and abs((ts - kept_ts).total_seconds()) <= 72 * 3600 \
                    and _similar(kept["title"], event["title"]):
                found = kept
                break
        if found is None:
            row = dict(event)
            row["reports"] = 1
            row["last_seen"] = event["ts"]
            merged.append(row)
            continue
        found["reports"] += 1
        found["last_seen"] = max(found["last_seen"], event["ts"])
        known = {s["url"] for s in found["sources"]}
        for source in event.get("sources") or []:
            if source["url"] not in known and len(found["sources"]) < 9:
                found["sources"].append(source)
                known.add(source["url"])
        found["domains"] = sorted({s["domain"] for s in found["sources"]
                                    if s["domain"]})
        for kind in event.get("kinds") or []:
            if kind not in found["kinds"]:
                found["kinds"].append(kind)
    for row in merged:
        digest = hashlib.sha256(
            f"{row['actor']}|{row['target']}|{row['kind']}|{row['ts']}|"
            f"{_fold(row['title'])}".encode()).hexdigest()[:16]
        row["id"] = digest
    return merged


def chain_score(events, now):
    """Score 0-100 transparente: pesos x decay, diversidade, corroboracao."""
    precursors = [e for e in events if e["kind"] != "strike"]
    components = []
    raw = 0.0
    for event in precursors:
        ts = _parse_ts(event["ts"]) or now
        age_days = max(0.0, (now - ts).total_seconds() / 86400)
        decay = 0.5 ** (age_days / HALF_LIFE_DAYS)
        corroboration = 1.0 + 0.15 * math.log1p(max(0, len(event.get("domains") or []) - 1))
        points = EVENT_WEIGHTS[event["kind"]] * decay * corroboration
        raw += points
        components.append({"kind": event["kind"], "ts": event["ts"],
                           "weight": EVENT_WEIGHTS[event["kind"]],
                           "age_days": round(age_days, 2),
                           "decay": round(decay, 3),
                           "domains": len(event.get("domains") or []),
                           "points": round(points, 2)})
    kinds = sorted({e["kind"] for e in precursors})
    diversity = 4.0 * max(0, len(kinds) - 1)
    raw += diversity
    score = 100.0 * (1.0 - math.exp(-raw / 55.0)) if raw else 0.0
    return {"score": round(score, 1), "raw_points": round(raw, 2),
            "diversity_points": diversity, "kinds": kinds,
            "half_life_days": HALF_LIFE_DAYS, "components": components}


def shadow_probability(score):
    """Mapeamento declarado, nao calibrado; tecto 0.50 por abstencao."""
    return round(min(0.50, 0.02 + 0.48 / (1.0 + math.exp(-(score - 55.0) / 12.0))), 4)


def build_chains(events, now):
    """Cadeias actor->target dos ultimos 30 dias, ordenadas por score."""
    cutoff = now - timedelta(days=CHAIN_WINDOW_DAYS)
    grouped = {}
    for event in dedupe_events(events):
        ts = _parse_ts(event["ts"])
        if ts is None or ts < cutoff or ts > now + timedelta(minutes=10):
            continue
        grouped.setdefault((event["actor"], event["target"]), []).append(event)
    chains = []
    for (actor, target), rows in grouped.items():
        rows.sort(key=lambda e: e["ts"])
        scored = chain_score(rows, now)
        strikes = [e for e in rows if e["kind"] == "strike"]
        domains = sorted({d for e in rows for d in e.get("domains") or []})
        chains.append({
            "actor": actor, "target": target,
            "score": scored["score"], "raw_points": scored["raw_points"],
            "diversity_points": scored["diversity_points"],
            "half_life_days": scored["half_life_days"],
            "kinds": scored["kinds"],
            "sequence": [{"kind": e["kind"], "ts": e["ts"],
                          "title": e["title"], "reports": e.get("reports", 1),
                          "domains": e.get("domains") or []} for e in rows],
            "components": scored["components"],
            "events_n": len(rows),
            "precursors_n": len(rows) - len(strikes),
            "reports_n": sum(e.get("reports", 1) for e in rows),
            "domains": domains, "domains_n": len(domains),
            "first_ts": rows[0]["ts"], "last_ts": rows[-1]["ts"],
            "outcome_strike": bool(strikes),
            "strike_ts": strikes[-1]["ts"] if strikes else None,
            "prob_7d_shadow": shadow_probability(scored["score"]),
            "baseline": BASELINE, "calibrated": False, "verdict": "abstain",
        })
    return sorted(chains, key=lambda c: (-c["score"], c["actor"], c["target"]))


def _coverage(state):
    quota = state.get("rss_quota") or {}
    return {"headlines_n": len(state.get("news") or []),
            "rss_denominator": quota.get("denominator"),
            "rss_domains": quota.get("domains"),
            "rss_sufficient": bool(quota.get("sufficient"))}


def _resolve_ledger(ledger, events, coverage, now):
    strikes = [e for e in dedupe_events(events) if e["kind"] == "strike"]
    for row in ledger:
        if row.get("status") != "issued" or row.get("outcome") is not None \
                or row.get("indeterminate"):
            continue
        created = _parse_ts(row.get("created"))
        deadline = _parse_ts(row.get("resolve_at"))
        hit = next((e for e in strikes
                    if e["actor"] == row["actor"] and e["target"] == row["target"]
                    and created and deadline
                    and created < (_parse_ts(e["ts"]) or created) <= deadline), None)
        if hit:
            row["outcome"] = 1
            row["resolved_at"] = hit["ts"]
            row["resolution"] = "strike_observed"
        elif deadline and now >= deadline:
            # Sem strike observado so resolve 0 com cobertura declarada
            # suficiente; ausencia sem cobertura e indeterminada, nunca zero.
            if coverage.get("rss_sufficient") and (coverage.get("headlines_n") or 0) >= 20:
                row["outcome"] = 0
                row["resolved_at"] = now.isoformat()
                row["resolution"] = "no_strike_with_coverage"
            else:
                row["indeterminate"] = True
                row["resolution"] = "insufficient_coverage"
            row["resolution_coverage"] = coverage
    return ledger


def update_escalation(state, now):
    """Actualiza ledger de eventos/candidatos sombra e resumo API/UI."""
    extracted, denominators = extract_events(state.get("news") or [], now)
    stored = [e for e in (state.get("escalation_events") or [])
              if isinstance(e, dict) and e.get("actor") and e.get("target")]
    events = dedupe_events(stored + extracted)
    cutoff = now - timedelta(days=180)
    events = [e for e in events if (_parse_ts(e["ts"]) or now) >= cutoff][-2000:]
    state["escalation_events"] = events
    chains = build_chains(events, now)
    coverage = _coverage(state)
    ledger = [r for r in (state.get("escalation_ledger") or []) if isinstance(r, dict)]
    _resolve_ledger(ledger, events, coverage, now)
    known = {r.get("id") for r in ledger}
    for chain in chains:
        candidate_id = (f"esc-{chain['actor']}-{chain['target']}-"
                        f"{now.date().isoformat()}").replace(" ", "-").lower()
        if candidate_id in known:
            continue
        eligible = chain["precursors_n"] >= 2 and len(chain["kinds"]) >= 2 \
            and chain["domains_n"] >= 2 and not chain["outcome_strike"]
        reason = None if eligible else (
            "strike_already_observed" if chain["outcome_strike"] else
            "insufficient_precursors_or_domains")
        ledger.append({
            "id": candidate_id, "date": now.date().isoformat(),
            "created": now.isoformat(),
            "resolve_at": (now + timedelta(days=HORIZON_DAYS)).isoformat(),
            "actor": chain["actor"], "target": chain["target"],
            "horizon_days": HORIZON_DAYS,
            "status": "issued" if eligible else "blocked", "reason": reason,
            "score": chain["score"], "kinds": chain["kinds"],
            "precursors_n": chain["precursors_n"],
            "domains_n": chain["domains_n"],
            "prob": chain["prob_7d_shadow"] if eligible else None,
            "baseline": BASELINE, "calibrated": False, "verdict": "abstain",
            "coverage": coverage, "outcome": None, "indeterminate": False,
            "alerts": False,
        })
    state["escalation_ledger"] = ledger[-2000:]
    issued = [r for r in ledger if r.get("status") == "issued"]
    resolved = [r for r in issued if r.get("outcome") in (0, 1)]
    positives = sum(r["outcome"] for r in resolved)
    result = {
        "version": VERSION, "mode": "shadow", "alerts": False,
        "calibrated": False, "validated": False, "verdict": "abstain",
        "horizon_days": HORIZON_DAYS, "baseline": BASELINE,
        "denominators": denominators, "coverage": coverage,
        "chains": chains[:20], "chains_n": len(chains),
        "events_n": len(events),
        "issued": len(issued),
        "blocked": len([r for r in ledger if r.get("status") == "blocked"]),
        "resolved": len(resolved), "positives": positives,
        "negatives": len(resolved) - positives,
        "indeterminate": len([r for r in issued if r.get("indeterminate")]),
        "remaining_to_descriptive": {
            "windows": max(0, 30 - len(resolved)),
            "positives": max(0, 5 - positives),
            "negatives": max(0, 5 - (len(resolved) - positives))},
    }
    state["military_escalation"] = result
    return result


def backtest(headlines, as_of, horizon_days=HORIZON_DAYS):
    """Avalia cadeia so com relatos ate as_of; outcome na janela seguinte.

    Nenhum resultado futuro entra no score: eventos apos as_of servem
    apenas para rotular o outcome strike.
    """
    events, denominators = extract_events(headlines, as_of, clamp_future=False)
    events = dedupe_events(events)
    before = [e for e in events if (_parse_ts(e["ts"]) or as_of) <= as_of]
    chains = build_chains(before, as_of)
    deadline = as_of + timedelta(days=horizon_days)
    for chain in chains:
        hit = next((e for e in events if e["kind"] == "strike"
                    and e["actor"] == chain["actor"]
                    and e["target"] == chain["target"]
                    and as_of < (_parse_ts(e["ts"]) or as_of) <= deadline), None)
        chain["backtest_outcome"] = 1 if hit else None
        chain["backtest_strike_ts"] = hit["ts"] if hit else None
    return {"as_of": as_of.isoformat(), "horizon_days": horizon_days,
            "denominators": denominators, "chains": chains,
            "calibrated": False, "verdict": "abstain"}
