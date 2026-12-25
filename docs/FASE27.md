# Fase 27 — RSS oficiais: empty honesto, não invalid_response

Medição em 2026-12-25 ~20:07Z, com o fetcher de produção:

| Feed | HTTP/parse | Item mais recente | Itens <24h |
|---|---|---|---:|
| ECB `rss/press.html` | RSS 2.0 válido, 15 itens | 2026-12-24 08:00+01 | 0 |
| Fed `press_monetary.xml` | RSS 2.0 válido (BOM), 15 itens | 2026-12-09 | 0 |
| WHO `news-english.xml` | RSS 2.0 válido (BOM), 83 itens, 772 KB | 2026-10-10 | 0 |
| Comissão Europeia | RSS 2.0 válido, 10 itens | 2026-12-25 | 1 |

## Causa

Os três feeds oficiais **não** estavam inválidos: publicam menos
frequentemente do que a janela de manchetes de 24h (WHO legacy está
parado desde outubro; não foi encontrado endpoint RSS global atual da
WHO). `run_source` transformava qualquer lista vazia em
`ValueError("no observations")`, classificado `invalid_response`, e o
parser de arquivo só aceitava RSS 2.0 — RDF/Atom válidos falhariam lá.

## Correção

- Parser único `feed_items` (RSS 2.0, RDF/RSS 1.0 com `dc:date`, Atom
  com `rel=alternate`, BOM), usado por manchetes e arquivo; DOCTYPE/
  ENTITY rejeitados. A janela de 24h filtra **depois** de varrer todos
  os itens — um item fresco após 20 antigos já não se perde.
- Feed válido sem item fresco regista `last_result="empty"`,
  `count=0`, sem erro e **sem avançar `last_ok`**: `empty` nunca finge
  observação fresca nem conta como cobertura. Malformado continua
  `invalid_response`. `public_status` expõe `status="empty"`.
- Fed passa de `press_monetary.xml` para `press_all.xml` (oficial,
  mais frequente: último item 21 dez vs 9 dez na medição).

## Limites declarados

- WHO continua sem cobertura fresca até o feed voltar a publicar ou
  existir endpoint atual; fica `empty`, visível, não inventado.
- ECB/Fed só entram nas manchetes/arquivo quando publicarem <24h.
- Sem backfill: itens antigos não são re-etiquetados como recentes.
