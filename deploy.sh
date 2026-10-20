#!/usr/bin/env bash
set -euo pipefail

cd "$DEPLOY_PATH"
git fetch origin main
git reset --hard origin/main
docker compose down
# Mit Layer-Cache bauen: die teure ffmpeg-Schicht im Worker-Image wird nur
# neu kompiliert, wenn sich worker/Dockerfile aendert — nicht bei jedem Deploy.
# (Fuer einen erzwungenen Komplett-Neubau manuell: docker compose build --no-cache)
docker compose build
docker compose up -d
