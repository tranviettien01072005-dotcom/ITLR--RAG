# ITLR-RAG V2 — image chạy API (FastAPI + uvicorn).
#
# Container mount `var/` từ host để dùng chung artifacts/SQLite:
#   docker compose up -d
# Build index lần đầu / refresh: xem deploy/DEPLOY.md.
#
# Lưu ý: image KHÔNG chứa model HF — model được tải lúc runtime vào volume
# `var/hf` (HF_HOME). Không build artifacts lúc docker build (giữ image nhẹ,
# và artifacts thuộc về dữ liệu runtime, có phiên bản + được probe/activate).

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/var/hf \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app

# Chỉ copy file khai báo deps trước — tận dụng cache layer khi đổi code.
# CPU-only host: cài torch bản CPU trước để requirements không kéo wheel CUDA (image nhỏ hơn
# nhiều). Nếu triển khai GPU, bỏ dòng torch CPU và cài torch phù hợp CUDA.
COPY requirements-runtime.txt requirements-cpu-py312.lock requirements-torch-cpu-py312.txt ./
RUN pip install --no-cache-dir --no-deps --require-hashes -c requirements-cpu-py312.lock -r requirements-torch-cpu-py312.txt \
    && pip install --no-cache-dir -r requirements-runtime.txt -c requirements-cpu-py312.lock

# Freeze the signed security index along with the base image for reproducible upgrades.
RUN --mount=type=tmpfs,target=/var/lib/apt/lists <<'SH'
set -eu
echo 'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg check-valid-until=no] https://snapshot.debian.org/archive/debian-security/20261207T000000Z/ trixie-security main' > /tmp/security.list
apt_snapshot() { apt-get -o Dir::Etc::sourcelist=/tmp/security.list -o Dir::Etc::sourceparts=- "$@"; }
apt_snapshot -o APT::Update::Error-Mode=any update
printf '%s  %s\n' '3fe7c72f90d7c026cdf41da3f1e7f8f54d282d12377a4543743760d51c2a278e' /var/lib/apt/lists/*_InRelease | sha256sum -c -
DEBIAN_FRONTEND=noninteractive apt_snapshot -y --no-install-recommends upgrade
rm /tmp/security.list
SH

# Code + cấu hình + scripts vận hành. Eval/LTR chạy từ checkout với requirements-eval.txt,
# không nằm trong image serving (giảm size và attack surface).
COPY itlr ./itlr
COPY configs ./configs
COPY scripts ./scripts

# Smoke-import: bắt lỗi deps thiếu ngay lúc build image, không đợi khi chạy
RUN python -c "import itlr.api.server" \
    && python -c "import itlr.collect.runner; import itlr.indexv2; import itlr.versioning"

# Dữ liệu runtime (artifacts + SQLite crawl.db + HF cache) sống ngoài image.
# Chạy non-root: volume ./var trên host phải thuộc UID 10001 (xem deploy/DEPLOY.md).
RUN mkdir -p /app/var/artifacts /app/var/data/collect /app/var/hf \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin itlr \
    && chown -R itlr:itlr /app
USER itlr

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=300s --retries=3 \
  CMD python -c "import sys,urllib.request; \
r=urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=8); \
sys.exit(0 if r.status==200 else 1)" || exit 1

CMD ["uvicorn", "itlr.api.server:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]
