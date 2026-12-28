# Fase 31 — alternativa ao GDELT sem registo

Decisão do Luis (2026-12-28): implementar alternativa sem registo.
Sem contas, tokens, alertas novos ou mudança do índice/probabilidades
existentes. Merge é do Luis.

## Quota RSS auditável (`quotarss7`)

- Denominador: manchetes RSS únicas por título normalizado nas últimas
  24 h, antes do cap de exibição de 60; cópias exactas entre domínios
  contam uma vez e ficam em `duplicate_copies`.
- Expostos: `share`, `conflict_n`, `denominator`, `domains`,
  contagens por domínio, `top_domain_share`, feeds
  attempted/ok/empty/error, método e `fetched_at`
  (`state.rss_quota`, `quality.rss_quota`, detalhe do índice e UI).
- Amostra mínima: 20 manchetes únicas e 3 domínios. Abaixo disso
  `share=None` e candidato bloqueado `insufficient_rss_sample`;
  ausência nunca é zero. Frescura máxima para emitir/resolver: 6 h.
- Pergunta nova `quotarss7` v1: quota RSS sobe 5+ pontos percentuais
  em 7 dias; prob/baseline iniciais 0,3/0,3 declaradas como heurística
  sem calibração (`validated=false` até haver janelas suficientes).
  Resolução só com quota RSS fresca comparável.

## `quota30` aposentada

Sem novos candidatos `quota30`. Previsões antigas só resolvem dentro da
janela se a timeline GDELT estiver fresca; caso contrário ficam
indeterminadas com motivo explícito. Nunca resolvem sobre share velha,
zero inventado ou quota RSS (definições diferentes).

## UCDP Candidate mensal sem chave

- Descoberta do CSV mensal mais recente em
  `https://ucdp.uu.se/downloads/` (`candidateged/GEDEvent_v*.csv`),
  sem token/conta; licença CC BY 4.0 registada no estado.
- Agregados: versão, eventos, mortes `best` com denominador conhecido,
  países, período, eventos/dia, `lag_days` e `fetched_at`
  (`state.ucdp_candidate`, UI e features de contexto).
- Cache de 7 dias; falha mantém o anterior com idade visível.
  É chão/base rate mensal com lag declarado — não é tempo real e não
  entra em probabilidade, baseline, shadow, índice ou alertas.
  Features só com idade ≤45 dias; stale devolve valores `None`.

## Limites

RSS mede velocidade/atenção editorial dos feeds configurados, não
eventos de conflito validados. UCDP valida o chão mensal, com atraso.
ACLED/ReliefWeb continuam fora: exigiriam registo/aprovação.
