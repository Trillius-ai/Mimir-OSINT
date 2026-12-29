# Fase 40 — Backfill histórico sem leakage (sombra)

## Resposta curta

Sim, há backfill útil, mas não uniforme nem misturável com o live.
Importador último ano: USGS M6, S&P, petróleo Brent, CISA KEV e OMIE PT.
A fase 40 acrescenta o motor walk-forward e a cotação de fontes
as-of; colectores históricos por fonte entram depois, um a um,
com proveniência e denominadores próprios.

## Regra anti-leakage

Cada observação guarda `event_at` e `available_at` separados.
Feature retrospectiva só usa `available_at <= emissão`.
Outcome usa eventos em `(emissão, deadline]` e regista
`resolution_available_at`. Revisão posterior é observação nova;
nunca reescreve feature antiga. Sem timestamp provado, não entra.
Ausência/cobertura incompleta é indeterminado, nunca zero.
Coortes `backfill_*` ficam separadas das prospetivas/live e
`validated=false`: backfill orienta, não prova precisão live.

## Viabilidade por fonte

| Fonte | Profundidade | `available_at` | Risco principal |
|---|---|---|---|
| Arquivo manchetes local | desde dez/2026 | observed/ingested | não existe antes do arquivo |
| GDELT DOC | artigos ~3 meses; timeline ~1 ano | seendate | rate limit, query/cobertura mudam |
| UCDP | GED desde 1989; Candidate mensal | release/extracção da versão | Candidate revisto; GED final é futuro para emissões passadas |
| USGS FDSN | catálogo longo | updated da revisão | magnitude/local revistos, merges |
| Mercados Yahoo | séries diárias longas | fecho da sessão | não oficial, ajustes |
| OMIE day-ahead | ficheiros diários PT/ES | publicação do leilão | baixo |
| Fact-check | ClaimReview/RSS | publicação da verificação | selecção de alegações não aleatória |

## O que acelera de facto

- Sismo7, drawdown/petróleo e energia: séries longas permitem
  dezenas de janelas não sobrepostas já.
- Quota GDELT: até ~1 ano de timeline, com query fixa e cache;
  não martelar a API (breaker/orçamento existentes mandam).
- Conflito UCDP: base rates mensais longas, mas só com versões
  cuja release preceda a emissão; caso contrário é contexto
  retrospectivo rotulado, não feature.
- Cotação de fontes: fact-checks históricos datados dão
  adjudicações reais, mas enviesadas para alegações verificáveis/
  virais. Contam por fonte×tópico, mínimo 20 resolvidas,
  sem exclusão automática.
- Manchetes: arquivo local só acelera desde dez/2026. RSS antigo
  não se reconstrói honestamente sem arquivo datado.

## Integração nesta fase

1. Copiar módulo/testes/docs para o repo, branch fase 40.
2. Importar 365 dias com máximo 8 pedidos/ciclo, pausa 2 s,
   cache por fonte, cursor OMIE por dia/checkpoint e paragem
   imediata em 429 com Retry-After. Cobertura por fonte/mês.
   Coortes sismo7/kev7/drawdown7/petroleo7/energia7 sombra.
3. Publicar `historical_backfill` na API/UI Previsões separado do
   registo prospetivo, com denominadores e caveats.
4. GDELT não contorna breaker/orçamento; UCDP actual é
   contexto retrospectivo sem versões as-of; manchetes só
   arquivo local desde dez/2026; fact-check só adjudicações datadas.
5. Sem novos alertas, sem registos pagos, sem merge automático.
