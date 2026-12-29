# Fase 42 — intervalo temporal do gráfico de mercados

O gráfico de bens essenciais/índices passa a ter selector **1M / 3M / 6M / 1A**.

- Filtra apenas os fechos diários reais já recolhidos em `market_history`
  (Yahoo, máximo cerca de 1 ano / 260 pontos); não faz pedidos novos nem
  interpola/inventa pontos.
- O corte é por timestamp face ao último fecho disponível: 31, 93, 186 ou
  366 dias. A info mostra o número exacto de fechos reais visíveis e a
  variação nesse intervalo.
- A projecção estatística de 120 dias continua ligada por omissão, mas pode
  ser desligada no checkbox **Projeção 120 dias**. Quando ligada, mantém a
  metodologia anterior: deriva/volatilidade de todo o ano real disponível,
  mesmo numa vista 1M/3M/6M, e a legenda declara-o.
- Sem histórico suficiente para projecção, a UI diz indisponível em vez de
  fabricar banda.
- Corrigido o formato do último fecho, que reutilizava o formatador de datas
  e podia mostrar texto como “Jan 70”.

Sem novos alertas, fontes, thresholds ou alteração do índice/previsões.
Validação UI em mobile, desktop, TV e TV Samsung, incluindo overflow e
controlos dentro do cartão.
