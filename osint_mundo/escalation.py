"""Fases 36-38: cadeia de escalada militar actor -> alvo, em modo sombra.

Liga precursores relatados em manchetes ja recolhidas (ameacas, diplomacia,
bloqueio, movimentos navais/aereos, tankers, reconhecimento, exercicios,
logistica, medico e busca/salvamento) ao outcome strike do mesmo par
actor/alvo. A fase 37 substitui a heuristica "primeira mencao = actor" por
regras sintaticas EN/PT (activa, passiva, nominal e movimento): sem relacao
direccional explicita, ou com relacoes contraditorias, o evento fica
unlinked em vez de arriscar a direccao invertida. O ledger v1 e reconstruido
reanalisando os titulos guardados, sem duplicar eventos nem candidatos.
A fase 38 remove o residuo dessa migracao: candidato blocked cujo par ja
nao tem nenhum evento ligado (o evento caiu para unlinked em vez de ser
corrigido) sai do ledger, mesmo ja carimbado com o parser actual;
candidatos issued/resolved/superseded ficam sempre para auditoria.
Nao cria fontes, alertas nem limiares de notificacao; nao altera o indice
de tensao. A probabilidade e declarada nao calibrada e o veredicto fica
abstain ate existirem janelas resolvidas suficientes. Ausencia de manchete
nunca e tratada como zero: sem cobertura suficiente, o outcome expirado
fica indeterminado.
"""
import hashlib
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone

VERSION = 2
PARSER_VERSION = 2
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
               r"(?:attacks?|strikes?) (?:on|against)|bombing of|"
               r"launched (?:an? )?(?:attack|strike)|attacked|struck|ataques? aereos?|"
               r"ataques?|bombarde\w*|atingiu|atacou|atacad\w*)\b"),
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
    ("blockade", r"\b(blockade|oil embargo|fuel embargo|bloqueio|bloquead\w*|bloqueia\w*|embargo)\b"),
    ("naval", r"\b(warships?|naval (?:buildup|deployment|forces?|base)|destroyers?|"
              r"aircraft carriers?|submarines?|navios? de guerra|forcas navais)\b"),
    ("air", r"\b(fighter jets?|bombers?|military aircraft|air force deployment|"
            r"cacas?|bombardeiros?|aeronaves militares)\b"),
    ("logistics", r"\b(deploy(?:s|ed|ing|ment)? (?:troops|forces|hundreds|thousands)|"
                  r"(?:troops|forces) deploy\w*|troop buildup|military buildup|"
                  r"additional forces|reforcos militares|concentracao militar|"
                  r"(?:tropas|forcas)(?: \w+)? (?:desloca\w*|enviad\w*))\b"),
    ("diplomatic", r"\b(severed diplomatic|expel\w*|ultimatum|"
                   r"ruptura diplomatica|expuls\w*|ultimato)\b"),
    ("threat", r"\b(threaten\w*|threats?|warn\w*|warnings?|"
               r"vow\w* (?:an? )?(?:attack|strike|retaliat\w*|response)|"
               r"military action (?:against|may)|ameac\w*|avis\w*)\b"),
)
# Aliases EN/PT. Nomes de lideres/orgaos contam como actor estatal apenas
# quando aparecem no titulo; sem actor/alvo explicitos nao se inventa ligacao.
ACTORS = {
    "United States": r"united states|estados unidos|u\.s\.a\.?|usa|u\.s\.|us|"
                     r"americans?|norte[- ]americanos?|eua|pentagon|pentagono|"
                     r"(?:donald )?trump|marco rubio|rubio|southern command|"
                     r"white house|casa branca|washington",
    "Cuba": r"cuba|cubans?|havana|cubanos?|(?:miguel )?diaz[- ]canel|"
            r"raul castro|bruno rodriguez",
    "Russia": r"russia|russians?|moscow|moscovo|russo|putin|kremlin",
    "Ukraine": r"ukraine|ukrainians?|kyiv|kiev|ucrania|ucranianos?|zelenskyy?",
    "China": r"china|chinese|beijing|pequim|chines(?:es)?|xi jinping|xi",
    "Taiwan": r"taiwan|taiwanese|taipei|lai ching[- ]te",
    "Iran": r"iran|iranians?|tehran|teerao|irao|iranianos?|khamenei|pezeshkian",
    "Israel": r"israel|israelis?|israelitas?|netanyahu",
    "North Korea": r"north korea|north koreans?|pyongyang|coreia do norte|"
                   r"kim jong[- ]un",
    "South Korea": r"south korea|south koreans?|seoul|coreia do sul|"
                   r"lee jae[- ]myung",
    "Venezuela": r"venezuela|venezuelans?|caracas|venezuelanos?|maduro",
    "NATO": r"nato|otan|mark rutte|rutte",
    "India": r"india|indians?|new delhi|narendra modi|modi",
    "Pakistan": r"pakistan|pakistanis?|islamabad|paquistao|shehbaz sharif|"
                r"asim munir",
    "Turkey": r"turkey|turkish|ankara|turquia|turcos?|erdogan",
    "United Kingdom": r"united kingdom|britain|british|london|reino unido|"
                      r"britanicos?|keir starmer|starmer",
    "France": r"france|french|paris|franca|frances(?:es)?|emmanuel macron|macron",
    "Germany": r"germany|germans?|berlin|alemanha|alemaos?|friedrich merz|merz",
    "Poland": r"poland|polish|warsaw|polonia|polacos?|donald tusk|tusk",
    "Japan": r"japan|japanese|tokyo|japao|japones(?:es)?|sanae takaichi|takaichi",
    "Philippines": r"philippines|philippine|manila|filipinas|"
                   r"ferdinand marcos(?: jr\.?)?|marcos",
    "Yemen": r"yemen|yemenis?|houthis?|iemen",
    "Lebanon": r"lebanon|lebanese|beirut|libano|hezbollah",
    "Syria": r"syria|syrians?|damascus|siria|ahmed al[- ]sharaa|al[- ]sharaa",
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


def _mentions(title):
    """Todas as mencoes actor/alvo com spans, sem sobreposicoes.

    "us" minusculo e pronome ingles, nao Estados Unidos; so "US"/"U.S."
    contam. Aliases longos vencem aliases contidos (Donald Trump > Trump).
    """
    folded = _fold(title)
    found = []
    for name, pattern in _ACTOR_RES.items():
        for match in pattern.finditer(folded):
            text = match.group(0)
            original = str(title)[match.start():match.end()]
            if text == "us" and original != "US":
                continue
            if text == "xi" and original[:1].islower():
                continue
            found.append({"name": name, "start": match.start(),
                          "end": match.end(), "text": text})
    found.sort(key=lambda m: (m["start"], -(m["end"] - m["start"])))
    mentions = []
    for mention in found:
        if any(mention["start"] < kept["end"] and kept["start"] < mention["end"]
               for kept in mentions):
            continue
        mentions.append(mention)
    return folded, mentions


def _prep_before(folded, mention):
    """Preposicao imediatamente antes da mencao (ultimas 3 palavras)."""
    words = re.findall(r"[a-z']+", folded[max(0, mention["start"] - 32):mention["start"]])
    return words[-3:] if words else []


def actor_target(title, kind=None):
    """(actor, target) por sintaxe explicita EN/PT ou (None, None).

    Regras activas (X threatens/warns/attacks Y, X ameaca/avisa/ataca Y),
    passivas (Y threatened/attacked by X, Y ameacada/atacada por X),
    nominais (X threat against Y, threat by X against Y, ameaca de X
    contra Y, ataque de X a Y) e de movimento (X warship near Y, navio de
    X perto de Y). Sem relacao direccional, ou com relacoes contraditorias
    no mesmo titulo, devolve (None, None): unlinked e preferivel a uma
    direccao invertida. `kind` restringe as regras ao tipo primario do
    evento, para uma ameaca subordinada nao competir com o strike
    principal nem vice-versa.
    """
    folded, mentions = _mentions(title)
    if len({m["name"] for m in mentions}) < 2:
        return None, None
    if re.search(r"\b(exchange[sd]?|trade[sd]?|trocam|trocaram)\b[^.]{0,30}"
                 r"\b(threats?|warnings?|ameacas?|avisos?)\b", folded) or \
            re.search(r"\b(threaten|ameacam)\b[^.]{0,20}\beach other\b", folded):
        return None, None
    if re.search(r"\b(denies|denied|deny|nega|negou|desmente|desmentiu)\b"
                 r"[^.]{0,40}\b(threaten\w*|warn\w*|attack\w*|ameac\w*|avis\w*|"
                 r"atac\w*)\b", folded):
        return None, None

    candidates = set()

    def add(actor, target):
        if actor and target and actor != target:
            candidates.add((actor, target))

    def relevant(*kinds):
        return kind is None or kind in kinds

    def nearest_before(pos, max_gap=64):
        before = [m for m in mentions if m["end"] <= pos and pos - m["end"] <= max_gap]
        return before[-1] if before else None

    def first_after(pos, exclude=None, max_gap=96):
        for mention in mentions:
            if mention["start"] >= pos and mention["start"] - pos <= max_gap \
                    and mention["name"] != exclude:
                return mention
        return None

    # Atribuicao de ameaca: "Cuba is a direct threat to US" e
    # "Trump calls Cuba a direct threat to US" — a fonte da ameaca e Cuba,
    # nao quem a denuncia. "Trump threat to Cuba" cai na regra nominal.
    if relevant("threat"):
        for noun in re.finditer(r"\b(threats?|ameacas?)\b", folded):
            source = nearest_before(noun.start(), max_gap=28)
            target = first_after(noun.end(), exclude=source["name"] if source else None)
            if source and target:
                between = folded[source["end"]:noun.start()]
                prep = _prep_before(folded, target)
                if re.search(r"\b(is|are|was|were|e|foi|direct|direta|a|an|uma)\b",
                             between) and any(p in prep for p in
                                              ("to", "against", "para", "contra")):
                    add(source["name"], target["name"])
            # "threat to Cuba from Trump" / "ameaca contra Cuba dos EUA"
            after = [m for m in mentions if m["start"] >= noun.end()
                     and m["start"] - noun.end() <= 80]
            actor = target = None
            for mention in after:
                prep = _prep_before(folded, mention)
                if any(p in prep for p in ("by", "from", "de", "do", "da", "dos",
                                           "das", "pelos", "pelas", "pelo", "pela")):
                    actor = actor or mention
                elif any(p in prep for p in ("to", "against", "on", "para",
                                             "contra", "a", "ao", "aos")):
                    target = target or mention
            if actor and target:
                add(actor["name"], target["name"])
        # "Cuba faces/under threat from Trump", "Cuba sob ameaca dos EUA"
        for match in re.finditer(r"\b(faces?|facing|under|sob|enfrenta)\b"
                                 r"[^.]{0,32}\b(threats?|ameacas?)\b", folded):
            target = nearest_before(match.start(), max_gap=48)
            actor = first_after(match.end(), exclude=target["name"] if target else None)
            if target and actor:
                add(actor["name"], target["name"])

    # Passiva: alvo antes do participio, actor depois de by/from/por.
    passive = (
        (("threat",), r"threatened|warned|ameacad\w*|avisad\w*"),
        (("strike",), r"attacked|bombed|struck|hit|targeted|atacad\w*|"
                      r"bombardead\w*|atingid\w*"),
        (("blockade",), r"blockaded|bloquead\w*"),
        (("diplomatic",), r"expelled|expuls\w*"),
        (("naval", "air", "recon", "logistics", "tanker", "sar", "medical",
          "exercise"), r"watched|monitored|vigiad\w*|monitorizad\w*"),
    )
    for kinds, verbs in passive:
        if not relevant(*kinds):
            continue
        for verb in re.finditer(r"\b(?:" + verbs + r")\b", folded):
            target = nearest_before(verb.start(), max_gap=72)
            actor = None
            for mention in mentions:
                if mention["start"] < verb.end() or mention["start"] - verb.end() > 64:
                    continue
                prep = _prep_before(folded, mention)
                if any(p in prep for p in ("by", "from", "por", "pelos", "pelas",
                                           "pelo", "pela", "de", "do", "da",
                                           "dos", "das")):
                    actor = mention
                    break
            if target and actor:
                add(actor["name"], target["name"])

    # Nominal: "Trump threat against Cuba", "US blockade of Cuba",
    # "ameaca dos EUA contra Cuba", "ataque de Trump a Cuba",
    # "warning from Cuba to US", "attack on Cuba by US".
    nominal = (
        (("threat",), r"threats?|warnings?|ameacas?|avisos?"),
        (("strike",), r"attacks?|strikes?|airstrikes?|bombing|ataques?|"
                      r"bombardeamentos?"),
        (("blockade",), r"blockade|embargo|bloqueio"),
        (("diplomatic",), r"ultimatum|ultimato"),
    )
    for kinds, nouns in nominal:
        if not relevant(*kinds):
            continue
        for noun in re.finditer(r"\b(?:" + nouns + r")\b", folded):
            before = nearest_before(noun.start(), max_gap=4)
            after = [m for m in mentions if m["start"] >= noun.end()
                     and m["start"] - noun.end() <= 88]
            actor = before
            target = None
            for mention in after:
                prep = _prep_before(folded, mention)
                if actor is None and any(p in prep for p in
                                         ("by", "from", "de", "do", "da", "dos",
                                          "das", "pelos", "pelas", "pelo", "pela")):
                    actor = mention
                elif target is None and any(p in prep for p in
                                            ("against", "on", "to", "of", "in", "contra",
                                             "a", "ao", "aos", "para", "em")):
                    target = mention
            if actor and target:
                add(actor["name"], target["name"])

    # Activa: actor sujeito antes do verbo, alvo depois. "warns against
    # attack by Cuba" nao liga: o alvo do aviso nao e Cuba.
    active = (
        (("threat",), r"threaten\w*|warn\w*|ameac\w*|avis\w*|"
                      r"vow\w*|promet\w*"),
        (("strike",), r"attack\w*|bomb\w*|strike[sd]?|struck|atac\w*|"
                      r"bombarde\w*|ating\w*"),
        (("blockade",), r"blockade[sd]?|blockading|bloqueia\w*|bloqueou"),
        (("diplomatic",), r"expel\w*|sever\w*|expuls\w*|rompe\w*|rompeu"),
    )
    for kinds, verbs in active:
        if not relevant(*kinds):
            continue
        for verb in re.finditer(r"\b(?:" + verbs + r")\b", folded):
            actor = nearest_before(verb.start(), max_gap=56)
            if not actor:
                continue
            # Sujeito tem de estar na mesma clausula: sem separador forte
            # nem outro verbo de relacao entre actor e verbo.
            between = folded[actor["end"]:verb.start()]
            if re.search(r"[;:]", between) or re.search(
                    r"\b(condemns?|rejects?|criticizes?|condena|rejeita|critica|"
                    r"says?|said|diz|disse)\b", between):
                continue
            target = first_after(verb.end(), exclude=actor["name"], max_gap=88)
            if not target:
                continue
            gap = folded[verb.end():target["start"]].strip()
            if re.match(r"(against|contra)\b", gap):
                continue
            if re.search(r"\b(by|from|por|pelos|pelas|pelo|pela)\s*$", gap):
                continue
            add(actor["name"], target["name"])

    # Movimento/asset: "US warship near Cuba", "navio dos EUA perto de
    # Cuba", "tankers from US deploy near Cuba", locativo inicial
    # "Near Cuba, US warship sails".
    if relevant("naval", "air", "tanker", "recon", "exercise", "logistics",
                "medical", "sar", "blockade"):
        fronted = re.match(r"\s*(near|off|around|perto de|junto a|ao largo de)\s+",
                           folded)
        if fronted:
            target = first_after(fronted.end(), max_gap=8)
            actor = first_after(target["end"], exclude=target["name"]) if target else None
            if target and actor:
                add(actor["name"], target["name"])
        assets = (r"warships?|destroyers?|carriers?|submarines?|tankers?|"
                  r"fighter jets?|bombers?|aircraft|hospital ship|troops|forces|"
                  r"exercises?|reconnaissance|surveillance|navios?|cacas?|"
                  r"bombardeiros?|aeronaves|tropas|forcas|exercicios?|"
                  r"reconhecimento|vigilancia")
        for asset in re.finditer(r"\b(?:" + assets + r")\b", folded):
            actor = nearest_before(asset.start(), max_gap=32)
            if actor and re.search(r"\b(near|perto|junto|off|around)\b",
                                   folded[actor["end"]:asset.start()]):
                actor = None
            if actor is None:
                after = first_after(asset.end(), max_gap=32)
                if after and any(p in _prep_before(folded, after)
                                 for p in ("of", "from", "de", "do", "da",
                                           "dos", "das")):
                    actor = after
            if not actor:
                continue
            for mention in mentions:
                if mention["name"] == actor["name"] or mention["start"] < asset.end():
                    continue
                prep = _prep_before(folded, mention)
                if any(p in prep for p in ("near", "toward", "towards", "around",
                                           "off", "against", "for", "perto",
                                           "junto", "contra", "para", "a",
                                           "ao", "aos")) or \
                        re.search(r"\b(near|toward|towards|around|off|against|"
                                  r"perto|junto|contra|para)\b",
                                  folded[asset.end():mention["start"]]):
                    add(actor["name"], mention["name"])
                    break
        # Sujeito + movimento: "United States moves tankers for Cuba",
        # "US increases reconnaissance flights around Cuba".
        if not candidates:
            first = mentions[0]
            second = next((m for m in mentions[1:] if m["name"] != first["name"]),
                          None)
            if second and re.search(
                    r"\b(deploy\w*|moves?|sends?|holds?|increases?|desloca\w*|"
                    r"envia\w*|realiza\w*|aumenta\w*)\b",
                    folded[first["end"]:second["start"]]) and \
                    any(p in _prep_before(folded, second)
                        for p in ("near", "toward", "towards", "around", "off",
                                  "against", "for", "perto", "junto", "contra",
                                  "para", "a", "ao", "aos")):
                add(first["name"], second["name"])

    if len(candidates) != 1:
        return None, None
    return next(iter(candidates))


def _primary_kind(title, kinds):
    """Tipo primario: ameaca de ataque nao e strike; aviso sobre strike
    passado tambem nao. Strike consumado no verbo principal vence."""
    if not kinds:
        return None
    folded = _fold(title)
    if "threat" in kinds and re.match(
            r"\s*(threats?|warnings?|ameacas?|avisos?)\b", folded):
        return "threat"
    if "threat" in kinds and "strike" in kinds:
        threat = re.search(r"\b(threaten\w*|warn\w*|ameac\w*|avis\w*|vow\w*)\b",
                           folded)
        strike = re.search(r"\b(airstrikes?|air strikes?|attacks?|strikes?|"
                           r"bombing|ataques?|bombardeamentos?)\b", folded)
        consumed = re.search(r"\b(attacked|bombed|struck|hit|atacou|"
                             r"bombardeou|atingiu)\b", folded)
        if threat and strike and threat.start() < strike.start() and not consumed:
            return "threat"
    return kinds[0]


def _classify_event(title):
    """Tipos do evento com gates de contexto (hipotetico/natural)."""
    folded = _fold(title)
    kinds = classify(title)
    # "threat/warning of attack" e ameaca, nao outcome strike.
    if "strike" in kinds and re.search(
            r"\b(threat\w*|warn\w*|vow\w*|fear\w*|risk|possible|planned|"
            r"ameac\w*|avis\w*|risco|possivel)\b[^.]{0,40}"
            r"\b(attacks?|strikes?|airstrikes?|ataques?)\b", folded) and \
            not re.search(r"\b(attacked|bombed|struck|hit|atacou|bombardeou|"
                          r"atingiu)\b", folded):
        kinds = [k for k in kinds if k != "strike"]
    # Aviso/ameaca de fenomeno natural nao e precursor militar.
    if kinds == ["threat"] and re.search(
            r"\b(hurricane|storm|flood\w*|earthquake|tsunami|wildfire|"
            r"furacao|tempestade|cheias?|sismo|terramoto|incendio)\b", folded) and \
            not re.search(r"\b(military|attack|war|retaliat\w*|strike|militar|"
                          r"ataque|guerra|retalia\w*)\b", folded):
        return []
    # Aviso informativo "X warns Y that ..." sem consequencia militar
    # declarada nao e ameaca de X contra Y.
    if kinds == ["threat"] and re.search(
            r"\b(warn\w*|avis\w*)\b[^.]{0,64}\b(that|que)\b", folded) and \
            not re.search(r"\b(against retaliat\w*|face[sd]?|response|attack|"
                          r"strike|force|consequences|retalia\w*|resposta|"
                          r"ataque|forca|consequencias)\b", folded):
        return []
    return kinds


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
        kinds = _classify_event(title)
        if not kinds:
            continue
        typed += 1
        primary = _primary_kind(title, kinds)
        kinds = [primary] + [k for k in kinds if k != primary]
        actor, target = actor_target(title, primary)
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
            "actor": actor, "target": target, "kind": primary,
            "parser_version": PARSER_VERSION,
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
        reports = max(1, int(event.get("reports") or 1))
        if found is None:
            row = dict(event)
            row["reports"] = reports
            row["last_seen"] = event.get("last_seen") or event["ts"]
            row["sources"] = list(event.get("sources") or [])
            row["domains"] = sorted({*(event.get("domains") or []),
                                     *(s["domain"] for s in row["sources"]
                                       if s.get("domain"))})
            merged.append(row)
            continue
        known = {s["url"] for s in found["sources"]}
        same_report = bool(known & {s["url"] for s in event.get("sources") or []}) \
            or (_fold(found["title"]) == _fold(event["title"])
                and found["ts"] == event["ts"])
        found["reports"] = max(found["reports"], reports) if same_report \
            else found["reports"] + reports
        found["last_seen"] = max(found["last_seen"],
                                 event.get("last_seen") or event["ts"])
        for source in event.get("sources") or []:
            if source["url"] not in known and len(found["sources"]) < 9:
                found["sources"].append(source)
                known.add(source["url"])
        found["domains"] = sorted({*(found.get("domains") or []),
                                   *(event.get("domains") or []),
                                   *(s["domain"] for s in found["sources"]
                                     if s.get("domain"))})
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
        # Fase 43: sequência agrupada por dia/tipo para UI. Relatos
        # distintos do mesmo strike no mesmo dia (manchetes diferentes,
        # Jaccard abaixo do dedupe) apareciam repetidos muitas vezes;
        # agrupar conta eventos/relatos/dominios sem apagar o raw
        # `sequence` auditável.
        grouped = {}
        for event in rows:
            day = str(event["ts"])[:10]
            key = (day, event["kind"])
            bucket = grouped.setdefault(key, {
                "date": day, "kind": event["kind"], "events_n": 0,
                "reports_n": 0, "domains": set(), "titles": []})
            bucket["events_n"] += 1
            bucket["reports_n"] += event.get("reports", 1)
            bucket["domains"].update(event.get("domains") or [])
            if len(bucket["titles"]) < 3:
                bucket["titles"].append(event["title"])
        sequence_grouped = [
            {**bucket, "domains": sorted(bucket["domains"]),
             "domains_n": len(bucket["domains"])}
            for _, bucket in sorted(grouped.items())]
        chains.append({
            "actor": actor, "target": target,
            "score": scored["score"], "raw_points": scored["raw_points"],
            "diversity_points": scored["diversity_points"],
            "half_life_days": scored["half_life_days"],
            "kinds": scored["kinds"],
            "sequence": [{"kind": e["kind"], "ts": e["ts"],
                          "title": e["title"], "reports": e.get("reports", 1),
                          "domains": e.get("domains") or []} for e in rows],
            "sequence_grouped": sequence_grouped,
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


def _rebuild_stored_events(stored):
    """Reanalisa eventos guardados com o parser actual (migracao v1->v2).

    Titulo e a fonte: direccao/tipo sao recalculados, ts/fontes/relatos
    preservados. Evento que ja nao liga explicitamente sai da cadeia e
    conta em dropped_unlinked — nunca fica com a direccao antiga.
    Devolve (eventos, stats, pares_corrigidos {(antigo): novo}).
    """
    rebuilt, corrected_pairs = [], {}
    stats = {"stored": 0, "corrected": 0, "retyped": 0,
             "dropped_unlinked": 0, "already_current": 0}
    for event in stored or []:
        if not isinstance(event, dict) or not event.get("actor") \
                or not event.get("target"):
            continue
        stats["stored"] += 1
        title = str(event.get("title") or "").strip()
        kinds = _classify_event(title) if title else []
        primary = _primary_kind(title, kinds) if kinds else event.get("kind")
        actor, target = actor_target(title, primary) if title else (None, None)
        if not actor:
            stats["dropped_unlinked"] += 1
            continue
        row = dict(event)
        old_pair = (event["actor"], event["target"])
        if old_pair != (actor, target):
            stats["corrected"] += 1
            corrected_pairs[old_pair] = (actor, target)
        elif event.get("parser_version") == PARSER_VERSION:
            stats["already_current"] += 1
        if primary and primary != event.get("kind"):
            stats["retyped"] += 1
        row["actor"], row["target"] = actor, target
        if primary:
            row["kind"] = primary
            row["kinds"] = [primary] + [k for k in kinds if k != primary] \
                if kinds else row.get("kinds") or [primary]
        row["parser_version"] = PARSER_VERSION
        rebuilt.append(row)
    return rebuilt, stats, corrected_pairs


def _migrate_ledger(ledger, corrected_pairs, now, linked_pairs=None):
    """Migra candidatos v1 sem duplicar e limpa residuo blocked orfao.

    Bloqueado com direccao corrigida e removido (o candidato do par certo
    e criado no mesmo ciclo se a cadeia existir); emitido nao resolvido
    com direccao corrigida fica superseded/indeterminado para auditoria e
    nunca resolve contra o par errado; resolvido fica intacto. IDs
    duplicados fundem mantendo o estado mais avancado.

    Fase 38: bloqueado cujo par nao tem nenhum evento ligado apos a
    reconstrucao (o evento caiu para unlinked em vez de corrigido, e o
    candidato chegou a ser carimbado com o parser actual) tambem e
    removido — sem eventos nao ha cadeia que o sustente. So blocked sai:
    issued (resolvido ou nao) e superseded ficam sempre auditaveis.
    `linked_pairs=None` desliga a limpeza (chamadas sem eventos).
    """
    stats = {"removed_blocked": 0, "removed_blocked_unlinked": 0,
             "removed_blocked_ids": [], "superseded_issued": 0,
             "deduped": 0, "stamped": 0}
    priority = {"superseded": 0, "blocked": 1, "issued": 2}
    by_id = {}
    for row in ledger or []:
        if not isinstance(row, dict):
            continue
        row_id = row.get("id")
        if row_id in by_id:
            stats["deduped"] += 1
            kept = by_id[row_id]
            kept_rank = (kept.get("outcome") is not None,
                         priority.get(kept.get("status"), 0))
            row_rank = (row.get("outcome") is not None,
                        priority.get(row.get("status"), 0))
            if row_rank <= kept_rank:
                continue
        by_id[row_id] = row
    migrated = []
    for row in by_id.values():
        pair = (row.get("actor"), row.get("target"))
        if linked_pairs is not None and row.get("status") == "blocked" \
                and row.get("outcome") is None \
                and pair not in linked_pairs \
                and corrected_pairs.get(pair, pair) == pair:
            stats["removed_blocked_unlinked"] += 1
            if len(stats["removed_blocked_ids"]) < 20:
                stats["removed_blocked_ids"].append(row.get("id"))
            continue
        if row.get("outcome") is not None:
            migrated.append(row)
            continue
        if pair in corrected_pairs and corrected_pairs[pair] != pair:
            if row.get("status") == "blocked":
                stats["removed_blocked"] += 1
                if len(stats["removed_blocked_ids"]) < 20:
                    stats["removed_blocked_ids"].append(row.get("id"))
                continue
            if row.get("status") == "issued":
                row = dict(row)
                row["status"] = "superseded"
                row["reason"] = "direction_corrected_parser_v2"
                row["indeterminate"] = True
                row["resolution"] = "direction_corrected_parser_v2"
                row["superseded_at"] = now.isoformat()
                row["parser_version"] = PARSER_VERSION
                stats["superseded_issued"] += 1
                migrated.append(row)
                continue
        if row.get("parser_version") == PARSER_VERSION:
            migrated.append(row)
            continue
        row = dict(row)
        row["parser_version"] = PARSER_VERSION
        stats["stamped"] += 1
        migrated.append(row)
    return migrated, stats


def update_escalation(state, now):
    """Actualiza ledger de eventos/candidatos sombra e resumo API/UI."""
    extracted, denominators = extract_events(state.get("news") or [], now)
    stored, migration, corrected_pairs = _rebuild_stored_events(
        state.get("escalation_events") or [])
    events = dedupe_events(stored + extracted)
    migration["merged_duplicates"] = len(stored) + len(extracted) - len(events)
    cutoff = now - timedelta(days=180)
    events = [e for e in events if (_parse_ts(e["ts"]) or now) >= cutoff][-2000:]
    state["escalation_events"] = events
    chains = build_chains(events, now)
    coverage = _coverage(state)
    ledger, ledger_migration = _migrate_ledger(
        state.get("escalation_ledger") or [], corrected_pairs, now,
        linked_pairs={(e["actor"], e["target"]) for e in events})
    migration["ledger"] = ledger_migration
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
            "alerts": False, "parser_version": PARSER_VERSION,
        })
    state["escalation_ledger"] = ledger[-2000:]
    issued = [r for r in ledger if r.get("status") == "issued"]
    resolved = [r for r in issued if r.get("outcome") in (0, 1)]
    positives = sum(r["outcome"] for r in resolved)
    result = {
        "version": VERSION, "parser_version": PARSER_VERSION,
        "mode": "shadow", "alerts": False, "migration": migration,
        "calibrated": False, "validated": False, "verdict": "abstain",
        "horizon_days": HORIZON_DAYS, "baseline": BASELINE,
        "denominators": denominators, "coverage": coverage,
        "chains": chains[:20], "chains_n": len(chains),
        "events_n": len(events),
        "issued": len(issued),
        "blocked": len([r for r in ledger if r.get("status") == "blocked"]),
        "superseded": len([r for r in ledger
                           if r.get("status") == "superseded"]),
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
