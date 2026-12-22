# Fase 24 — qualidade da IA local

Executar no ambiente do Mimir com acesso de leitura ao diretório da cache.
Substituir o caminho se OSINT_CACHE tiver outro valor.

```sh
python -m osint_mundo.ai_quality /data/cache.json
```

O comando gera JSON agregado a pedido. Não consulta a rede, não executa
inferência nem altera ficheiros, revisões, índice ou alertas. O relatório
é uma fotografia da fila atual e da última síntese guardada em disco.
Comparar as_of e created antes de interpretar os resultados. A síntese em
memória pode ser mais recente e não tem de usar as manchetes da fila.

## Como interpretar

- candidate_coverage mede a fração de comparações candidatas com sugestão
  válida da fase 23, incluindo as incertas. Uma ausência de sugestões pode
  significar fila renovada, resultados expirados ou IA indisponível.
- supports e contradicts contam propostas de apoio e contradição. compared
  exige uma revisão humana válida da mesma manchete integral (ignorando
  diferenças de espaços), com a fonte inicial favorável e uma posição
  explícita para a mesma revisão candidata. Posições incertas, revisões
  inválidas e alegações reformuladas ficam em unassessed.
- disputed_rate divide as divergências face ao revisor pelos casos comparáveis.
  Uma contradição contestada é uma possível falsa contradição. O revisor
  pode ter visto a sugestão e pode enganar-se. A amostra é selecionada.
- claim_coverage conta as manchetes distintas citadas nas alegações sobre
  todas as disponíveis. overall_coverage inclui também as incertezas.
  Cobertura elevada não demonstra apoio factual. Um denominador nulo
  produz null. As taxas variam entre 0 e 1.

## Verificar suporte textual

Em terminal privado, sem redirecionar a saída para relatórios partilhados:

```sh
python -m osint_mundo.ai_quality /data/cache.json --audit-synthesis
```

Este modo mostra o texto das alegações e as manchetes citadas. Responder
s se o conjunto de manchetes sustentar a alegação completa, n se faltar
suporte ou Enter se não for possível decidir. Conferir datas, números,
negações e qualificações. unsupported_rate usa só decisões explícitas.
Os votos duram apenas durante a sessão. Apenas o JSON agregado final pode
ser partilhado. A auditoria não verifica o conteúdo integral dos artigos.

Após deploy, inspecionar contagens, horários, ausência de texto privado
no modo normal e taxas nulas sem amostra. Não criar revisões artificiais.
Reverter o PR remove o comando sem migração.
