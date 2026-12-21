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

## 14B — modelo de mercado e contexto temporal

Usar os mesmos argumentos da fase 14A com o módulo market_model.

```sh
python -m osint_mundo.market_model data/mimir-evidence.sqlite3 \
  --revision ID --asset '^IXIC' --benchmark '^GSPC' \
  --as-of 2026-12-21T18:00:00Z
```

Para cada horizonte, prior mede o movimento anterior à deteção e post o
posterior. O par de cotações na fronteira deve coincidir. Cada janela
continua sujeita às condições da fase 14A. Uma subida anterior pode
anteceder a primeira observação local por atraso na recolha.

Para estimar o retorno esperado, usar o mesmo par de instrumentos, metadados
e horizonte, com início à mesma hora UTC nos 120 dias anteriores. Começar
três dias antes da deteção para evitar a janela de análise. Para o horizonte
de 24 h saltar de dois em dois dias para evitar sobreposição de intervalos
reais. Os outros horizontes usam um início por dia. Horários de verão,
feriados, alterações do contrato e duração efetiva das janelas podem afetar
a comparabilidade. Os intervalos são selecionados pela disponibilidade
dos pares, sem condicionar ao sinal dos retornos.

O ajuste por mínimos quadrados usa os retornos simples em percentagem da
fase 14A. expected_pct = alpha_pct + beta × benchmark_pct. abnormal_pp é o
retorno observado menos o esperado, em pontos percentuais. O mínimo inicial
de 30 pares históricos por horizonte é uma regra operacional proposta.
Não garante precisão. Com histórico insuficiente ou referência constante
o resultado omite a estimativa. extrapolated avisa quando o retorno da
referência excede a amplitude da amostra. Não há teste de significância
nem correção para múltiplas comparações. Não atribuir causalidade.

contemporaneous mostra até 200 outras revisões por primeira disponibilidade
no arquivo entre 24 h antes e 24 h depois, respeitando o corte. Uma revisão
do mesmo URL recebe same_article. Verificar truncated antes de interpretar.
São pistas para investigar possíveis explicações concorrentes. Podem ser
cópias ou acontecimentos irrelevantes. O cálculo da primeira ocorrência
percorre o histórico e pode demorar em bases grandes. Manter o JSON privado.

Aceitação local em cópia privada: repetir o teste de 14A, confrontar prior
e post com os preços disponíveis e reportar n e os estados por horizonte.
Na ausência de amostra suficiente confirmar que abnormal_pp está ausente.
Não publicar títulos, URLs ou JSON. Reverter o commit remove apenas a
consulta nova, testes e documentação.
