# Fase 13A — proveniência e revisão por alegação

Executar localmente com o arquivo da fase 12 e um intervalo até 72 horas.
O primeiro comando devolve JSON com referências por revisão, possíveis
cópias e agências identificadas. Ajustar o período ao arquivo disponível.

```sh
python -m osint_mundo.corroboration data/mimir-evidence.sqlite3 \
  --start 2026-12-21T00:00:00Z --as-of 2026-12-21T12:00:00Z
```

Para rever uma única alegação, consultar as fontes e documentos de origem.
Usar um identificador comum para relatos derivados da mesma evidência.
Indicar independent=true apenas se a produção independente da evidência
foi verificada e explicar a justificação em basis. Sem origem conhecida,
usar null e false. As posições aceites são supports, opposes e unclear.
Exemplo fictício para um ficheiro local review.json (substituir a revisão
pela chave de references e indicar o instante real da revisão).

```json
{
  "claim": "A empresa X suspendeu o serviço Y no dia Z",
  "reviewed_at": "2026-12-21T11:30:00Z",
  "evidence": [
    {"revision": "CHAVE", "stance": "unclear", "origin": null,
     "independent": false, "basis": "A manchete não indica a data da suspensão."}
  ]
}
```

Repetir o comando acrescentando `--review review.json`. Manter o ficheiro
e os resultados privados. Uma revisão pode conter 1 a 100 referências,
até 512 KiB. A revisão tem de estar disponível na data de corte e cada
referência já tem de ter sido ingerida à data declarada da revisão.
A data e a análise humana são declarativas e não autenticadas.

O agrupamento conservador liga revisões selecionadas pelo mesmo URL,
host, agência explícita, formulação normalizada ou origem declarada,
inclusive por ligações transitivas. Pode agrupar relatos independentes
e deixar passar republicações sem atribuição. O domínio não permite
deduzir propriedade editorial. As marcas de agência são heurísticas.
Verificar também títulos revistos, fontes contrárias e os ciclos em
cache ou incompletos na consulta da fase 12B. Não há deteção automática
de contradições semânticas ou pesquisa autónoma de fontes externas.

Dois grupos com apoio marcado independente permitem corroborated_by_review
somente no conjunto analisado. Uma oposição com apoio dá conflicting,
oposição isolada dá challenged, restantes casos dão insufficient.
unassessed_revisions conta as outras versões da janela, mesmo sem relação
com a alegação. Nenhum estado confirma verdade factual. Sem ficheiro,
o resultado fica unreviewed. Sem escrita, migração, HTTP ou efeito no
índice. Reverter o commit remove a ferramenta.

## 13B — triagem automática local

```sh
python -m osint_mundo.corroboration data/mimir-evidence.sqlite3 \
  --start 2026-12-21T00:00:00Z --as-of 2026-12-21T12:00:00Z --triage
```

Ajustar as datas aos ciclos locais. Após verificar a proveniência de uma
fonte primária para a alegação, repetir com `--primary ID_DA_REVISAO`,
usando a chave de references. A opção é repetível. Uma referência fora
da janela ou ingerida após o corte provoca erro. Sem designação, a lista
designated_primary fica vazia. A seleção é feita pelo revisor no momento
da consulta. Não se presume que a seleção era conhecida à data de corte.

- shared_signals agrupa host, artigo, redação ou agência em comum. Um
  host ou agência pode cobrir assuntos distintos. Estes indícios não
  demonstram que os relatos derivam do mesmo acontecimento.
- possible_disagreements agrupa variantes com a mesma redação restante
  depois de normalizar espaços, maiúsculas e marcas de agência. Compara
  uma só alteração de número, negação ou par de verbos PT/EN. Exige três
  palavras e exclui perguntas explícitas e alguns termos de incerteza.
  Formatos numéricos, datas, correções e mudanças no tempo podem produzir
  falsos positivos. Paráfrases, traduções e múltiplas diferenças podem escapar.
- Cada variante lista revisões e as primárias designadas presentes. Consultar
  references para URL, disponibilidade, publicação e estados dos lotes.
  unmatched_primary indica ausência de texto idêntico ou variação detetada.
  Não se consultam documentos externos nem se compara o corpo dos artigos.
- review_required indica diferenças para inspeção. inconclusive também
  cobre arquivo vazio ou incompleto. O estado geral permanece unreviewed.
  Confirmar a atualidade, os documentos e o contexto antes de usar --review
  numa invocação separada. A triagem não altera a classificação da fase 13A.

Teste de aceitação numa cópia privada do arquivo: registar apenas número
de ciclos, referências, grupos por motivo e falsos positivos revistos.
Não publicar o JSON. Reverter o commit remove as opções sem mudar a base.
