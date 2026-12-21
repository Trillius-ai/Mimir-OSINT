# Fase 18A — resumo de impacto por revisão

Consulta local a pedido, sem Ollama, rede ou escrita. Usar o seed da fila 17B,
o intervalo do arquivo e dois símbolos distintos com cotações comparáveis.
Manter o JSON privado. Exemplo de sintaxe com índices americanos.

```sh
python -m osint_mundo.impact_brief /data/mimir-evidence.sqlite3 \
  --start 2026-12-21T00:00:00Z --as-of 2026-12-21T18:00:00Z \
  --revision ID --asset '^IXIC' --benchmark '^GSPC'
```

A escolha do par cabe ao analista. A consulta não verifica a adequação
económica do par ao tema. Os limites do grafo aplicam-se, incluindo 72 h
e 2 000 revisões. Acrescentar --review ficheiro.json para uma revisão
humana da fase 13 até ao corte, com a manchete selecionada entre as referências.
Conferir se a alegação analisada corresponde à manchete.

- claim_confidence é qualitativa. Sem revisão fica unassessed.
  Com revisão fica limited, exceto quando há dois ou mais grupos de apoio
  independentes segundo a revisão, sem oposição, com a revisão selecionada
  a apoiar a alegação e sem avisos do grafo. Nesse caso fica
  corroborated_by_review. A declaração de independência depende do revisor.
- market usa a primeira disponibilidade arquivada da revisão e janelas de
  30, 60, 360 e 1440 minutos da fase 14A. spread_pp mede a diferença entre
  variações percentuais. coverage separa observações, pendências e lacunas.
  Comparações temporais não demonstram causalidade nem alteram a confiança.
- portugal reutiliza as perguntas setoriais da fase 15. hypothesis_only
  indica uma hipótese para investigar, withheld indica avisos e no_rule
  indica ausência de regra. Nenhum destes estados quantifica perdas ou ganhos.
- next_checks lista verificações. A consulta não modifica risco ou alertas.

Após deploy, comparar no mesmo corte com market_events e knowledge_graph,
repetir com corte anterior e confirmar integridade da base. Sem revisão real
manter unassessed. Reportar apenas métricas e categorias sem amostra.
Reverter o PR remove a consulta.
