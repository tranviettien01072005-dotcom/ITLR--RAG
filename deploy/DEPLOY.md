# Cài đặt local và vòng đời dữ liệu

Hướng dẫn native dùng Linux, filesystem local và một worker mỗi service. Với Docker,
dùng runbook Compose cho Web, API, PostgreSQL và Ollama. Migrate và publish là hai
bước tường minh trong cả hai cách chạy. [Docker Compose local](#docker-compose-local) ·
[HTTPS một host](PRODUCTION.md) · [Kiến trúc](../docs/ARCHITECTURE.md)

## Thành phần

| Thành phần | Địa chỉ local | Yêu cầu |
|---|---|---|
| Web Express/TypeScript/EJS | `http://localhost:3000` | Node.js 22, PostgreSQL |
| API FastAPI | `http://127.0.0.1:8000` | Python ≥3.11 (đã kiểm với 3.14.4), artifacts + model cache |
| PostgreSQL | theo `DATABASE_URL` | database + credentials riêng |
| Ollama (tùy chọn) | `http://127.0.0.1:11434` | model generation local |

Checkout mới không tự có `var/`, model hay database. Login render được không chứng minh
RAG hay DB đã sẵn sàng.

Container API chạy non-root (UID/GID `10001`). Trước khi `docker compose -f
compose.production.yml up`, tạo và chown thư mục runtime trên host:
`install -d -o 10001 -g 10001 var var/data var/data/collect var/hf`. Không dùng
`chmod 777`; quyền ghi chỉ thuộc UID của container.

## Cài đặt

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd web && npm ci && cp -n .env.example .env)
```

Root `.env.example` là tài liệu cấu hình; lệnh Python không tự nạp `.env`. Nếu muốn dùng
file local, source có chủ đích:

```bash
cp .env.example .env    # điền giá trị
set -a; . ./.env; set +a
```

Chạy các lệnh tiếp theo từ repo root. Điền các biến Web ở mục bên dưới cho DB local đã chọn.
Đặt cùng `DATABASE_URL` trong môi trường của coordinator. Web đọc `web/.env` khi chạy từ
`web/`. Chỉ source file môi trường do bạn quản lý.

## Cấu hình

### Python / API

| Biến | Mặc định / ý nghĩa |
|---|---|
| `ITLR_ARTIFACTS_DIR` | root có `CURRENT.json` hoặc thư mục release trong `versions/` có `MANIFEST.json`; mặc định `var/artifacts` |
| `ITLR_ITEMS_CSV`, `ITLR_INTERACTIONS_CSV` | override CSV catalog/interactions |
| `ITLR_QDRANT_URL`, `ITLR_QDRANT_API_KEY` | URL Qdrant (native mặc định `http://127.0.0.1:6333`) và khóa tùy cấu hình. API luôn kiểm SHA256 artifact manifest trước khi nạp pickle |
| `ITLR_ADMIN_TOKEN` | bảo vệ `/admin/reload` và `/metrics`; rỗng ⇒ tắt (403) |
| `DEEPSEEK_API_KEY`, `DEEPSEEK_MODEL`, `DEEPSEEK_BASE_URL` | cloud provider ưu tiên khi không ép local; cần quyền gọi trả phí |
| `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL` | provider OpenAI-compatible |
| `ITLR_LLM_LOCAL_ONLY=1` hoặc `USE_OLLAMA=1`; `OLLAMA_MODEL`, `OLLAMA_BASE_URL`, `OLLAMA_TIMEOUT` | ép generation local; bỏ qua cloud key; timeout hữu hạn dương |
| `EMBEDDING_MODEL`, `RERANKER_MODEL`, `DISABLE_RERANKER` | preset E5/BGE và reranker |
| `ITLR_EVIDENCE_EXCERPT_CHAR_BUDGET` | giới hạn prompt view mỗi chunk; mặc định `None` ([ADR-013](../docs/decisions/ADR-013-evidence-excerpt-budget.md)) |
| `ITLR_RATE_SEARCH_PER_MIN`, `ITLR_RATE_CHAT_PER_MIN`, `ITLR_RATE_ADMIN_PER_MIN` | rate limit theo IP; `0` = tắt bucket |
| `HF_HOME`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` | cache và chế độ offline của model |
| `ITLR_REAL_ONLY=1` | refresh pipeline chỉ dùng nguồn thật |

### Web

| Biến | Yêu cầu |
|---|---|
| `DATABASE_URL` | PostgreSQL URL, mật khẩu riêng, không dùng mặc định phổ biến |
| `JWT_SECRET` | ≥32 ký tự, ngẫu nhiên |
| `ADMIN_PASSCODE` | ≥16 ký tự, ngẫu nhiên |
| `APP_ORIGIN` | origin tuyệt đối; production bắt buộc HTTPS |
| `RECOMMENDER_URL` | `http://127.0.0.1:8000` (local) / `http://api:8000` (Compose) |
| `PORT`, `WEB_CONCURRENCY=1`, `TRUSTED_PROXIES` | một worker; chỉ khai IP/CIDR proxy thật |
| `ITEMS_CSV` | đường dẫn CSV catalog (Compose: `/app/var/data/web_items.csv`) |
| `SMTP_*`, `RESET_TOKEN_TTL_MINUTES`, `RESET_EMAIL_COOLDOWN_SECONDS` | tùy chọn; thiếu SMTP thì không gửi email; cooldown chống spam reset (mặc định 60s) |

Sinh secret: `python3 -c 'import secrets; print(secrets.token_urlsafe(48))'` — không đưa
kết quả vào commit/log/report. Giữ `.env` 0600 và ngoài Git.

Áp dụng schema một lần trước khi đồng bộ catalog vào DB mới:

```bash
(cd web && npm run migrate)
```

## Nạp dữ liệu

Chọn import [snapshot curated hiện tại](../data/README.md) hoặc crawl có kiểm soát.

```bash
.venv/bin/python scripts/import_curated_snapshot.py
# hoặc
.venv/bin/python scripts/collect_data.py --sources help
.venv/bin/python scripts/collect_data.py
```

Crawler ghi `var/data/collect/crawl.db` + `last_run.json`; robots/rate limit không thay thế
việc kiểm giấy phép. Rolling feed không phải danh mục đầy đủ — không suy ra bài bị xóa chỉ
vì vắng mặt.

## Build, probe, activate

Refresh so fingerprint của nội dung và metadata catalog, gồm category override của nguồn.
Đổi category sẽ tạo candidate mới dù crawl báo không có tài liệu mới; cấu hình giới hạn
số trang crawl không tự làm thay đổi fingerprint của catalog hiện có.

Probe engine dùng title của một tài liệu trong candidate và yêu cầu kết quả chứa đúng
ID tài liệu đó. Đây là smoke check tải/search index, không thay benchmark chất lượng.
Import snapshot giữ metadata nguồn (platform, loại, cấp độ, category) theo cấu hình
curated; dùng cùng cấu hình nguồn khi so sánh catalog giữa bootstrap và release.

**Khởi tạo từ snapshot trên máy mới.** Sau khi nạp nguồn và chuẩn bị model cache,
chạy các lệnh dưới đây từ repo root khi API/Web chưa phục vụ và thư mục artifacts còn mới.
Builder probe rồi đặt version đầu tiên làm active. Coordinator xuất catalog của
chính version đó và ghi release vào PostgreSQL.

```bash
docker compose -p itlr-qdrant -f deploy/qdrant/compose.yaml up -d
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY \
  HF_HOME="$PWD/var/hf" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  ITLR_LLM_LOCAL_ONLY=0 USE_OLLAMA=0 DISABLE_RERANKER=1 \
  .venv/bin/python scripts/build_all_v2.py --real-only
env -u ITLR_API_URL .venv/bin/python scripts/refresh_pipeline.py --publish-current --sync-web
```

- Builder mặc định chỉ lấy nguồn thật. `--include-legacy` dành cho thử nghiệm offline.
- `--with-cf` sinh interactions synthetic và CF (tùy chọn; thiếu CF thì personas/for-you 503).
- `--no-activate` giữ candidate đã probe ở staging khi chỉ kiểm thử builder.
- `--online` chỉ khi chủ động cho phép tải model.
- Tên CLI V2 giữ vì tương thích; builder lưu chunk vectors cho đường V3.

Probe kiểm cấu trúc, hàng/cột, NaN, norm, ID và self-retrieval. Engine nạp collection
Qdrant theo hash của manifest và thử truy hồi trước khi publish. Với release đã có,
[nạp collection từ artifacts hiện hành](qdrant/README.md) trước khi chạy API.

Với Web/PostgreSQL, chạy coordinator từ checkout đã cài Web dependencies, đặt
`DATABASE_URL`, `JWT_SECRET` và `ADMIN_PASSCODE` theo môi trường đích. Khi API đang chạy,
đặt thêm `ITLR_API_URL` và `ITLR_ADMIN_TOKEN` để coordinator reload sau commit.

```bash
.venv/bin/python scripts/refresh_pipeline.py --sync-web
# Đồng bộ lại phiên bản active sau khi restore vào DB mới
.venv/bin/python scripts/refresh_pipeline.py --publish-current --sync-web
# Đưa cả PostgreSQL, CSV, snapshot và index về release trước
.venv/bin/python scripts/refresh_pipeline.py --rollback --sync-web
```

Mỗi release dùng catalog đã probe của candidate. PostgreSQL nhận cùng version và manifest
trước khi pointer của CSV/snapshot và `CURRENT.json` đổi. Receipt trong
`var/data/collect/last_refresh.json` giữ target qua restart. Chạy lại lệnh khi bị gián đoạn.
Các lệnh Docker tương ứng ở mục 6 bên dưới.

## Chạy API và Web

Model local: [LOCAL_MODELS](LOCAL_MODELS.md). API một worker, loopback, không proxy header
khi không có proxy tin cậy:

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY \
  HF_HOME="$PWD/var/hf" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  ITLR_LLM_LOCAL_ONLY=0 USE_OLLAMA=0 DISABLE_RERANKER=1 \
  .venv/bin/python -m uvicorn itlr.api.server:app \
  --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

Sau khi schema và release đã đồng bộ, chạy Web ở terminal riêng:

```bash
cd web
npm run build
npm start         # hoặc npm run dev
```

Các lần cập nhật sau dùng refresh có `--sync-web` để khóa và publish cùng release.
Sau lần đồng bộ release đầu tiên, `npm run sync` chỉ chấp nhận các hàng crawl khớp
release hiện hành. Dùng coordinator cho thay đổi metadata, rút tài nguyên hoặc rollback.

## Refresh định kỳ

`scripts/refresh_pipeline.py` chạy crawl → build khi có thay đổi → activate sau probe;
`--no-build` chỉ crawl. Với `--sync-web`, refresh giữ candidate ở staging đến khi
export, verify và sync PostgreSQL thành công rồi mới activate và reload. Refresh dùng chế độ chỉ lấy nguồn thật của builder. CLI dùng pipeline
lock, refresh parent dùng refresh lock — chỉ đúng cho writer dùng cùng cơ chế khóa trên Linux
local. Refresh phát hiện thay đổi content/metadata/membership/policy, giữ fingerprint lần
build thành công và retry khi build lỗi. Reload tự động cần `ITLR_API_URL` và
`ITLR_ADMIN_TOKEN`; thiếu cấu hình/lỗi thì trạng thái reload còn chờ, không chứng minh engine
đã nạp index mới. Bật timer/cron là hành động vận hành riêng.

## Xử lý sự cố

| Hiện tượng | Kiểm tra / hành động |
|---|---|
| `/login` 200 nhưng thao tác lỗi | `GET /ready`, credentials/schema PostgreSQL |
| API `/health` 503 | log lỗi artifacts/model; build/probe staging tin cậy, không thêm dữ liệu giả |
| `/api/personas`, `/api/for-you` 503 | `cf` trong `/health`; CF là tùy chọn |
| Admin reload 403 | `ITLR_ADMIN_TOKEN` đã đặt và header đúng; không bỏ auth |
| `/metrics` 403 | chưa đặt token thì chỉ loopback; đặt token thì phải gửi header |
| Model offline không nạp | `HF_HOME`, cache, quyền đọc; chỉ tải online có chủ đích |
| Stream dừng/citation lỗi | đọc `error`/`final`; provisional không phải đáp án; kiểm chunk id |
| Bấm khóa học bị 404 dù search thấy item | chạy coordinator với `--publish-current --sync-web` và kiểm readiness |
| Activate lỗi sau khi đổi pointer | đọc `CURRENT.json` + history trước khi retry |
| Upload 415 | chỉ PNG/JPEG/GIF/WebP/PDF, ≤20 MB, magic bytes đúng |
| TestClient treo trong sandbox | chạy ngoài sandbox theo quyền được cấp; không skip test |

## Giới hạn

- Không hỗ trợ nhiều host: limiter/presence trong RAM, khóa file local.
- Không có transaction xuyên artifacts ↔ PostgreSQL ↔ CSV; đổi index cần maintenance window.
- Docker/HTTPS/backup/Chrome là gate riêng: xem [PRODUCTION](PRODUCTION.md) và
  [certification](../reports/FINAL_E2E_CERTIFICATION.md).

## Docker Compose local

Các bước dưới là hướng dẫn vận hành, không phải lần kiểm chứng runtime mới.
Đọc từ repo root; chỉ migrate/build/activate trên môi trường đã chọn.


Stack local gồm **Web (3000) + FastAPI RAG (8000) + PostgreSQL 16 + Ollama/Qwen2.5:3b**,
HTTP trên loopback. Production (TLS/Caddy/image bất biến) dùng
[compose.production.yml](../compose.production.yml) theo [PRODUCTION](PRODUCTION.md).

Điều kiện: Docker Engine + Compose v2; dự trù RAM/đĩa theo embedding và model generation.
Ước lượng local trước đây là ≥8 GB RAM/≥15 GB đĩa cho Qwen 3B + E5, không phải capacity
guarantee. Lần chạy đầu cần mạng để tải model. Kiểm tra: `docker --version && docker compose version`.

### Bắt đầu với Docker

```bash
cp .env.docker.example .env.docker          # rồi thay mọi REPLACE_* (xem dưới)
dc() { docker compose --env-file .env.docker -f compose.local.yml -f compose.release.yml "$@"; }
dc build api web && dc build release
dc up -d --wait postgres qdrant
dc run --rm --no-deps web node dist/db/migrate.js
dc run --rm --no-deps api python -m scripts.provision_qdrant
dc run --rm --no-deps release --publish-current --sync-web
dc up -d --wait
dc exec ollama ollama pull qwen2.5:3b
```

Lệnh này dùng artifacts đã probe trong `var/`. Máy mới chưa có index làm mục 3 sau
migration, rồi mới khởi động các service. Mở **http://localhost:3000**.

### 1. Cấu hình `.env.docker`

```bash
cp .env.docker.example .env.docker
# thay REPLACE_WITH_openssl_rand_hex_16 (2 lần), _32, _24 bằng secret thật, ví dụ:
#   openssl rand -hex 16   → POSTGRES_PASSWORD, ADMIN_PASSCODE
#   openssl rand -hex 32   → JWT_SECRET
#   openssl rand -hex 24   → ITLR_ADMIN_TOKEN
chmod 600 .env.docker
```

Không commit `.env.docker` (đã gitignore). `POSTGRES_PASSWORD` chỉ dùng ký tự hex để không phải
URL-encode trong `DATABASE_URL`; đổi mật khẩu sau khi volume đã tạo **không** tự đổi mật khẩu
PostgreSQL — xem mục Backup/restore.

### 2. Ollama: container (mặc định) hoặc host

- **Container (mặc định):** service `ollama`, model lưu trong volume `ollama_models`; tải bằng
  `docker compose ... exec ollama ollama pull qwen2.5:3b` (khoảng vài GB). API gọi
  `http://ollama:11434`.
- **Host Ollama (tiết kiệm RAM, dùng model đã có):** chạy Ollama bind cả interface
  (`OLLAMA_HOST=0.0.0.0:11434 ollama serve`; mặc định `127.0.0.1` sẽ bị container từ chối), rồi:

  ```bash
  docker compose --env-file .env.docker -f compose.local.yml -f compose.host-ollama.yml up -d
  ```

  Override đặt `OLLAMA_BASE_URL=http://host.docker.internal:11434` và `host-gateway` (Linux).
  Model phải có sẵn trên host (`ollama list` thấy `qwen2.5:3b`).

`OLLAMA_TIMEOUT` mặc định 240s cho local; đây **không** phải SLO production — cold prompt trên
CPU vẫn có thể vượt 45s ([certification lịch sử §12](../reports/FINAL_E2E_CERTIFICATION.md)).

### 3. Dữ liệu và index (máy mới)

Sau khi PostgreSQL healthy và schema đã migrate, chạy release job. Job dùng Python
của image API và sync tool đã biên dịch của image Web. Hai image phải cùng checkout.
Compose dùng tên image mặc định `itlr-local-api` và `itlr-local-web`; nếu đặt tên image
riêng hãy cấu hình `API_IMAGE` và `WEB_IMAGE` khớp với các image vừa build. Image API chỉ
cài `requirements-runtime.txt`; eval/LTR chạy từ checkout với `requirements-eval.txt`.

```bash
dc run --rm --no-deps release --force-build --sync-web
```

Nguồn crawl lấy từ `configs/collect.sources.json`, cache model nằm tại `var/hf`.
Thêm `--online` khi được phép tải model lần đầu.

### 4. Schema PostgreSQL

```bash
dc run --rm --no-deps web node dist/db/migrate.js
```

Migration dùng schema của image Web. Release job thực hiện phần đồng bộ catalog.

### 5. Khởi động và kiểm tra

```bash
dc up -d
dc ps
curl -fsS http://127.0.0.1:8000/health        # engine ready, items, fingerprint artifacts
curl -fsS http://127.0.0.1:3000/health        # Web liveness
curl -fsS http://127.0.0.1:3000/ready         # Schema, publication và catalog khớp engine
```

`/health` API chỉ đổi `artifacts.version/manifest_sha256` sau reload thành công. API healthcheck
có `start-period` 300s (nạp E5 lần đầu có thể lâu); Web chỉ khởi động khi PostgreSQL healthy và
API healthy.

### 6. Cập nhật dữ liệu và rollback

Trong cửa sổ bảo trì, dừng traffic và hai server. Dùng cùng `dc` như mục Bắt đầu với Docker.

```bash
dc stop web api
dc run --rm --no-deps release --force-build --sync-web &&
  dc up -d --wait api web
curl -fsS http://127.0.0.1:3000/ready
```

Chỉ mở traffic khi Web `/ready` trả 200 với catalog đã nạp. Nếu publication lỗi, giữ
traffic đóng và chạy lại release job để hoàn tất receipt. Để rollback trong cửa sổ
bảo trì, thay `--force-build` bằng `--rollback` và giữ `--sync-web`. Các server khởi
động mới sẽ đọc release đã commit.

### 7. Backup và restore

```bash
mkdir -p backups && umask 077
dc exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "backups/db-$(date -u +%Y%m%dT%H%M%SZ).dump"
tar -czf "backups/var-$(date -u +%Y%m%dT%H%M%SZ).tgz" var
```

Restore vào **stack/DB mới** (không `pg_restore --clean` lên DB đang chạy): tạo database rỗng,
`pg_restore --exit-on-error`, rồi trỏ `DATABASE_URL` của Web vào DB đó và kiểm account/catalog.
Khôi phục `var/` (artifacts + `web_items.csv` + `hf`) vào checkout/staging riêng trước.

### 8. Dừng, khởi động lại, log

```bash
dc stop                         # giữ container + volume
dc up -d --force-recreate api web  # áp dụng env mới cho API và Web
dc down                         # xóa container, GIỮ volume (pgdata, ollama_models)
dc logs -f --tail=200 web api
# TUYỆT ĐỐI không dùng `dc down -v` trừ khi chủ động xóa toàn bộ DB/model
```

### 9. Troubleshooting

| Hiện tượng | Nguyên nhân / cách sửa |
|---|---|
| Web exit: `Thiếu biến môi trường JWT_SECRET` / `ADMIN_PASSCODE` | `.env.docker` chưa thay `REPLACE_*`; JWT ≥32 ký tự, passcode ≥16; `dc logs web` |
| Web `DATABASE_URL phải dùng credentials riêng` | mật khẩu còn `postgres/password/changeme`; đổi `POSTGRES_PASSWORD`, tạo lại volume nếu DB đã khởi tạo |
| `/ready` 503 / `ECONNREFUSED postgres` | PostgreSQL chưa healthy hoặc sai host: trong Compose dùng `postgres:5432`, không `localhost`; `dc ps`, `dc logs postgres` |
| API 503, log `VersionError`/manifest | thiếu artifacts đã probe hoặc manifest SHA sai: build/probe/activate lại |
| API 503, log Qdrant chưa sẵn sàng | kiểm URL, kết nối, log Qdrant và collection của đúng release |
| API 503 sau khi activate | chưa reload: `POST /admin/reload` với token, hoặc `dc restart api`; kiểm `artifacts` fingerprint |
| Bấm khóa học 404 | Chạy release job với `--publish-current --sync-web` và kiểm `/ready` |
| Thiếu embedding E5 / lỗi tải model | `var/hf` rỗng khi offline: bỏ `HF_HUB_OFFLINE`/`TRANSFORMERS_OFFLINE`, cho container tải lần đầu, hoặc mount cache có sẵn vào `/app/var/hf` |
| API không gọi được Ollama | trong Compose dùng `http://ollama:11434`; nếu Ollama ở host dùng `compose.host-ollama.yml`; kiểm `dc exec api python -c "import urllib.request;print(urllib.request.urlopen('http://ollama:11434/api/tags').status)"` |
| Cổng bị chiếm (3000/8000/5432/11434) | đổi `WEB_PORT`/`API_PORT`/`POSTGRES_PORT`/`OLLAMA_PORT` trong `.env.docker`; các cổng chỉ bind `127.0.0.1` |
| Qwen trả lời rất chậm/timeout | CPU-only prefill ~30–50s/prompt; tăng `OLLAMA_TIMEOUT` cho local, hoặc dùng hardware mạnh hơn |

### 10. Windows 11 (WSL2) và Ubuntu

**Ubuntu (Docker Engine + Compose plugin):**

```bash
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2
sudo usermod -aG docker "$USER"      # logout/login lại để có quyền
docker --version && docker compose version
```

**Windows 11:** cài WSL2 + Docker Desktop (bật "Use the WSL 2 based engine"), clone repo **trong
filesystem WSL** (ví dụ `~/ITLR--RAG`, không dùng `/mnt/c/...` để tránh chậm I/O), rồi chạy các
lệnh y hệt trong terminal WSL. Docker Desktop tự cung cấp `host.docker.internal` cho
`compose.host-ollama.yml`. Nếu file bị checkout CRLF, chạy `git config core.autocrlf input` và chỉ chuyển line endings của file cần thiết; giữ các thay đổi chưa commit.
Entrypoint Web đã tự gỡ CR cho script.

**Khởi động lại toàn bộ sau khi đã có dữ liệu/index** (một lệnh):

```bash
docker compose --env-file .env.docker -f compose.local.yml up -d
docker compose --env-file .env.docker -f compose.local.yml ps      # trạng thái + health
docker compose --env-file .env.docker -f compose.local.yml logs -f api web
docker compose --env-file .env.docker -f compose.local.yml stop    # giữ volume
```
