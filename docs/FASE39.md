# Fase 39 — cotação de fontes em sombra

Registo canónico das fontes de manchetes actuais (11 RSS + GDELT
agregador): proprietário, tipo, tópicos, idioma, afiliação declarada,
cluster de independência e primariedade. Afiliação estatal declarada
não é falsidade; fonte oficial é primária para "o que declarou", não
necessariamente para "o que aconteceu".

Cartão multidimensional por fonte (`osint_mundo/source_rating.py`,
publicado em `state["source_rating"]` / `/api`):

- precisão adjudicada com shrinkage beta (prior 0,5, força 10) e
  intervalo de Wilson 95%; sem ≥20 alegações resolvidas o estado é
  `insuficiente` e a precisão é `None` — ausência nunca é zero;
- correcções documentadas e fracção corrigida dos erros;
- primariedade e cluster de independência (corroboração futura conta
  clusters, não domínios);
- frescura operacional (idade do último ok, stale >6 h, erro) —
  mede operação, não veracidade;
- duplicação de títulos observada e denominadores completos
  (registo/observadas/manchetes/cópias/clusters/adjudicadas/
  não registadas).

Sombra estrita: não altera índice, previsões, escalada nem alertas;
sem exclusão nem redução de peso automática; evidência preservada.
Estados: `insuficiente` / `observacao` / `normal`. Quarentena por
tópico só em fase posterior, com amostra suficiente e sim do Luis;
exclusão global idem.

Adjudicações entram por `state["source_reputation"]` no formato de
`reputation.py` quando existir; sem elas, tudo fica `insuficiente`,
que é a leitura honesta actual.

UI: cartão "Cotação de fontes // sombra" na tab Previsões, com
denominadores e estado por fonte.
