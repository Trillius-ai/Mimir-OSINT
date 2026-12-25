"""Histórico instrumentado do índice de tensão.

Cada recolha guarda, além do índice: os componentes (parts), os inputs
principais que os produziram, a frescura por componente (idade em
segundos da fonte usada e lista de componentes stale/em falta) e a versão
da fórmula. Sem isto, uma subida do índice não era auditável depois do
facto: não se sabia qual componente mexeu, com que dados, nem se eram
velhos.

Tamanho: chaves curtas para os componentes e valores arredondados mantêm
cada entrada abaixo de ~900 bytes; o teto continua a ser 500 entradas
(~10 dias a 30/30 min), ou seja <0,5 MB na cache do Pi. A API emagrece o
histórico (ver server.py): a UI só precisa de t/index/v/parts, os inputs
e a frescura ficam na cache para auditoria.
"""

# v5 (2026-12-24): quota GDELT de manchetes com peso degradado quando
# stale há mais de 72 h (0,5 até 7 dias, 0,25 depois; ver quality.py),
# em vez de transportar o último valor com peso total durante um
# rate-limit longo. v4 (2026-12-17): Cibersegurança 5->10 (KEV baseline,
# SEC verificados, alegações ransomware, IODA log, fraude IA; ver
# cyber.py), Desastres 15->12 e Bens essenciais 10->8. v3: militar sem
# total diurno. Valores de versões anteriores não são comparáveis —
# percentil e sparkline só usam a versão atual.
FORMULA_VERSION = 5

HISTORY_LIMIT = 500

# Chave curta (histórico) -> nome do componente (parts do estado/UI).
PART_KEYS = {
    "war": "Conflitos ativos (War Map)",
    "cross": "Sinais cruzados (anomalia + Polymarket)",
    "news": "Manchetes de conflito (30 dias)",
    "disasters": "Desastres e alertas",
    "markets": "Mercados em queda",
    "military": "Movimentos militares",
    "cyber": "Cibersegurança",
    "space": "Espaço",
    "essentials": "Bens essenciais",
    "airsea": "Ar e mar",
}


def build_entry(now, index, parts, inputs, fresh_s, stale):
    """Entrada de histórico compacta e auditável de uma recolha.

    parts: dict nome longo -> pontos. inputs: escalares principais.
    fresh_s: chave curta -> idade (s) da fonte usada, ou None se em falta.
    stale: chaves curtas cujo componente usou dados velhos ou em falta.
    """
    return {
        "t": now.isoformat(),
        "index": index,
        "v": FORMULA_VERSION,
        "parts": {short: round(parts[long], 1) for short, long in PART_KEYS.items()
                  if long in parts},
        "inputs": inputs,
        "fresh_s": {short: (round(fresh_s[short]) if fresh_s.get(short) is not None else None)
                    for short in PART_KEYS},
        "stale": [short for short in PART_KEYS if short in (stale or [])],
    }


def append_history(state, entry, limit=HISTORY_LIMIT):
    hist = state.get("history") or []
    hist.append(entry)
    state["history"] = hist[-limit:]
    return state["history"]


def slim_history(history):
    """Histórico para a API: sem inputs/frescura (ficam só na cache)."""
    return [{"t": h.get("t"), "index": h.get("index"), "v": h.get("v"),
             **({"parts": h["parts"]} if h.get("parts") else {}),
             **({"coverage": h["coverage"]} if "coverage" in h else {}),
             **({"shadow": h["shadow"]} if "shadow" in h else {}),
             **({"local": h["local"]} if isinstance(h.get("local"), dict) else {})}
            for h in history or [] if isinstance(h, dict)]
