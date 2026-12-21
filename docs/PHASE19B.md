# Fase 19B — períodos de comparação históricos

Consulta local de leitura. Manter IDs e JSON privados. Ajustar intervalo
e par à consulta da fase 19A.

```sh
python -m osint_mundo.association_controls data/mimir-evidence.sqlite3 \
  --start 2026-12-01T00:00:00Z --as-of 2026-12-21T15:00:00Z \
  --asset '^IXIC' --benchmark '^GSPC'
```

Para cada observação usada pela 19A, procurar o primeiro controlo elegível
nas 16 semanas anteriores, do mais recente ao mais antigo. O histórico de
controlo pode anteceder start. Mantêm-se o dia da semana, hora UTC, par,
prazo, metadados e alinhamento da 14A. Cada cotação pode desviar-se até
5 minutos do instante homólogo. Para índices do calendário 14C, exigir
a mesma categoria de sessão conhecida em ambos os extremos.
Os intervalos de controlo não podem sobrepor-se dentro do grupo.

Exigir lotes principais present sem rejeições antes ou no início e depois
ou no fim, com intervalos máximos de 150 minutos (cadência de duas horas
e margem de um ciclo). Excluir o controlo se alguma manchete arquivada
entre esses lotes, inclusive em cache ou RSS suplementar, corresponder
ao ativo pelas regras atuais, mesmo além das duas primeiras associações.
Este filtro não deteta notícias ausentes do arquivo nem eventos sem
correspondência lexical. Limite de 500 000 observações para o filtro.

observed corresponde a used da fase 19A. matched e unmatched contam eventos.
rejected_attempts conta semanas recusadas, potencialmente várias por evento.
delta_abs_pp subtrai o valor absoluto da diferença ativo menos referência no
controlo ao valor absoluto dessa diferença no evento. Um valor positivo
indica maior divergência relativa no evento, independentemente da direção.
A mediana é nula sem pares. larger_share só aparece como número a partir
de 30 pares, com empates no denominador. Este diagnóstico não demonstra
causalidade, significância estatística ou capacidade de previsão.

Após deploy, comparar contagens com 19A e conferir pares com 14A em cópia
privada, incluindo cortes anteriores e repetibilidade. Reportar só agregados.
Sem observações ou semanas elegíveis, assinalar a limitação. Sem escrita,
Ollama ou alterações no risco. Reverter o PR remove a consulta.
