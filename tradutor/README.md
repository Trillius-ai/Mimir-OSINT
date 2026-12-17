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
volume de dados. As bibliotecas NVIDIA/CUDA/Triton (dependências
transitivas do torch, inúteis em CPU) são removidas no build; o torch
fica porque o stanza o importa para dividir frases. Mesmo assim a
imagem é pesada (cerca de 1,2 GB); é o preço do Argos/stanza.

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
