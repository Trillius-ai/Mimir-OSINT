# Fase 28 — Calibração com abstinência explícita

A avaliação de previsões (`forecast_eval`, `evaluation_version` 4) já
separava coortes por modelo, fórmula, tópico/alvo, pergunta e horizonte,
e só contava janelas não sobrepostas selecionadas cronologicamente sem
olhar para os resultados. Faltava o veredicto: 30 janelas resolvidas
todas com o mesmo resultado publicavam um *skill* descritivo, embora
não digam nada sobre discriminação.

## Limiares (por coorte, janelas não sobrepostas resolvidas)

| Veredicto | Condição | O que se pode dizer |
|---|---|---|
| `abstain` | <30 janelas, ou <5 sim, ou <5 não, ou baseline com erro zero | Brier bruto visível com denominador; sem skill, sem ECE, sem intervalo do delta |
| `descriptive` | ≥30 janelas e ≥5 de cada resultado | Skill vs baseline, ECE, calibração em média e intervalo ilustrativo do delta emparelhado |
| `reviewable` | ≥100 janelas e ≥10 de cada resultado | Um humano pode julgar a coorte (ex.: check-in de precisão); `validated` continua `false` |

Cada coorte expõe `verdict`, `abstain_reasons` (`windows`, `positives`,
`negatives`, `baseline_zero_error`, `mixed_cohorts`) e
`remaining_to_descriptive` com a falta exacta. O topo expõe
`thresholds` e `verdict_counts`. Coortes de versões/horizontes
diferentes nunca são agrupadas para atingir o limiar — cada uma
abstém-se ou passa sozinha.

## Métricas novas (só em `descriptive`/`reviewable`)

- `expected_calibration_error`: erro absoluto médio ponderado entre
  probabilidade média e taxa observada nos 5 bins.
- `brier_delta_ci95_illustrative`: intervalo normal do delta emparelhado
  por janela (modelo − baseline). Ilustrativo: janelas adjacentes podem
  ser serialmente dependentes; não prova superioridade.
- Sempre visíveis com denominador: `positives`/`negatives`,
  `base_rate`, `mean_probability`, `calibration_in_the_large`.

## Limites declarados

- Nenhum limiar valida automaticamente: `validated=false` em todos os
  níveis. A decisão de precisão continua humana e calendarizada.
- Sem backfill nem re-etiquetagem de previsões legacy para encher
  coortes; legacy continua excluído e contado à parte.
- A UI mostra «abstém-se (faltam N janelas, +a/+b sim/não)» em vez de
  «amostra reduzida», para a falta ser accionável e mensurável.
