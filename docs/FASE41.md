# Fase 41 — Backfill mercados por sessões e proveniência

Correções à auditoria da fase 40, sombra, sem novos alertas e sem
alterar índice/previsões live/escalada.

## Mercados por sessões

- Outcome de mercados resolve em **5 sessões** (~7 dias de
  calendário), janelas não sobrepostas em sessões. Antes exigia 7
  valores em 7 dias de calendário, impossível com fins de semana:
  drawdown/petróleo ficavam 0 resolvidas.
- Buraco >10 dias de calendário, sessão incompleta ou menos de 5
  sessões futuras = indeterminado, nunca zero.
- Denominadores mensais recortados à janela `[start,end]`; mercados
  usam unidade `sessions`, esperado = dias úteis recortados.
  Feriados de mercado são desconhecidos sem calendário oficial:
  `complete=null`, não falso por feriado.

## Alinhamento com perguntas live

| Coorte | Pergunta backfill | Alinhamento |
|---|---|---|
| petroleo7 | WTI (CL=F) sobe >3% em 5 sessões, valor no vencimento | mesma pergunta live, horizonte em sessões |
| drawdown7 | S&P drawdown do pico 6 meses >15% em 5 sessões | parcial: live é média de índices |
| sismo7 | M6+ em 7 dias | mesma pergunta, modelo diferente |
| kev7/energia7 | — | research-only, sem equivalente live |

Brent (BZ=F) saiu; entra WTI (CL=F). Baseline de mercados deixa de
ser fixa: empírica as-of de janelas passadas não sobrepostas já
resolvidas à emissão, Beta com prior live (0,30 petróleo / 0,20
drawdown, força 10). Modelo volatilidade encolhido 50% para ela.
Summary ganha `log_loss`, `baseline_log_loss` e deltas Brier/log-loss.

## Proveniência

Schema de importação v2. Cada fonte guarda `provenance` com URL,
`dataset_version`, `fetched_at`, `dataset_hash`/`events_hash`
(SHA-256 do payload guardado), `available_at_basis` e
`revision_history_complete`. Linhas guardam `available_at`,
`provenance_url` e `dataset_version` quando aplicável.

- USGS: eventos com `id/event_at/updated_at/mag/status/url`; dia só
  conhecível após `max(updated)` actual dos eventos desse dia
  (conservador). Revisões intermédias, merges/deletes e magnitude
  as-of continuam não reconstruídos: `revision_history_complete=false`.
- Yahoo: snapshot actual não oficial; `available_at` = fim do dia da
  sessão (conservador pós-fecho); ajustes posteriores possíveis.
- CISA: `catalogVersion/dateReleased`, eventos com CVE/dateAdded.
- OMIE: URL/versão por ficheiro diário, day-ahead publicado na
  véspera, `available_at` conservador à meia-noite da entrega.

Checkpoint v1 completo é reimportado de forma espaçada (máx. 8
pedidos/ciclo, pausa 2 s, paragem 429) para ganhar proveniência e
WTI; OMIE preserva daily/cursor e enriquece linhas sem refetch.

## Limites que ficam

Backfill continua `validated=false`, coortes separadas, abstain até
critérios de suficiência. Acelera base rates e sanidade; não prova
precisão live nem elimina a espera prospetiva.
