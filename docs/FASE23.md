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
