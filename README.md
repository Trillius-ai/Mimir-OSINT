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

Pacote Python só com biblioteca padrão, em imagem Docker própria
(`Dockerfile`, utilizador não-root, healthcheck em `/health`):

```bash
docker compose up -d --build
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
  validate.py    validação de precisão/atualidade do estado
  server.py      servidor HTTP (página + /api + /health)
  templates/     index.html
tests/           testes das peças puras, sem rede
pyproject.toml   metadados do projeto (sem dependências)
Dockerfile       imagem própria (python:3.12-slim, não-root, healthcheck)
compose.yaml     serviço Docker (build local, porta 8090, volume ./data)
.github/         CI: ruff + pytest + build Docker + smoke test
```

## Docker, CI e validação de dados

- **Docker**: `docker compose up -d --build` constrói `osint-mundo:local`
  (arm64 no Pi, amd64 no CI), corre como utilizador não-root e persiste
  os dados em `./data`. O entrypoint acerta as permissões do volume, por
  isso o `cache.json` antigo (de root) continua a funcionar.
- **Saúde e frescura**: `GET /health` devolve JSON com estado geral
  (`ok`/`degradado`, HTTP 200/503), idade da última recolha e de cada
  domínio lento (históricos, ofertas, manchetes 30 dias, satélites,
  trajetos), n.º de erros de fontes e o resultado da validação.
- **Validação**: no fim de cada recolha, `validate.py` verifica esquema,
  intervalos plausíveis (coordenadas, magnitudes, preços, probabilidades,
  componentes do índice dentro dos tetos e a somar o total), frescura
  (recolha > 75 min ou domínios de 6 h > 13 h geram aviso; timestamps no
  futuro são erro) e coerência cruzada (ex.: eventos de conflito 24 h).
  O resultado fica em `state["validation"]`; nunca derruba a recolha.
- **CI** (`.github/workflows/ci.yml`, em push/PR, sem segredos): ruff,
  pytest sem rede, build da imagem com buildx (sem push) e smoke test
  que sobe o contentor e exige resposta JSON de `/health`.
- **Testes locais**: `pip install -r requirements-dev.txt && pytest -q`
  (pytest/ruff são só de desenvolvimento; a app não tem dependências).

Sem dependências externas: só biblioteca padrão do Python 3.11+.
