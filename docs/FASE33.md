# Fase 33 — detalhe do alerta da notificação

Problema: tocar numa notificação ntfy do Mimir abria apenas a homepage.
O Android dispensava a notificação e o texto do alerta desaparecia da
vista, mesmo continuando no histórico da app ntfy.

## Contrato do clique

O emissor local pode apontar o `click` do ntfy para um fragmento:

```text
https://mimir.tdg.lan/#alerta?title=<urlencoded>&message=<urlencoded>&ts=<ISO-8601 urlencoded>
```

- O fragmento não é enviado ao servidor Mimir.
- Limites no browser: URL/hash até 8192 caracteres, título até 160,
  mensagem até 2000, timestamp até 64.
- Caracteres de controlo são removidos, exceto quebras de linha/tab.
- Timestamp inválido é mostrado como hora não indicada/inválida, nunca
  inventado.
- Título e mensagem são inseridos exclusivamente com `textContent` e
  nós DOM criados por código; não há `innerHTML` com texto do alerta.

## Caixa e histórico

Ao abrir o link, o Mimir mostra imediatamente uma caixa âmbar com título,
hora e mensagem completa. O alerta fica guardado em
`localStorage` (`mimir-alert-history`), no máximo 20, sem duplicar o
mesmo título+mensagem+timestamp. Fechar o detalhe não apaga o histórico:
o cabeçalho passa a mostrar `[ ALERTAS n ]` para reabrir o mais recente e
consultar os anteriores. Limpar histórico mantém apenas o alerta aberto.

O histórico é local ao browser/PWA onde o clique foi aberto. Não cria
contas, não sincroniza entre aparelhos e não altera fontes, índice,
limiares, dedupe nem regras de alerta. Nenhum alerta novo é criado por
esta fase.

## Sequência de ativação

1. Merge desta fase pelo Luis e deploy CD do Mimir.
2. Confirmar no runtime servido que `#alerta?...` mostra a caixa.
3. Só depois atualizar o script local de alertas no STIGMA para gerar o
   clique codificado e enviar uma notificação de teste.
4. Tocar na notificação no telemóvel e confirmar detalhe + histórico.

Até ao passo 3, as notificações existentes continuam a abrir a homepage;
o histórico antigo da app ntfy não é importado.
