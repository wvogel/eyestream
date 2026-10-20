#!/usr/bin/env bash
set -euo pipefail

cd "$DEPLOY_PATH"
git fetch origin main
git reset --hard origin/main

# .env laden, damit Schalter wie WORKER_BUILD_ONCE aus der .env hier greifen.
set -a
[ -f .env ] && . ./.env
set +a

docker compose down

# WORKER_BUILD_ONCE=true: Das Worker-Image (mit dem selbst kompilierten ffmpeg)
# wird nur EINMAL gebaut. Existiert das Image eyestream-worker schon, wird es
# einfach wiederverwendet — kein erneutes ffmpeg-Kompilieren beim Deploy. Das
# App-Image wird weiterhin bei jedem Deploy gebaut (schnell).
# Ohne den Schalter (Default): normaler Build mit Layer-Cache.
# Neubau des Worker-Images erzwingen: `docker image rm eyestream-worker`.
if [ "${WORKER_BUILD_ONCE:-false}" = "true" ] && docker image inspect eyestream-worker >/dev/null 2>&1; then
  echo "WORKER_BUILD_ONCE: Image eyestream-worker vorhanden -> wird wiederverwendet (kein Build)."
  docker compose build app
else
  docker compose build
fi
docker compose up -d
