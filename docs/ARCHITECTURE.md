# Kiến trúc ITLR–RAG

Tài liệu này mô tả trách nhiệm và luồng dữ liệu của source hiện tại. Cách chạy nằm ở
[DEPLOY](../deploy/DEPLOY.md), HTTP/SSE contract ở [API](API.md), trạng thái kiểm chứng ở
[PROJECT_MEMORY](PROJECT_MEMORY.md). Sơ đồ không chứng minh một môi trường đã được triển khai.

## Thành phần và dependency

```mermaid
flowchart TB
    B[Browser] --> W[Express / TypeScript / EJS :3000]
    W --> PG[(PostgreSQL)]
    W -->|HTTP nội bộ| A[FastAPI :8000]
    A --> E[RecommenderEngine]
    E --> R[RetrievalService / ChunkIndex]
    E --> C[Chatbot / citation binding]
    C --> R
    C --> L[LLM client]
    A --> G[Agent: plan / static analysis / rubric / coach]
    G --> R
    G --> L
    C -->|optional, off mặc định| D[Decision POC]
    S[Nguồn được duyệt] --> I[Ingestion / SQLite]
    I --> BU[Catalog + chunking + embeddings]
    BU --> V[Staging + probe + manifest]
    V --> P[Atomic CURRENT.json]
    P --> RE[Admin reload]
    RE --> E
    PG -.->|snapshot, on-demand| Lake[(MinIO / DataLake tùy chọn)]
```

Web sở hữu phiên người dùng và dữ liệu bền vững; Python không ghi database Web.
Retrieval không phụ thuộc Express/PostgreSQL hay provider generation. Pipeline offline
không chạy ngầm trong HTTP request. Generation của ứng dụng ITLR đi qua `llm_client`;
Streamlit legacy trong `DataLake/` có đường riêng, ngoài primary production stack.

| Khu vực | Trách nhiệm |
|---|---|
| `web/src/app.ts`, `server.ts` | middleware, routes, static/view, startup và shutdown |
| `web/src/routes/`, `services/` | auth/quyền, HTTP orchestration, chat/SSE, learning, social, journey |
| `web/src/db/`, `config/` | PostgreSQL/schema/catalog upsert và cấu hình Web |
| `itlr/api/`, `engine.py` | validation, rate/concurrency limits, HTTP và snapshot engine |
| `itlr/retrieval/`, `core/chunks.py` | dense/BM25 retrieval, RRF, candidate/reranking và ngưỡng |
| `itlr/core/` | primitives và đường item retrieval legacy |
| `itlr/chatbot/` | query/intent, evidence, prompt, transport LLM và citation |
| `itlr/agent/` | kế hoạch MVP, review tĩnh, rubric tất định và coach |
| `itlr/decision/` | seam định tuyến thử nghiệm; off/shadow/assist, fallback baseline |
| `itlr/collect/`, `pipelines/` | thu thập có policy, chuẩn hóa/catalog, build artifacts |
| `itlr/versioning.py`, `locking.py`, `catalog_lock.py` | staging/pointer/history, khóa local và catalog writers |
| `itlr/config.py` | đường dẫn artifacts/data của Python |
| `scripts/`, `eval/` | entrypoint vận hành và đánh giá có chủ đích |
| `DataLake/`, `scripts/datalake_sync.py` | lakehouse tùy chọn và bridge snapshot/tài nguyên |
| `deploy/` | cấu hình mẫu và runbook local/single-host |

## Chat: từ browser đến câu trả lời đã lưu

1. Browser gửi `POST /api/chat/stream` qua Web với cookie phiên và CSRF.
2. `chat.handlers.ts` lấy history thuộc user, gọi API bằng `services/recommender.ts`.
3. FastAPI validate, giới hạn tần suất/request đồng thời rồi gọi engine.
4. Chatbot xử lý guard, query/intent và follow-up; gate và retrieval dùng vector đúng
   query. Retrieval trả chunk có provenance; generation chọn bằng chứng hoặc dùng template.
5. Engine bind/validate citation. SSE có `sources`, `meta`, `text` provisional, `final`,
   `done`. `services/chat-stream.ts` chỉ chấp nhận chuỗi hoàn chỉnh và EOF sạch.
6. Web lưu kết quả cuối trong transaction thuộc đúng user và render Markdown đã kiểm soát.
   Hủy request/lỗi stream không được lưu response một phần thành công.

`llm_extractive` chọn chunk ID rồi bind excerpt nguyên văn. Citation validity/verbatim
không chứng minh entailment. Ngưỡng, modes và fallback chi tiết: [RAG](RAG.md).

## Journey: quyền ghi và quyền đánh giá

Web giữ `learning_plans`, tasks/submissions, runs/steps và task messages trong PostgreSQL.
Mỗi transition kiểm user, idempotency và điều kiện trong transaction. Python `/api/agent/*`
trả envelope kết quả; rubric tất định quyết định tiêu chí pass/fail/unknown, LLM chỉ soạn
phản hồi. Review là `static_ast|pattern|text`, `execution=not_run`; không chạy code người học.
Web kiểm lại kết quả trước khi mở task kế tiếp. State machine và giới hạn ở
[AGENT_JOURNEY](AGENT_JOURNEY.md).

Decision POC chỉ đề xuất nhãn khi rule chưa giải quyết, không có quyền đổi rubric, dữ liệu
hay tool permission. `ITLR_DECISION_MODE=off` là baseline; kết quả POC chưa cho phép rollout
assist. Pin, gates và phạm vi đo ở [DECISION_POC](DECISION_POC.md).

## Dữ liệu: ingest → staging → serving

1. Import [snapshot curated](../data/README.md) hoặc crawl nguồn được duyệt vào SQLite,
   giữ ID/provenance/license và policy full-text.
2. Builder chuẩn hóa catalog, chia chunk, tạo embeddings/lexical artifacts trong version mới.
3. Probe kiểm tính toàn vẹn/kỹ thuật; `MANIFEST.json` giữ inventory SHA256. Probe không thay
   đánh giá chất lượng độc lập.
4. Activate ghi `CURRENT.json` nguyên tử. API vẫn giữ engine đã nạp cho tới reload/restart;
   reload thành công mới swap engine và fingerprint `version`/`manifest_sha256`.
5. Export/verify catalog rồi upsert PostgreSQL để ID trong search/chat có trang Web tương ứng.
   Rollback artifacts cũng cần reload; rollback code không tự rollback schema/database.

Lệnh và thứ tự vận hành: [DEPLOY](../deploy/DEPLOY.md). Bridge MinIO trao đổi snapshot
on-demand; không tự activate RAG và không phải event log đầy đủ ([DATALAKE](DATALAKE.md)).

## State, atomicity và giới hạn mở rộng

| State | Chủ sở hữu / ranh giới |
|---|---|
| Tài khoản, hội thoại, tiến độ, journey | PostgreSQL; transaction/constraints bảo vệ từng thao tác |
| Engine đang phục vụ | snapshot trong RAM; reload lỗi giữ engine cũ |
| Artifacts version/pointer | local filesystem, probe/integrity và atomic pointer |
| Catalog Web CSV | writer dùng khóa local; không có transaction xuyên CSV ↔ PostgreSQL ↔ artifacts |
| Rate limit, presence và in-flight state | RAM theo process; không phải shared store |
| Dữ liệu lake | hệ thống tùy chọn; commit/pointer riêng, không tham gia transaction Web |

Phạm vi hỗ trợ là một host Linux, một worker/replica mỗi service, local filesystem.
Khóa và limiter hiện tại không cung cấp multi-host/HA. Triển khai/rollback xuyên nhiều
state cần quy trình release và backup tương ứng ([PRODUCTION](../deploy/PRODUCTION.md)).

## Tương thích phải giữ

- `itlr/core/bm25.py` là shim cho pickle cũ; không đổi module/class path tùy tiện.
- Giữ REST/SSE, response fields, CLI và PostgreSQL contracts khi refactor nội bộ.
- Sync `chat/stream` dùng cho caller sync; code đã có event loop dùng async interface.
- Đổi embedding/dimension/prefix cần rebuild artifacts tương ứng.
- Pickle chỉ từ builder tin cậy: SHA256 không xác nhận tác giả khi cả file và manifest bị sửa.

Bối cảnh/trade-off lịch sử nằm trong [ADRs](decisions/); kiểm chứng và giới hạn phương pháp
nằm trong [TESTING](TESTING.md), [EVALUATION](EVALUATION.md) và [SECURITY](SECURITY.md).
