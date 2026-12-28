"""Fase 32: hipóteses de investimento em modo sombra.

Radar de investigação pessoal: pré-regista teses falsificáveis por classe/
proxy, com catalisador, prazo, risco, invalidação e custos de cenário.
Não executa ordens, não recomenda a ninguém, não usa perfil pessoal e
não gera alertas. Ausência de sinal bloqueia; nunca entra como zero.
"""
import hashlib
import json
import math
from datetime import timedelta

VERSION = 1
HORIZONS = (5, 20, 60)
# Custos de cenário (ida+volta, bps) declarados, não medidos: spread +
# comissão/slippage + FX. TER/impostos fora, assinalados no cartão.
COST_BPS = 35
TEMPLATES = (
    {"id": "energia_choque", "proxy": "Brent/WTI vs acções globais",
     "thesis": "Choque energético com tensão alta pode fazer energia superar acções globais.",
     "signal": "rss_quota_share", "threshold": 20.0,
     "invalidation": "Quota RSS normaliza abaixo de 10% e tensão cai abaixo de 35."},
    {"id": "ciber_pressao", "proxy": "Cibersegurança temática vs acções globais",
     "thesis": "Pressão ciber medida (KEV/IODA) pode deslocar procura por segurança.",
     "signal": "cyber_points", "threshold": 4.0,
     "invalidation": "Componente ciber abaixo de 2 sem novos KEV em 7 dias."},
    {"id": "tensao_defensiva", "proxy": "Ouro/obrigações euro vs acções globais",
     "thesis": "Tensão global alta pode favorecer activos defensivos.",
     "signal": "tension_index", "threshold": 55.0,
     "invalidation": "Tensão abaixo de 40 durante 3 dias."},
    {"id": "drawdown_reversao", "proxy": "Acções globais vs caixa",
     "thesis": "Drawdown profundo com tensão a estabilizar pode preceder reversão parcial.",
     "signal": "markets_drawdown", "threshold": -8.0, "below": True,
     "invalidation": "Novo mínimo de drawdown além de -12%."},
    {"id": "europa_exposicao", "proxy": "Europa vs acções globais",
     "thesis": "Exposição externa europeia alta pode penalizar Europa face ao mundo.",
     "signal": "europe_exposure", "threshold": 6.0,
     "invalidation": "Exposição externa de Lisboa abaixo de 3."},
)


def _num(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def signals(state):
    """Sinais medidos com denominador/frescura; ausência = None."""
    tension = state.get("tension") or {}
    parts = tension.get("parts") or {}
    detail = tension.get("detail") or {}
    quota = state.get("rss_quota") or {}
    local = state.get("local_risk") or {}
    local_parts = local.get("parts") or {}
    exposure = local_parts.get("exposicao_externa") or local_parts.get("external") or {}
    return {
        "tension_index": _num(tension.get("index")),
        "cyber_points": _num(parts.get("ciberseguranca") or parts.get("cyber")),
        "rss_quota_share": _num(quota.get("share")) if quota.get("sufficient") else None,
        "rss_denominator": quota.get("denominator"),
        "rss_domains": quota.get("domains"),
        "markets_drawdown": _num(detail.get("markets_drawdown")),
        "europe_exposure": _num(exposure.get("points") if isinstance(exposure, dict) else exposure),
        "coverage": (state.get("quality") or {}).get("coverage"),
    }


def candidates(state, now):
    sig = signals(state)
    out = []
    for tpl in TEMPLATES:
        value = sig.get(tpl["signal"])
        if value is None:
            status, reason = "blocked", f"missing_{tpl['signal']}"
        elif (value <= tpl["threshold"]) if tpl.get("below") else (value >= tpl["threshold"]):
            status, reason = "issued", None
        else:
            status, reason = "blocked", "below_threshold"
        for horizon in HORIZONS:
            snap = {"template": tpl["id"], "signal": tpl["signal"], "value": value,
                    "threshold": tpl["threshold"], "horizon": horizon, "signals": sig}
            out.append({
                "id": f"{tpl['id']}-{horizon}d-{now.date().isoformat()}",
                "date": now.date().isoformat(), "created": now.isoformat(),
                "resolve_at": (now + timedelta(days=horizon)).isoformat(),
                "template": tpl["id"], "template_version": VERSION,
                "proxy": tpl["proxy"], "thesis": tpl["thesis"],
                "catalyst": {"signal": tpl["signal"], "value": value,
                             "threshold": tpl["threshold"]},
                "horizon_days": horizon, "status": status, "reason": reason,
                "prob": 0.5, "baseline": 0.5, "calibrated": False,
                "cost_bps": COST_BPS, "invalidation": tpl["invalidation"],
                "risk": "volatilidade, moeda, liquidez e evento já no preço",
                "snapshot_hash": hashlib.sha256(
                    json.dumps(snap, sort_keys=True, default=str).encode()).hexdigest()[:16],
                "features": sig, "outcome": None, "excess_net_pct": None,
                "execution": False, "personalised": False, "alerts": False,
            })
    return out


def resolve(ledger, returns, now):
    """Resolve com retornos de proxy fornecidos (pct); sem retorno, fica aberto.

    returns: {candidate_id: {"proxy_pct": x, "baseline_pct": y}} medidos
    depois do sinal. Excesso líquido desconta custos de cenário.
    """
    for row in ledger:
        if row.get("status") != "issued" or row.get("outcome") is not None:
            continue
        data = (returns or {}).get(row["id"])
        if not isinstance(data, dict):
            continue
        proxy, base = _num(data.get("proxy_pct")), _num(data.get("baseline_pct"))
        if proxy is None or base is None:
            continue
        excess = proxy - base - row.get("cost_bps", COST_BPS) / 100
        row["excess_net_pct"] = round(excess, 4)
        row["outcome"] = int(excess > 0)
        row["resolved_at"] = now.isoformat()
    return ledger


def summary(ledger):
    issued = [r for r in ledger if r.get("status") == "issued"]
    blocked = [r for r in ledger if r.get("status") == "blocked"]
    resolved = [r for r in issued if r.get("outcome") in (0, 1)]
    positives = sum(r["outcome"] for r in resolved)
    # Mesma disciplina da fase 28: descritivo só 30 janelas e 5/5.
    verdict = ("descriptive" if len(resolved) >= 30 and positives >= 5
               and len(resolved) - positives >= 5 else "abstain")
    return {"version": VERSION, "mode": "shadow", "execution": False,
            "personalised": False, "alerts": False, "calibrated": False,
            "issued": len(issued), "blocked": len(blocked),
            "resolved": len(resolved), "positives": positives,
            "negatives": len(resolved) - positives,
            "hit_rate": round(positives / len(resolved), 4) if resolved else None,
            "mean_excess_net_pct": (round(sum(r["excess_net_pct"] for r in resolved)
                                          / len(resolved), 4) if resolved else None),
            "verdict": verdict, "validated": False,
            "remaining_to_descriptive": {
                "windows": max(0, 30 - len(resolved)),
                "positives": max(0, 5 - positives),
                "negatives": max(0, 5 - (len(resolved) - positives))},
            "templates": [t["id"] for t in TEMPLATES], "horizons": list(HORIZONS)}


def update_opportunities(state, now):
    """Ledger append-only por dia/template/prazo, cap 2000 registos."""
    ledger = [r for r in (state.get("opportunity_ledger") or []) if isinstance(r, dict)]
    known = {r.get("id") for r in ledger}
    for row in candidates(state, now):
        if row["id"] not in known:
            ledger.append(row)
    state["opportunity_ledger"] = ledger[-2000:]
    result = summary(state["opportunity_ledger"])
    result["today"] = [r for r in state["opportunity_ledger"]
                       if r.get("date") == now.date().isoformat()]
    state["opportunities"] = result
    return result
