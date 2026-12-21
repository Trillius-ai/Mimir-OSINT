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

## 12B — consulta histórica local

Exemplo de leitura do arquivo a partir da raiz do projeto, ajustando o
caminho e o intervalo aos ciclos disponíveis.

```sh
python -m osint_mundo.evidence_history data/mimir-evidence.sqlite3 \
  --start 2026-12-21T00:00:00Z --as-of 2026-12-21T12:00:00Z
```

O JSON inclui ciclos com estado do lote, artigos identificados pelo URL,
versões com observações e grupos de títulos candidatos a análise. A consulta
usa uma transação SQLite só de leitura. As duas datas exigem fuso horário.
Os extremos são inclusivos para o instante do ciclo. A ingestão registada
também tem de ser anterior ou igual ao corte, mesmo em recolhas atrasadas.
Esse instante foi registado dentro da transação de escrita e não mede a
hora exata de commit. Datas declaradas pelas fontes ficam como metadados.

O agrupamento normaliza Unicode NFC e espaços. Conserva números, pontuação,
maiúsculas e negações. Um título pode ser uma pergunta, reaparecer em
eventos diferentes ou conter várias alegações. Cada grupo identifica apenas
uma formulação. A independência das origens e a data do evento ficam
desconhecidas. Uma nova versão do URL por si só não prova uma correção.
Ciclos em falta não permitem concluir que não houve notícias.

Limites iniciais de 72 horas, 192 ciclos e 10 000 observações por consulta.
Em excesso, reduzir a janela. A consulta falha sem emitir resultados
parciais quando excede limites ou deteta referências inconsistentes.
O resultado contém URLs e títulos do arquivo privado. Não publicar os dados.
Não há tarefa automática, endpoint público ou alteração ao esquema.
Para reverter basta remover a ferramenta e os testes.
