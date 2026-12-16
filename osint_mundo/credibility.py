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


def score_news(news):
    """Acrescenta corroboration (n.º de fontes com manchete semelhante) e trusted."""
    word_sets = [_words(n.get("title", "")) for n in news]
    for i, n in enumerate(news):
        domains = set()
        for j, m in enumerate(news):
            if i == j or not word_sets[i]:
                continue
            overlap = len(word_sets[i] & word_sets[j]) / max(1, min(len(word_sets[i]), len(word_sets[j])))
            if overlap >= 0.45:
                domains.add(m.get("domain") or j)
        n["corroboration"] = len(domains)
        dom = (n.get("domain") or "").lower().removeprefix("www.")
        n["trusted"] = dom in TRUSTED
        n["credibility"] = ("corroborada" if len(domains) >= 2 or (domains and n["trusted"])
                            else "fonte conhecida" if n["trusted"]
                            else "fonte única")
    return news
