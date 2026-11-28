#!/bin/bash
# Real-browser end-to-end check against the running stack (http://localhost:8501).
#   bash e2e/run.sh          (run from WSL, with `docker compose up -d` already done)
# Uses the admin credentials from .env; screenshots land in e2e/screenshots/.
cd "$(dirname "$0")"
PW=$(grep ^RAG_ADMIN_PASSWORD ../.env | cut -d= -f2)
mkdir -p screenshots
docker run --rm --network host --ipc=host -e ADMIN_PW="$PW" -v "$PWD:/work" -w /work mcr.microsoft.com/playwright:v1.48.0-jammy \
  sh -c "npm init -y >/dev/null 2>&1 && npm i playwright@1.48.0 --no-audit --no-fund >/dev/null 2>&1 && node check.mjs"
