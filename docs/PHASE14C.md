# 14C — cobertura das sessões regulares e recuperação local

Executar no host ou no contentor com o caminho real do arquivo.
O relatório é só de leitura. As fronteiras UTC devem estar alinhadas
com 5 ou 30 minutos, no passado e separadas por até 120 dias.

```sh
python -m osint_mundo.market_coverage data/mimir-evidence.sqlite3 report \
  --start 2026-12-18T00:00:00Z --end 2026-12-21T00:00:00Z \
  --pair '^IXIC' '^GSPC' --minutes 30
```

O calendário cobre ^IXIC, ^GSPC e ^DJI por aproximação à sessão regular
das ações dos EUA em 2026 e 2027. Hora de Nova Iorque, 09h30 até às 16h
(exclusivo), com fechos antecipados às 13h. Sem suspensões extraordinárias.
Usa zoneinfo, com transições UTC explícitas para a imagem Alpine mínima.
Fora destes anos o calendário é desconhecido. Futuros, câmbios e cripto
ficam excluídos até existir calendário próprio.

Fontes para atualização anual
- https://www.nasdaq.com/market-activity/stock-market-holiday-schedule
- https://www.nyse.com/markets/hours-calendars
- https://www.nist.gov/pml/time-and-frequency-division/popular-links/daylight-saving-time-dst

live_pct mede os intervalos regulares com pelo menos um par de cotações
válidas separado por no máximo cinco minutos. Agrupa pela hora da cotação
em intervalos [início, fim), com receção e ingestão até ao corte final
e atraso até à largura do intervalo. Pode aceitar ciclos distintos.
Mede cobertura de dados, sem substituir as condições mais estritas das
janelas por notícia de 14A/B. Fechos e feriados ficam fora do denominador.
Sem sessão regular, live_pct é null. As contagens de exclusão referem-se
às linhas lidas, incluindo fora da sessão. Horas repetidas contam uma vez.
Preços divergentes para o mesmo instante invalidam a observação. O relatório
lista as primeiras 100 lacunas e sinaliza truncagem.

## Importação voluntária de histórico

Usar apenas observações autorizadas, em pontos USD, com hora real da
cotação e fuso explícito. Não usar datas de fecho diário como dados
intradiários. CSV UTF-8 com cabeçalho exato. Exemplo fictício para testes.

```csv
symbol,quoted_at,price,currency,unit,provider
^IXIC,2026-12-18T15:05:00Z,100,USD,points,fixture
^GSPC,2026-12-18T15:05:00Z,110,USD,points,fixture
```

```sh
python -m osint_mundo.market_coverage data/mimir-evidence.sqlite3 import-csv autorizado.csv
```

Repetir report com --provider NOME e, para amostras de cinco minutos,
--minutes 5. counts.recoverable indica lacunas onde há um par possível
com ajuda da fonte importada à hora da auditoria, mesmo se a importação
foi posterior ao intervalo. live_pct mantém o valor original.

Até 100 000 linhas por importação. Duplicados idênticos são ignorados,
conflitos ou dados inválidos anulam a transação. Só a importação escreve,
em mimir-market-history.sqlite3 ao lado da base original. Controlar espaço
separadamente, sem expurgo automático. A fonte e os timestamps são declarados.
O histórico externo não alimenta retroativamente o modelo 14B. Nenhuma
frequência de rede mudou. Medir a cinco minutos não ativa polling.
Confirmar autorização e quotas antes de aumentar os pedidos.

Aceitação em cópia privada: comparar dia útil completo e fim de semana,
verificar uma lacuna, repetir a importação e confirmar live_pct inalterado.
Reverter o commit para remover a ferramenta e conservar a base auxiliar.
