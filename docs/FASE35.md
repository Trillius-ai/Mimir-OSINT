# Fase 35 — RSS ONU: gzip não solicitado

## Diagnóstico

Em 2026-12-29, `news.un.org` aparecia como `invalid_response`, embora o
feed estivesse válido. Reprodução com o fetcher de produção:

- URL: `https://news.un.org/feed/subscribe/en/news/all/rss.xml`
- HTTP 200, `application/rss+xml; charset=utf-8`
- `Content-Encoding: gzip`, mesmo sem `Accept-Encoding` no pedido e
  também com `Accept-Encoding: identity`
- Corpo comprimido: cerca de 6,9 KB; XML descomprimido: cerca de
  33,6 KB, RSS 2.0 válido com itens frescos
- O fetcher entregava bytes gzip ao parser XML, que falhava na primeira
  posição; a classificação `invalid_response` era consequência local,
  não falha do feed

## Correção mínima

- O fetcher anuncia `Accept-Encoding: gzip`.
- Descomprime respostas com `Content-Encoding: gzip`/`x-gzip` e também
  gzip não declarado detectado pelos magic bytes.
- Mantém limite de 16 MiB no corpo recebido e no corpo descomprimido.
- Gzip corrompido e encodings não suportados continuam erro honesto;
  feed válido sem itens frescos continua `empty`, sem avançar `last_ok`.
- Sem nova fonte, registo, alerta, threshold ou mudança de índice/quota.

## Testes

Fixture RSS no formato da ONU cobre gzip declarado, gzip sem header,
integração do fetcher, gzip corrompido como `invalid_response`, limite
de expansão e encoding não suportado.
