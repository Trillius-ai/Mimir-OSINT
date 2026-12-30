# Fase 46 — Dedupe de manchetes por URL canónico e aspas tipográficas

Bug medido na validação diária de 2026-12-30: a mesma história da ONU
(`news.un.org/story/2026/12/1169084`) aparecia duas vezes na lista de
notícias. Os títulos diferiam só em aspas curvas vs rectas e
`merge_news` dedupava apenas por título normalizado, sem dobrar
pontuação tipográfica nem olhar para o URL.

## Mudança (só `osint_mundo/news.py`)

- `title_key` dobra aspas simples/duplas tipográficas («» incluídas),
  travessões (– — ― ‐ ‑ −) e reticências (…) para as formas rectas,
  depois de NFKC+casefold. Negação e números continuam a distinguir.
- Novo `url_key`: identidade canónica do URL — scheme/host em
  minúsculas, porta por omissão removida, fragmento removido, barra
  final removida, parâmetros de tracking (`utm_*`, `fbclid`, `gclid`,
  `mc_cid`, `mc_eid`, `ref`, `ref_src`) removidos, restante query
  ordenada. URL inseguro devolve `None` e nunca dedupa.
- `merge_news` mantém uma linha visível por história: cópia é o mesmo
  título normalizado **ou** o mesmo URL canónico. Ambas as identidades
  de cada cópia fundida ficam registadas, por isso uma terceira cópia
  que case só com o título ou só com o URL de uma cópia anterior cai
  na mesma linha. `alternate_reports` continua limitado a 8 e já não
  inclui o próprio URL canónico da linha principal.

## Fora de âmbito

Sem mudança de modelo, thresholds, fontes, alertas ou índice. A
contagem de manchetes visíveis pode descer onde havia duplicados
exactos — é a correcção, não uma fonte nova nem removida.

## Testes

`tests/test_news.py`: regressão da manchete ONU com aspas diferentes e
mesmo URL, mesmo URL canónico com títulos diferentes, distinção entre
histórias/URLs inseguros e preservação de alternate_reports reais.
Suite non-UI completa: 613 passed; ruff limpo.
