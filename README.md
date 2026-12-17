# MIMIR // OSINT

Painel OSINT pessoal do estado do mundo inteiro. Nasceu num Raspberry Pi 4
em casa, mas corre em qualquer PC com Docker ou só com Python.
Fontes públicas e gratuitas, sem chaves de API. Recolha de 30 em 30 minutos.

## O que mostra

- Índice de tensão global (0 a 100), transparente e calculado só dos dados recolhidos:
  conflitos nas manchetes, desastres e alertas, mercados em queda e cibersegurança.
- Mapa mundial com sismos (USGS), alertas de desastre (GDACS) e eventos naturais (NASA EONET).
- Manchetes das últimas 24 horas (GDELT, com reserva Al Jazeera, ONU e BBC), com filtros por categoria.
- Mercados e energia: S&P 500, Dow Jones, Nasdaq, petróleo WTI, ouro, EUR/USD e Bitcoin.
- Vulnerabilidades exploradas mais recentes (CISA KEV).

## Instalar no teu PC

### 1. Obter o código

Com Git:

```bash
git clone https://github.com/Trillius-ai/Mimir-OSINT.git
cd Mimir-OSINT
```

Sem Git: na página do repositório no GitHub, botão verde **Code** →
**Download ZIP**, descompacta e entra na pasta.

### 2. Com Docker (recomendado)

Pré-requisito: Docker com o plugin Compose.

- Windows/Mac: [Docker Desktop](https://docs.docker.com/get-started/get-docker/)
  (já traz o Compose).
- Linux: [Docker Engine](https://docs.docker.com/engine/install/) +
  [plugin Compose](https://docs.docker.com/compose/install/linux/).

Confirma com `docker compose version` e depois, na pasta do projeto:

```bash
docker compose up -d --build
```

Abre <http://localhost:8090>. A primeira recolha demora alguns minutos
(dezenas de fontes públicas): no início o painel pode abrir vazio e
`http://localhost:8090/health` responder `503 degradado` — é normal,
passa a `ok` quando a primeira recolha termina. Depois recolhe de 30 em
30 minutos sozinho.

Os dados ficam em `./data/cache.json` na pasta do projeto (volume
`./data`), para o painel abrir logo com a última recolha.

Parar, atualizar e desinstalar:

```bash
docker compose down              # parar (os dados em ./data ficam)
git pull                         # atualizar o código
docker compose up -d --build     # reconstruir com a versão nova
docker compose down -v           # desinstalar contentor e volumes
docker rmi osint-mundo:local     # apagar também a imagem
```

Mudar porta ou timezone: edita o `compose.yaml` — em `ports`, o primeiro
número é a porta no teu PC (ex.: `"9000:8090"` abre em
`http://localhost:9000`); em `environment`, muda `TZ` para o teu fuso
(ex.: `TZ: Europe/London`). Depois `docker compose up -d` outra vez.

### 3. Sem Docker (só Python)

Pré-requisito: [Python 3.11 ou superior](https://www.python.org/downloads/).
A app só usa a biblioteca padrão, não há nada para instalar com pip.
Na pasta do projeto:

```bash
# Linux/Mac
mkdir -p data
OSINT_CACHE=./data/cache.json OSINT_PORT=8090 python3 -m osint_mundo
```

```powershell
# Windows (PowerShell)
mkdir data -Force
$env:OSINT_CACHE = "./data/cache.json"; $env:OSINT_PORT = "8090"
python -m osint_mundo
```

Abre <http://localhost:8090>. Sem as variáveis, o cache vai para
`/data/cache.json` (caminho pensado para o contentor), por isso define
sempre `OSINT_CACHE` para um caminho local válido. `OSINT_PORT` muda a
porta. Para parar, `Ctrl+C`. Para atualizar, `git pull` e arranca outra vez.

### Notas para quem instala

- **Tradutor local não incluído**: no Pi do autor há um serviço de
  tradução local separado (não publicado). Sem ele, a tradução das
  manchetes usa um serviço público de reserva — funciona, mas pode ter
  limites de quota.
- **Sem chaves de API**: tudo funciona sem chaves; as opcionais estão
  documentadas mais abaixo.
- **Licença**: este repositório ainda não tem ficheiro de licença, por
  isso não há permissão formal de reutilização/redistribuição além de
  veres e correres o código para uso pessoal. Fala com o autor se
  quiseres outro uso.
- Não exponhas a porta 8090 à internet: foi pensado para rede local.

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
Dockerfile       imagem própria (python:3.12-alpine, não-root, healthcheck)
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
  pytest sem rede, `docker build` da imagem (sem push) e smoke test
  que sobe o contentor e exige resposta JSON de `/health`.
- **Testes locais**: `pip install -r requirements-dev.txt && pytest -q`
  (pytest/ruff são só de desenvolvimento; a app não tem dependências).

Sem dependências externas: só biblioteca padrão do Python 3.11+.

## Chaves de API (opcionais)

O Mimir funciona **sem nenhuma chave**: todas as fontes atuais são públicas.
As chaves abaixo são apenas para fontes extra planeadas (incêndios por
satélite em tempo quase real, conflitos curados). Todas são gratuitas e
pedidas em nome do utilizador; nenhuma deve ir para o Git nem para a imagem
Docker — guarda-as num ficheiro `.env` local (ignorado pelo Git) ou em
variáveis de ambiente do serviço, e nunca as coles em chats ou issues.

### NASA FIRMS — MAP_KEY (pontos de calor de incêndios)

É uma chave **diferente** da chave geral da NASA (api.nasa.gov): a do
api.nasa.gov não serve para o FIRMS.

1. Abre <https://firms.modaps.eosdis.nasa.gov/api/map_key/> e escolhe
   **Get MAP_KEY**.
2. Introduz o teu email; a chave (32 caracteres) é emitida de imediato
   na página e/ou por email. Não precisa de conta Earthdata.
3. Limite: 5 000 transações por janela de 10 minutos — muito acima do
   que uma recolha de 30 em 30 minutos precisa.
4. Testar sem expor a chave em logs (vai no caminho do URL, por isso não
   registes URLs completos do FIRMS):
   `https://firms.modaps.eosdis.nasa.gov/api/area/csv/<MAP_KEY>/VIIRS_SNPP_NRT/-9.6,36.9,-6.2,42.2/1`
   Uma chave inválida devolve `Invalid MAP_KEY.` — verifica que copiaste
   só a chave, sem espaços antes/depois.
5. Variável prevista: `FIRMS_MAP_KEY`.

### NASA (api.nasa.gov) — chave geral

Para APIs gerais da NASA (ex.: NeoWs/asteroides, APOD). Os asteroides do
Mimir vêm hoje do JPL sem chave, por isso esta é opcional.

1. Abre <https://api.nasa.gov/> e preenche o formulário de registo
   (nome, email e uso pretendido).
2. A chave chega por email, de imediato.
3. Limite típico: 1 000 pedidos por hora por chave.
4. Variável prevista: `NASA_API_KEY`.

### UCDP — token de acesso (conflitos curados)

A API do Uppsala Conflict Data Program exige token desde 2025; os
downloads em massa continuam sem token.

1. Lê <https://ucdp.uu.se/apidocs/> — lá está o email atual do
   responsável pela API e um modelo de mensagem.
2. Envia um email curto a descrever o projeto/uso pretendido.
   Resposta indicada: 3 a 5 dias úteis. Gratuito.
3. O token vai no cabeçalho `x-ucdp-access-token` de cada pedido
   (não funciona colado na barra de endereços do browser).
4. Quota indicada: 5 000 pedidos por dia.
5. Variável prevista: `UCDP_TOKEN`.

### ACLED — conta de acesso (conflitos curados)

1. Regista-te em <https://acleddata.com/> (Register / Access data) com
   o teu email e descreve o uso.
2. O nível de acesso e a atualidade dos dados dependem do tipo de conta
   aprovado; confirma as condições na conta antes de integrar.
3. Variáveis previstas: `ACLED_EMAIL` e `ACLED_KEY` (conforme o método
   de autenticação indicado na conta).

### OpenSky Network — conta (aeronaves, opcional)

Os aviões militares vêm hoje do adsb.lol sem chave. Uma conta OpenSky
aumenta os créditos diários se um dia for preciso.

1. Regista-te em <https://opensky-network.org/>.
2. Usa as credenciais da conta na API; limites conforme o tipo de conta.
3. Variáveis previstas: `OPENSKY_USERNAME` e `OPENSKY_PASSWORD`.

### Regras de segurança das chaves

- Uma chave por serviço, em nome do utilizador; nunca partilhar nem
  reutilizar chaves de terceiros.
- Guardar só em `.env` local ou variáveis de ambiente; `.env` está no
  `.gitignore` e nunca entra na imagem Docker.
- Se uma chave aparecer num log, commit ou chat, revoga-a e pede outra.
- Ao integrar uma fonte nova, documenta aqui a variável, o limite e o
  comportamento quando a chave falta (a app deve continuar a funcionar
  sem ela, apenas sem essa fonte).
