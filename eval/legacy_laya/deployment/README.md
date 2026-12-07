> Archive: chỉ tái lập POC Laya lịch sử. Serving hiện tại dùng [Typesafe Jev](../../../docs/JEV_DECISION.md). Các lệnh dưới đây không phải hướng dẫn triển khai hiện hành.

# Laya/Ollaya sidecar — POC (không production)

Pin trong `manifest.json`. Trạng thái: **NO-GO cho assist**; cấu hình này chỉ để tái lập
đo lường. Không dùng làm dịch vụ production.

## Đã chạy thật trên host POC (Linux, 8 core, không GPU)

```bash
# 1) Ollaya v0.18.0 + SHA256
curl -fsSL -o /tmp/ollaya.tar.zst \
  https://github.com/ollaya-dev/ollaya/releases/download/v0.18.0/ollaya-linux-amd64.tar.zst
echo "9d1d13cc16437a2748e1cc7af7e98cc31a5dea23a9cd82705f374abf49d7b084  /tmp/ollaya.tar.zst" \
  | sha256sum -c -
mkdir -p ~/.cache/itlr-laya-poc/ollaya
tar --zstd -xf /tmp/ollaya.tar.zst -C ~/.cache/itlr-laya-poc/ollaya

# 2) Model (683.340.362 bytes; digest 2840506e…d384eb)
export OLLAYA_MODELS=~/.cache/itlr-laya-poc/models
~/.cache/itlr-laya-poc/ollaya/bin/ollaya pull laya:multilingual
~/.cache/itlr-laya-poc/ollaya/bin/ollaya serve
```

Server POC:

```bash
export OLLAYA_MODELS=~/.cache/itlr-laya-poc/models
export OLLAYA_HOST=127.0.0.1:11435
export OLLAYA_READ_ONLY=1
export OLLAYA_DEVICE=cpu
export OLLAYA_THREADS=4
export OLLAYA_MAX_LOADED_MODELS=1
export OLLAYA_MAX_QUEUE=8
export OLLAYA_KEEP_ALIVE=30m
export OLLAYA_API_KEY="$(openssl rand -hex 24)"   # không ghi vào repo/log
~/.cache/itlr-laya-poc/ollaya/bin/ollaya serve
```

Kiểm tra pin:

```bash
curl -s -H "Authorization: Bearer $OLLAYA_API_KEY" http://127.0.0.1:11435/api/tags
# digest phải là 2840506e1f978aeb696a6f84af43ecc7fca95754cb63a67bafe6132532d384eb
```

## Cấu hình ITLR

```bash
ITLR_DECISION_MODE=off                 # off | shadow | assist; POC kết luận giữ off
ITLR_DECISION_URL=http://127.0.0.1:11435
ITLR_DECISION_MODEL=laya:multilingual
ITLR_DECISION_DIGEST=2840506e1f978aeb696a6f84af43ecc7fca95754cb63a67bafe6132532d384eb
ITLR_DECISION_API_KEY=<key>
ITLR_DECISION_TIMEOUT_MS=350
ITLR_DECISION_QUEUE_WAIT_MS=50
ITLR_DECISION_CACHE_SIZE=256
ITLR_DECISION_CACHE_TTL_S=300
ITLR_DECISION_CIRCUIT_FAILS=5
ITLR_DECISION_CIRCUIT_COOLDOWN_S=30
ITLR_DECISION_CALIBRATION=configs/decision_calibration.json
```

`ITLR_DECISION_MODEL` phải khớp model đã pull; digest lấy từ `/api/tags` và so với pin.
Sai digest → runtime tắt decision (fallback baseline).

## Docker (mẫu, CHƯA verify trong POC)

```bash
cd eval/legacy_laya/deployment
export OLLAYA_API_KEY="$(openssl rand -hex 24)"
docker compose build
# seed model vào volume trước khi bật read-only:
docker run --rm -v laya-poc_laya-models:/models \
  -e OLLAYA_MODELS=/models --entrypoint /opt/ollaya/bin/ollaya \
  itlr-ollaya-poc:0.18.0 pull laya:multilingual
docker compose up
```

Chưa chạy build/compose trong POC; không tuyên bố image đã verify. Nếu dùng, kiểm tra
`/api/tags` digest và `OLLAYA_READ_ONLY=1` trước khi cho API trỏ tới.

## Rollback

1. `ITLR_DECISION_MODE=off` — baseline ngay, không sửa dữ liệu.
2. Xoá cache trong process (restart API) hoặc đổi `calibration_version`.
3. Dừng sidecar; baseline vẫn chạy vì mọi lỗi decision đều fallback.
4. Model/image rollback theo `manifest.json` (digest + SHA256).

## Giới hạn đã đo

- Warm p50/p95: 480/512ms (4 threads), 449/486ms (8 threads) → vượt mục tiêu 350ms.
- Cold load: 4.2–4.5s; RSS sidecar ~1.9–2.0GB.
- Timeout 350ms: 5/7 request timeout rồi circuit mở; coverage 0.
- 350ms timeout không dừng forward pass: CPU sidecar tăng sau khi client ngắt.
- Engine ITLR (E5 + artifacts) max RSS 2.6GB; không đủ RAM để chạy đồng thời sidecar
  trên host POC (available 1.5–3.4GB) → chưa đo end-to-end assist thật.
