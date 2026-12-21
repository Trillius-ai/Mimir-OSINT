# Fase 20D — validação automática pós-deploy

O resumo de maturidade histórica valida-se a si próprio, só com agregados.
Na primeira atualização após o arranque do processo — ou seja, após cada
deploy — o resumo é recalculado ao mesmo corte e tem de ser idêntico
(determinismo). Nas atualizações seguintes correm as verificações de
invariantes: corte válido, janela permitida, níveis a somar os grupos,
contagens de cobertura ordenadas (dias frescos e de cotações dentro dos dias
de recolha, pares dentro dos eventos observados, melhor grupo dentro dos
pares), motivos de insuficiência nunca acima do número de grupos e ausência
de chaves privadas (títulos, URLs, revisões, pares, preços).

O resultado viaja em `maturity_summary.validation` na API geral apenas como
`status`, número de verificações e códigos de falha, e o painel mostra uma
linha PT/EN com o estado. Se a validação falhar, o resumo anterior continua
publicado e o log regista só os códigos — dados inconsistentes nunca
substituem dados bons. Sem títulos, URLs, IDs privados nem preços em
relatórios ou logs.

Sem alterações ao índice, alertas, risco, recolha ou exposição. Após
deploy, verificar saúde, a linha de validação no painel e o log
`maturity_summary ... validation=passed`. Reverter o PR remove a validação
e volta a publicar sem ela.
