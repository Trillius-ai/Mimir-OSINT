# Fase 23 — GDELT, risco local canónico, histórico honesto

Um só PR, a partir da auditoria empírica da fase 22 (25 dez 2026).

- **GDELT (P0)**: degradação formal com expiração. Peso da quota de
  manchetes 30d: 1,0 até 72 h, 0,5 até 7 dias, 0,25 até 14 dias,
  **0 depois** — o componente sai, a cobertura perde o cap inteiro
  (5) e fica `unavailable`+`provisional`, em vez de transportar dados
  mortos a 0,25 para sempre. Sem chamadas novas ao GDELT (429); a
  alternativa viva são as manchetes RSS. Idade/peso/expiração visíveis
  no detalhe do índice.
- **Fonte única do risco local (P1)**: `state["local_risk"]` top-level
  no `/api`, o mesmo objeto persistido no histórico. Para Lisboa a UI
  consome valor/componentes/denominador do servidor; só recalcula para
  outras cidades. Drift backend/frontend eliminado na referência.
- **Gráfico global (P1)**: série completa com segmentos por versão da
  fórmula (v2–v5), linha+rótulo nas quebras de versão e nas lacunas
  >2 h; pontos não são ligados através de quebras/lacunas.
- **Cobertura/precisão (P2)**: parser RSS aceita RDF/RSS 1.0 (ECB,
  dc:date) e Atom — ECB/Fed deixam de falhar `invalid_response`.
  Calibração continua em abstinência até n comparável suficiente
  (fase 22: precisão não mensurável; nada aqui inventa precisão).

## Restante da fase 23 (segundo PR)

- **GDELT breaker/backoff observável**: `gdelt_status` expõe
  `breaker` (open/closed), falhas consecutivas, `pause_remaining_s`,
  `retry_at` e `skipped_blocked` (ciclos sem pedido DOC durante a
  pausa, persistido). O backoff exponencial com teto 6 h e
  Retry-After já existia; faltava visibilidade.
- **Diagnósticos de swap**: `/api/operations` ganha `host_memory`
  (RAM/swap agregados de `/proc/meminfo`, ausência = `null`, nunca
  zero) e `/metrics` expõe `mimir_host_swap_used_percent` etc. só
  quando medidos. Sem processos nem caminhos.
- **Corroboração com denominadores**: `assess` sem revisão devolve
  `corroboration_summary` (referências, hosts, agências, grupos de
  cópia possível e multi-domínio, `independent_confirmations: 0`).
  Cópia multi-domínio é candidata a revisão, nunca confirmação.
- **RSS oficiais**: WHO (`who.int`) e Comissão Europeia
  (`ec.europa.eu`), verificados 200/RSS 2.0 em 2026-12-25, nas
  manchetes e no arquivo, marcados oficiais nos candidatos de
  evidência. NATO/IMF/Conselho testados e rejeitados (404/403).

## Fecho da fase 23 (revisão Codex, terceiro PR)

O PR #65 já estava merged quando a revisão chegou, por isso o fecho
vai num PR novo único, sem avançar para a fase 24.

- **23.1 GDELT**: orçamento de chamadas DOC explícito (4/hora rolante,
  `gdelt_status.budget`, `skipped_budget`), além de Retry-After,
  backoff exponencial+jitter, breaker persistente e cache
  last-known-good — todos com testes (429, orçamento, recuperação).
  Alternativa gratuita equivalente para eventos militares estruturados:
  **não existe sem credenciais/licença** (ACLED exige conta/licença;
  UCDP é anual/desfasado; RSS não é evento estruturado). Lacuna
  declarada e aceite: War Map continua GDELT Events com idade/peso
  degradado visíveis; manchetes RSS são semântica distinta.
- **23.2/23.3 Histórico/lacunas**: entregues no PR #63 (segmentos por
  versão, quebras >2h sem interpolação).
- **23.4 Risco local**: backend canónico para **todas** as 29 zonas
  pré-definidas (`state["local_risks"]`); a fórmula saiu do frontend.
  Fora de Portugal, IPMA/socioeconómico são `null` e saem do
  denominador; cidade livre/offline sem objeto canónico mostra
  provisório/sem dados, nunca score fabricado. Pesos inalterados.
- **23.5 Swap**: `host_memory` ganha MemAvailable, swap-in/out
  (totais vmstat + páginas/s por delta entre amostras), PSI
  some/full avg10/60/300, tendência de ocupação e
  `swap_pressure_active` (ocupação ≠ pressão). Ausência = `null`.
  Sem alterações ao host.
- **23.6 Corroboração**: sem revisão, agrupamento determinístico de
  republicações/agência comum/host comum, contradições possíveis por
  negação lexical e candidatos independentes para revisão;
  `independent_confirmations` continua 0 sem revisão humana.
- **23.7 RSS oficiais**: produção 2026-12-25 ~18:44Z — ECB, Fed, WHO
  e Comissão Europeia com HTTP ok no `/api/operations`; CE com 1 item
  fresco (≤24h), ECB/Fed/WHO `empty` por não haver itens ≤24h
  (comunicados esporádicos, ex. ECB último 24 dez 07:00Z), não por
  falha de parsing. Timestamps `published`/`observed` preservados.
- **Cobertura 87,5→97,5%**: não é recuperação GDELT. A cobertura perde
  `cap×(1−fator)` por componente stale: news (cap 5, fator 0,5) perde
  2,5; military (cap 10) carried perde 10. Com military fresco e só
  news degradado: 97,5. Com ambos stale: 87,5 (estado às 18:44Z).

Veredictos: 23.1 PASS com lacuna declarada (sem alternativa
equivalente gratuita); 23.2–23.7 PASS. Rollback: reverter o PR;
histórico/estado existentes não são migrados.
