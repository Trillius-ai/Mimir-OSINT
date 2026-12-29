# Fase 43 — ciclo de vida das previsões e strikes agrupados

Pedido do Luis (2026-12-29, com screenshot): a lista misturava previsões
activas com ACONTECEU/NÃO ACONTECEU antigos e a cadeia de escalada
repetia strikes EUA→Cuba muitas vezes. Nas previsões de eventos, as que
não aconteceram devem sair das activas e ser substituídas por novas.

## Ciclo de vida

- `forecast_lifecycle_status`: só vencimento futuro + sem outcome + não
  indeterminada é `active`. Expirada na graça de evidência (72 h) é
  `expired_pending_resolution`; resolvida é `resolved_yes/no`;
  sem evidência é `indeterminate`.
- UI principal mostra só **activas futuras**; resolvidas/indeterminadas/
  expiradas ficam em **arquivo colapsado** (últimas 15), com Brier.
- Histórico nunca é apagado: outcomes falsos ficam para Brier/calibração.
- Resolução ganha `resolution_evidence` (outcome, método, deadline,
  observação, lag; ou motivo da indeterminação).
- Substitutas: candidatos diários já emitem nova janela por tópico;
  emissão que sucede a uma expirada/resolvida fica ligada por
  `replacement_for`. Tópico sem activa fica declarado em
  `forecast_lifecycle.replacement_due_topics` — sem inventar
  probabilidade quando o candidato está bloqueado.
- API: `forecast_lifecycle` com denominadores active/archive/
  resolved_yes/resolved_no/indeterminate/expired_pending e próxima
  resolução. `forecast_score` ganha active/archive/expired_pending.

## Escalada

- `sequence_grouped` agrupa eventos por dia/tipo com `events_n`,
  `reports_n` e domínios; UI mostra `strike ×N (relatos, domínios)`
  em vez de repetir cada manchete. `sequence` raw fica para auditoria.

Sem novos alertas, thresholds, fontes ou mudança de probabilidades.
