#!/usr/bin/env bash
# deploy-to-server.sh <commit-sha>: tell the running Credo server to deploy that
# image, wait for the result, and fail if the deploy failed.
# The server exists only during work sessions, so "no server" is not an error.
# Needs AWS credentials and AWS_REGION.
set -euo pipefail

TAG="${1:?usage: deploy-to-server.sh <commit-sha>}"
: "${AWS_REGION:?}"

ids="$(aws ec2 describe-instances \
  --filters Name=tag:Name,Values=credo-app Name=instance-state-name,Values=pending,running \
  --query 'Reservations[].Instances[].InstanceId' --output text)"
if [ -z "$ids" ]; then
  echo "::notice::No Credo server is running, so nothing was deployed. The image is in ECR."
  exit 0
fi

errors="$(mktemp)"
failed=0
for id in $ids; do
  echo "Deploying $TAG to $id"
  command_id=""
  # A server that has only just started is not registered with SSM yet.
  for _ in $(seq 1 20); do
    if command_id="$(aws ssm send-command --document-name credo-deploy \
      --instance-ids "$id" --parameters "tag=$TAG" \
      --query Command.CommandId --output text 2>"$errors")"; then
      break
    fi
    command_id=""
    if ! grep -q InvalidInstanceId "$errors"; then
      cat "$errors" >&2
      exit 1
    fi
    echo "The server is not accepting commands yet; waiting"
    sleep "${POLL_SECONDS:-15}"
  done
  if [ -z "$command_id" ]; then
    echo "::error::$id never became ready for commands"
    failed=1
    continue
  fi

  status=Pending
  unreadable=0
  for _ in $(seq 1 200); do
    if result="$(aws ssm get-command-invocation --command-id "$command_id" --instance-id "$id" \
      --query Status --output text 2>"$errors")"; then
      status="$result"
      unreadable=0
    else
      # Normal for a moment after sending. If it goes on, something else is wrong.
      unreadable=$((unreadable + 1))
      if [ "$unreadable" -ge 6 ]; then
        cat "$errors" >&2
        break
      fi
    fi
    case "$status" in
      Success | Failed | Cancelled | TimedOut) break ;;
    esac
    sleep "${POLL_SECONDS:-10}"
  done

  aws ssm get-command-invocation --command-id "$command_id" --instance-id "$id" \
    --query StandardOutputContent --output text || true
  if [ "$status" != Success ]; then
    echo "::error::Deploy on $id ended as $status"
    failed=1
  fi
done
exit "$failed"
