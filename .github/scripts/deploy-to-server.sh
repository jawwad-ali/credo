#!/usr/bin/env bash
# deploy-to-server.sh <commit-sha>: tell the running Credo servers to deploy that
# commit's images, wait for each result, and fail if a deploy failed.
# The app server goes first (it runs the migrations, and the dashboard calls it);
# if it fails, the web server is left as it is.
# The servers exist only during work sessions, so "no server" is not an error.
# Needs AWS credentials and AWS_REGION.
set -euo pipefail

TAG="${1:?usage: deploy-to-server.sh <commit-sha>}"
: "${AWS_REGION:?}"

errors="$(mktemp)"
failed=0

# running_ids <Name tag>
running_ids() {
  aws ec2 describe-instances \
    --filters "Name=tag:Name,Values=$1" Name=instance-state-name,Values=pending,running \
    --query 'Reservations[].Instances[].InstanceId' --output text
}

# deploy_to <instance id>: sets failed=1 when that server did not take the new version.
deploy_to() {
  local id=$1 command_id="" status unreadable result
  echo "Deploying $TAG to $id"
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
    return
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
}

found=no
for name in credo-app credo-web; do
  ids="$(running_ids "$name")"
  if [ -z "$ids" ]; then
    echo "::notice::No $name server is running. Its image is in ECR."
    continue
  fi
  found=yes
  for id in $ids; do
    deploy_to "$id"
  done
  if [ "$failed" != 0 ]; then
    break
  fi
done
if [ "$found" = no ]; then
  echo "::notice::No Credo server is running, so nothing was deployed."
fi
exit "$failed"
