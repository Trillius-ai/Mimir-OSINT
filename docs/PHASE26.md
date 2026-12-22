# Fase 26 — pedidos GDELT DOC e diversidade da síntese

## Recolha

A lista de artigos passa de 60 para 30 resultados e de duas para seis
horas entre tentativas. O RSS mantém o intervalo de duas horas. Em 24 h
sem falhas e com os ciclos alinhados são quatro pedidos de manchetes e
uma série diária. As tentativas após erros da série dependem da pausa
progressiva. O limite de artigos não se aplica à série temporal
([documentação DOC](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/)).

O coletor reserva a hora anterior à atualização da série e aguarda pelo
menos uma hora após uma tentativa DOC para pedir artigos. Quando ambos
estão pendentes, a série tem prioridade após um 429. Se o formato da
série for inválido, o coletor alterna com artigos elegíveis. Permanece
um pedido DOC por ciclo, com a pausa partilhada persistida na cache e
respeito por Retry-After mesmo quando excede o teto da pausa local.

A última série válida mantém a data de recolha original. O RSS não
preenche lacunas da série. Continua a haver aviso quando os dados estão
velhos. Não há garantia de disponibilidade do fornecedor. O mapa de
eventos, que usa ficheiros de outro serviço, não muda.

## Síntese principal

Depois de arquivar com sucesso o lote RSS suplementar, o coletor reutiliza
até 30 referências públicas dos seis canais. Só são elegíveis notícias
publicadas nas últimas 24 horas e observadas nas últimas 12 horas.
A seleção exclui títulos normalizados e URLs repetidos entre os dois
fluxos. Uma ronda dá lugar a uma história por domínio, repetindo até
encher 15 referências ou esgotar as histórias. Ligações da mesma
história só preenchem lugares restantes. BBC .com e .co.uk contam
como um domínio. Vários domínios podem republicar a mesma origem.

O lote bruto fica fora da API. Apenas as referências selecionadas aparecem
no campo habitual da síntese. Não se leem revisões ou dossiers privados.
As notícias suplementares não entram nos sinais, alertas ou índice.
Alterar a disponibilidade das manchetes GDELT pode mudar os dados de
entrada do cálculo de recurso quando não existe série. A fórmula é a mesma.

Uma mudança das referências invalida a síntese anterior. O ciclo normal
de IA gera a próxima, sem pedidos adicionais imediatos. Até lá pode
aparecer a versão determinística. A auditoria da fase 24 apresenta
domains e largest_domain_share para a síntese experimental em disco.

## Validação no PRAGMA

Verificar após o deploy e novamente após 24 horas, só com agregados.

- Comparar tentativas, último sucesso e erros de headlines e timeline em
  gdelt_doc.endpoints. Distinguir rate_limited de invalid_response.
- Conferir o instante previsto para nova tentativa e a idade real da série.
  Não apagar a cache nem forçar chamadas para testar.
- Verificar os canais RSS, incluindo o Jornal de Negócios, as contagens
  de domínios e a maior fração por domínio. Comparar com 14 em 15.
- Confirmar saúde, latência, cobertura, custo de inferência e referências
  após o ciclo normal. A cache em disco pode estar atrasada face à API.

Para reverter, reverter o PR. Antes de regressar a uma versão que não
filtre synthesis_rss na API, retirar essa chave da cache com o serviço
parado, preservando a pausa do GDELT e os restantes dados.
