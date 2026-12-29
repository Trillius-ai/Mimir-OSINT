# Fase 45 — Mapa de eventos verificáveis + perfis país/chokepoints

Estado: sombra/read-only. Sem alertas novos, sem efeito no índice,
previsões, escalada ou exclusão de fontes, `validated=false`.
Merge e deploy só pelo Luis/CD depois de CI verde.

## Entradas (sem fontes nem pedidos novos)

- `escalation_events`: manchetes tipadas actor→alvo dos últimos 30 dias.
  Não trazem coordenadas, por isso ficam `unlocated`; nunca recebem
  centróide do país-alvo.
- `war_events`: GDELT Events dos últimos 7 dias, com coordenadas e
  codificação automática declarada. Amostra de entrada limitada às
  400 linhas com mais menções; denominador de entrada exposto.
- USGS/EMSC, GDACS e NASA EONET já recolhidos, com coordenadas da fonte.
- CISA KEV recente como evento ciber sem localização.
- AIS seleccionado e ADS-B militar já recolhidos para tráfego observado
  nos chokepoints. São amostras seleccionadas/truncadas; sem baseline
  histórica declarada, `traffic_deviation_pct=None`.

UCDP continua contexto agregado mensal e não é transformado em eventos
individuais.

## Evento canónico e confiança

Tipo, actor→alvo, país/local, lat/lon apenas se a fonte os der, precisão
de localização, fontes com URL/domínio/cluster de independência/primária,
relatos e proveniência. Dedupe por tipo, título Jaccard ≥0,85, janela
72 h e mesmo par/proximidade/mesmo país. Cópias do mesmo cluster não
contam como corroboração independente.

Confiança é score transparente por componentes — clusters independentes,
fonte primária, precisão e idade — declarada não-probabilidade. Estados:
`unverified`, `corroborated`, `primary_only`, `primary_corroborated`,
`disputed`. Marcador no mapa é relato geolocalizado, não prova de
ocorrência.

Denominadores: `scanned/events/mapped/unlocated/deduped_reports/
corroborated`, mais contagens devolvidas após truncagem da API
(500 pontos, 200 sem localização) e denominadores de entrada por fonte.

## Perfis de país e chokepoints

Perfis contam eventos únicos como local/actor/alvo, tipos e corroborados.
Ainda não há canais bilaterais Portugal recolhidos por país; por isso a
exposição fica `insufficient` com denominador de canais, nunca zero nem
score inventado.

Doze chokepoints declarados, de Gibraltar/Açores-Madeira a Suez, Ormuz,
Malaca, Panamá, Báltico, Bósforo, Taiwan, Moçambique e Boa Esperança.
Cada um mostra raio, eventos próximos/corroborados/tipos, AIS/ADS-B
observados ou `None`, desvio apenas com baseline e canais qualitativos
de exposição a Portugal.

## API/UI

- `state["fase45"]` publicado no `/api` pelo ciclo de recolha, depois de
  escalada, cotação de fontes e backfill.
- Nova tab **Eventos**: mapa canvas com filtros por tipo/confiança,
  lista combinada mapa+sem localização, perfis de país e chokepoints.
- Mobile/desktop/TV cobertos pelos testes Playwright de todas as tabs,
  overflow, grelha sem buracos e canvas pintado.
