# Fase 21 — corroboração, mercados e tensão global

Após cada atualização dos dossiers, o coletor escreve um ficheiro privado
`mimir-reliability.json` junto da cache. Comparar sempre o campo `as_of`
com o de `mimir-impact-briefs.json`. Se a tarefa falhar, pode ficar o
resultado da recolha anterior. Não publicar estes ficheiros.

## Revisão humana opcional

Criar localmente `mimir-reviews.json` junto da cache, legível pelo utilizador
do serviço, com permissões 0600. Usar um objeto JSON com uma chave por
`revision` do dossier e como valor a revisão da [fase 13](PHASE13.md).
Máximo de 20 revisões e 512 KiB no total. Substituir o ficheiro atomicamente.
Remover a entrada para retirar uma revisão na próxima recolha.

A revisão tem de citar a versão escolhida e usar evidências disponíveis na
janela do dossier, até à data da revisão. A revisão é declarativa. A análise
é retrospetiva ao corte, podendo a revisão ser posterior ao movimento.
Sem ficheiro, o sistema continua a observar os movimentos como
`unreviewed`. Consultar `review_source` para detetar ficheiros inválidos
ou ilegíveis. Um erro numa revisão individual produz `invalid_review`.

## Leitura

Cada dossier inclui a comparação geral e até duas específicas da fase 18.
As janelas de 30, 60, 360 e 1440 minutos usam as cotações alinhadas da fase
14. O diferencial ativo menos referência é expresso em pontos percentuais.
A variação do índice de tensão é medida em pontos entre as mesmas duas
recolhas. Só contam ciclos únicos, com fórmula atual, cobertura integral e
sem componentes desatualizados. Registos anteriores à fase 21 sem a chave
privada de ciclo ficam de fora.

- `market_unavailable` conserva o motivo da fase 14 em `market_status`.
- `risk_unavailable` indica ausência de dois valores de tensão comparáveis.
- `insufficient_evidence` permite descrever as variações sem validar a alegação.
- `reviewed_context` exige corroboração humana por pelo menos dois grupos
  independentes, versão favorável e sem avisos do grafo.

O índice já incorpora notícias e mercados. A variação não constitui evidência
independente, causalidade ou previsão. Os limiares da fase 20 continuam
a aplicar-se à maturidade histórica. Sem alterações ao cálculo do risco,
alertas, API ou painel. Para reverter, reverter o PR e retirar os ficheiros
privados se já não forem necessários.
