# Fase 16A — diversidade no arquivo

Após a recolha principal, o processo consulta [RTP País](https://www.rtp.pt/noticias/rss/feeds),
[Guardian World](https://www.theguardian.com/help/feeds) e [BCE](https://www.ecb.europa.eu/home/html/rss.en.html).
Uso pessoal, sem chaves. A fonte institucional documenta o que o BCE publicou.
Não prova a veracidade de outras alegações nem a causa de uma variação de mercado.

A cada duas horas, até cinco títulos distintos por URL por canal entre os primeiros 50 itens.
Só entram ligações do domínio configurado e publicações datadas das últimas 24 horas.
O lote archive_rss tem hora própria, sem cotações nem reutilização de cache.
Sem entradas elegíveis não há lote. A pesquisa histórica mantém os limites de 192 ciclos
e 10 000 observações por consulta. Reduzir a janela se necessário.
O agendamento e Retry-After residem em memória e reiniciam com o processo.
Cada pedido usa timeout de 5 segundos por operação de socket e o limite HTTP comum de 16 MiB.
O parser rejeita documentos acima de 1 048 576 caracteres.

## Validação após deploy

- Conferir os três resultados por domínio nos logs, distinguindo zero itens, erros e sucesso.
- Consultar evidence_history em modo de leitura com cortes UTC antes e depois da ingestão.
  Verificar source archive_rss, domínio, publicação, observação e ausência de antecipação.
- Confirmar que os ciclos principais continuam com notícias e cotações próprias.
  Inspecionar um título por origem antes de considerar a cobertura validada.
- Reverter o PR para suspender a recolha suplementar. Os dados já arquivados continuam legíveis.
