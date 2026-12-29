# Fase 37 — direcção actor→alvo da cadeia de escalada

## Problema

A fase 36 ligava actor/alvo pela heurística "primeira menção = actor".
Em produção isso inverteu uma ameaça: manchete do tipo "Cuba threatened
by Trump…" ficou como cadeia Cuba→Estados Unidos, quando a ameaça é
Estados Unidos→Cuba. Direcção errada contamina score, candidato sombra e
resolução contra o par errado.

## Correcção

`actor_target(title, kind)` passa a usar sintaxe explícita EN/PT, restrita
ao tipo primário do evento:

- **Activa**: "Trump threatens/warns Cuba", "Cuba ameaça/avisa os EUA",
  "Trump ameaça acção militar contra Cuba".
- **Passiva**: "Cuba threatened/warned/attacked by Trump", "Cuba
  ameaçada/avisada/atacada por Trump", "diplomatas cubanos expulsos
  pelos EUA".
- **Nominal**: "Trump threat against Cuba", "threat by Trump against
  Cuba", "threat against Cuba from Trump", "ameaça dos EUA contra Cuba",
  "ataque de Trump a Cuba", "warning from Cuba to United States",
  "aviso de Cuba aos EUA", ultimato/ultimatum.
- **Atribuição**: "Trump calls Cuba a direct threat to US" é Cuba→EUA
  (fonte da ameaça), não de quem denuncia; "Cuba faces threat from
  Trump" é EUA→Cuba.
- **Movimento/asset**: "US warship near Cuba" vs "Cuban warship near
  United States", "navio de guerra dos EUA perto de Cuba", locativo
  inicial "Near Cuba, US warship sails", tankers/reconhecimento/
  exercícios com sujeito e destino explícitos.
- Líderes contam como o Estado (Trump/Rubio→EUA, Díaz-Canel→Cuba,
  Putin→Rússia, Zelensky→Ucrânia, Xi→China, Netanyahu→Israel,
  Kim Jong Un→Coreia do Norte, Maduro→Venezuela, etc.); "us" minúsculo
  é pronome inglês e não conta como Estados Unidos.

Sem relação direccional explícita — "Cuba condemns Trump threats",
"Trump warns against attack by Cuba", troca mútua de ameaças, negação
("Trump denies threatening Cuba") ou relações contraditórias no mesmo
título — o evento fica **unlinked** e conta no denominador. Unlinked é
preferível a direcção invertida.

Gates de contexto: "threat/warning of attack" e "US threatens
airstrikes on Cuba" são ameaça, não outcome strike; aviso de fenómeno
natural ("US warns Cuba of hurricane") e aviso informativo ("X warns Y
that…", sem consequência militar declarada) não são precursores.

## Migração do ledger v1

No primeiro ciclo com o parser v2 (`version=2`, `parser_version=2` na
API), os eventos guardados são reconstruídos reanalisando os títulos:
direcção/tipo recalculados, `ts`/fontes/relatos preservados. Evento que
já não liga explicitamente sai da cadeia (`dropped_unlinked`), nunca
fica com a direcção antiga. Estatísticas em `migration` na API
(`stored/corrected/retyped/dropped_unlinked/merged_duplicates/ledger`).

Candidatos sem duplicar: bloqueado com direcção corrigida é removido e o
candidato do par certo é criado no mesmo ciclo se a cadeia existir;
emitido não resolvido com direcção corrigida fica `superseded`/
indeterminado para auditoria e nunca resolve contra o par errado;
resolvido fica intacto. Republicação da mesma fonte não infla `reports`
(fusão por URL/título+ts usa o máximo; relatos distintos somam).

Sem novos alertas, thresholds, fontes ou mudança do índice. Continua
sombra, `calibrated=false`, `verdict=abstain`.

## Validação

`tests/test_phase37.py`: direcção activa/passiva/nominal EN e PT nos dois
sentidos (incl. "Trump threatens Cuba" e inversos), líderes, ambíguos
unlinked, strike/movimento, ameaça-de-ataque ≠ strike, e migração de um
estado v1 com ameaça invertida sem duplicar eventos/candidatos
(idempotente no segundo ciclo).
