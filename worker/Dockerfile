# ---------------------------------------------------------------------
# ffmpeg: selbst kompiliert, mit libfdk_aac.
#
# Warum selbst bauen? xHE-AAC/USAC-Tonspuren crashen im nativen ffmpeg-
# Decoder ("Terminating thread with return code -1145393733"). Der echte,
# zuverlaessige xHE-AAC-Decoder ist Fraunhofers FDK (libfdk_aac, seit FDKv2).
# Der ist aber nicht GPL-kompatibel ("nonfree") und daher in keinem fertigen
# ffmpeg-Binary enthalten — er muss selbst reingebaut werden
# (--enable-libfdk-aac --enable-nonfree). Dekodiert wird damit per
# "ffmpeg -c:a libfdk_aac -i …"; enkodiert weiterhin mit dem nativen
# AAC-LC-Encoder.
#
# x264 (H.264-Encoder) und Fraunhofer FDK AAC kommen aus Debian (x264 aus
# main, fdk-aac aus non-free) — beide ueber deb.debian.org (IPv4). Nur der
# ffmpeg-Quellcode wird extern geladen (ffmpeg.org, IPv4), an Version
# gepinnt und per sha256 verifiziert. Wichtig: keine IPv6-only-Quelle
# anziehen (z. B. code.videolan.org), die Build-Umgebung ist IPv4-only.
# ---------------------------------------------------------------------
FROM debian:trixie-slim AS ffmpeg

ARG FFMPEG_VERSION="9.0.2"
ARG FFMPEG_SHA256="8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e"

# fdk-aac liegt in non-free
RUN echo "deb http://deb.debian.org/debian trixie non-free" \
      > /etc/apt/sources.list.d/nonfree.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential pkg-config nasm yasm make \
      curl xz-utils ca-certificates \
      zlib1g-dev libx264-dev libfdk-aac-dev \
 && rm -rf /var/lib/apt/lists/*

RUN cd /tmp \
 && curl -fsSL -o ffmpeg.tar.xz \
      "https://ffmpeg.org/releases/ffmpeg-${FFMPEG_VERSION}.tar.xz" \
 && echo "${FFMPEG_SHA256}  ffmpeg.tar.xz" | sha256sum -c - \
 && mkdir -p ffmpeg && tar -xJf ffmpeg.tar.xz -C ffmpeg --strip-components=1 \
 && cd ffmpeg \
 && ./configure \
      --prefix=/usr/local \
      --enable-gpl --enable-nonfree \
      --enable-libx264 --enable-libfdk-aac \
      --disable-doc --disable-debug --disable-ffplay \
 && make -j"$(nproc)" && make install

# Sanity: Build schlaegt fehl, falls der libfdk_aac-DECODER nicht drin ist.
RUN /usr/local/bin/ffmpeg -hide_banner -decoders 2>/dev/null | grep -q libfdk_aac \
 && /usr/local/bin/ffmpeg -hide_banner -version | grep -q -- --enable-libfdk-aac \
 && /usr/local/bin/ffmpeg -version

# ---------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------
FROM python:3.14-slim

# Laufzeit-Bibliotheken fuer das selbst gebaute ffmpeg (x264 aus main,
# fdk-aac aus non-free). Gleiche Debian-Version wie im Build-Stage, daher
# passen die Sonames (libx264.so.164 / libfdk-aac.so.2).
RUN echo "deb http://deb.debian.org/debian trixie non-free" \
      > /etc/apt/sources.list.d/nonfree.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      libx264-164 libfdk-aac2t64 \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ffmpeg /usr/local/bin/ffmpeg  /usr/local/bin/ffmpeg
COPY --from=ffmpeg /usr/local/bin/ffprobe /usr/local/bin/ffprobe

# Sanity auch im finalen Image: ffmpeg laeuft und hat den libfdk_aac-Decoder.
RUN /usr/local/bin/ffmpeg -hide_banner -decoders 2>/dev/null | grep -q libfdk_aac \
 && /usr/local/bin/ffprobe -version >/dev/null

WORKDIR /worker
COPY worker.py /worker/worker.py

RUN pip install --no-cache-dir pyyaml==6.0.4 psycopg[binary]==3.3.10 psycopg-pool==3.3.4 psutil==7.2.2

# Build-Stand einbacken (spät platziert, damit der ffmpeg-Layer im Cache bleibt).
ARG GIT_SHA=unknown
ARG BUILD_TIME=
ENV GIT_SHA=$GIT_SHA BUILD_TIME=$BUILD_TIME

CMD ["python", "/worker/worker.py"]
