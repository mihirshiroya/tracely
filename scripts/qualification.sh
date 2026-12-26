#!/bin/bash
set -eu
root=$PWD
export COMPOSE_PROJECT_NAME=qualification_$(openssl rand -hex 6)
w=$(mktemp -d "$root/../load.XXXXXXXX")
git archive HEAD | tar -x -C "$w"
cp -al .venv "$w/.venv"
cd "$w"
sed -i 's/:55432:/:55433:/;s/:8000:8000/:58000:8000/' compose.yaml
export APP_UID=$(id -u) APP_GID=$(id -g)
umask 077
for k in PG_PASSWORD APP_PASSWORD KEY_PEPPER CONTENT_KEY; do echo "$k=$(openssl rand -hex 32)" >>.env; done
set -a
source .env
set +a
export DATABASE_URL="postgresql://postgres:$PG_PASSWORD@127.0.0.1:55433/tracely_test"
trap 'docker compose down --volumes -t 3; cd "$root"; rm -rf -- "$w"' EXIT
docker compose up -d --wait db
.venv/bin/python -m alembic upgrade head
docker compose up -d api worker
curl -fsS --retry 12 --retry-all-errors http://localhost:58000/ready
.venv/bin/python tests/qualification.py
