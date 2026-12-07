# HTTP API và route Web

Hai bề mặt HTTP: **API Python** (FastAPI, cổng 8000) và **Web** (Express, cổng 3000).
Web gọi API qua HTTP nội bộ; client cuối chỉ nên đi qua Web/Caddy.

## 1. API Python (`itlr/api/server.py`)

Base URL local: `http://127.0.0.1:8000`. OpenAPI: `/docs`, `/openapi.json`.
Một worker (`--workers 1`); rate limit lưu trong RAM theo IP.

### Endpoint

| Method | Path | Auth | Mô tả |
|---|---|---|---|
| GET | `/live` | — | liveness, luôn `{"status":"ok"}` |
| GET | `/ready` | — | readiness tường minh: engine đã nạp artifacts, số items, CF, fingerprint |
| GET | `/health` | — | readiness (tương thích): cùng payload `/ready` |
| GET | `/metrics` | token nếu có cấu hình, ngược lại chỉ loopback | Prometheus text: đếm request, latency TB/max theo route |
| POST | `/api/search` | rate `SEARCH` (120/phút mặc định) | tìm kiếm lai |
| POST | `/api/chat` | rate `CHAT` (30/phút) | chat non-stream (sync) |
| POST | `/api/chat/stream` | rate `CHAT` | chat SSE |
| POST | `/admin/reload` | `X-Admin-Token` + rate `ADMIN` (10/phút) | nạp lại artifacts sau activate |
| GET | `/api/personas` | — | danh sách persona; 503 nếu thiếu CF model |
| POST | `/api/for-you` | — | gợi ý theo persona; 503 nếu thiếu CF model |
| GET | `/api/suggested` | — | gợi ý catalog |
| GET | `/` | — | thông tin/health rút gọn cho UI tĩnh phụ |

Rate limit đọc lại mỗi request: `ITLR_RATE_SEARCH_PER_MIN`, `ITLR_RATE_CHAT_PER_MIN`,
`ITLR_RATE_ADMIN_PER_MIN` (`0` = tắt bucket đó). Vượt ngưỡng → `429` + `Retry-After`.
Client IP lấy từ kết nối trực tiếp; chỉ tin `X-Forwarded-For` khi peer nằm trong
`ITLR_TRUSTED_PROXIES`. Ngoài rate/phút còn có trần request đang xử lý đồng thời
(`ITLR_CONCURRENCY_SEARCH`, `ITLR_CONCURRENCY_CHAT`; mặc định 16/8) → `429` khi đầy.
Thân request tổng tối đa 512 KiB và field lạ bị từ chối (`422`).

### Request/response

**`POST /api/search`**

```json
{"query": "docker volumes", "type": "Tài liệu", "min_pct": 84}
```

- `query`: 1–500 ký tự; `type`: `"Khóa học" | "Tài liệu"` (giá trị khác bị bỏ qua);
  `min_pct`: 0–100, mặc định 84.
- Trả `{"results":[{"item_id","title","type","category","description","topics",
  "instructor","platform","link","origin","crawl_license","crawl_lang","crawl_hash",
  "source_updated_at","source_fetched_at","level","score","chunk_id","excerpt"}]}`.
- Với index V2, `evidence_kind=source_text` chỉ đoạn nguồn. Kết quả bổ sung từ
  tiêu đề và metadata đạt cùng ngưỡng có `evidence_kind=catalog_metadata` và `chunk_id=null`.
- Với đúng hai bước nối bằng `, sau đó ` hoặc `, then `, search tìm câu đầy đủ trước.
  Nếu câu đầy đủ có kết quả và mỗi vế có ít nhất ba từ, search thử thêm từng vế
  với cùng bộ lọc loại và `min_pct`. Khi cả hai vế có kết quả, danh sách ưu tiên
  hit đầu của câu đầy đủ rồi hit đầu của mỗi vế, loại trùng theo item và trả tối đa
  tám mục. `score` của mỗi mục thuộc lượt tìm đã chọn excerpt đó. Nếu một vế rỗng
  hoặc backend tạm thời không khả dụng ở lượt bổ sung, API trả kết quả câu đầy đủ.

**`POST /api/chat`** — `{"message": "...", "history": [{"role":"user","content":"..."}]}`;
`message` ≤2000 ký tự, tối đa 20 lượt history, mỗi content ≤4000 ký tự. Trả JSON kết quả
chat (`response`, `intent`, `sources`, `recommendations`, `generation_mode`,
`citation_validation`, …). Lỗi tầng chatbot/LLM → `503` với `intent="error"`.

**`POST /api/chat/stream`** — cùng body; trả `text/event-stream`, mỗi frame:

```
data: {"type":"sources","sources":[...]}

data: {"type":"meta","intent":"...","generation_mode":"llm_extractive"}

data: {"type":"final","response":"...","sources":[...],"citation_validation":{...}}

data: {"type":"done"}
```

- `text` (nếu có) là **provisional**; chỉ `final` là kết quả đã qua xử lý.
- `done` chỉ đóng stream, không chứng minh thành công; lỗi giữa stream phát frame
  `{"type":"error",...}` rồi `final` mode `error` và `done`.
- Citation: `final.citation_validation.status` (`valid|missing|invalid`) và
  `evidence_binding` (`verbatim` ở chế độ `llm_extractive`).

**`POST /admin/reload`** — header `X-Admin-Token` phải khớp `ITLR_ADMIN_TOKEN`; env rỗng
⇒ endpoint tắt (403). Trả fingerprint mới. Reload nạp engine trước khi swap; lỗi giữ engine cũ.

**`GET /health`** ví dụ payload (số items/version chỉ minh họa, không phải inventory hiện tại):

```json
{"status":"ok","engine":"ready","cf":false,"items":118,
 "artifacts":{"version":"docker-a","manifest_sha256":"29098b37…","catalog_sha256":"8f020b76…"}}
```

`artifacts` chỉ đổi sau reload thành công; đây là fingerprint của engine đang phục vụ,
không phải nội dung `CURRENT.json`. Thiếu artifacts/model → `503`.

### Agent học tập (`itlr/api/agent_routes.py`)

Các route **stateless**: Web giữ trạng thái bền vững và quyền; API chỉ đề xuất/phân tích.
Rate bucket `AGENT` (mặc định 20/phút) + trần chạy đồng thời 4; body vẫn bị giới hạn 512 KiB
và field lạ bị từ chối.

| Method | Path | Mô tả |
|---|---|---|
| GET | `/api/agent/capabilities` | dự án MVP, số mốc/nhiệm vụ, giới hạn, danh sách tool |
| POST | `/api/agent/plan` | sinh kế hoạch 5 mốc/10 nhiệm vụ từ mục tiêu + đầu vào |
| POST | `/api/agent/evaluate` | rubric tất định trên bài nộp; **không chạy code** |
| POST | `/api/agent/coach` | trả lời/gợi ý theo nhiệm vụ, có retrieval + citation |

Mọi response là envelope:

```json
{"ok": true, "result": {"...": "..."}, "error": null,
 "steps": [{"seq":1,"tool":"analyze_submission","status":"succeeded",
            "duration_ms":4,"summary":"","error_code":""}]}
```

Lỗi tool/timeout trả `ok:false`, `result:null`, `error.code` (`tool_timeout`,
`tool_failed`, `run_timeout`) và HTTP `502/504`; không có kết quả một phần.
Kết quả đánh giá luôn có `execution: "not_run"` và `analysis_mode` (`static_ast|pattern|text`).
Tiêu chí thiếu bằng chứng là `unknown` và chặn `passed`. Xem
[AGENT_JOURNEY](AGENT_JOURNEY.md) để biết state machine và giới hạn.

## 2. Web (`web/src/`)

Base URL local: `http://localhost:3000`.

### Health

| Path | Ý nghĩa |
|---|---|
| `GET /health` | liveness process |
| `GET /ready` | 200 khi schema sẵn sàng, hết publication đang chờ, catalog crawl khớp engine và release đã sync. Khi phụ thuộc lỗi hoặc lệch dữ liệu, trả 503. |

### Xác thực và CSRF

- Đăng nhập đặt cookie JWT tên `token` (`HttpOnly`, `SameSite=Lax`, `Secure` khi
  `NODE_ENV=production`). Không có API token dạng bearer cho trình duyệt.
- Cookie `csrf` (không HttpOnly) sinh theo phiên; request ghi phải gửi lại giá trị qua
  header `x-csrf-token` hoặc field `_csrf`. Thiếu/sai → 403.
- Giới hạn: 300 request/phút/IP toàn cục; 20 lần/15 phút cho login/register/reset
  (bỏ qua request thành công).

### Nhóm route

| Nhóm | Ví dụ |
|---|---|
| Auth | `GET/POST /login`, `/register`, `/forgot`, `/reset/:token`, `/account`, `POST /logout`, `POST /account/logout-all` |
| Trang | `/`, `/search`, `/courses/:id`, `/dashboard`, `/blog`, `/chat`, `/learning`, `/journey` |
| Học tập | `POST /api/learning/diagnostic`, `POST /api/learning/progress` |
| Hành trình dự án | `POST /api/journey/start`, `POST /api/journey/tasks/:id/submit`, `POST /api/journey/tasks/:id/chat`, `POST /api/journey/runs/:id/cancel` |
| Chat | `POST /api/chat`, `POST /api/chat/stream` (SSE), `GET /api/conversations`, `DELETE /api/conversations/:id` |
| Tài liệu | `POST /api/courses/:id/attachments`, `GET /api/download/:id`, `GET /api/attachment/:id/text`, `DELETE /api/attachments/:id` |
| Cộng đồng | `POST /api/posts/:id/like`, `POST /api/posts/:id/comments`, `POST /api/friends/request`, `GET /api/messages/:userId` |
| Quản trị | `/admin/login`, `/admin/`, `GET /admin/pending`, `POST /admin/lessons/:id/approve`, `POST /admin/user/:id/role` |

Upload: chỉ nhận ảnh raster (PNG/JPEG/GIF/WebP) hoặc PDF, có kiểm chữ ký và kích thước
(≤20 MB tổng); nội dung lạ bị từ chối `415` và buffer bị zero. Đây là kiểm tra định dạng,
không phải antivirus.

### Contract SSE ở Web

Web chuyển tiếp stream của API và **chỉ lưu final** khi nhận đủ `final` + `done` và EOF
sạch. Event đến sau `done`, stream bị cắt hoặc final thiếu `done` không được coi là hoàn
tất; partial/provisional không được lưu thành câu trả lời.

## 3. Giới hạn chung

- Một worker/replica mỗi service: limiter, presence và khóa artifacts đều trong process
  hoặc file local. Không scale ngang nếu chưa thay cơ chế.
- Không có CORS mở; Web gọi API qua mạng nội bộ. Nếu tách host, cần TLS và proxy tin cậy
  tường minh ([PRODUCTION](../deploy/PRODUCTION.md)).
- Không log body chat, cookie, token hay nội dung tệp.

### Lựa chọn dự án

`POST /api/agent/plan` nhận `project_slug`: `auto` (mặc định), `expense-api` hoặc `deploy-app`. Response luôn trả slug đã chọn. Auto nhận diện deploy/deployment, triển khai, Docker và DevOps; các mục tiêu khác dùng mẫu API hiện có, chưa hỗ trợ sinh dự án tùy ý.

Web `POST /api/journey/start` nhận `project_slug` tùy chọn và `track` (`python` hoặc `devops`). Quiz phải khớp dự án; mismatch trả 400 trước khi tạo run. Slug response không khớp yêu cầu trả 502, không thay kế hoạch cũ. `/journey?new=1` mở form tạo lại; bản cũ được supersede khi bản mới lưu thành công. Rubric deploy review tài liệu tĩnh, không thực thi cấu hình hay chứng minh deploy thành công.
