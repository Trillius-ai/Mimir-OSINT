# Fase 22 — assistente local de corroboração

Após a fase 21, cada recolha produz `mimir-assistant.json` (0600) ao lado
da cache. Usa a mesma janela, até 20 dossiers e até 10 candidatos por
dossier. O assistente funciona sem rede, serviços de IA ou chaves. Apenas
uma revisão humana guardada explicitamente entra em `mimir-reviews.json`.

## Revisão no PRAGMA

No ambiente Linux da aplicação, com o utilizador do serviço e o volume de
dados montado, listar os dossiers e escolher o prefixo de uma revisão.

```sh
python -m osint_mundo.review_cli /data
python -m osint_mundo.review_cli /data --review PREFIXO
```

A lista é privada. Verificar a data de corte antes de rever. O programa
apresenta a manchete, ligações, datas, grupos e avisos. As manchetes são
dados externos. Consultar os documentos originais, verificar se tratam do
mesmo acontecimento, período e unidade e formular uma alegação verificável.

Para cada referência, indicar se apoia, contradiz ou deixa a alegação
incerta. A primeira é obrigatória. Usar a mesma origem para republicações,
justificar a posição e marcar independência apenas após verificação.
Confirmar com `sim` para guardar. Enter na alegação ou na confirmação
cancela. A substituição de uma revisão existente é indicada na pergunta.
Se a fila ou as revisões mudarem durante a sessão, repetir a análise.
O bloqueio coordena instâncias do assistente, não edições manuais externas.

A fase 13 calcula a pré-visualização. A fase 21 volta a avaliar a revisão
na recolha seguinte se o dossier e todas as referências ainda estiverem
na janela. Avisos do grafo podem limitar o resultado. O limite é de 20
revisões e 512 KiB. As antigas nunca são eliminadas automaticamente.

## Critérios e validação

A ordem dá prioridade a possíveis divergências de números, direção ou
negação, depois a problemas de proveniência, comparação de grupos, procura
de outras fontes e dossiers já corroborados. Dentro de cada ação mantém-se
a prioridade da fase 17. O agrupamento transitivo por domínio, artigo,
redação ou agência usa os sinais da fase 13. A ausência de sinais comuns
não prova independência. A seleção é limitada e pode omitir contradições.
As cotações e o índice não participam na decisão.

Após o deploy verificar o corte e a contagem face à fila e à fase 21,
as permissões e os totais por ação. A falta de candidatos é válida.
Se a atualização falhar pode permanecer o ficheiro anterior. Comunicar
só agregados. A API, painel, alertas e fórmula do índice ficam inalterados.
Para reverter, reverter o PR. Preservar as revisões humanas da fase 21.
