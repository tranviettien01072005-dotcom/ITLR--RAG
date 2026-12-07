# POC sidecar only. Chưa được build/chạy trong POC này; xem README.md.
FROM ubuntu:24.04

ARG OLLAYA_VERSION=0.18.0
ARG OLLAYA_SHA256=9d1d13cc16437a2748e1cc7af7e98cc31a5dea23a9cd82705f374abf49d7b084
ARG OLLAYA_URL=https://github.com/ollaya-dev/ollaya/releases/download/v0.18.0/ollaya-linux-amd64.tar.zst

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl zstd \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL "$OLLAYA_URL" -o /tmp/ollaya.tar.zst \
    && echo "${OLLAYA_SHA256}  /tmp/ollaya.tar.zst" | sha256sum -c - \
    && mkdir -p /opt/ollaya \
    && tar --zstd -xf /tmp/ollaya.tar.zst -C /opt/ollaya \
    && rm -f /tmp/ollaya.tar.zst

ENV OLLAYA_MODELS=/models \
    OLLAYA_HOST=0.0.0.0:11435 \
    OLLAYA_DEVICE=cpu \
    OLLAYA_THREADS=4 \
    OLLAYA_MAX_LOADED_MODELS=1 \
    OLLAYA_MAX_QUEUE=8 \
    OLLAYA_READ_ONLY=1

VOLUME ["/models"]
EXPOSE 11435
ENTRYPOINT ["/opt/ollaya/bin/ollaya"]
CMD ["serve"]
