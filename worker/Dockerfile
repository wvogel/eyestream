# ---------------------------------------------------------------------
# ffmpeg: aktuelle statische GPL-Binary (BtbN) mit nativem xHE-AAC/USAC-
# Decoder. Debians ffmpeg-Paket ist zu alt und kann xHE-AAC-Audio nicht
# dekodieren ("AAC USAC Mps212 is not implemented"). An den autobuild-Tag
# gepinnt (unveraenderlich) und per sha256 verifiziert.
# ---------------------------------------------------------------------
FROM debian:trixie-slim AS ffmpeg

ARG FFMPEG_URL="https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-10-20-13-08/ffmpeg-n9.0.2-29-g6dfaba896f-linux64-gpl-9.0.tar.xz"
ARG FFMPEG_SHA256="6a40dd0b5a020854573aa8bf11449694fabd4fdff1be09b43f6713ca8a2abab1"

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl xz-utils ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && curl -fsSL "$FFMPEG_URL" -o /tmp/ffmpeg.tar.xz \
 && echo "${FFMPEG_SHA256}  /tmp/ffmpeg.tar.xz" | sha256sum -c - \
 && mkdir -p /tmp/ff \
 && tar -xJf /tmp/ffmpeg.tar.xz -C /tmp/ff --strip-components=1 \
 && install -m 0755 /tmp/ff/bin/ffmpeg  /usr/local/bin/ffmpeg \
 && install -m 0755 /tmp/ff/bin/ffprobe /usr/local/bin/ffprobe \
 && /usr/local/bin/ffmpeg -version

# ---------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------
FROM python:3.14-slim

COPY --from=ffmpeg /usr/local/bin/ffmpeg  /usr/local/bin/ffmpeg
COPY --from=ffmpeg /usr/local/bin/ffprobe /usr/local/bin/ffprobe

WORKDIR /worker
COPY worker.py /worker/worker.py

RUN pip install --no-cache-dir pyyaml==6.0.3 psycopg[binary]==3.3.3 psycopg-pool==3.3.0 psutil==6.1.1

CMD ["python", "/worker/worker.py"]
