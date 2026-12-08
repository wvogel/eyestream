FROM python:3.14-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py db.py helpers.py /app/
COPY routes /app/routes
COPY i18n /app/i18n
COPY templates /app/templates
COPY static /app/static

# Build-Stand einbacken (spät platziert, damit frühere Layer im Cache bleiben).
ARG GIT_SHA=unknown
ARG BUILD_TIME=
ENV GIT_SHA=$GIT_SHA BUILD_TIME=$BUILD_TIME

EXPOSE 80
# Läuft bewusst als root: App und Worker teilen sich dieselben Bind-Mounts
# (/data/uploads, /data/hls) und löschen/benennen dort gegenseitig Dateien um
# (videos.py: os.remove/shutil.rmtree/os.rename). Der Worker läuft als root;
# ein Non-root-User nur in der App würde beim Löschen root-eigener Worker-
# Dateien an Permission-denied scheitern. Zudem bindet der Dienst Port 80.
# Netzwerk ist intern (nur über oauth2-proxy erreichbar, kein Host-Port).
# Akzeptiertes Risiko -> Regel hier unterdrückt.
# nosemgrep: dockerfile.security.missing-user.missing-user
CMD ["python", "/app/main.py"]
