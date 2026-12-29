# Fase 34 — fiabilidade dos dados e precisão das previsões

Auditoria de produção em 2026-12-29 ~12:20 UTC, sem prometer precisão:
todas as coortes continuam `verdict=abstain`, `validated=false`.

## Medido em produção

- Índice 46, cobertura 96,2%, provisional; stale só `news`, peso GDELT 0,25.
- Fontes rastreadas no health: 19 fresh, 3 empty (ECB/Fed/WHO RSS),
  1 stale (`gdelt_timeline`, ~226 h), 1 unavailable
  (`gdelt_headlines`, rate-limited) em 24. Empty honesto não avança
  `last_ok` nem conta como fresco.
- RSS quota: 39/119 manchetes únicas de conflito, 8 domínios, top
  domain 16,8%, cópias exactas 0, feeds 8 ok/3 empty/0 erro em 11.
  Quase-duplicados de sindicação não eram medidos.
- News de exibição: 55 itens, 7 domínios, confirmações independentes 0.
- Registo: 90 previsões; 35 resolvidas, 37 abertas, 18 indeterminadas.
  Score legado misturado Brier 0,3177 vs baseline 0,3014 (pior).
- Indeterminadas: 13 resolution window missed, 4 index formula changed,
  1 quota30 suspensa. A graça de resolução de 2 h era a maior perda
  evitável de denominador.
- Por tópico (resolvidas sobrepostas, só diagnóstico):
  drawdown7 prob média 0,444, 0/7, Brier 0,2011 vs 0,0400;
  petroleo7 0,440, 1/6, 0,2218 vs 0,1567;
  guerra7 0,381, 6/7, 0,3496 vs 0,4329;
  pais1 0,781, 6/11, 0,2168 vs 0,2500;
  sismo7 0,942, 0/4 resolvidas (janelas sobrepostas).
- Coortes não sobrepostas: máximo 2 janelas resolvidas por coorte;
  24 coortes abstain. Não há base para afirmar skill.
- Sismo: backfill 66 M6+/180 dias. Poisson dá 92,3%/7d, mas janelas
  empíricas não sobrepostas de 7 dias foram 21/25=84,0% (clustering).
- Prior do índice: `daily_n=0` porque exigia cobertura 100%, apesar do
  gate de degradação declarada aceitar cobertura 96,2% para emitir.

## Mudanças

1. **Shrinkage empírico**: heurísticas encolhem 50% para baseline
   empírica Beta (prior = constante histórica, força 20 janelas; pais1
   força 10) usando só desfechos anteriores não sobrepostos já
   resolvidos à emissão. Features guardam raw, prior n/yes, baseline.
2. **Sismo empírico**: baseline por janelas não sobrepostas de 7 dias
   do backfill (prior Poisson força 10), prob shrinkage 50%.
3. **Prior do índice** aceita degradação declarada (cobertura >=90,
   sem indisponíveis, stale só news), mesmo gate de emissão/resolução.
4. **Resolução arquivada**: cada ciclo guarda observação de resolução
   (índice, war, drawdown, oil, RSS, países, qualidade). Previsão
   vencida resolve com observação válida mais próxima do vencimento
   dentro de ±12 h, processável até 72 h; método/lag registados.
   Sem observação válida continua indeterminada, nunca zero.
   Evaluation v9 valida observação dentro da tolerância; legacy sem
   observação só válido na graça antiga de 2 h.
5. **RSS quase-duplicados**: diagnóstico Jaccard de tokens >=0,85 com
   `near_duplicate_copies`/`effective_denominator`, sem mudar share
   nem denominador v1 de quotarss7.
6. Versões de modelo sobem nos tópicos afectados; coortes antigas não
   são misturadas nem reescritas. Sem novos alertas, sem mudar índice.

## Limite honesto

Isto reduz sobreconfiança e perda de resolução; não prova precisão.
Precisão só quando coortes não sobrepostas atingirem limiares
descritivos (30 janelas, >=5 sim e >=5 não) e baterem baseline em
Brier/log-loss emparelhados.
