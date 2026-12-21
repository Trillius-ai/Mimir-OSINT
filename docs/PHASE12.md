# Fase 12A — arquivo temporal local

A recolha passa a escrever mimir-evidence.sqlite3 junto do cache, depois de
tentar persistir o histórico e o cache. Sem pedidos extra nem leitura pela UI.
Uma falha de arquivo sinaliza o ciclo como parcial e não reverte a base original.
Cada ciclo UTC é uma transação independente. Repetir o mesmo instante conserva
a primeira escrita. Sem importação retrospetiva.

- cycles_v1 guarda o fim da recolha, ingestão, origem, última recolha do lote
  de notícias, estado, rejeições e cotações ausentes. Um lote RSS pode incluir
  linhas antigas. A idade do lote não certifica a atualidade de cada linha.
- reports_v1 identifica o artigo por hash do URL sem fragmento e a versão pelo
  conteúdo da referência. URLs distintos podem ter a mesma origem editorial.
  sightings_v1 liga versões ao ciclo e ao instante observado em UTC (string
  vazia se desconhecido). A publicação pode ser nula. GDELT seendate não
  indica publicação. Sem inferir data do evento ou confirmação independente.
  Apenas manchetes já selecionadas pelo coletor e referências limitadas.
- quotes_v1 guarda por ciclo e símbolo os campos disponíveis do fornecedor,
  preço, fecho de referência, moeda, unidade quando conhecida, hora de mercado
  e receção. Observed não garante frescura. Em mercados fechados pode repetir-se
  a mesma cotação. Não contar repetições como transações. Não interpolar falhas.
  Sem ajustes, calendário de bolsa ou inferência causal nesta fase.

## Operação

Antes do merge verificar espaço e condições de retenção das fontes. Limite
inicial proposto de 512 MiB para a base, além de espaço de journal e backups.
Sem eliminação automática. Ao atingir o limite a gravação falha e o ciclo fica
parcial. Medir crescimento no volume real e rever antes de atingir o limite.
Manter o volume privado. Copiar pela API SQLite backup e validar a cópia com
PRAGMA integrity_check. Para validar após dois ciclos, verificar que o número
de ciclos e cotações aumenta e que falhas não geram preços antigos.
Rollback por reversão do commit, conservando a base auxiliar para auditoria.
