# Refinamentos 2026-12-24 — métricas IA, fila IA e GDELT stale

Validação de ~48 h após a fase 26 (issue #11 do agent-bridge): síntese a
melhorar (8 domínios, maior domínio 2/15), mas `with_ai`/cobertura de
candidatos a zero no ciclo observado e GDELT DOC rate-limited há dias,
com a quota de conflito stale a ser transportada com peso total.

## Métricas históricas por ciclo

Cada ciclo do loop de IA local regista uma linha agregada em
`mimir-ai-metrics.jsonl`, junto à cache: contagens e rácios de síntese e
dossiers, sem manchetes, alegações, títulos ou URLs. Ciclos repetidos
(mesma fila e mesma síntese) são registados uma vez; retenção de 90 dias
e máximo de 5000 linhas, escrita atómica. A auditoria da fase 24 passa a
incluir `history` com ciclos, primeiro/último registo e tendência
(último, anterior, média, amostras) por métrica. A auditoria continua
read-only; quem escreve é só o loop de IA.

## Fila IA: matching exato e expiração

As sugestões deixam de exigir o hash/as_of da fila inteira — a fila muda
a cada recolha e órfãva análises ainda válidas. Cada análise casa com a
fila atual por seed + revisões exatas dos candidatos + manchete; o que
saiu da fila, mudou de revisão ou tem mais de 6 horas expira sem deitar
abaixo as restantes. Uma fila stale continua a não produzir sugestões.
No refresh, análises em disco que ainda casam exatamente com um pacote
atual são preservadas (sobrevivem a restart e a movimento da fila) em
vez de serem substituídas por uma única análise nova; expiradas e não
correspondentes são removidas da saída. A idade máxima de análise passa
de 2 para 6 horas nos dois lados.

## GDELT stale com peso degradado (fórmula v5)

A quota de manchetes de conflito da série GDELT mantém peso total até
72 horas de idade, passa a 0,5 até 7 dias e a 0,25 depois, em vez de
transportar o último componente com peso total durante um rate-limit
longo. A degradação é transparente: `quality.degraded`, cobertura perde
só a fração degradada do teto do componente, e o detalhe do índice
expõe `gdelt_age_hours`, `gdelt_weight_factor` e `news_points_raw`.
Sem série (recurso por manchetes atuais) não há degradação. A fórmula
sobe para v5; percentil e sparkline só usam a versão atual, como antes.

## Validação e rollback

Testes novos em `tests/test_refinamentos_20261224.py`: deduplicação e
tendência do histórico, poda por retenção, sugestões a sobreviver a
movimento da fila mas não a mudança de revisão, preservação em disco
após restart, calendário de pesos GDELT e componente degradado sem
carry-over. Precisão continua por medir até haver amostra; check-in de
2027-01-29 mantém-se. Para reverter, reverter o PR; o ficheiro de
métricas é aditivo e pode ficar.
