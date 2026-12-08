#!/usr/bin/env bash
# Das gesamte Skript ist in { } gekapselt, damit bash es KOMPLETT parst,
# bevor der erste Befehl läuft. Sonst könnte `git reset --hard` dieses
# gerade laufende Skript unter uns austauschen (bash liest sonst häppchen-
# weise weiter und führt ab da Müll aus).
{
set -euo pipefail

cd "$DEPLOY_PATH"
git fetch origin main
git reset --hard origin/main

# Build-Stand für die Images (wird per compose-build-arg eingebacken und von
# App/Worker in den Settings angezeigt — Drift-Abgleich).
export GIT_SHA="$(git rev-parse --short HEAD)"
export BUILD_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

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

# Kein `docker compose down`: der öffentliche Nginx (public) und die DB bleiben
# durchgehend oben, damit Zuschauer während des Deploys nicht abreißen.
# `up -d --build` baut nur Services mit build-Sektion (app, worker) neu und
# ersetzt danach ausschließlich Container mit geändertem Image/Config.
# WORKER_BUILD_ONCE=true: Worker-Image (mit selbst kompiliertem ffmpeg) nur
# EINMAL bauen. Existiert eyestream-worker schon, wird es wiederverwendet —
# der Worker wird dann nicht mal neu gestartet, ein laufendes Encode überlebt
# den App-Deploy. Neubau erzwingen: `docker image rm eyestream-worker`.
if [ "$worker_build_once" = "true" ] && docker image inspect eyestream-worker >/dev/null 2>&1; then
  echo "WORKER_BUILD_ONCE: Image eyestream-worker vorhanden -> wird wiederverwendet (kein Build)."
  docker compose up -d --remove-orphans --build app
  docker compose up -d --remove-orphans                # restliche Services starten, falls unten (ohne Rebuild)
else
  docker compose up -d --remove-orphans --build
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
