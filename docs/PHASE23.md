# Fase 23 — comparação de manchetes com Ollama na revisão privada

A fila automática procura até duas pistas adicionais no arquivo da própria
janela quando não há candidatos sem sinais comuns com a manchete inicial.
Exige pelo menos dois termos comuns de cinco ou mais caracteres que apareçam
em até 5% do arquivo (mínimo de três ocorrências como limite de frequência).
Só considera recolhas frescas e exclui datas de publicação conhecidas fora
da janela. Exclui coincidências de domínio, artigo, redação ou agência com
as referências já selecionadas. O teto mantém-se em dez candidatos.
Estas pistas podem aumentar o agregado de dossiers com candidatos.
Termos comuns podem juntar eventos diferentes. A ausência de sinais de
cópia não prova independência. Não se consultam sites adicionais.

## Utilização no PRAGMA

Reutiliza a configuração privada da [fase 17C](PHASE17C.md). Sem
MIMIR_OLLAMA_URL e MIMIR_OLLAMA_MODEL em conjunto não há inferência.
Manter o destino local e privado. O ciclo de IA trata no máximo um
dossier adicional por iteração. Entre dossiers novos, dá prioridade a
divergências e depois a possíveis origens distintas. As análises em
memória expiram após duas horas. A cobertura pode ser parcial.

No terminal privado do serviço, listar e abrir um dossier da [fase 22](PHASE22.md).

```sh
python -m osint_mundo.review_cli /data
python -m osint_mundo.review_cli /data --review PREFIXO
```

A marca [IA] identifica sugestões disponíveis. A ferramenta cruza o
resumo SHA-256 da fila com o assistente e a análise experimental, verifica
o corte, a idade, a manchete integral e a ordem das referências. Filas
novas podem ficar temporariamente sem sugestões até ao próximo ciclo de IA.
Sem resultados válidos continua a revisão manual. Os ficheiros devem
permanecer privados. O resumo identifica a fila, não autentica o autor.

Cada hipótese refere-se às fontes numeradas no terminal. Uma possível
contradição tem de ser conferida no texto original, para o mesmo evento e
período. O assistente trata como incertas as comparações com avisos e
descarta apoios de grupos comuns ou com divergências sinalizadas.
A seleção de posição, origem, independência e justificação é sempre humana.
A IA não escreve revisões, não valida factos nem altera risco ou alertas.

## Validação

Verificar saúde, permissões 0600, correspondência da fila e cobertura no
ciclo seguinte de IA. Distinguir Ollama inativo de fila sem candidatos ou
resposta rejeitada. Conferir manualmente as sugestões frente aos documentos
originais. Reportar apenas agregados. Reverter o PR e aguardar a renovação
da fila repõe o comportamento anterior sem apagar decisões humanas.
