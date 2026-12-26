#!/usr/bin/env bash
# Validate exactly the committed tree. Use a dedicated Compose project and DB.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
if [[ -n "$(git status --porcelain)" ]]; then
    echo "Commit your intended changes before checking the release." >&2
    exit 1
fi
root=$PWD
sha=$(git rev-parse HEAD)
workspace=$(mktemp -d "$root/../tracely-check.XXXXXXXX")
export COMPOSE_PROJECT_NAME="check_$(openssl rand -hex 10)"
export CI=true
cleanup() {
    if [[ -f "$workspace/compose.yaml" && -f "$workspace/.env" ]]; then
        (cd "$workspace" && docker compose down -t 5 --volumes)
    fi
    rm -rf -- "$workspace"
}
trap cleanup EXIT
git archive "$sha" | tar -x -C "$workspace"
cd "$workspace"
make setup
make migrate seed dev lint test generate
cmp apps/web/src/schema.ts "$root/apps/web/src/schema.ts"
.venv/bin/python -m packages.runner.check fixed
.venv/bin/python tests/journey.py
scripts/recovery.sh
cd "$root"
test "$sha" = "$(git rev-parse HEAD)"
test -z "$(git status --porcelain)"
echo "Checked $sha"
