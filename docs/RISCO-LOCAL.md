# Índice de risco local (Portugal)

Pesos renormalizados, soma 100. Emergência 70 + socioeconómico 20 + exposição externa 10.
Componente socioeconómico ausente ou desatualizado sai do denominador
(renormalização); ausência nunca conta como zero.

| Componente | Peso | Fonte | Fórmula |
|---|---:|---|---|
| Sismos | 15 | USGS/EMSC recolhidos | M≥5,5 a <800 km = 15; outro M4,5+ = 6 |
| IPMA | 20 | IPMA, área mais próxima | vermelho 20, laranja 12,5, amarelo 5 (sem agitação marítima) |
| Mar | 20 | IPMA + Open-Meteo | maior de aviso de agitação e ondulação `(m-2)*4`, teto 20 |
| GDACS | 5 | GDACS ≤750 km | alerta laranja/vermelho = 5 |
| Ambiente | 10 | Open-Meteo AQI, OMIE, FAO, NOAA Kp | soma anterior ×0,5, teto 10 |
| Custo de vida | 5 | Eurostat `prc_hicp_minr` IHPC homólogo mensal | 2% = 0, 10% = 5, linear; período >6 meses exclui |
| Habitação | 5 | Eurostat `prc_hpi_q` preços homólogos trimestrais | 3% = 0, 20% = 5, linear; período >15 meses exclui |
| Desemprego | 5 | Eurostat `une_rt_m` mensal ajustado | 4% = 0, 15% = 5, linear; período >6 meses exclui |
| Imigração | 5 | Eurostat `migr_imm1ctz` fluxo anual + `demo_pjan` população | 70% nível fluxo/população (0,5% = 0, 4% = 5) + 30% variação homóloga do fluxo (≤0% = 0, ≥50% = 5); ano anterior a atual-3 exclui |

| Exposição externa | 10 | Componentes da tensão global + War Map Europa | conflitos globais 3 (`war/28`) + conflitos Europa 24 h 2 (caixa 35–72°N, 25°O–45°E, saturação log) + mercados 2 (`mercados/15`) + bens essenciais/energia 2 (`essenciais/8`) + ciber 1 (`ciber/10`) |

Exposição externa é a correlação global/Europa→Portugal: reutiliza
componentes já medidos com tetos pequenos, nunca soma o índice global
inteiro, para limitar dupla contagem com Ambiente/GDACS locais. Sem
componentes de tensão, sai do denominador.

Imigração mede pressão de fluxo sobre serviços/habitação, não pessoas
nem chegadas em tempo real: é estatística anual oficial desfasada.
Fora de Portugal os componentes socioeconómicos portugueses não se
aplicam e o índice renormaliza sobre os restantes.

## Auditoria de outros candidatos (2026-12-25)

Incluídos: custo de vida (IHPC), habitação, desemprego, imigração —
fontes Eurostat oficiais, mensuráveis, sem duplicar componentes.

Rejeitados por agora:

- **Energia**: já entra no Ambiente via preço OMIE; duplicaria.
- **Seca/incêndios**: avisos IPMA e GDACS/EONET já cobrem o sinal
  agudo; índice de seca oficial atempado não está recolhido.
- **Crime**: estatísticas anuais com grande desfasamento; sem série
  oficial mensal comparável recolhida.
- **Saúde**: despesa/mortalidade são contexto lento, não risco local
  atempado; sem série oficial mensal adequada.
- **Ciber**: já entra no índice global de tensão; sem série oficial
  portuguesa atempada por localidade.
- **Dívida/juros**: Eurostat anual/trimestral lento e sobreposto a
  custo de vida/habitação; rever se houver sinal de stress.
- **Transportes**: sem série oficial nacional atempada de disrupção;
  greves/avisos seriam manchetes, não medição.
## Histórico

A UI calcula o índice no browser para a cidade escolhida. Para haver
série histórica comparável (como o sparkline global), o servidor calcula
a mesma fórmula para a referência **Lisboa** em cada recolha
(`osint_mundo/local_risk.py`, fórmula local v1) e guarda
`local: {index, denom, v, ref, parts}` na entrada de histórico.
`/api` e `/api/history` expõem-no; o painel desenha o sparkline com
lacuna onde `index` é `null` (sem dados nunca é zero). Valores de
versões diferentes da fórmula local não são misturados no gráfico.

Nota CI: job Tradutor falhou em 10s na corrida push e passou no mesmo commit na corrida PR (flaky de infra); rerun disparado.
