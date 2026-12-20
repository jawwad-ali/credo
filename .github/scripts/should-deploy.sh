#!/usr/bin/env bash
# should-deploy.sh <commit-sha>: print "true" if main holds no newer change to what
# gets deployed, so this commit's build may go to the server; otherwise "false".
#
# Comparing commit ids is not enough: a newer commit that only touches docs starts
# no Deploy run of its own, so the older run must still deploy.
set -euo pipefail

sha="${1:?usage: should-deploy.sh <commit-sha>}"
cd "$(git rev-parse --show-toplevel)"

# The workflow's paths-ignore list is read here, so it is written down only once.
excludes=()
while IFS= read -r pattern; do
  excludes+=(":(exclude,glob)$pattern")
done < <(sed -n '/^    paths-ignore:$/,/^  [a-z_]*:$/s/^      - "\(.*\)"$/\1/p' .github/workflows/deploy.yml)
if [ "${#excludes[@]}" -eq 0 ]; then
  echo "should-deploy: no paths-ignore list found in deploy.yml" >&2
  exit 1
fi

git fetch --quiet origin main
changed="$(git diff --name-only "$sha" FETCH_HEAD -- . "${excludes[@]}")"
if [ -z "$changed" ]; then
  echo true
else
  echo false
fi
