# Tradutor local (Argos EN↔PT)

Serviço HTTP de tradução inglês↔português a correr localmente, sem
serviços externos. Usado pelo Mimir OSINT para traduzir manchetes.

## Contrato da API

- `POST /translate` com `{"q": "texto", "target": "pt"}` devolve
  `{"translatedText": "...", "source": "en"}`.
- Texto já em português devolve o original com `source: "pt"`
  (heurística de português antes da deteção, para títulos curtos).
- Língua detetada que não seja EN nem PT: HTTP 422 com
  `translatedText: null` — o cliente usa um serviço público como fallback.
- `GET /health` devolve `{"status": "ok", ...}`.
- CORS aberto (`Access-Control-Allow-Origin: *`), porta 8091.

## Docker

A partir da raiz do repositório Mimir-OSINT, como serviço opcional:

```bash
docker compose --profile tradutor up -d --build
curl http://127.0.0.1:8091/health
```

Ou só o tradutor, nesta pasta: `docker compose up -d --build`.

A imagem (`python:3.12-slim`) traz `argostranslate` + `langdetect` e os
modelos Argos EN→PT e PT→EN pré-instalados — sem pip no arranque e sem
volume de dados. Sem PyTorch/stanza/spaCy: o modelo Argos já é
CTranslate2 e a divisão de frases é feita por MiniSBD (ONNX,
`ARGOS_CHUNK_TYPE=MINISBD`), com um stub mínimo de `stanza` em `stubs/`
porque o argostranslate o importa sem guarda. O argostranslate é
instalado com `--no-deps` e as dependências reais estão explícitas em
`requirements.txt` — rever a lista em upgrades do argostranslate.
Imagem cerca de 540 MB (antes 1,24 GB com torch).

## Testes e CI

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -q
```

Os testes não usam rede; o teste com Argos real faz skip se os modelos
não estiverem instalados. O CI do repositório (`.github/workflows/ci.yml`
na raiz) corre ruff + pytest do tradutor e constrói a imagem com smoke
test de `/health`.
