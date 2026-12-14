#!/bin/bash
# credo-deploy <image-tag>: deploy (or redeploy) the Credo stack on this server.
#
# 1. Log in to ECR.  2. Read secrets from SSM and Secrets Manager.  3. Write
# /opt/credo/.env (root only).  4. Pull images, run migrations, start everything.
# 5. Wait until the API answers /healthz and /readyz through nginx.
# The first boot runs it; running it again with a new tag is a redeploy.
set -euo pipefail

TAG="${1:?usage: credo-deploy <image-tag>}"

# Non-secret settings written at first boot: AWS_REGION, REGISTRY, DB_HOST,
# DB_NAME, DB_SECRET_ARN, LOG_GROUP.
# shellcheck source=/dev/null
source /etc/credo/instance.conf
cd /opt/credo

aws ecr get-login-password --region "$AWS_REGION" |
  docker login --username AWS --password-stdin "$REGISTRY"

# Secrets reach the renderer through environment variables, never as arguments.
DB_SECRET_JSON="$(aws secretsmanager get-secret-value --region "$AWS_REGION" \
  --secret-id "$DB_SECRET_ARN" --query SecretString --output text)"
SSM_PARAMS_JSON="$(aws ssm get-parameters --region "$AWS_REGION" --with-decryption \
  --names /credo/stripe_secret_key /credo/stripe_webhook_secret /credo/api_key_hash \
  --output json)"
CREDO_IMAGE="$REGISTRY/credo:$TAG"
export DB_SECRET_JSON SSM_PARAMS_JSON CREDO_IMAGE AWS_REGION DB_HOST DB_NAME LOG_GROUP

umask 077
python3 /opt/credo/render_env.py >.env.new
mv .env.new .env
unset DB_SECRET_JSON SSM_PARAMS_JSON

docker compose pull --quiet
docker compose up -d --remove-orphans

# Up to 3 minutes for the API to answer through nginx.
for _ in $(seq 1 36); do
  if curl -fsS http://localhost/healthz >/dev/null && curl -fsS http://localhost/readyz >/dev/null; then
    echo "credo-deploy: $CREDO_IMAGE is up and ready"
    exit 0
  fi
  sleep 5
done

echo "credo-deploy: the API did not become ready. State and recent logs:" >&2
docker compose ps >&2
docker compose logs --tail 50 migrate app >&2 || true
exit 1
