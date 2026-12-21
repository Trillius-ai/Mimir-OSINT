# Fase 20A — Evidência e mercados

Abrir Manchetes e expandir Evidência e mercados. A secção PT/EN mostra
o último lote completo, independentemente dos filtros locais das manchetes.
Conferir a hora UTC. Após duas horas aparece um aviso de desatualização.
Uma falha na geração conserva o último resumo disponível.

O campo impact_summary da API geral contém apenas contagens agregadas,
hora e duração da janela. Sem títulos, identificadores, URLs, excertos de
IA ou leitura dos ficheiros privados por pedido. Cada barra mostra o
número de dossiers com comparação geral observada, pendente e sem dados.
Não inclui comparações adicionais. Um dossier pode apontar para vários
setores e só conta uma vez por setor. As hipóteses não demonstram impacto.

A rubrica por avaliar refere-se à revisão da alegação na 18B, que não
importa avaliações humanas. A maturidade estatística da 19C continua na
consulta privada. Sem novas chamadas externas nem alterações ao risco.

Após deploy, verificar /health e /api, comparar o corte, contagens e
setores com o lote 18B. Confirmar que cada prazo soma o total de dossiers.
Testar PT/EN e ecrã estreito. Reportar apenas métricas. Reverter o PR
remove a integração. O resumo agregado anterior pode persistir na cache.
