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
| `itlr/core/` | primitives dùng chung: chuẩn hóa, tokenize, lexical/vector retrieval và xếp hạng |
| `itlr/chatbot/` | query/intent, evidence, prompt, transport LLM và citation |
| `itlr/agent/` | kế hoạch MVP, review tĩnh, rubric tất định và coach |
| `itlr/decision/` | seam định tuyến thử nghiệm; off/shadow/assist, fallback baseline |
| `itlr/collect/`, `pipelines/` | thu thập có policy, chuẩn hóa/catalog, build artifacts |
| `itlr/catalog_identity.py` | chuẩn hóa ID, phát hiện một URL crawl mang nhiều ID, định nghĩa 16 cột của catalog Web và digest |
| `itlr/versioning.py`, `locking.py`, `catalog_lock.py` | staging/pointer/history, khóa local và catalog writers |
| `itlr/config.py` | đường dẫn artifacts/data của Python |
| `scripts/`, `eval/` | entrypoint vận hành và đánh giá có chủ đích |
| `DataLake/`, `scripts/datalake_sync.py` | lakehouse tùy chọn và bridge snapshot/tài nguyên |
| `deploy/` | cấu hình mẫu và runbook local/single-host |

## Chat: từ browser đến câu trả lời đã lưu

1. Browser gửi `POST /api/chat/stream` qua Web với cookie phiên và CSRF.
2. `chat.handlers.ts` lấy history thuộc user, gọi API bằng `services/recommender.ts`.
   Client dùng deadline và tín hiệu hủy cho cả JSON, agent và SSE. Khi request kết thúc,
   client gỡ listener, dừng timer và hủy phần body upstream còn mở.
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

Khi luật chưa xác định được ý định, chế độ `shadow` có thể hỏi Typesafe Jev để đo
chất lượng phân loại. Luật hiện có vẫn quyết định cách trả lời. Mặc định
`ITLR_DECISION_MODE=off`; policy Jev hiện chưa phê duyệt `assist`. Bộ phân loại
không có quyền đổi rubric, ghi dữ liệu hay cấp quyền dùng công cụ. [Cấu hình và kiểm chứng Jev](JEV_DECISION.md)

## Dữ liệu: ingest → staging → serving

```mermaid
flowchart LR
    Crawl["Crawler / snapshot import"] --> SQLite["SQLite crawl và item_map"]
    SQLite --> Build["Build catalog và index V2"]
    Build --> Probe["Staging artifacts và probe"]
    Build --> Export["Export / verify CSV"]
    Web["Express"] --> PG["PostgreSQL"]
    Web -. "append tài liệu cộng đồng" .-> CSV["Web catalog CSV"]
    Export --> CSV
    CSV --> Sync["Upsert catalog"]
    Sync --> PG
    Probe --> Activate["CURRENT.json"]
    Sync -. "gate với --sync-web" .-> Activate
    Activate --> API["FastAPI engine sau reload"]
    Web --> API
```

1. Import [snapshot curated](../data/README.md) hoặc crawl nguồn được duyệt vào SQLite,
   giữ ID/provenance/license và policy full-text. Sàn ID SQLite chỉ tăng. Nếu ID legacy
   trùng mapping đã cấp, build dừng để giữ nguyên mapping.
2. Builder chốt `catalog.csv` trong thư mục version mới. Các bước tạo item, chunk và
   vector đọc file này. Hai builder dùng chung char TF-IDF của scikit-learn trên title,
   topics và category. V2 ưu tiên `full_text` gốc khi tạo đoạn cho embedding.
   Coordinator kiểm tên version và SHA-256 của manifest trong
   receipt mới trước khi lưu trạng thái chờ, rồi đối chiếu digest khi publish hoặc retry.
3. Probe kiểm tính toàn vẹn kỹ thuật qua inventory SHA256 trong `MANIFEST.json`.
   Loader từ chối manifest symlink hoặc JSON sai kiểu. Artifact root phải thuộc writer tin cậy.
4. Khi dùng `refresh_pipeline.py --sync-web`, coordinator kiểm identity hai chiều,
   upsert PostgreSQL bằng một transaction, rồi chuyển pointer dùng chung cho CSV/snapshot.
   Cuối cùng coordinator cập nhật `CURRENT.json`. Retry dùng receipt để hoàn tất lần công bố bị ngắt.
   Sau lần sync release đầu tiên, import CSV trực tiếp kiểm từng trường crawl với bản
   đang hoạt động. Nếu dữ liệu crawl cũ hoặc lạ, PostgreSQL rollback toàn batch.
5. Pointer lưu cả lịch sử dùng để rollback. Engine đổi snapshot sau reload thành công.
   Web readiness so digest 16 trường catalog crawl với engine và kiểm version/manifest đã sync.
6. PostgreSQL giữ ID đã cấp kể cả khi ngừng hiển thị tài nguyên. Nguồn cộng đồng mới dùng
   source key và sequence giảm dần từ 2³¹−1 đến 2³⁰. Cùng transaction thay đổi nguồn, Web ghi yêu cầu xuất
   vào `catalog_publications`. Worker xử lý lại yêu cầu còn chờ sau restart.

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
