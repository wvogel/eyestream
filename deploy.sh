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

# Nach dem Reset liefe sonst das alte Skript weiter, während
# docker-compose.yml schon neu ist. Deshalb startet es sich einmal neu und
# arbeitet ab hier in der Fassung, die zum übrigen Stand passt.
if [ -z "${DEPLOY_REEXEC:-}" ]; then
  export DEPLOY_REEXEC=1
  exec bash "$DEPLOY_PATH/deploy.sh" "$@"
fi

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

# DEPLOY_IMAGE nennt das Repository, in das die Pipeline die Images eines
# Releases schiebt (Registry/Pfad ohne Tag). Damit werden die Images gezogen
# statt hier gebaut; ohne wird wie bisher vor Ort gebaut. Bewusst nur aus der
# .env gelesen, nicht aus der Umgebung: das Skript läuft im Worker des
# Deploy-Tools, dessen eigenes DEPLOY_IMAGE hier nichts zu suchen hat.
# docker-compose.yml startet immer <DEPLOY_IMAGE>/<dienst>:latest (ohne
# DEPLOY_IMAGE: localhost/eyestream/<dienst>:latest), ein
# `docker compose up -d` von Hand bleibt also auf dem ausgerollten Release.
image="$(env_value DEPLOY_IMAGE)"
image="${image%/}"
# Compose soll denselben Wert sehen — und nie den aus der Umgebung des Workers.
if [ -n "$image" ]; then export DEPLOY_IMAGE="$image"; else unset DEPLOY_IMAGE; fi

# WORKER_BUILD_ONCE=true: Das Worker-Image (mit selbst kompiliertem ffmpeg)
# bleibt, wenn es schon existiert — der Worker wird dann nicht mal neu
# gestartet, ein laufendes Encode überlebt den Deploy. Neues Image erzwingen:
# `docker image rm <DEPLOY_IMAGE>/worker:latest`, dann deployen.
worker_image="${image:-localhost/eyestream}/worker:latest"
# Frühere Fassungen nannten das Image eyestream-worker: einmal übernehmen,
# damit es nicht neu gezogen oder gebaut wird.
if ! docker image inspect "$worker_image" >/dev/null 2>&1 &&
   docker image inspect eyestream-worker:latest >/dev/null 2>&1; then
  docker tag eyestream-worker:latest "$worker_image"
fi
keep_worker="false"
if [ "$(env_value WORKER_BUILD_ONCE)" = "true" ] && docker image inspect "$worker_image" >/dev/null 2>&1; then
  keep_worker="true"
  echo "WORKER_BUILD_ONCE: Image $worker_image vorhanden -> wird wiederverwendet."
fi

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
    docker tag "${image}/${service}:${release}" "${image}/${service}:latest"
  done
  docker compose up -d --remove-orphans --no-build
  # Images früherer Releases wegräumen (ein per WORKER_BUILD_ONCE behaltenes
  # Worker-Image bleibt über seinen Namen <DEPLOY_IMAGE>/worker:latest erhalten).
  # Nur :latest bleibt uebrig: Den letzten Namen eines laufenden Images laesst jeder Prune stehen.
  docker images --format '{{.Repository}}:{{.Tag}}' --filter "reference=${image}/*" |
    { grep -v -e ':latest$' || true; } |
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

# Die Namen früherer Fassungen der Compose-Datei wegräumen (nur die Namen:
# das Worker-Image selbst bleibt unter seinem neuen erhalten).
docker rmi eyestream-app:latest eyestream-worker:latest >/dev/null 2>&1 || true
}
exit
