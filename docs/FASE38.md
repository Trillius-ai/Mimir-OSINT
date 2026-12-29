# Fase 38 — limpeza do resíduo blocked órfão no ledger de escalada

## Problema

A fase 37 corrigiu a direcção actor→alvo e migrou o ledger, mas deixou um
resíduo em produção (validado 2026-12-29): o candidato bloqueado
`esc-cuba-united-states-2026-12-29` (threat, score 13,4) continuava no
`escalation_ledger`, já carimbado `parser_version=2`.

Causa: o evento invertido não foi *corrigido* para o par certo — caiu para
`dropped_unlinked` na reconstrução (sem relação direccional explícita).
Sem par corrigido, a migração não removia o candidato; carimbava-o. A
cadeia Cuba→EUA já não existia, mas o candidato órfão ficava no ledger/API
(blocked, prob null, abstain — não emitia nada, mas era resíduo invertido).

## Correcção

Em `_migrate_ledger`, um candidato `blocked` sem outcome cujo par
(actor, target) já não tem **nenhum evento ligado** após a reconstrução é
removido, mesmo já carimbado com o parser actual:

- `update_escalation` passa `linked_pairs` = pares dos eventos retidos
  (janela de 180 dias) à migração.
- Stats novas em `migration.ledger`: `removed_blocked_unlinked` e
  `removed_blocked_ids` (máx. 20 IDs, inclui também remoções por
  direcção corrigida) — a remoção fica registada, não silenciosa.
- Par com direcção corrigida continua a contar em `removed_blocked`
  (blocked) / `superseded_issued` (issued), agora mesmo se o candidato já
  estava carimbado.
- **Só blocked sai.** `issued` (resolvido ou não) e `superseded` ficam
  sempre para auditoria, mesmo sem eventos ligados do par; resolvido fica
  intacto.
- Idempotente: no ciclo seguinte não há nada a remover e o ledger fica
  estável. Candidato novo do mesmo ciclo nasce de uma cadeia com eventos,
  por isso nunca é removido pela limpeza.
- Sem novos alertas, thresholds, fontes ou mudança do índice; sombra,
  `calibrated=false`, abstain. Versão do ledger/parser mantém-se 2 (sem
  mudança de schema).

## Validação

- `tests/test_phase38.py`: resíduo carimbado removido + idempotência;
  blocked com eventos ligados mantido; issued/resolved/superseded órfãos
  preservados; evento `dropped_unlinked` orfana o blocked no mesmo ciclo.
- Ruff limpo; pytest não-UI 572 passed; UI Playwright 56 passed.

Sequência: Luis merge → CD → validar runtime: `migration.ledger.
removed_blocked_unlinked=1`, sem `esc-cuba-united-states-*` no ledger,
única cadeia United States→Cuba.

## Auditoria tab Previsões (runtime/UI/API, 2026-12-29)

Runtime real: registo 90 = 35 resolvidas + 37 abertas + 18 indeterminadas;
Brier legado misto modelo 0,3177 vs baseline 0,3014 (pior); avaliação v9,
24/24 coortes abstain, validated=false; próximas resoluções a partir de
2026-12-30; escalada scanned 58 / typed 18 / linked 8 / unlinked 10,
1 cadeia, blocked 2 (1 é o resíduo removido acima).

Gaps de leitura corrigidos no mesmo PR, sem prometer precisão:

- `#fscore`: denominador total (35/90), indeterminadas sempre visíveis,
  Brier legado modelo vs baseline com veredicto pior/melhor e
  "precisão não provada", coortes abstain/total.
- Nova linha `#forecast-next`: resoluções nas 24 h / 7 dias, data mais
  próxima e total em aberto.
- Cada previsão mostra delta vs baseline em pp.
- Título da calibração mostra coortes abstain/total sem abrir o details.
- Estado da escalada mostra unlinked, nº de cadeias, blocked e janelas
  em falta para descritivo.
- Fixture UI com estes denominadores; teste parametrizado
  mobile/desktop/TV/TV-Samsung sem overflow horizontal.
