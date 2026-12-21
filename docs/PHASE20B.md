# Fase 20B — maturidade histórica no dashboard

Em Manchetes, abrir Maturidade histórica junto de Evidência e mercados.
A distribuição conta grupos de associações financeiras da fase 19C.
Cada grupo corresponde a uma regra, ativo, referência e prazo.
Os filtros de manchetes não alteram a distribuição. Consultar PHASE19C.md
para os limiares e as limitações do teste retrospetivo.

A API geral inclui maturity_summary com as_of, days, groups e levels.
Sem IDs, títulos, preços ou detalhes de pares. O intervalo máximo de
120 dias não garante que o arquivo cubra todos os dias. Quando a consulta
ultrapassa os limites de linhas, a janela tenta sucessivamente 90, 60, 30,
14, 7 e 1 dias. Uma janela curta pode impedir atingir os níveis superiores.
O par configurado é o mesmo da 18B.

O cálculo arranca em segundo plano após a primeira iteração do coletor
e volta a ser elegível seis horas após terminar. Não se repete por pedido
HTTP. Em caso de erro mantém-se o último resumo e tenta-se de novo após
30 minutos no próximo ciclo elegível. Uma atualização com mais de oito
horas recebe um aviso. Sem cálculo válido o painel aguarda dados.
Uma distribuição vazia distingue-se de grupos sem comparações elegíveis.

Após deploy, verificar saúde, logs maturity_summary, PT/EN e largura móvel.
Comparar /api com association_controls usando o mesmo par, as_of e início
igual a as_of menos days dias. A soma dos níveis deve coincidir com groups.
Partilhar apenas agregados. Reverter o PR remove a visualização e o cálculo.
Um resumo antigo pode persistir na cache.
