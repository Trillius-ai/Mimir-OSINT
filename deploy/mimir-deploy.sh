#!/usr/bin/env bash
# Deploy automático do Mimir (modelo pull, sem self-hosted runner).
# Corre no Pi por timer systemd. Só faz deploy de um commit novo de main
# quando o CI desse commit terminou com sucesso em todos os workflows.
# Em caso de falha na validação, faz rollback para o contentor anterior.
set -uo pipefail

REPO="Trillius-ai/Mimir-OSINT"
BASE="${MIMIR_DEPLOY_BASE:-$HOME/osint-mundo-deploy}"
STAGING="$BASE/repo"
STATE="$BASE/deployed_commit"
LOG="$BASE/deploy.log"
DATA="${MIMIR_DATA:-$HOME/osint-mundo/data}"
CONTAINER="osint-mundo"
PORT="${MIMIR_PORT:-8090}"
BIND="${MIMIR_BIND:-}"
ENV_FILE="${MIMIR_ENV_FILE:-$HOME/osint-mundo/.env}"
ENV_ARGS=()
if [ -f "$ENV_FILE" ]; then
  ENV_ARGS=(--env-file "$ENV_FILE")
  # docker --env-file only sets container env; extract the host binding separately.
  if [ -z "$BIND" ]; then
    BIND=$(sed -n 's/^MIMIR_BIND=//p' "$ENV_FILE" | tail -n 1)
    BIND=${BIND%$'\r'}
  fi
fi

mkdir -p "$BASE"
log() { echo "$(date -Is) $*" | tee -a "$LOG"; }

# Um deploy de cada vez.
exec 9>"$BASE/deploy.lock"
if ! flock -n 9; then
  log "outro deploy em curso; a sair"
  exit 0
fi

# Guarda de disco: não construir imagens com o cartão quase cheio.
free_kb=$(df -Pk / | awk 'NR==2 {print $4}')
if [ "${free_kb:-0}" -lt 2097152 ]; then
  log "disco com menos de 2 GB livres; deploy adiado"
  exit 0
fi

api() { curl -fsS -m 30 -H "Accept: application/vnd.github+json" "https://api.github.com/$1"; }

sha=$(api "repos/$REPO/commits/main" | jq -r '.sha // empty') || sha=""
if [ -z "$sha" ]; then
  log "não consegui ler o head de main no GitHub; a sair"
  exit 0
fi
short="${sha:0:12}"
current=$(cat "$STATE" 2>/dev/null || echo "")
if [ "$sha" = "$current" ] && [ "${MIMIR_DEPLOY_FORCE:-0}" != "1" ]; then
  exit 0
fi

# CI do commit: pelo menos um workflow, todos concluídos com sucesso.
runs=$(api "repos/$REPO/actions/runs?head_sha=$sha&per_page=20") || runs=""
if [ -z "$runs" ]; then
  log "não consegui ler o CI de $short; a sair"
  exit 0
fi
total=$(echo "$runs" | jq '.workflow_runs | length')
required=$(echo "$runs" | jq --arg sha "$sha" '[.workflow_runs[] | select(.head_sha == $sha and .head_branch == "main" and .event == "push" and .status == "completed" and .conclusion == "success") | .name] | unique | contains(["CI","Segurança (CVEs)"])')
bad=$(echo "$runs" | jq '[.workflow_runs[] | select(.status != "completed" or .conclusion != "success")] | length')
if [ "$required" != "true" ] || [ "$total" -eq 0 ] || [ "$bad" -ne 0 ]; then
  log "CI de $short ainda não está verde (workflows=$total, não-verdes=$bad); sem deploy"
  exit 0
fi
log "commit novo $short com CI verde; a preparar deploy"

# Código em staging, exatamente nesse commit.
if [ -d "$STAGING/.git" ]; then
  git -C "$STAGING" fetch -q origin main || { log "git fetch falhou"; exit 1; }
  git -C "$STAGING" reset -q --hard "$sha" || { log "git reset falhou"; exit 1; }
else
  rm -rf "$STAGING"
  git clone -q "https://github.com/$REPO.git" "$STAGING" || { log "git clone falhou"; exit 1; }
  git -C "$STAGING" reset -q --hard "$sha" || { log "git reset falhou"; exit 1; }
fi

# Build com tag por commit; o contentor atual continua a servir.
if ! docker build -q -t "osint-mundo:$short" "$STAGING" >>"$LOG" 2>&1; then
  log "docker build de $short falhou; sem troca"
  exit 1
fi

# Preserve the existing published host binding unless explicitly overridden.
# An existing LAN installation must not suddenly become loopback-only.
if [ -z "$BIND" ] && docker inspect "$CONTAINER" >/dev/null 2>&1; then
  BIND=$(docker inspect -f '{{with index .HostConfig.PortBindings "8090/tcp"}}{{(index . 0).HostIp}}{{end}}' "$CONTAINER" 2>/dev/null) || BIND=""
  if [ -z "$BIND" ]; then BIND="0.0.0.0"; fi
fi
BIND="${BIND:-127.0.0.1}"
# Bracket IPv6 literals for the Docker publish argument.
if [[ "$BIND" == *:* && "$BIND" != \[*\] ]]; then BIND="[$BIND]"; fi

# Guardar a imagem atual como rollback.
if docker inspect "$CONTAINER" >/dev/null 2>&1; then
  docker tag "$(docker inspect -f '{{.Image}}' "$CONTAINER")" osint-mundo:previous || true
fi

wait_healthy() {
  local i
  for i in $(seq 1 48); do
    # Probe inside the container: a specific LAN binding need not answer on 127.0.0.1 of the host.
    if docker exec "$CONTAINER" python3 -c 'import json, os, urllib.request; base="http://127.0.0.1:"+os.environ.get("OSINT_PORT","8090"); assert json.load(urllib.request.urlopen(base+"/health", timeout=5))["status"]=="ok"; assert urllib.request.urlopen(base+"/api", timeout=5).status==200' >/dev/null 2>&1; then
      return 0
    fi
    sleep 5
  done
  return 1
}

rollback() {
  log "validação falhou; rollback"
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  if docker inspect osint-mundo-antigo >/dev/null 2>&1; then
    docker rename osint-mundo-antigo "$CONTAINER"
    docker start "$CONTAINER" >/dev/null
  elif docker image inspect osint-mundo:previous >/dev/null 2>&1; then
    docker run -d --name "$CONTAINER" --restart unless-stopped \
      -e TZ=Europe/Lisbon "${ENV_ARGS[@]}" -p "$BIND:$PORT:8090" -v "$DATA:/data" \
      osint-mundo:previous >/dev/null
  fi
  if wait_healthy; then
    log "rollback concluído e saudável"
  else
    log "ATENÇÃO: rollback não ficou saudável; verificar manualmente"
  fi
}

# Troca com fallback: o antigo fica parado mas intacto até validar.
docker rm -f osint-mundo-antigo >/dev/null 2>&1 || true
if docker inspect "$CONTAINER" >/dev/null 2>&1; then
  docker rename "$CONTAINER" osint-mundo-antigo
  docker stop osint-mundo-antigo >/dev/null
fi
if ! docker run -d --name "$CONTAINER" --restart unless-stopped \
      -e TZ=Europe/Lisbon "${ENV_ARGS[@]}" -p "$BIND:$PORT:8090" -v "$DATA:/data" \
      "osint-mundo:$short" >/dev/null; then
  log "arranque do contentor novo falhou"
  rollback
  exit 1
fi

if wait_healthy; then
  docker rm -f osint-mundo-antigo >/dev/null 2>&1 || true
  docker tag "osint-mundo:$short" osint-mundo:local || true
  echo "$sha" > "$STATE"
  # Limpar imagens antigas por commit, mantendo local/previous/atual.
  docker images osint-mundo --format '{{.Tag}}' | while read -r tag; do
    case "$tag" in
      local|previous|"$short") ;;
      *) docker rmi "osint-mundo:$tag" >/dev/null 2>&1 || true ;;
    esac
  done
  # Auto-atualizar o script para a próxima execução.
  if [ -f "$STAGING/deploy/mimir-deploy.sh" ]; then
    cp "$STAGING/deploy/mimir-deploy.sh" "$BASE/.mimir-deploy.sh.tmp" \
      && chmod +x "$BASE/.mimir-deploy.sh.tmp" \
      && mv "$BASE/.mimir-deploy.sh.tmp" "$BASE/mimir-deploy.sh" || true
  fi
  log "deploy de $short concluído e saudável"
  exit 0
else
  rollback
  exit 1
fi
