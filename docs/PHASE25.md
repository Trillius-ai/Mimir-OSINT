# Fase 25 — pesquisa multilingue e diversidade de fontes

A recolha suplementar inclui agora o Jornal de Negócios, a secção
Internacional do El País e os comunicados de política monetária da Reserva
Federal. Os endereços constam das páginas de
[Negócios](https://www.jornaldenegocios.pt/institucional/detalhe/2012_11_23_rss_feeds),
[El País](https://elpais.com/info/rss/) e
[Reserva Federal](https://www.federalreserve.gov/feeds/feeds.htm).
A confirmação da entrega e formato depende da recolha em produção.

São até seis pedidos a cada duas horas, com timeout de socket de cinco
segundos por pedido e até cinco itens recentes por canal. Mantêm-se o
controlo do domínio do artigo e o isolamento de falhas por canal. Os
novos itens entram no arquivo de evidências e na pesquisa de candidatos.
Não são injetados nas manchetes do índice ou da síntese principal.

## Como rever uma pista

Na fila privada, event_lead indica um conceito de evento e uma localização
partilhados. Há vocabulário em português, inglês e espanhol para sismos,
cheias, incêndios, eleições, sanções e cessar-fogo em locais selecionados.
A regra também funciona dentro de uma língua. Confirmar no original a
data, a localidade exata, os intervenientes e as negações. Dois sismos
no mesmo país podem ser acontecimentos diferentes. A regra não traduz
artigos nem mede equivalência semântica.

Os comunicados pertinentes do BCE e da Reserva Federal têm prioridade
sobre relações genéricas entre candidatos com a mesma frescura. Uma
instituição pode documentar uma decisão própria sem confirmar as
interpretações de terceiros. O agrupamento por agência, redação, artigo
e domínio mantém-se. Uma tradução sem atribuição pode escapar a estes
controlos. Só uma revisão humana pode declarar independência.

## Síntese e operação

Quando há mais de 15 referências no fluxo principal, seleciona-se primeiro
uma por história e domínio distintos, depois outras histórias e finalmente
ligações relacionadas. A ordem original mantém-se quando tudo cabe.
O teto continua em 15 referências, 20 dossiers, dez candidatos por dossier
e um dossier adicional por ciclo de IA. A diversidade efetiva e o uso de
GPU devem ser medidos após o deploy.

Verificar saúde e erros por canal após uma ronda de RSS. Distinguir um
canal válido sem notícias recentes de uma falha de formato ou transporte.
Verificar as contagens agregadas por tipo de pista, a diversidade dos
domínios e a cobertura da fase 24. Não divulgar títulos nem URLs dos
dossiers. Reverter o PR interrompe as novas recolhas e regras de seleção.
As observações já arquivadas permanecem no histórico.
