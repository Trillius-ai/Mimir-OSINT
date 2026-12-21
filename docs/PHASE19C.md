# Fase 19C — maturidade histórica das associações

A consulta association_controls da 19B inclui agora maturity em cada grupo
e um resumo com as contagens dos quatro níveis. Sem agendamento adicional,
escrita, Ollama ou efeitos em alertas e risco.

```sh
python -m osint_mundo.association_controls data/mimir-evidence.sqlite3 \
  --start 2026-12-01T00:00:00Z --as-of 2026-12-21T15:00:00Z
```

Ajustar as datas ao arquivo. Cada par é um evento com um controlo elegível.
Em cada semana ISO UTC do evento, calcular a mediana de delta_abs_pp da 19B.
Um valor positivo significa maior divergência absoluta face ao índice durante
o evento. Tanto uma subida como uma descida podem contribuir. Cada semana
com dados tem um voto. Empates contam contra a hipótese.

| Nível | Critérios operacionais v1 |
| --- | --- |
| insufficient | Nenhum par elegível |
| evaluating | Há pares, mas falta algum critério preliminar |
| preliminary | Pelo menos 30 pares em 6 semanas, controlos para pelo menos metade dos eventos observados e maioria de semanas positivas |
| historically_consistent | Critérios preliminares, pelo menos 60 pares em 12 semanas, maioria positiva em cada metade cronológica das semanas e valor p ajustado até 0,05 |

As semanas são ordenadas e a segunda metade recebe a semana extra quando
a contagem é ímpar. checks indica cada condição. Um grupo pode descer de nível.
Sem grupos não se atribui uma classificação. Uma série longa sem efeito
positivo fica em avaliação, mesmo com cobertura completa.

A cauda binomial unilateral usa probabilidade nula de 0,5 e conta semanas
positivas. Bonferroni multiplica o valor p pelo número de grupos da consulta,
incluindo os sem dados, com teto de 1. Sem pares ambos os valores são nulos.
Os limiares são escolhas exploratórias. O teste pressupõe semanas independentes
e probabilidade de semana positiva até metade sob a hipótese nula. Dependência
temporal, cobertura seletiva e controlos imperfeitos podem invalidar essa
interpretação. O ajuste não cobre pesquisas repetidas com cortes diferentes.
A classificação descreve o histórico e não valida previsão ou causalidade.

Após deploy, comparar contagens com 19B. A soma dos níveis deve igualar
family_size. Confirmar valores nulos sem pares, repetir o mesmo corte e
comparar um corte anterior. Comunicar apenas agregados. Reverter o PR remove
os campos adicionais.
