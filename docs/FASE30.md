# Fase 30 — Candidatos registados, degradação declarada e quota suspensa

## Porquê

Auditoria de 2026-12-27, depois da fase 29 (PR #71 merged/deployada):
tensão 40, cobertura 96,2%, Lisboa 16/100. O gargalo das previsões não
era a fórmula: `tensao7`/`composto7`/`quota30` não emitiam desde
2026-12-21 porque qualquer índice provisional (timeline GDELT stale,
peso degradado 0,25) bloqueava emissão **e** resolução — 0 resolvidas
novas nessas perguntas, sem registo de quantos candidatos foram
bloqueados nem porquê. As features não incluíam qualidade nem o
contexto KEV/IODA já recolhido para o componente ciber, e o backfill
sísmico estava congelado até 2026-12-15 (`if state.get("backfill"):
return`), com denominador implícito de dias com alguma linha.

Sem contas, tokens, alertas novos nem mudança de produção nesta fase.
IODA/CISA KEV já eram usados no ciber (não duplicar fontes); UCDP exige
token na API e os downloads mensais são preliminares/com lag — fora de
tempo real, não usados.

## O que muda

### 1. Registo diário de candidatos (`forecast.py`)

`state["forecast_candidates"]` (últimos 800, ~100 dias a 8/dia): um
registo por candidato/dia com `status` issued/blocked, `reason` exacto
(`quota30_suspended_stale_timeline`,
`provisional_index_below_degraded_gate`, `stale:<componente>`,
`missing_oil_from`, `no_country_anomaly`, …), prob/baseline do
candidato (None sem alvo, nunca zero), features completas e snapshot
de qualidade (coverage/provisional/stale/carried/unavailable/degraded/
idade e peso GDELT). Emitido é terminal no dia; bloqueado guarda a
verificação mais recente, por isso bloqueado de manhã pode passar a
emitido à tarde sem duplicar. Não alimenta índice, alertas nem
probabilidades. A UI mostra candidatos de hoje emitidos/bloqueados com
motivos. `validate.py` rejeita bloqueado sem motivo e features não
finitas.

### 2. Degradação declarada e quota suspensa

`tensao7`/`composto7` emitem e resolvem sob degradação declarada:
cobertura ≥ 90, nenhum componente indisponível e peso GDELT conhecido
> 0 quando a news está stale (auditoria: 96,2% e peso 0,25 passa;
cobertura baixa, componente fora ou peso 0 bloqueia com motivo).
Coverage/stale/idade/peso GDELT vão nas features de emissão e em
`resolution_quality` na resolução (persistido no arquivo). Prob,
baseline e shadow inalterados; o regime novo sobe `model_version`
destas perguntas para 3 (coorte nova). A observação diária provisional
continua com `index=None` na série e fora do prior — degradação não
vira observação completa.

`quota30` depende directamente da timeline: fica **suspensa explícita**
enquanto ela não estiver fresca (idade > 30 h ou news stale), com
candidato bloqueado e motivo próprio. Na resolução espera dentro da
janela e, passada ela, fica indeterminada com razão
`quota30 suspended: stale GDELT timeline` — nunca resolve sobre quota
velha nem sobre zero inventado (o `or 0` antigo foi removido; idem
`index_from` do composto).

### 3. Features de contexto KEV/IODA e qualidade

Todas as emissões/candidatos ganham features planas de qualidade
(coverage, status, stale/carried/unavailable, peso degradado, idade/
peso GDELT, domínios de manchetes) e de contexto já recolhido:
KEV (`kev_total` denominador, new7/new30, baseline semanal, ratio,
ransomware30, `kev_fetched_at`, idade) e IODA (países n com limite 10
declarado, bad_n > 50000, max score, fetched_at, idade). Fresco só com
idade conhecida (KEV ≤ 6 h, IODA ≤ 2 h); stale/desconhecido devolve
valores `None` com estado/idade para auditoria — ausência nunca é
zero. Contexto não entra em prob/baseline/shadow/índice/alertas.

`docs/FASE29.md` corrigida: IODA/KEV já usados no ciber, UCDP com
token/lag fora de tempo real.

### 4. Backfill sísmico refrescado (`backfill.py`)

Refresh quando a janela tem > 30 dias (verificado em cada ciclo, gate
interno barato) e já no deploy para o legacy sem janela declarada,
porque a definição da taxa mudou: janela de 180 dias de calendário
declarada (`window_days`, `from`/`to`, `fetched_at`,
`refresh_after_days=30`) e `m6_per_day = m6_total / 180` — antes o
denominador era dias com alguma linha (subestimava a janela e
sobrestimava a taxa). A prob do sismo muda com a taxa refrescada/
redefinida, por isso `sismo7` sobe para model_version 3. Se o USGS
falhar, o backfill anterior fica intacto, a tentativa fica em
`backfill_status` e há backoff de 24 h; nunca se substitui por zeros.

Versões por tópico (`forecast_eval.py`, `evaluation_version` 6):
tensao7/composto7/sismo7 = 3; petroleo7/pais1/guerra7/drawdown7/
quota30 = 2, com probs golden inalteradas e coortes não fragmentadas.
`legacy_count` e grupos correntes passam a ser por tópico;
`validated=false` sempre.

### 5. Cache de cortesia KEV/IODA/EONET (`source_cache.py`)

Pedidos a cada 30 min passam a reutilizar dentro de TTL declarado —
KEV 6 h (catálogo completo), IODA 1 h, EONET 1 h — com
`fetched_at`, idade, TTL e contadores hit/miss em `state["source_cache"]`
e resumo em `quality["source_cache"]` (medido, não escondido). Fora do
TTL pede-se outra vez; se falhar, o componente fica stale como antes e
as features de contexto devolvem None. Idade desconhecida nunca é
fresca. Isto reduz pedidos de ~48/dia para ~4/dia (KEV) e ~24/dia
(IODA/EONET) por fonte, sem mudar a fórmula do índice; os valores
dentro do TTL são os mesmos que o índice já transportava entre
recolhas, agora com idade visível.

## O que isto não prova

- Emitir sob degradação não torna o índice provisional completo: a
  coorte v3 mistura dias completos e degradados, distinguíveis pelas
  features; leitura descritiva continua a exigir os limiares da
  fase 28 (~210 dias em horizontes de 7 dias) e `validated=false`.
- Candidatos bloqueados registados não são previsões: não entram em
  Brier/log loss nem devem ser pontuados retrospectivamente.
- Contexto KEV/IODA nas features não melhora probabilidades por si;
  serve auditoria point-in-time para um futuro modelo pré-registado.
- Cache de cortesia troca frescura máxima por menos pedidos dentro do
  TTL declarado; a idade está exposta para quem julgar o índice.
