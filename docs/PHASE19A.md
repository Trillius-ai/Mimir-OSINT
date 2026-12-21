# Fase 19A — consistência histórica por associação

Consulta local de leitura, sem Ollama ou rede. Ajustar o corte ao arquivo.

```sh
python -m osint_mundo.association_history data/mimir-evidence.sqlite3 \
  --start 2026-12-01T00:00:00Z --as-of 2026-12-21T15:00:00Z \
  --asset '^IXIC' --benchmark '^GSPC'
```

Até 120 dias e 10 000 primeiras disponibilidades. Reduzir o intervalo em
excesso. Escolher o par usado na 18B. São reaplicadas as regras atuais
18C/D às manchetes arquivadas, incluindo as que ficaram fora dos 20 dossiers.
Este cálculo retrospetivo não reconstitui decisões históricas do operador.

A primeira disponibilidade de cada revisão é determinada antes do filtro
inicial. Só entram primeiras observações em lotes present sem publicação
futura conhecida. Na janela, entre títulos com associação, conta-se apenas a
primeira ocorrência por URL ou redação normalizada da fase 13. Isto pode
omitir atualizações legítimas e não deteta todas as paráfrases.

Cada grupo separa regra, instrumento, referência, prazo e tipo de associação.
As janelas seguem a fase 14A. statuses discrimina pendências e falhas.
Para cada grupo conservam-se observações por ordem de chegada, excluindo
como overlap intervalos de cotações que se sobrepõem ao anterior aceite.
Podem partilhar um extremo. Não somar grupos ou prazos como amostras independentes.

above, below e equal comparam a variação do ativo com a referência.
median_asset_pct é a mediana das variações do ativo. median_spread_pp e
median_abs_spread_pp resumem a diferença assinada e absoluta em pontos
percentuais. Sem observações estas medianas ficam nulas.
A partir de 30 observações usadas, dominant_share é a maior das contagens
above e below dividida por used, incluindo empates no denominador.
É um limiar exploratório. As regras não preveem direção. A frequência
não mede acerto, causalidade, significância ou vantagem sobre períodos
sem notícias. Há seleção por cobertura e eventos concorrentes.

Após deploy, repetir o mesmo corte, comparar amostras com market_events,
verificar cortes anteriores, faltas de cobertura e contagens. Sem exemplos
reais suficientes, comunicar a limitação. Manter IDs privados e divulgar
apenas agregados. Reverter o PR remove a consulta.
