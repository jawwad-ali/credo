#!/usr/bin/env bash
# deploy-reconciliation.sh <commit-sha>: point the reconciliation function at that
# commit's image, or it would go on running the code it was created with.
# The function exists only during work sessions, so "no function" is not an error.
# Needs AWS credentials and AWS_REGION.
set -euo pipefail

TAG="${1:?usage: deploy-reconciliation.sh <commit-sha>}"
: "${AWS_REGION:?}"
FUNCTION=credo-reconciliation

errors="$(mktemp)"
if ! current="$(aws lambda get-function --function-name "$FUNCTION" \
  --query Code.ImageUri --output text 2>"$errors")"; then
  if grep -q ResourceNotFoundException "$errors"; then
    echo "::notice::No $FUNCTION function exists. Its image is in ECR."
    exit 0
  fi
  cat "$errors" >&2
  exit 1
fi

# The same repository, this commit's tag.
aws lambda update-function-code --function-name "$FUNCTION" \
  --image-uri "${current%:*}:$TAG" --query LastUpdateStatus --output text
aws lambda wait function-updated --function-name "$FUNCTION"
echo "$FUNCTION now runs $TAG"
