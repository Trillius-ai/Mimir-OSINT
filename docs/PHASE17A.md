# Fase 17A — procura automática de evidências candidatas

Executar localmente sobre o arquivo privado. A consulta é de leitura e
corre a pedido. Não pesquisa na Internet nem descarrega artigos.

```sh
python -m osint_mundo.evidence_candidates data/mimir-evidence.sqlite3 \
  --start 2026-12-20T12:00:00Z --as-of 2026-12-21T12:00:00Z
```

Ajustar as datas. Acrescentar --revision ID para uma revisão concreta.
Sem essa opção são examinadas as 20 revisões mais recentemente disponíveis
na janela, incluindo empates ordenados pelo ID. Até 72 h, 192 ciclos,
10 000 observações e 2 000 revisões pesquisadas. Reduzir a janela em excesso.
Cada dossier inclui até dez candidatos e a contagem omitted dos restantes.

## Seleção

1. A triagem da fase 13 destaca diferenças de número, direção ou negação.
2. A consulta procura redação igual, dois conceitos comuns (pelo menos um
   fora da categoria país) ou três palavras comuns que cubram pelo menos
   metade da união dos termos filtrados. O vocabulário PT/EN da fase 15
   é ampliado com BCE, juros, inflação e política monetária.
3. O host do BCE indica contexto institucional. Confirmar sempre a ligação,
   o documento, as datas e o assunto. Um URL arquivado não autentica conteúdo.
4. A ordem inicial favorece divergências, contexto do BCE, relações temáticas
   e depois cópias. Repetições de host, agência ou redação entre resultados
   passam para o fim. shared_signals compara cada candidato com a manchete
   inicial. A ausência de sinais comuns não prova independência.

## Revisão e validação

Seguir seed e revision até references. Verificar batch_states, publicação,
disponibilidade na janela, origem e contexto. Títulos sobre acontecimentos
diferentes podem coincidir. Reformulações e traduções podem passar despercebidas.
O campo review_draft é um rascunho compatível com corroboration --review.
Antes de o usar, delimitar a alegação, atualizar reviewed_at para a hora real
da revisão, ajustar o corte, verificar cada documento e preencher stance,
basis e, quando justificável, origin e independent. Por defeito todas as
posições ficam unclear e nenhuma fonte é considerada independente.
Sem efeitos em reputação, risco, alertas ou UI.

Após deploy, repetir o mesmo corte, testar um corte anterior e consultar
uma revisão específica. Confirmar que os IDs resolvem, que o rascunho intacto
tem zero grupos de apoio e que a base se mantém inalterada. Registar ausência
de amostra quando aplicável. Manter JSON, títulos e URLs em privado.
Reverter o PR remove a consulta.
