# Fase 32 — oportunidades sombra, qualidade IA, relógio de precisão

Três frentes num PR, sem merge automático, sem novos alertas/contas/tokens.

## 1. Oportunidades de investimento (modo sombra)
`osint_mundo/opportunities.py`: 5 templates pré-registados por classe/proxy
(energia, cibersegurança, defensivo, drawdown, Europa), prazos 5/20/60 dias,
ledger append-only diário com emitidas/bloqueadas, hash do snapshot de
features, catalisador com valor/threshold, invalidação, custos de cenário
35 bps e probabilidade 0,5 declarada **não calibrada**. Ausência de sinal
bloqueia (`missing_*`), nunca zero. Resolução só com retornos de proxy
posteriores ao sinal, excesso líquido de custos, abstinência até 30 janelas
e 5/5 (disciplina fase 28). Sem execução, sem corretora, sem perfil pessoal,
sem recomendação personalizada, sem alertas. UI: linha em Previsões.

## 2. Qualidade IA local mensurável
`ai_quality.budget_verdict`: veredicto abstain/descriptive a partir de ciclos
registados e revisões comparadas (síntese + dossiers), com denominadores e
restante até amostra. Política de custo explícita: zero chamadas Ollama
extra, concorrência 1, contexto 4096, keep_alive 5 min, orçamento nunca
sobe sozinho — sem sacrificar performance do PRAGMA.

## 3. Precisão: relógio por coorte
`forecast_eval` v8: cada coorte expõe `precision_clock` com janelas em falta,
horizonte, dias mínimos até descritivo e necessidade de diversidade de
resultados. Não promete precisão nem data; `validated=false` mantém-se.
Check-in de 2027-01-29 inalterado.
