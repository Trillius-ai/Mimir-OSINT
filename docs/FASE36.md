# Fase 36 — cadeia de escalada militar actor→alvo

## Problema

O Mimir agrupava manchetes, dossiers e grafo de evidências, mas não ligava
uma sequência de precursores militares ao outcome do mesmo par actor/alvo.
Caso motivador (dezembro de 2026): ameaças, exercício anfíbio, navio de
guerra, navio-hospital, tankers, busca/salvamento e reconhecimento antes
dos ataques dos EUA a Cuba a 28 de dezembro.

## Mecanismo

- Só manchetes já recolhidas; sem fontes novas nem registo.
- Eventos tipificados: `threat`, `diplomatic`, `blockade`, `naval`, `air`,
  `tanker`, `recon`, `exercise`, `logistics`, `medical`, `sar`, `strike`.
  Especificidade primeiro (tanker/medical/SAR antes de air/naval genérico;
  strike é outcome e vale 0 como precursor).
- Actor→alvo só com os dois lados explícitos no título (aliases EN/PT);
  manchete tipificada sem par conta em `unlinked`, nunca é inventada.
- Near-duplicates (Jaccard de tokens ≥0,85, mesmo par/tipo, 72 h) fundem
  fontes/dominíos e contam relatos; republicação não multiplica eventos.
- Ledger de eventos persistido no estado (180 dias, cap 2000); cadeias
  calculadas sobre 30 dias.
- Score 0–100 transparente: peso por tipo × decay (half-life 7 dias) ×
  corroboração logarítmica de domínios + diversidade de tipos, saturado
  por `100×(1−exp(−raw/55))`. Componentes expostos na API.
- Candidato sombra diário por cadeia: emitido só com ≥2 precursores,
  ≥2 tipos e ≥2 domínios e sem strike já observado; caso contrário
  bloqueado com razão. Probabilidade 7d por mapeamento declarado do
  score, tecto 0,50, baseline 0,02, `calibrated=false`, `verdict=abstain`.
- Resolução: strike do mesmo par dentro do horizonte resolve 1; sem
  strike só resolve 0 com cobertura declarada suficiente (RSS sufficient
  e ≥20 manchetes); sem cobertura fica indeterminado — ausência nunca
  é zero.
- Sem novos alertas, thresholds de notificação, fontes ou mudança do
  índice de tensão. UI: cartão na tab Previsões; API:
  `military_escalation` em `/api`, ledgers truncados para a UI.

## Backtest fixture Cuba (sem leakage)

Fixture em `tests/test_phase36.py` com a sequência relatada; o score usa
só relatos até `as_of`, o strike posterior só rotula o outcome:

- 12 dez (só ameaça): score 12,3, prob. sombra 3,3%, outcome 7d nenhum.
- 23 dez (+exercício): score 22,0, prob. 4,9%.
- 27 dez (cadeia completa pré-ataque): score 78,9, prob. 44,2%,
  outcome strike a 28 dez dentro do horizonte.

Isto valida o mecanismo de ligação, não a precisão: um caso não calibra
nada. Precisão só com ≥30 janelas resolvidas não sobrepostas, ≥5 sim e
≥5 não, e Brier/log-loss melhores que a baseline — até lá, abstain.

## Limites

- Heurística de título: actor/alvo implícitos (ex. "tankers para a
  Florida") ficam fora; negação e contexto podem falhar.
- Manchetes são relatos não verificados; corroboração conta domínios,
  não independência editorial.
- Pesos/decay/mapeamento são declarados, não estimados de dados.
