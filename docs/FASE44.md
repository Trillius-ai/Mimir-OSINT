# Fase 44 — backfill de todo o stock market

## Auditoria

As listas de activos divergiam:

| Superfície | Activos |
|---|---:|
| Cotações live | 10 |
| Histórico/gráfico de mercados | 7 |
| Backfill histórico | 2 (S&P 500, WTI) |

Ouro, EUR/USD e Bitcoin nem no gráfico estavam. Daí a leitura correcta
do Luis: o backfill não cobria o stock market.

## Correção

- Registo canónico único `osint_mundo/market_assets.py` alimenta
  cotações live, histórico do gráfico e importador histórico:
  S&P 500, Dow Jones, Nasdaq, Petróleo WTI, Ouro, EUR/USD, Bitcoin,
  VIX, Gás natural e Trigo.
- Gráfico ganha Ouro/EUR-USD/Bitcoin; histórico refresca de imediato
  se faltar qualquer activo e falha parcial preserva a série antiga.
- Importador histórico (schema v3) pede o último ano dos 10 activos:
  fechos diários reais Yahoo, sessões para índices/futuros/FX/VIX
  (denominador dias úteis, feriados desconhecidos, `complete=null`)
  e dias de calendário para Bitcoin (365).
- Rate limit intacto: máximo 8 pedidos/passo, pausa 2 s, paragem
  imediata em 429 com `Retry-After`, checkpoint por fonte concluída.
  Com 12 fontes de um pedido + OMIE diário, o primeiro passo conclui
  8 e o seguinte retoma sem repetir.
- Migração v2→v3 preserva fontes completas (USGS/S&P/WTI/CISA/OMIE):
  só os activos em falta são pedidos, sem refetch.
- API/UI expõem `market_backfill`: activos completos/10, sessões/dias
  observados vs esperados, em falta por nome e cobertura por activo.
- Coortes só onde há pergunta definida (`drawdown7`, `petroleo7`).
  Os restantes activos são cobertura denominador, não previsão nova.
- Sombra, `validated=false`, sem alertas nem efeito no índice/live.
  Yahoo continua snapshot actual não oficial; revisões posteriores
  possíveis, como declarado na proveniência.
