# Fase 18B — relatórios automáticos da fila

Após escrever a fila 17B, o coletor usa o mesmo corte, ordem e intervalo
para produzir mimir-impact-briefs.json junto à cache. Até 20 relatórios
equivalentes à consulta 18A sem revisão humana. A confiança fica unassessed.
O grafo é calculado uma vez por lote não vazio. Sem Ollama, pedidos externos,
alterações ao índice, alertas ou UI.

O par predefinido é Nasdaq Composite (^IXIC) e S&P 500 (^GSPC).
MIMIR_IMPACT_ASSET e MIMIR_IMPACT_BENCHMARK permitem escolher outros dois
símbolos distintos já arquivados. O par é comum a todo o lote e serve de
contexto geral. A pertinência para uma notícia exige avaliação humana.
As contagens de coverage somam quatro janelas por dossier. As janelas
podem sobrepor-se e não constituem observações independentes.

O resultado substitui o anterior atomicamente, incluindo para filas vazias.
Só acompanha as revisões da fila atual. Uma revisão pode sair antes das
24 h. Para reavaliar uma revisão antiga usar a consulta 18A com um intervalo
que inclua a revisão e um corte posterior. Em caso de erro o ficheiro antigo
pode permanecer. Comparar sempre as_of, start e os IDs com a fila 17B.

Após deploy verificar permissões 0600, log impact_queue e saúde do serviço.
Confirmar ordem e IDs, soma da cobertura, comparar uma amostra com 18A
e verificar renovação no ciclo seguinte. Manter ficheiros privados e comunicar
apenas métricas agregadas. Reverter o PR interrompe a atualização e deixa
o último ficheiro no disco.
