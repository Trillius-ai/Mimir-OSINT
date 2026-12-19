"""Credibilidade de manchetes: corroboração entre fontes e fontes conhecidas."""
import re

TRUSTED = {"reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "lusa.pt", "publico.pt",
           "observador.pt", "expresso.pt", "dn.pt", "jn.pt", "rtp.pt", "sicnoticias.pt",
           "aljazeera.com", "theguardian.com", "nytimes.com", "washingtonpost.com",
           "economist.com", "ft.com", "bloomberg.com", "afp.com", "efe.com", "dpa.com",
           "un.org", "who.int", "nato.int", "europa.eu"}
STOP = set("the a an of to in on for and or with at by from as is are was were be been "
           "o a os as de do da dos das em no na nos nas por pelo pela para com sem que e ou um uma".split())


def _words(title):
    return {w for w in re.findall(r"[a-zà-ÿ]{4,}", title.lower()) if w not in STOP}


def _source(n):
    dom = (n.get("domain") or "").lower().strip().removeprefix("www.")
    for base in TRUSTED:
        if dom == base or dom.endswith("." + base):
            return "bbc.com" if base == "bbc.co.uk" else base
    return dom


def score_news(news):
    """Report related publishers, never claim independent confirmation from titles alone."""
    word_sets = [_words(n.get("title", "")) for n in news]
    for i, n in enumerate(news):
        own = _source(n)
        domains = set()
        for j, m in enumerate(news):
            other = _source(m)
            if i == j or not own or not other or own == other or len(word_sets[i]) < 3:
                continue
            overlap = len(word_sets[i] & word_sets[j]) / max(1, len(word_sets[i] | word_sets[j]))
            if overlap >= 0.45:
                domains.add(other)
        n["corroboration"] = len(domains)
        n["related_publishers"] = sorted(domains)
        n["trusted"] = own in TRUSTED
        n["credibility"] = "fonte conhecida" if n["trusted"] else "fonte única"
        n["verification"] = "não verificada"
    return news
