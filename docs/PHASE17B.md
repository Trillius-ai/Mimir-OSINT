# Fase 17B — fila automática para revisão

No fim de cada iteração do coletor, após as tentativas principal e RSS,
o processo consulta o arquivo local e substitui mimir-review-queue.json
junto à cache (por omissão /data). O ficheiro privado contém títulos e URLs.
Não o publicar. Não há rede adicional, API, alteração de reputação, índice
ou alertas. A consulta manual da fase 17A mantém a ordenação anterior.

## Seleção

- Janela de 24 h. Se exceder os limites da fase 17A, tentar 12, 6, 3 e 1 h.
  Conferir window_hours e as_of. O corte indica a hora da consulta.
- Para iniciar dossiers usar apenas revisões vistas em lotes present.
  Excluir publicações conhecidas fora da janela. A data pode ser desconhecida.
  Usar a última observação elegível de cada URL. Desempatar por ID de revisão.
  Conservar uma entrada por redação normalizada. Os candidatos de contexto
  mantêm as regras da fase 17A e podem incluir cache.
- priority_reasons assinala termos económicos e geopolíticos em PT e EN.
  Primeiro vêm os títulos com ambos os temas, depois um e depois nenhum.
  Dentro de cada grupo priorizar divergências da triagem, depois disponibilidade
  inicial na janela e ID. recency indica ausência dos outros sinais.
- Até 20 dossiers com 10 candidatos cada. Palavras-chave podem falhar ou
  ocorrer em perguntas e desmentidos. A prioridade orienta revisão humana.
  Não mede magnitude, veracidade nem probabilidade de impacto.

## Operação

A escrita usa um temporário privado no mesmo diretório e substituição atómica.
Limite de 4 MiB. Sem notícias elegíveis, a fila fica vazia. Em caso de erro
o ficheiro anterior pode estar desatualizado. Verificar as_of e o log review_queue.
O processamento é síncrono antes da espera para o ciclo seguinte.

Após deploy verificar permissões 0600, corte, janela, contagens e razões.
Conferir referências e rascunhos sem apoios automáticos. Confirmar novo corte
na iteração seguinte, continuidade da recolha e saúde do serviço. Reportar
apenas métricas agregadas. Reverter o PR interrompe a atualização e deixa
o último ficheiro no disco. A base de evidências permanece intacta.
