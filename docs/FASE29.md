# Fase 29 — Features point-in-time, shadow pré-registado e log loss

## Porquê

Medição de 2026-12-27 (antes desta fase): tensão v5 em 40 (Moderado,
provisória, cobertura 96,2%), timeline GDELT stale há 7,55 dias com peso
0,25 e breaker aberto, RSS com 6 domínios com conteúdo em 60 manchetes
(cap 10/domínio) e 0 confirmações independentes, risco local de Lisboa
16/100 com denominador 100. O arquivo de previsões tinha 72 registos
(32 abertos, 25 resolvidos, 15 indeterminados; 46 elegíveis e 26
legacy), 18 coortes todas em `abstain`, amostra efectiva resolvida não
sobreposta de 11 no total e no máximo 2 por coorte, `validated=false`.
O Brier legacy misto (0,2635 vs baseline 0,2814) mistura perguntas e
versões: não é um veredicto de precisão.

Com amostras desta dimensão, o maior ganho mensurável não é uma fórmula
nova nem uma fonte nova: é registar, no momento da emissão, exactamente
com que valores cada probabilidade foi calculada e pré-registar uma
hipótese alternativa simples, para ela poder ser julgada mais tarde sem
reconstrução retrospectiva nem leakage. Esta fase não muda
probabilidades, baselines, versão do modelo, fórmula do índice, alertas
nem fontes de rede. Não há chaves, contas, tokens ou custos novos.

## O que muda

### Features exactas por emissão (`forecast.py`)

Cada previsão emitida ganha `features` com os valores exactos usados
nesse instante, por tópico: índice e taxa base com fonte e denominador
(`base_rate_source`, `daily_n`, `daily_above_threshold_n`), taxa sísmica
com fonte e janela do backfill quando existe (`rate_source`,
`backfill_days`, `backfill_m6_total`, `backfill_from`/`backfill_to`),
`composite_hot`, escalada de guerra, drawdown, quota de manchetes e
eventos do país, sempre com os limiares da pergunta.

Ausência nunca é registada como zero inventado. Quando a fórmula
histórica usa um substituto — `composite.hot` ausente entra como 0,
escalada ausente entra como 1, drawdown/quota ausentes entram como 0 —
a feature crua fica `None` e o substituto vai num campo `*_used`
separado. As probabilidades emitidas são exactamente as de antes
(teste golden em `tests/test_fase29.py`); só o registo ficou honesto.

`features`, `shadow_probs` e `shadow_version` fazem parte da emissão
imutável no arquivo (`storage.py`): uma reemissão com valores
diferentes é conflito rejeitado, e um outcome terminal já arquivado é
preservado. `validate.py` rejeita shadow fora de 0..1, `ensemble_mean`
incoerente com prob/baseline, features não finitas e tipos errados;
legacy sem estes campos continua válido.

### Shadow pré-registado

Cada emissão ganha `shadow_version=1` e
`shadow_probs={"ensemble_mean": round((prob+baseline)/2, 4)}`.

Hipótese: as probabilidades actuais são heurísticas com coeficientes
fixos (6 das 8 baselines são constantes); encolher a meio caminho para
a baseline (shrinkage) pode reduzir o erro quadrático se as heurísticas
forem demasiado extremas. É uma hipótese registada antes dos
resultados, não uma melhoria demonstrada: o shadow não substitui
`prob`, não alimenta o índice nem alertas, e `validated` continua
`false` em todos os blocos.

Nota de desenho: `ensemble_mean` não é um ensemble de modelos
independentes — é a média de duas quantidades já registadas e
correlacionadas. Não traz informação nova; testa apenas se menos
extremo seria melhor nestas perguntas. No sismo, `prob == baseline`,
logo o shadow é idêntico ao modelo por construção.

### Avaliação (`forecast_eval.py`, `evaluation_version` 5)

- **Log loss cru** (`log_loss`/`baseline_log_loss`) ao lado do Brier,
  sempre com denominador (`log_loss_n`) e clip declarado
  `log_loss_epsilon=1e-6`. Sem clip, uma probabilidade 0/1 errada daria
  infinito; o epsilon faz parte da definição da métrica. Valores crus
  são visíveis com denominador; claims continuam a exigir os limiares
  da fase 28.
- **Bloco `shadow`** por coorte, calculado nas mesmas janelas não
  sobrepostas seleccionadas cronologicamente sem olhar para outcomes:
  `n`, `distinct_n` (janelas em que shadow ≠ modelo), Brier e log loss
  crus do shadow e do modelo no mesmo subconjunto, delta emparelhado
  shadow−modelo e intervalo ilustrativo do delta apenas quando o
  subconjunto shadow passa sozinho os limiares da fase 28 (≥30 janelas
  não sobrepostas resolvidas e ≥5 de cada resultado; ≥100/≥10 para
  `reviewable`), com `verdict`/`abstain_reasons`/
  `remaining_to_descriptive` próprios. Não há skill shadow, por isso o
  gate de baseline com erro zero não se aplica ao delta.
- Legacy sem shadow contribui `n=0` e métricas `None`, nunca zero,
  com razão `no_shadow`. Shadow presente mas inválido conta em
  `invalid_n` e fica fora das métricas.
- `distinct_n=0` (ex.: sismo) devolve `brier_delta=None` com razão
  `identical` e veredicto `abstain`: idêntico não é um delta de zero
  medido, é ausência de comparação.
- **`due`/`resolution_rate`**: `due = resolved + indeterminate +
  overdue`, `resolution_rate = resolved / due` (`None` se `due=0`).
  Apenas reportado, nunca um gate: mede quantas janelas vencidas
  produziram um desfecho utilizável, não precisão.

A UI mostra por coorte `shadow n=<n>/<resolvidas não sobrepostas>`
com `distinct_n`, «shadow abstém-se» enquanto o subconjunto shadow não
for descritivo, e `ΔBrier shadow−modelo` (com intervalo ilustrativo)
só quando o veredicto do shadow é `descriptive`/`reviewable`. Ausência
de bloco shadow mostra `n=—`, nunca zero.

## Quanto tempo até haver leitura descritiva

Janelas de 7 dias não sobrepostas acumulam no máximo uma por semana e
por coorte: 30 janelas são cerca de **210 dias** desde a primeira
emissão shadow dessa coorte, mais a resolução da última; `reviewable`
(100) são cerca de 700 dias. `pais1` (1 dia) pode chegar a descritivo
em cerca de 30 dias, mas o alvo muda com o país e cada alvo é uma
coorte separada. Mudanças de modelo, fórmula, pergunta ou alvo começam
coortes novas; janelas indeterminadas/vencidas ocupam o seu intervalo e
atrasam a acumulação. Até lá, a resposta honesta continua a ser
`abstain` com a falta exacta.

## O que isto não prova

- Não prova que o shadow é melhor, nem que o modelo é preciso: sem
  subconjunto descritivo, delta cru é só aritmética com denominador.
- Intervalos do delta e de Wilson são ilustrativos: janelas adjacentes
  podem ser serialmente dependentes; independência não está
  demonstrada e walk-forward sem leakage continua a ser a disciplina
  (emissão antes do evento, selecção sem olhar para outcomes).
- Features registadas não melhoram probabilidades por si; servem para
  auditoria point-in-time e para um futuro modelo poder ser treinado e
  avaliado sem reconstruir o passado com dados de hoje.
- Baselines constantes continuam constantes; climatologia/persistência
  melhores são trabalho futuro que precisa do mesmo registo prospetivo
  para ser julgado, não de backtest sobre o arquivo legacy.
- Nenhum limiar valida automaticamente: `validated=false` sempre. A
  decisão de precisão continua humana e calendarizada.

## Fontes futuras (fora desta fase)

Sem rede nova nesta fase. Correcção (auditoria 2026-12-27, fase 30):
IODA e CISA KEV **já eram usados** no componente ciber do índice
(`cyber.py`/`extra.py`: KEV novos 7/30d vs mediana, IODA com outlier
log limitado) e no backfill — não são fontes novas nem devem ser
duplicadas; a fase 30 só os expõe como features de contexto já
recolhidas, sem uso em probabilidade. UCDP: a API exige token (não
registar conta) e os downloads mensais são preliminares/com lag, por
isso não servem para tempo real nem foram usados. Fora por exigirem
registo/token/chave ou custo: ACLED, ReliefWeb, Cloudflare Radar, AIS,
NASA FIRMS e Metaculus. Nenhuma conta foi registada nem token pedido
para esta fase.
