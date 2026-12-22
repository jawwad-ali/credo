#!/bin/bash
# credo-deploy <image-tag> [--no-migrate]: deploy (or redeploy) this server's stack.
# The same script runs on both servers; ROLE in instance.conf says which one this is:
# "app" (API, workers, migrations) or "web" (dashboard; it has no database).
#
# 1. Get the image and the secrets, write /opt/credo/.env (root only).
# 2. Run migrations while the old version is still serving.
# 3. Replace the containers; check the API answers and every service stays up.
# A failure in 1 or 2 leaves the running version untouched. A failure in 3 starts
# the last version that passed again. Every failure exits non-zero.
# The first boot runs this; running it again with a new tag is a redeploy.
# --no-migrate is for going back to an older image by hand.
set -euo pipefail

TAG="${1:?usage: credo-deploy <image-tag> [--no-migrate]}"
MIGRATE=yes
if [ "${2:-}" = "--no-migrate" ]; then
  MIGRATE=no
fi

# A command sent through SSM may have no HOME, and Docker keeps its login there.
export HOME="${HOME:-/root}"

# Non-secret settings written at first boot: ROLE, AWS_REGION, REGISTRY, LOG_GROUP, and
# DB_HOST, DB_NAME, DB_SECRET_ARN (app) or APP_ORIGIN (web).
# shellcheck source=/dev/null
source /etc/credo/instance.conf

case "${ROLE:-app}" in
  app)
    REPO=credo
    HEALTH_PATHS=(/healthz /readyz)
    MAIN_SERVICES=(migrate app)
    HAS_MIGRATIONS=yes
    ;;
  web)
    REPO=credo-web
    HEALTH_PATHS=(/login)
    MAIN_SERVICES=(web nginx)
    HAS_MIGRATIONS=no
    ;;
  *)
    echo "credo-deploy: unknown ROLE '${ROLE:-}' in /etc/credo/instance.conf" >&2
    exit 1
    ;;
esac
cd /opt/credo
umask 077

# One deploy at a time: one sent by GitHub can arrive while another is running.
exec 9>/var/lock/credo-deploy.lock
if ! flock -w 600 9; then
  echo "credo-deploy: another deploy has been running for 10 minutes; giving up" >&2
  exit 1
fi

# The version that last passed the checks: where a failed deploy goes back to.
LAST_GOOD_FILE=/opt/credo/last-good-tag
COMPOSE=(docker compose -f compose.yml)

# An older image cannot run migrations on a newer schema (Alembic stops at a
# revision it does not know), so this makes the one-shot migrate service do nothing.
skip_migrations() {
  [ "$HAS_MIGRATIONS" = yes ] || return 0
  printf 'services:\n  migrate:\n    command: ["true"]\n' >compose.no-migrate.yml
  COMPOSE=(docker compose -f compose.yml -f compose.no-migrate.yml)
}

# Masks passwords and keys: this output also ends up in the GitHub Actions log.
redact() {
  sed -E 's#://[^/@[:space:]]+@#://***@#g; s#(sk|rk)_(test|live)_[A-Za-z0-9]+#***#g; s#whsec_[A-Za-z0-9]+#***#g'
}

# Last log lines of the given services.
show_logs() {
  "${COMPOSE[@]}" logs --no-color --tail 15 "$@" 2>&1 | redact || true
}

# Make .env (and so any later `docker compose` command) name this version's image.
point_env_at() {
  export CREDO_IMAGE="$REGISTRY/$REPO:$1"
  sed -i "s#^CREDO_IMAGE=.*#CREDO_IMAGE='$CREDO_IMAGE'#" .env
}

# Bring the schema up to date before anything is replaced. Alembic runs pending
# migrations in one transaction, so a failure changes nothing. (The exception is a
# migration that builds an index CONCURRENTLY: that cannot be inside one.)
migrate() {
  [ "$HAS_MIGRATIONS" = yes ] || return 0
  "${COMPOSE[@]}" run --rm --no-deps -T migrate </dev/null 2>&1 | redact | tail -30
}

# "<container id> <restart count>" for every container of the stack.
restart_counts() {
  docker ps -aq --filter label=com.docker.compose.project=credo |
    xargs -r docker inspect -f '{{.Id}} {{.RestartCount}}'
}

# Get the image and write .env. Nothing that is running is touched, so a failure
# here needs no rollback. (bash switches `set -e` off inside a function that is
# called from an `if`, so every step is checked by hand.)
prepare() {
  # Not fatal by itself: the image may already be on this server.
  aws ecr get-login-password --region "$AWS_REGION" |
    docker login --username AWS --password-stdin "$REGISTRY" ||
    echo "credo-deploy: could not log in to ECR"
  docker image inspect "$CREDO_IMAGE" >/dev/null 2>&1 ||
    docker pull --quiet "$CREDO_IMAGE" || return 1

  # Secrets reach the renderer through environment variables, never as arguments.
  if [ "${ROLE:-app}" = web ]; then
    SSM_PARAMS_JSON="$(aws ssm get-parameters --region "$AWS_REGION" --with-decryption \
      --names /credo/web/api_key /credo/web/dashboard_password_hash \
      /credo/web/session_password /credo/web/stripe_publishable_key \
      --output json)" || return 1
    export SSM_PARAMS_JSON AWS_REGION LOG_GROUP APP_ORIGIN
  else
    DB_SECRET_JSON="$(aws secretsmanager get-secret-value --region "$AWS_REGION" \
      --secret-id "$DB_SECRET_ARN" --query SecretString --output text)" || return 1
    SSM_PARAMS_JSON="$(aws ssm get-parameters --region "$AWS_REGION" --with-decryption \
      --names /credo/stripe_secret_key /credo/stripe_webhook_secret /credo/api_key_hash \
      --output json)" || return 1
    export DB_SECRET_JSON SSM_PARAMS_JSON AWS_REGION DB_HOST DB_NAME LOG_GROUP
  fi

  python3 /opt/credo/render_env.py "${ROLE:-app}" >.env.new || return 1
  unset DB_SECRET_JSON SSM_PARAMS_JSON
  mv .env.new .env
}

# Replace the running containers with the ones for $CREDO_IMAGE and check them.
start() {
  local before
  before="$(restart_counts)" || return 1
  "${COMPOSE[@]}" pull --quiet --policy missing || return 1
  if ! "${COMPOSE[@]}" up -d --remove-orphans; then
    "${COMPOSE[@]}" ps -a || true
    show_logs "${MAIN_SERVICES[@]}"
    return 1
  fi
  wait_until_ready "$before"
}

# wait_until_ready "<restart counts from before>"
wait_until_ready() {
  local before=$1 ready=no path service id state allowed

  # Up to 3 minutes for this server to answer through nginx.
  for _ in $(seq 1 36); do
    ready=yes
    for path in "${HEALTH_PATHS[@]}"; do
      curl -fsS "http://localhost$path" >/dev/null 2>&1 || ready=no
    done
    if [ "$ready" = yes ]; then
      break
    fi
    sleep 5
  done
  if [ "$ready" = no ]; then
    echo "credo-deploy: ${ROLE:-app} did not become ready"
    "${COMPOSE[@]}" ps -a || true
    show_logs "${MAIN_SERVICES[@]}"
    return 1
  fi

  # The workers serve no traffic, so the API check says nothing about them. Give
  # one that crashes at startup time to show it, then look at each service.
  sleep 20
  for service in $("${COMPOSE[@]}" config --services); do
    if [ "$service" = migrate ]; then
      continue
    fi
    id="$("${COMPOSE[@]}" ps -a -q "$service")"
    state="$(docker inspect -f '{{.State.Status}} {{.RestartCount}}' "$id" 2>/dev/null || echo missing)"
    # A container that was kept may have restarted long ago; only new restarts count.
    allowed="$(awk -v id="$id" '$1 == id { print $2 }' <<<"$before")"
    if [ "$state" != "running ${allowed:-0}" ]; then
      echo "credo-deploy: $service is not stable (status and restarts: $state)"
      show_logs "$service"
      return 1
    fi
  done
}

previous=""
if [ -s "$LAST_GOOD_FILE" ]; then
  previous="$(cat "$LAST_GOOD_FILE")"
fi

export CREDO_IMAGE="$REGISTRY/$REPO:$TAG"
if [ "$MIGRATE" = no ]; then
  skip_migrations
fi

if ! prepare; then
  echo "credo-deploy: DEPLOY OF $TAG FAILED before anything was changed"
  exit 1
fi

if ! migrate; then
  if [ -n "$previous" ]; then
    point_env_at "$previous"
  fi
  echo "credo-deploy: DEPLOY OF $TAG FAILED: migrations failed; the running version was not touched"
  exit 1
fi

if start; then
  echo "$TAG" >"$LAST_GOOD_FILE"
  # Keep this version and the one before it; the disk would fill up otherwise.
  docker images --format '{{.Repository}}:{{.Tag}}' "$REGISTRY/$REPO" |
    grep -vxF -e "$CREDO_IMAGE" -e "$REGISTRY/$REPO:${previous:-$TAG}" |
    xargs -r docker rmi >/dev/null 2>&1 || true
  echo "credo-deploy: $CREDO_IMAGE is up and ready"
  exit 0
fi

if [ -z "$previous" ] || [ "$previous" = "$TAG" ]; then
  echo "credo-deploy: DEPLOY OF $TAG FAILED, and there is no other good version to go back to"
  exit 1
fi

# Going back needs nothing from AWS: the old image is still on this server and only
# the image line in .env changes. Migrations stay applied, so they must only add
# things that the older code can ignore.
echo "credo-deploy: $TAG failed; going back to $previous"
point_env_at "$previous"
skip_migrations
if start; then
  echo "credo-deploy: DEPLOY OF $TAG FAILED. $previous is running again."
else
  echo "credo-deploy: DEPLOY OF $TAG FAILED AND SO DID THE ROLLBACK. The server needs a look."
fi
exit 1
