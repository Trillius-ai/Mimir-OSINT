# Runner self-hosted no PRAGMA (deploy imediato)

Estado preparado no PRAGMA (2026-12-20): runner oficial v2.339.1 em
`~/actions-runner-mimir` (checksum verificado), serviço systemd de
utilizador `github-runner-mimir.service` criado mas desativado até ao
registo, script `~/actions-runner-mimir/registar-runner.sh` pronto.
O timer pull de 10 em 10 min continua ativo como rede de segurança;
ambos chamam o mesmo `~/osint-mundo-deploy/mimir-deploy.sh`, com o
mesmo lock e estado, por isso não há deploy duplicado. O gate desse
script exclui os runs do workflow Deploy (senão o próprio deploy em
curso bloquearia o deploy).

Faltam dois passos do Luis (a app do Muse não tem permissão para
ficheiros em `.github/workflows/` nem para gerar o token de registo):

1. Registar o runner: GitHub > Trillius-ai/Mimir-OSINT > Settings >
   Actions > Runners > New self-hosted runner > Linux x64; copiar o
   token (válido ~1 h) e, no PRAGMA, correr
   `~/actions-runner-mimir/registar-runner.sh` e colar o token quando
   pedido. Nunca enviar o token por chat.
2. Criar `.github/workflows/deploy.yml` na web do GitHub com o
   conteúdo guardado em `~/actions-runner-mimir/deploy.yml` no PRAGMA
   (workflow_run de CI + Segurança em main, job só para push em main
   com success, runs-on pragma-mimir, sem checkout nem código de PRs).

Segurança: repositório público + runner self-hosted — o workflow de
deploy nunca deve ganhar triggers pull_request nem fazer checkout;
corre sempre a partir da definição em main e só executa o script
local já instalado.
