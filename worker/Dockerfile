# ---------------------------------------------------------------------
# ffmpeg: selbst kompiliert, statisch gelinkt, mit libfdk_aac.
#
# Warum selbst bauen? xHE-AAC/USAC-Tonspuren crashen im nativen ffmpeg-
# Decoder ("Terminating thread with return code -1145393733"). Der echte,
# zuverlaessige xHE-AAC-Decoder ist Fraunhofers FDK (libfdk_aac, seit FDKv2).
# Der ist aber nicht GPL-kompatibel ("nonfree") und daher in keinem fertigen
# Binary enthalten — er muss aus Quellen gebaut werden
# (--enable-libfdk-aac --enable-nonfree). Dekodiert wird damit per
# "ffmpeg -c:a libfdk_aac -i …"; enkodiert weiterhin mit dem nativen
# AAC-LC-Encoder.
#
# Alle Quellen sind an Tag/Commit gepinnt und per sha256 verifiziert. Statisch
# gelinkt, damit nur die zwei Binaries ins Worker-Image kopiert werden muessen
# (keine Runtime-Libs noetig) — wie zuvor beim fertigen Binary.
# ---------------------------------------------------------------------
FROM debian:trixie-slim AS ffmpeg

ARG X264_COMMIT="b35605ace3ddf7c1a5d67a2eb553f034aef41d55"
ARG X264_SHA256="6eeb82934e69fd51e043bd8c5b0d152839638d1ce7aa4eea65a3fedcf83ff224"
ARG FDK_VERSION="2.0.3"
ARG FDK_SHA256="e25671cd96b10bad896aa42ab91a695a9e573395262baed4e4a2ff178d6a3a78"
ARG FFMPEG_VERSION="9.0.2"
ARG FFMPEG_SHA256="8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e"

ENV PREFIX=/opt/ff
ENV PKG_CONFIG_PATH=/opt/ff/lib/pkgconfig

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential autoconf automake libtool pkg-config \
      nasm yasm make cmake git curl xz-utils ca-certificates \
      zlib1g-dev \
 && rm -rf /var/lib/apt/lists/*

# --- x264 (H.264-Encoder), statisch -----------------------------------
RUN cd /tmp \
 && curl -fsSL -o x264.tar.bz2 \
      "https://code.videolan.org/videolan/x264/-/archive/${X264_COMMIT}/x264-${X264_COMMIT}.tar.bz2" \
 && echo "${X264_SHA256}  x264.tar.bz2" | sha256sum -c - \
 && mkdir -p x264 && tar -xjf x264.tar.bz2 -C x264 --strip-components=1 \
 && cd x264 \
 && ./configure --prefix="$PREFIX" --enable-static --enable-pic --disable-cli --disable-opencl \
 && make -j"$(nproc)" && make install

# --- Fraunhofer FDK AAC (xHE-AAC-Decoder), statisch -------------------
RUN cd /tmp \
 && curl -fsSL -o fdk-aac.tar.gz \
      "https://github.com/mstorsjo/fdk-aac/archive/refs/tags/v${FDK_VERSION}.tar.gz" \
 && echo "${FDK_SHA256}  fdk-aac.tar.gz" | sha256sum -c - \
 && mkdir -p fdk-aac && tar -xzf fdk-aac.tar.gz -C fdk-aac --strip-components=1 \
 && cd fdk-aac \
 && ./autogen.sh \
 && ./configure --prefix="$PREFIX" --disable-shared --enable-static \
 && make -j"$(nproc)" && make install

# --- ffmpeg, statisch, gpl + nonfree + libfdk_aac + libx264 -----------
RUN cd /tmp \
 && curl -fsSL -o ffmpeg.tar.xz \
      "https://ffmpeg.org/releases/ffmpeg-${FFMPEG_VERSION}.tar.xz" \
 && echo "${FFMPEG_SHA256}  ffmpeg.tar.xz" | sha256sum -c - \
 && mkdir -p ffmpeg && tar -xJf ffmpeg.tar.xz -C ffmpeg --strip-components=1 \
 && cd ffmpeg \
 && ./configure \
      --prefix="$PREFIX" \
      --pkg-config-flags="--static" \
      --extra-cflags="-I$PREFIX/include" \
      --extra-ldflags="-L$PREFIX/lib -static" \
      --extra-libs="-lstdc++ -lpthread -lm" \
      --enable-gpl --enable-nonfree \
      --enable-libx264 --enable-libfdk-aac \
      --disable-doc --disable-debug --disable-ffplay \
 && make -j"$(nproc)" && make install

# Sanity: Build schlaegt fehl, falls der libfdk_aac-DECODER nicht drin ist.
RUN "$PREFIX/bin/ffmpeg" -hide_banner -decoders 2>/dev/null | grep -q libfdk_aac \
 && "$PREFIX/bin/ffmpeg" -hide_banner -version | grep -q -- --enable-libfdk-aac \
 && install -m 0755 "$PREFIX/bin/ffmpeg"  /usr/local/bin/ffmpeg \
 && install -m 0755 "$PREFIX/bin/ffprobe" /usr/local/bin/ffprobe \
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
