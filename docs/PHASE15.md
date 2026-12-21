# Fase 15 — grafo de evidências

Consulta local em JSON, sem escrita, rede, interface HTTP ou efeito na
pontuação. Ajustar o caminho e as datas ao arquivo privado. Para incluir
janelas financeiras, acrescentar a opção indicada no segundo exemplo.

```sh
python -m osint_mundo.knowledge_graph data/mimir-evidence.sqlite3 \
  --start 2026-12-21T00:00:00Z --as-of 2026-12-21T12:00:00Z
python -m osint_mundo.knowledge_graph data/mimir-evidence.sqlite3 \
  --start 2026-12-21T00:00:00Z --as-of 2026-12-21T12:00:00Z \
  --market ID_DA_REVISAO '^IXIC' '^GSPC'
```

Usar como ID o campo revision de uma ligação do primeiro resultado.
Os limites de 12B e um máximo de 2 000 revisões aplicam-se à consulta.
Em excesso reduzir o intervalo. Não divulgar o JSON, que contém URLs e títulos.

## Leitura

nodes associa identificadores tipados a objetos. edges inclui origem,
destino, relação e revisão de evidência. Para cada ligação seguir
revision até ao nó revision:ID, depois has_revision até ao artigo e hosts
até ao domínio. Respeitar o ID da revisão ao percorrer entidades partilhadas.
A disponibilidade de uma revisão na janela pode ser posterior à primeira
disponibilidade no arquivo usada em 14A. A comparação financeira usa uma
segunda consulta de leitura com o mesmo corte. Usar cópia consistente para
repetir uma análise.

- candidate agrupa redação normalizada da fase 13A. É uma pista de evento.
  A mesma frase pode reaparecer em ocasiões diferentes. Paráfrases podem
  ficar separadas. A data do acontecimento permanece desconhecida.
- mentions regista texto encontrado com um vocabulário PT/EN limitado e
  versionado no código. Siglas e nomes admitem falsos positivos. agency_hint
  e possible_disagreement reutilizam os indícios da fase 13.
- portugal_hypotheses agrega caminhos por redação e termo, com referências
  deduplicadas por revisão. São perguntas de investigação definidas em
  ROUTES. A ligação possible_exposure é hipotética mesmo quando Portugal
  surge explicitamente na manchete. Uma empresa ou recurso mencionado
  não prova exposição, direção, magnitude ou aumento de risco.
- Ficam suspensas hipóteses para revisões com divergência detetada,
  palavras de negação ou incerteza reconhecidas, publicação futura,
  várias versões do URL na janela ou sem lote classificado present.
  A qualidade do lote não garante atualidade individual. As regras
  lexicais podem omitir negações ou rejeitar casos válidos, por exemplo
  a preposição portuguesa "no" também é uma negação inglesa.
- temporal_comparison associa apenas a revisão escolhida às janelas 14A.
  Verificar status e instantes reais. A escolha de instrumentos é do
  utilizador. Não há atribuição causal, inferência de independência,
  previsão ou recomendação financeira.

## Aceitação

Numa cópia privada contar revisões, candidatos, discrepâncias e caminhos.
Verificar uma cadeia até ao URL, comparar um corte anterior e auditar
um exemplo de hipótese, se existir. Conferir os estados das quatro janelas
com 14A. Devolver apenas contagens, desvios e casos sem dados. Reverter
o commit remove a ferramenta sem migração.
