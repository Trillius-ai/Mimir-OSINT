# Fase 18C — instrumentos associados à manchete

O ficheiro privado mimir-impact-briefs.json mantém reports e coverage
da fase 18B. O campo adicional asset_context liga cada revisão a até
duas comparações. A cobertura geral continua a contar quatro janelas
por dossier. Não somar as janelas adicionais como eventos independentes.

A seleção usa apenas o título arquivado, antes de consultar as cotações
específicas. matched mostra o termo, rule a regra e proxy assinala uma
aproximação. Cada instrumento aparece uma vez. Menções diretas têm
prioridade, seguidas de aproximações, por ordem de ocorrência no título.
omitted conta instrumentos adicionais. Sem correspondências, comparisons
fica vazio. O vocabulário PT/EN é limitado e admite falsos positivos.

- WTI, petróleo e Brent remetem para CL=F. O WTI é uma aproximação
  para referências genéricas ou a Brent.
- Gás natural, ouro e trigo usam NG=F, GC=F e ZW=F como aproximações.
  Futuros podem divergir de preços locais ou à vista e mudar de contrato.
- EUR/USD e BCE usam EURUSD=X. A referência ao BCE é indireta.
- Bitcoin usa BTC-USD. Os índices incluem ^IXIC, ^GSPC, ^DJI e ^VIX.
  Nasdaq sem Composite é uma aproximação.

Usa-se a referência geral configurada na 18B. Quando coincide com o ativo
selecionado, usa-se o outro instrumento do par. A diferença em pontos
percentuais é descritiva. Não estima causalidade, risco nem retorno anormal.
Preservam-se as regras de alinhamento, moeda, corte e indisponibilidade
da 14A. Sem novos pedidos de rede, Ollama ou alterações aos alertas.

Após deploy, conferir IDs e ordem com reports, verificar termos e proxies,
comparar uma amostra com market_events usando o mesmo par e corte e
confirmar continuidade da 18B e permissões 0600. Reportar apenas métricas
agregadas e indicar categorias sem amostra. Reverter o PR remove o campo
adicional na próxima atualização.
