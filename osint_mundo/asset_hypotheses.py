"""Conservative bilingual headline triggers. No predicted direction or price input."""
import re

from .triage import UNCERTAIN

CAUTION = re.compile(
    r"\b(?:não|nem|sem|nega|negam|desmente|desmentem|falso|boato|alegado|poderia|"
    r"no|not|never|denies|deny|denied|false|hoax|unconfirmed|possible|potential|risco de|possível|alleged|would|unlikely)\b")


def _terms(pattern):
    return re.compile(r"(?<!\w)(?:" + pattern + r")(?!\w)", re.I)


RULES = (
    ("hormuz_transit", ("CL=F", "NG=F"),
     _terms(r"estreito de (?:ormuz|hormuz)|strait of hormuz|hormuz strait"),
     _terms(r"bloqueio|bloqueia|encerramento|fecha|fecho|reabre|ataques?|trânsito|navegação|petroleiros?|"
            r"blockade|blocks?|closure|closed|closes|reopens?|attacks?|shipping|transit|tankers?")),
    ("ukraine_conflict", ("ZW=F", "NG=F"),
     _terms(r"ucrânia|ucranian[oa]s?|ukraine|ukrainian"),
     _terms(r"guerra|invasão|conflito armado|bombardeios?|bombardeamentos?|mísseis|míssil|cessar-fogo|"
            r"war|invasion|armed conflict|airstrikes?|missiles?|ceasefire|shelling")),
    ("trade_tensions", ("^GSPC", "^IXIC"),
     _terms(r"tensões comerciais|tensão comercial|guerra comercial|guerra tarifária|tarifas aduaneiras|"
            r"trade tensions?|trade war|tariff war|import tariffs?|retaliatory tariffs?"), None),
    ("monetary_decision", ("EURUSD=X", "GC=F"),
     _terms(r"bce|ecb|fed|fomc|reserva federal|federal reserve|banco central europeu|european central bank"),
     _terms(r"decisão (?:de política monetária|sobre (?:as )?(?:taxas|juros))|"
            r"(?:corta|sobe|aumenta|reduz|mantém|baixa) (?:as |os )?(?:taxas|juros)|"
            r"(?:cuts|raises|holds|hikes|lowers) (?:interest |policy )?rates?|"
            r"(?:interest rate|rate|monetary policy) decision")),
)


def hypotheses(text, selected):
    if CAUTION.search(text.lower()) or UNCERTAIN.search(text.lower()):
        return []
    found = []
    for rule, assets, subject, event in RULES:
        for clause in re.split(r"[;|.!?]", text):
            terms = [subject.search(clause)]
            if event:
                terms.append(event.search(clause))
            if not all(terms):
                continue
            start = min(t.start() for t in terms)
            end = max(t.end() for t in terms)
            if end - start <= 100:
                found.append((text.index(clause) + start, rule, assets, clause[start:end]))
                break
    used = set(selected)
    result = []
    for _, rule, assets, matched in sorted(found):
        for asset in assets:
            if asset not in used:
                result.append(dict(asset=asset, rule=rule, matched=matched, proxy=True,
                                   hypothesis=True, causal_attribution=False))
                used.add(asset)
    return result
