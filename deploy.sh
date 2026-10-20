#!/usr/bin/env bash
set -euo pipefail

cd "$DEPLOY_PATH"
git fetch origin main
git reset --hard origin/main

# WORKER_BUILD_ONCE aus der .env lesen — OHNE die .env als Shell-Skript zu
# sourcen (sie darf Werte mit Leerzeichen enthalten, z. B. BRAND_NAME=Smile Eyes).
worker_build_once="false"
if [ -f .env ]; then
  line="$(grep -E '^[[:space:]]*WORKER_BUILD_ONCE[[:space:]]*=' .env | tail -n1 || true)"
  if [ -n "$line" ]; then
    val="${line#*=}"; val="${val%%#*}"; val="${val//\"/}"; val="${val//\'/}"
    worker_build_once="$(printf '%s' "$val" | tr -d '[:space:]')"
  fi
fi

docker compose down

# WORKER_BUILD_ONCE=true: Worker-Image (mit selbst kompiliertem ffmpeg) nur
# EINMAL bauen. Existiert eyestream-worker schon, wird es wiederverwendet —
# kein erneutes ffmpeg-Kompilieren. Fehlt es, wird es (einmalig) gebaut.
# Ohne den Schalter: normaler Build mit Layer-Cache.
# Neubau erzwingen: `docker image rm eyestream-worker`, dann deployen.
if [ "$worker_build_once" = "true" ] && docker image inspect eyestream-worker >/dev/null 2>&1; then
  echo "WORKER_BUILD_ONCE: Image eyestream-worker vorhanden -> wird wiederverwendet (kein Build)."
  docker compose build app
else
  docker compose build
fi
docker compose up -d
