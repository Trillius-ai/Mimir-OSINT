# Fase 20C — cobertura histórica

O painel Maturidade histórica mostra agora quantos dias o arquivo cobre
realmente até ao corte: dias distintos com recolha, amplitude em dias
corridos, dias com notícias frescas e dias com cotações dos dois símbolos
do par configurado. A janela pedida (até 120 dias) continua separada da
cobertura real.

`maturity_summary.coverage` na API geral é só agregado: primeiro e último
ciclo, contagens de dias, eventos observados, pares evento–controlo,
melhor progresso de um grupo face a 30 pares e 6 semanas, e motivos de
insuficiência contados por grupo (sem eventos observados, sem pares,
menos de 30 pares, menos de 6 semanas, controlos abaixo de 50% e sem
maioria de semanas positivas), mais os critérios adicionais de
consistência histórica em `extended_reasons`. Motivos sobrepõem-se: um
grupo pode contar em vários. Sem IDs, títulos, URLs ou preços.

Os controlos da 19B precisam de semanas anteriores comparáveis, por isso
um arquivo com poucos dias mantém os grupos insuficientes por construção.
Histórico curto não é evidência de ausência de efeito. Resumos antigos em
cache, sem `coverage`, continuam a ser mostrados. Sem alterações ao
índice, alertas, risco, recolha ou exposição.

Após deploy, verificar saúde, painel PT/EN e largura móvel, e comparar as
contagens agregadas com `association_controls` ao mesmo corte. Partilhar
apenas agregados. Reverter o PR remove a cobertura do painel e da API.
