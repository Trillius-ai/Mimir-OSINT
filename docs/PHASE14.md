# Fase 14A — variação observada em torno de uma manchete

Obter a chave de revisão em references pela consulta da fase 13. Escolher
antes de consultar os resultados o ativo, a referência e a data de corte.
Exemplo local, substituindo ID e data pelos do arquivo.

```sh
python -m osint_mundo.market_events data/mimir-evidence.sqlite3 \
  --revision ID --asset '^IXIC' --benchmark '^GSPC' \
  --as-of 2026-12-21T18:00:00Z
```

A consulta lê uma transação SQLite em modo só de leitura. O instante zero
é a primeira disponibilidade arquivada dessa versão, tomando o mais tardio
entre ciclo e ingestão. Uma cópia, revisão ou notícia em cache pode já ser
conhecida do mercado. A publicação é metadado separado. A ingestão é registada
dentro da transação. Não há validação factual ou inferência causal.

A base usa o último par elegível até esse instante, com idade máxima de
35 minutos. As janelas usam tempo corrido de 30, 60, 360 e 1440 minutos.
Para cada extremo, considerar até 100 ciclos recentes, já ingeridos até
ao extremo, sem olhar para preços futuros. Exigir preços positivos e finitos,
mesmo ciclo, horas de mercado separadas por até 5 minutos e cotação até à
receção. Cada cotação final tem de ser posterior à metade da janela e ter
no máximo 35 minutos. O resultado inclui as horas efetivamente utilizadas.
A cadência de 30 minutos e atrasos do coletor podem deixar janelas sem par.

- pending indica que a janela ainda não terminou à data de corte.
- no_baseline ou no_aligned_quotes indica falta de par elegível.
- metadata_change, currency_mismatch ou invalid_return impedem a comparação.
- observed inclui retornos simples em percentagem e spread_pp, diferença
  em pontos percentuais entre o ativo e a referência. Uma subida de 3%
  face a 4% da referência dá −1 ponto percentual.

Valores repetidos com o mesmo timestamp não geram uma nova observação
pós-deteção. Não há calendário de sessões, ajustes por dividendos ou rolagem,
modelo de retorno esperado, controlo de notícias simultâneas ou significância
estatística. Escolher instrumentos comparáveis. A diferença descritiva não
mede o efeito isolado da notícia. Sem sinal de negociação ou alteração ao risco.

Para aceitação, usar uma cópia privada. Verificar os tempos da base e do fim,
comparar manualmente um par válido quando existir e reportar apenas contagens
por estado e desvios. Sem escrita, serviço novo ou migração. Reverter o commit
remove a consulta.
