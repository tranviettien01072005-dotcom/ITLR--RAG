# Cài đặt local và vòng đời dữ liệu

Hướng dẫn cho **ITLR–RAG | Intelligent IT Learning Platform** trên Linux local: cài đặt,
cấu hình, nạp dữ liệu, build/probe/activate index, chạy API + Web, xử lý sự cố. HTTPS/Compose
một host: [PRODUCTION](PRODUCTION.md). Kiến trúc: [ARCHITECTURE](../docs/ARCHITECTURE.md).

Giới hạn hiện hành: một worker/replica mỗi service, local filesystem, khóa file Linux.
Restart container **không** tự migrate/seed/activate.

**Docker full stack local** (Web + API + PostgreSQL + Ollama/Qwen): dùng
[`compose.local.yml`](../compose.local.yml) và hướng dẫn trong
[Docker Compose local](#docker-compose-local). Production TLS: [PRODUCTION](PRODUCTION.md).
Root `docker-compose.yml` chỉ còn API + refresh job (legacy), không phải full stack.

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
cd web
npm ci
cp .env.example .env
```

Root `.env.example` là tài liệu cấu hình; lệnh Python không tự nạp `.env`. Nếu muốn dùng
file local, source có chủ đích:

```bash
cp .env.example .env    # điền giá trị
set -a; . ./.env; set +a
```

Không source file `.env` từ nguồn không tin cậy.

## Cấu hình

### Python / API

| Biến | Mặc định / ý nghĩa |
|---|---|
| `ITLR_ARTIFACTS_DIR` | override thư mục artifacts: có thể trỏ **root có `CURRENT.json`** (tự resolve version) hoặc **version/staging phẳng** có `MANIFEST.json`; mặc định `var/artifacts` |
| `ITLR_ITEMS_CSV`, `ITLR_INTERACTIONS_CSV` | override CSV catalog/interactions |
| `ITLR_REQUIRE_ARTIFACT_MANIFEST=1` | kiểm SHA256 inventory trước khi nạp pickle |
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

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY \
  HF_HOME="$PWD/var/hf" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  ITLR_LLM_LOCAL_ONLY=0 USE_OLLAMA=0 DISABLE_RERANKER=1 \
  .venv/bin/python scripts/build_all_v2.py --real-only --no-activate
```

- `--real-only` chỉ lấy nguồn thật; bỏ cờ có thể ghép legacy synthetic.
- `--with-cf` sinh interactions synthetic và CF (tùy chọn; thiếu CF thì personas/for-you 503).
- `--online` chỉ khi chủ động cho phép tải model.
- Tên CLI V2 giữ vì tương thích; builder lưu chunk vectors cho đường V3.

Probe kiểm cấu trúc, hàng/cột, NaN, norm, ID, self-retrieval và nạp engine trong subprocess;
kết quả trong `MANIFEST.json` là kiểm tra kỹ thuật, không phải đánh giá chất lượng.

Sau khi build/activate, **đồng bộ catalog Web** — bỏ bước này thì item mới có trong search/chat
nhưng PostgreSQL chưa có row, người dùng bấm khóa học sẽ nhận 404:

```bash
.venv/bin/python scripts/export_web_catalog.py --refresh   # merge, giữ row cộng đồng
.venv/bin/python scripts/verify_web_catalog.py             # fail nếu thiếu id/link sai
cd web && npm run sync                                    # upsert PostgreSQL, không xóa enrollment
```

`--refresh` cập nhật row crawl, thêm item mới, giữ row cộng đồng do Web append và bỏ row crawl
cũ khỏi CSV (PostgreSQL không xóa row). `scripts/refresh_pipeline.py` tự chạy export + verify sau
build; native CLI có thể thêm `--sync-web` khi có `DATABASE_URL`, Node/npm và Web dependencies
trong cùng môi trường. Image API chỉ có Python; dùng Web container để sync. Audit link nguồn
(HTTP status/redirect/robots/404) chạy riêng vì cần mạng:

```bash
.venv/bin/python scripts/audit_source_links.py --csv var/data/web_items.csv --limit 50 --json /tmp/link-audit.json
```

Activate version đã probe (không có `--no-activate` thì builder tự activate sau probe):

```python
from itlr import versioning
versioning.activate(version="TEN_VERSION_DA_PROBE")
```

Sau đó reload API:

```bash
curl -fsS -X POST http://127.0.0.1:8000/admin/reload -H "X-Admin-Token: $ITLR_ADMIN_TOKEN"
```

`/health` trả `artifacts.version` + `manifest_sha256` của engine đang phục vụ; reload lỗi giữ
engine cũ. Rollback: `versioning.rollback()` + reload. Không đọc `CURRENT.json` thay cho
fingerprint engine.

## Chạy API và Web

Model local: [LOCAL_MODELS](LOCAL_MODELS.md). API một worker, loopback, không proxy header
khi không có proxy tin cậy:

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY \
  HF_HOME="$PWD/var/hf" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  ITLR_LLM_LOCAL_ONLY=0 USE_OLLAMA=0 DISABLE_RERANKER=1 ITLR_REQUIRE_ARTIFACT_MANIFEST=1 \
  .venv/bin/python -m uvicorn itlr.api.server:app \
  --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

Database Web (chỉ với DB đích đã kiểm tra):

```bash
cd web
npm run migrate
cd ..
.venv/bin/python scripts/export_web_catalog.py
cd web
npm run seed      # upsert, không reset enrollment
npm run build
npm start         # hoặc npm run dev
```

`npm run sync` để đồng bộ catalog về sau. Exporter mặc định từ chối đích đã tồn tại; dùng `--refresh` để merge có khóa và giữ
tài liệu cộng đồng. Sync không cung cấp transaction xuyên CSV/SQLite/PostgreSQL.

## Refresh định kỳ

`scripts/refresh_pipeline.py` chạy crawl → build khi có thay đổi → activate sau probe;
`--no-build` chỉ crawl. Không có cờ `--real-only`, dùng `ITLR_REAL_ONLY=1`. CLI dùng pipeline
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
| Bấm khóa học bị 404 dù search thấy item | catalog Web chưa sync sau build: chạy `export_web_catalog.py --refresh`, `verify_web_catalog.py`, `npm run sync`; DB cũ không tự xóa enrollment |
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
docker compose --env-file .env.docker -f compose.local.yml build
docker compose --env-file .env.docker -f compose.local.yml up -d postgres
docker compose --env-file .env.docker -f compose.local.yml run --rm --no-deps web node dist/db/migrate.js
docker compose --env-file .env.docker -f compose.local.yml run --rm --no-deps web node dist/db/sync-courses.js
docker compose --env-file .env.docker -f compose.local.yml up -d
docker compose --env-file .env.docker -f compose.local.yml exec ollama ollama pull qwen2.5:3b
```

Lệnh trên dùng `var/` hiện có (artifacts + `var/data/web_items.csv`) và quyền bind mount
phù hợp UID container. Máy mới chưa có dữ liệu:
làm mục **Dữ liệu và index** trước, rồi migrate/sync. Mở **http://localhost:3000**.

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

Chỉ dùng nguồn thật trong `configs/collect.sources.json`; không tạo URL/nội dung giả. Crawl và
build chạy trong container API để dùng đúng dependencies:

```bash
dc() { docker compose --env-file .env.docker -f compose.local.yml "$@"; }
dc run --rm api python scripts/collect_data.py --sources help   # xem nguồn được phép
dc run --rm api python scripts/collect_data.py                  # ghi var/data/collect/crawl.db
dc run --rm api python scripts/build_all_v2.py --real-only --online  # cho phép tải model lần đầu
```

Lần đầu `build_all_v2` tải E5 vào `var/hf` (mount), cần mạng; các lần sau dùng cache. Probe fail
thì index cũ giữ nguyên. Nếu artifacts đã có trong `var/artifacts`, bỏ qua bước build; chỉ cần
reload khi vừa activate: `curl -X POST localhost:8000/admin/reload -H "X-Admin-Token: $ITLR_ADMIN_TOKEN"`.

Sau khi index đổi, đồng bộ catalog Web (nếu bỏ qua, bấm khóa học sẽ 404):

```bash
dc run --rm api python scripts/export_web_catalog.py --refresh
dc run --rm api python scripts/verify_web_catalog.py
```

### 4. PostgreSQL: migrate và nạp catalog

```bash
dc run --rm --no-deps web node dist/db/migrate.js        # schema.sql, idempotent
dc run --rm --no-deps web node dist/db/sync-courses.js   # upsert từ ITEMS_CSV, giữ enrollment
```

Không có `tsx` trong runtime image nên dùng `node dist/db/*.js`, không dùng `npm run migrate`.
`sync-courses` upsert theo `item_id`, **không xóa** khóa học/enrollment đang có.

### 5. Khởi động và kiểm tra

```bash
dc up -d
dc ps
curl -fsS http://127.0.0.1:8000/health        # engine ready, items, fingerprint artifacts
curl -fsS http://127.0.0.1:3000/health        # Web liveness
curl -fsS http://127.0.0.1:3000/ready         # PostgreSQL sẵn sàng
```

`/health` API chỉ đổi `artifacts.version/manifest_sha256` sau reload thành công. API healthcheck
có `start-period` 300s (nạp E5 lần đầu có thể lâu); Web chỉ khởi động khi PostgreSQL healthy và
API healthy.

### 6. Cập nhật dữ liệu

```bash
dc run --rm -e ITLR_API_URL= api python scripts/refresh_pipeline.py --force-build &&
  dc run --rm --no-deps web node dist/db/sync-courses.js &&
curl -fsS -X POST http://127.0.0.1:8000/admin/reload -H "X-Admin-Token: $ITLR_ADMIN_TOKEN"
```

`refresh_pipeline.py` tự export và verify sau build. Lệnh trên để API reload ở bước cuối,
sau khi Web đồng bộ PostgreSQL thành công. Nạp `ITLR_ADMIN_TOKEN` vào shell từ cấu hình
được cấp trước khi chạy. Sync chạy ở Web container vì image API thiếu Node/npm.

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
| API 503, log `VersionError`/manifest | thiếu artifacts/probe hoặc manifest SHA sai: build/probe/activate lại; `ITLR_REQUIRE_ARTIFACT_MANIFEST=1` cố ý fail-closed |
| API 503 sau khi activate | chưa reload: `POST /admin/reload` với token, hoặc `dc restart api`; kiểm `artifacts` fingerprint |
| Bấm khóa học 404 | PostgreSQL chưa có item mới: `export_web_catalog.py --refresh` → `verify_web_catalog.py` → `sync-courses` |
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
