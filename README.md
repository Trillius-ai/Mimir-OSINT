# Estado do Mundo OSINT

Painel OSINT pessoal do estado do mundo inteiro, a correr num Raspberry Pi 4 em casa.
Fontes públicas e gratuitas, sem chaves de API. Recolha de 30 em 30 minutos.

## O que mostra

- Índice de tensão global (0 a 100), transparente e calculado só dos dados recolhidos:
  conflitos nas manchetes, desastres e alertas, mercados em queda e cibersegurança.
- Mapa mundial com sismos (USGS), alertas de desastre (GDACS) e eventos naturais (NASA EONET).
- Manchetes das últimas 24 horas (GDELT, com reserva Al Jazeera, ONU e BBC), com filtros por categoria.
- Mercados e energia: S&P 500, Dow Jones, Nasdaq, petróleo WTI, ouro, EUR/USD e Bitcoin.
- Vulnerabilidades exploradas mais recentes (CISA KEV).

## Como corre no Pi

Um único ficheiro Python, só biblioteca padrão, num contentor Docker:

```bash
docker run -d --name osint-mundo --restart unless-stopped \
  -e TZ=Europe/Lisbon -p 8090:8090 \
  -v ~/osint-mundo/app.py:/app.py:ro \
  -v ~/osint-mundo/data:/data \
  python:3.12-slim python3 /app.py
```

Painel em `http://<ip-do-pi>:8090`, só na rede local.
Acesso remoto privado por Tailscale Serve:

```bash
sudo tailscale serve --bg --https=8443 8090
```

Os dados recolhidos ficam em `data/cache.json`, para o painel abrir logo com a última recolha.

## Notas

- O índice de tensão é um resumo simples dos dados, não uma previsão.
- O GDELT limita pedidos com frequência; nesse caso as manchetes vêm dos feeds RSS de reserva.
- Nada é exposto à internet: rede local e tailnet apenas.

## Estrutura do projeto

```
osint_mundo/
  __main__.py    ponto de entrada (python -m osint_mundo)
  config.py      configuração por variáveis de ambiente
  state.py       estado partilhado
  fetch.py       acesso HTTP às fontes
  collect.py     recolha principal e índice de tensão
  extra.py       Polymarket, aeronaves militares, IPMA
  weather.py     clima de Portugal e radar RainViewer
  tracks.py      trajetos de aviões militares e navios AIS
  forecast.py    registo prospetivo de previsões e anomalias
  signals.py     sinais físicos e anomalia composta
  backfill.py    preenchimento retroativo de 180 dias
  news.py        categorias de manchetes
  server.py      servidor HTTP (página + /api)
  templates/     index.html
tests/           testes das peças puras, sem rede
pyproject.toml   metadados do projeto (sem dependências)
compose.yaml     serviço Docker
```

Sem dependências externas: só biblioteca padrão do Python 3.11+.
