# Fase 17C — comparação experimental com IA local

O ciclo de IA reutiliza MIMIR_OLLAMA_URL e MIMIR_OLLAMA_MODEL. Confirmar que
o destino configurado é privado. Sem ambos, o ciclo fica desligado. Após a
síntese habitual faz no máximo um pedido adicional ao Ollama por iteração,
com timeout de socket de 120 s. A espera de 30 minutos começa depois.
O coletor principal continua separado. Se a fila ainda não existir no arranque,
aguardar a iteração seguinte.

O modelo recebe títulos numerados (dados não fiáveis), sem os campos URL ou
domínio. Prioridade aos dossiers com candidatos, seguindo a ordem da fila.
Resultados são reutilizados em memória para entradas iguais até saírem da
fila ou o processo reiniciar. Falhas voltam ao fim da lista. Uma fila com mais
de duas horas é recusada. Se mudar durante a inferência o resultado é descartado.

## Leitura privada

Consultar mimir-dossier-ai.json junto à cache. Conferir as_of com a fila 17B
e o resumo queue_sha256 do JSON canónico (intelligence._sha256). Um ficheiro
antigo pode persistir em caso de falha. Há cobertura parcial, até 20 análises.
Consultar analysed_at e cruzar seed e revision com references da fila.

- claim é um excerto da manchete inicial ou vazio. Comparar sempre com headline
  para detetar contexto ou negações omitidas. A validação textual não garante
  equivalência de significado.
- supports, contradicts e unclear são hipóteses sobre títulos. Possíveis cópias
  e sinais de origem comum impedem classificar como apoio. Nenhuma comparação
  estabelece independência ou verdade. Confirmar no documento original.
- gaps inclui sempre documento primário e fonte independente por verificar.
  As restantes lacunas são sugestões do modelo.

Sem escrita na fila, SQLite, reputação, alertas, índice ou UI. Não publicar o JSON.
Após deploy verificar configuração sem divulgar valores, logs dossier_ai,
permissões 0600, correspondência temporal, citações, lacunas, duração do ciclo
e saúde. Distinguir modelo inativo, falta de candidatos e erros de formato.
Registar apenas métricas. Reverter o PR interrompe a integração e preserva
o último ficheiro.
