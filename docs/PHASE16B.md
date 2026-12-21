# Fase 16B — evolução das manchetes

Consulta local de leitura. Manter o JSON privado porque inclui URLs e títulos.

```sh
python -m osint_mundo.narratives data/mimir-evidence.sqlite3 \
  --start 2026-12-19T12:00:00Z --as-of 2026-12-21T12:00:00Z
```

Ajustar as datas ao arquivo. Até 72 h, 192 ciclos, 10 000 observações e
2 000 revisões. Reduzir a janela em caso de excesso. Usar o ID de revisão
em references para consultar título, URL, agência sugerida e estados dos lotes.
O mesmo ID permite consultar o grafo da fase 15 com o mesmo corte.

- timelines mostra mudanças no mesmo URL por ordem de disponibilidade no arquivo
  (o mais tardio entre ciclo e ingestão). Só entram lotes present. Repetições
  consecutivas são agrupadas. Uma sequência A, B, A dá baseline, changed, return.
  Títulos simultâneos diferentes dão ambiguous e reiniciam a sequência.
  A ordem editorial original pode ser diferente.
- possible_republications agrupa URLs distintos com redação igual após
  normalizar espaços, maiúsculas e marcas de agência reconhecidas na fase 13.
  Inclui o histórico disponível, mesmo em cache. delayed_reuse_candidate
  destaca um novo URL visto pela primeira vez na janela pelo menos 24 h
  após o primeiro URL do grupo. Limiar exploratório. Atrasos de recolha,
  parâmetros de URL e títulos genéricos podem gerar coincidências.
- possible_disagreements usa a triagem da fase 13 para diferenças de número,
  sentido ou negação com contexto textual igual. Conferir os títulos, as datas,
  os documentos e a origem antes de interpretar. Atualizações legítimas podem
  divergir. Não há análise do corpo, tradução ou prova de cópia ou falsidade.

Após deploy, comparar duas consultas com corte idêntico, repetir com corte
anterior e verificar uma amostra de cada grupo disponível. Registar grupos
ausentes como sem amostra. Sem escrita, rede, índice, alertas ou UI.
Para remover a consulta basta reverter o PR.
