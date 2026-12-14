#!/usr/bin/env bash
# Das gesamte Skript ist in { } gekapselt, damit bash es KOMPLETT parst,
# bevor der erste Befehl läuft. Sonst könnte `git reset --hard` dieses
# gerade laufende Skript unter uns austauschen (bash liest sonst häppchen-
# weise weiter und führt ab da Müll aus).
{
set -euo pipefail

cd "$DEPLOY_PATH"
git fetch --tags --force origin main
git reset --hard origin/main

# Wert einer Variable aus der .env lesen — OHNE die .env als Shell-Skript zu
# sourcen (sie darf Werte mit Leerzeichen enthalten, z. B. BRAND_NAME=Smile Eyes).
env_value() {
  local line val
  [ -f .env ] || return 0
  line="$(grep -E "^[[:space:]]*$1[[:space:]]*=" .env | tail -n1 || true)"
  [ -n "$line" ] || return 0
  val="${line#*=}"; val="${val%%#*}"; val="${val//\"/}"; val="${val//\'/}"
  printf '%s' "$val" | tr -d '[:space:]'
}

# WORKER_BUILD_ONCE=true: Das Worker-Image (mit selbst kompiliertem ffmpeg)
# bleibt, wenn eyestream-worker schon existiert — der Worker wird dann nicht
# mal neu gestartet, ein laufendes Encode überlebt den Deploy. Neues Image
# erzwingen: `docker image rm eyestream-worker`, dann deployen.
keep_worker="false"
if [ "$(env_value WORKER_BUILD_ONCE)" = "true" ] && docker image inspect eyestream-worker >/dev/null 2>&1; then
  keep_worker="true"
  echo "WORKER_BUILD_ONCE: Image eyestream-worker vorhanden -> wird wiederverwendet."
fi

# DEPLOY_IMAGE nennt das Repository, in das die Pipeline die Images eines
# Releases schiebt (Registry/Pfad ohne Tag). Damit werden die Images gezogen
# statt hier gebaut; ohne wird wie bisher vor Ort gebaut. Bewusst nur aus der
# .env gelesen, nicht aus der Umgebung: das Skript läuft im Worker des
# Deploy-Tools, dessen eigenes DEPLOY_IMAGE hier nichts zu suchen hat.
# docker-compose.yml startet immer eyestream-<dienst>:latest, ein
# `docker compose up -d` von Hand bleibt also auf dem ausgerollten Release.
image="$(env_value DEPLOY_IMAGE)"
image="${image%/}"

# Kein `docker compose down`: der öffentliche Nginx (public) und die DB bleiben
# durchgehend oben, damit Zuschauer während des Deploys nicht abreißen.
# `up -d` ersetzt ausschließlich Container mit geändertem Image/Config.
if [ -n "$image" ]; then
  # Das jüngste Release auf main; nur für Tags vX.Y.Z gibt es Images.
  release="$(git describe --tags --abbrev=0 --match 'v[0-9]*.[0-9]*.[0-9]*')"
  services="app worker"
  [ "$keep_worker" = "true" ] && services="app"
  echo "Ziehe ${image}/{${services// /,}}:${release} ..."
  # Schlägt ein Pull fehl, endet der Rollout hier, bevor etwas ersetzt wird.
  for service in $services; do
    docker pull "${image}/${service}:${release}"
  done
  for service in $services; do
    docker tag "${image}/${service}:${release}" "eyestream-${service}:latest"
  done
  docker compose up -d --remove-orphans --no-build
  # Images früherer Releases wegräumen (ein per WORKER_BUILD_ONCE behaltenes
  # Worker-Image bleibt über seinen Namen eyestream-worker erhalten).
  docker images --format '{{.Repository}}:{{.Tag}}' --filter "reference=${image}/*" |
    { grep -v ":${release}\$" || true; } |
    while read -r old; do docker rmi "$old" >/dev/null 2>&1 || true; done
  docker image prune -f >/dev/null
else
  # Build-Stand für die Images (wird per compose-build-arg eingebacken und von
  # App/Worker in den Settings angezeigt — Drift-Abgleich).
  export GIT_SHA="$(git rev-parse --short HEAD)"
  export BUILD_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  if [ "$keep_worker" = "true" ]; then
    docker compose up -d --remove-orphans --build app
    docker compose up -d --remove-orphans   # restliche Services starten, falls unten (ohne Rebuild)
  else
    # Baut nur Services mit build-Sektion (app, worker) neu.
    docker compose up -d --remove-orphans --build
  fi
fi

# Nginx-Konfig neu laden: der public-Container bleibt beim Deploy oben (kein
# `down` mehr), daher greift eine geänderte default.conf nicht von selbst.
# Erst validieren (nginx -t), dann grazil reloaden — eine kaputte Config würde
# den Proxy sonst lahmlegen; schlägt die Prüfung fehl, bleibt die alte aktiv.
if docker compose exec -T public nginx -t; then
  docker compose exec -T public nginx -s reload
else
  echo "WARN: nginx -t fehlgeschlagen — Reload übersprungen, alte Config bleibt aktiv." >&2
fi
}
exit
