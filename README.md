# ITLR–RAG | Intelligent IT Learning Platform

Nền tảng học CNTT tiếng Việt: tìm tài nguyên, hỏi đáp RAG có trích dẫn, theo dõi tiến độ
và học qua dự án. Giao diện chính là Express + TypeScript + EJS với PostgreSQL; FastAPI
phục vụ retrieval, chatbot và các công cụ agent không ghi database Web.

**Chưa đủ bằng chứng để phát hành production.** Các gate về chất lượng người chấm,
latency/capacity và vận hành phải được đánh giá trên môi trường đích. Trạng thái và lệnh
kiểm chứng gần nhất ở [PROJECT_MEMORY](docs/PROJECT_MEMORY.md); các báo cáo trong
[reports/](reports/) là bằng chứng theo từng thời điểm, không phải lần chạy mới.

## Khả năng hiện có

- Tìm kiếm lai theo chunk với E5, Qdrant, BM25 và RRF. Reranker tùy cấu hình. [Nạp collection và rollback release](deploy/qdrant/README.md)
- Chat có bằng chứng: model chọn chunk, engine bind excerpt nguyên văn và kiểm citation;
  thiếu bằng chứng trả lời có nhãn từ chối/fallback.
- Tài khoản, hội thoại SSE, tài nguyên/đính kèm, tiến độ học, cộng đồng và trang quản trị.
- [Hành trình dự án có agent](docs/AGENT_JOURNEY.md): kế hoạch, nộp bài, rubric tất định,
  phản hồi và bước tiếp theo. Phân tích bài nộp là review tĩnh, không thực thi code.
- Ingestion có provenance/license, build staging, probe, activate/reload và rollback index.
- [Data Lake tùy chọn](docs/DATALAKE.md) trao đổi snapshot/tài nguyên qua MinIO; serving
  không truy vấn lake trong mỗi request.

## Kiến trúc

```mermaid
flowchart LR
    Browser --> Web[Express :3000]
    Web --> DB[(PostgreSQL)]
    Web --> API[FastAPI :8000]
    API --> Retrieval[E5 + Qdrant + BM25 + RRF]
    API --> Chat[Chatbot + citation]
    Chat --> LLM[LLM client]
    API --> Agent[Agent: static analysis + rubric]
    Sources[Nguồn được duyệt] --> Ingest[Ingestion + SQLite]
    Ingest --> Build[Build + probe staging]
    Build --> Reload[Activate + reload]
    Reload --> API
```

Ranh giới và luồng end-to-end ở [ARCHITECTURE](docs/ARCHITECTURE.md). Một host Linux,
local filesystem và một worker/replica mỗi service là phạm vi vận hành hiện tại.

## Bắt đầu nhanh (local)

| Môi trường | Thứ tự khởi động |
|---|---|
| Native · Python ≥3.11, Node.js 22, PostgreSQL, Qdrant | Cài dependencies, cấu hình môi trường và migrate DB. Nạp nguồn, build/probe index, đồng bộ release vào PostgreSQL rồi chạy FastAPI và Web. [Runbook native](deploy/DEPLOY.md) |
| Docker Compose · Web, API, PostgreSQL 16, Qdrant, Ollama | Build image, migrate PostgreSQL và chạy release job. Khởi động các service sau khi đã có index và model cache. [Runbook Docker local](deploy/DEPLOY.md#docker-compose-local) |

Mở Web tại `http://localhost:3000`. API `/ready` xác nhận engine đã nạp. Web `/ready`
đối chiếu catalog PostgreSQL với release đang phục vụ và chờ publication hoàn tất.
Web đọc `web/.env` khi chạy từ `web/`. Python và release coordinator đọc biến môi trường
của tiến trình. Cấu hình database và model theo các hướng dẫn tương ứng.
[Web env](web/.env.example) · [Model local](deploy/LOCAL_MODELS.md)

Runbook HTTPS một host mô tả các bước vận hành với image đã build. Monitoring là
profile tùy chọn. [HTTPS](deploy/PRODUCTION.md) · [Monitoring](deploy/MONITORING.md)

## Kiểm chứng và đóng góp

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY \
  ITLR_LLM_LOCAL_ONLY=0 USE_OLLAMA=0 DISABLE_RERANKER=1 \
  OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -m pytest tests/ -o addopts='' -q -ra
(cd web && npm run typecheck && npm run lint && npm run build && npm test)
```

Phạm vi suite, coverage, dependency/static scans và gate runtime ở [TESTING](docs/TESTING.md).
Xem [CONTRIBUTING](CONTRIBUTING.md) và [AGENTS](AGENTS.md) trước khi sửa; chất lượng tối thiểu
ở [CONSTRAINTS](CONSTRAINTS.md). Không dùng số test lịch sử để tuyên bố working tree đã PASS.

## Dữ liệu và giới hạn

Snapshot thật và attribution nằm ở [data/README.md](data/README.md). Catalog/interactions
legacy là synthetic. Snapshot trong Git không chứng minh API đã reload corpus đó: kiểm
`artifacts.version` và `manifest_sha256` của engine qua `/health`.

Citation đúng ID/nguyên văn chưa chứng minh entailment; nhãn tự động không thay người chấm.
Pickle chỉ được nạp từ builder tin cậy. Khóa local/limiter RAM không cung cấp HA hoặc
multi-host. POC định tuyến [Typesafe Jev](docs/JEV_DECISION.md) giữ `ITLR_DECISION_MODE=off`;
POC không đạt gate assist và không thay embedding/generation.

Giấy phép nguồn/third-party áp dụng riêng; không suy ra toàn repository có giấy phép MIT.

## Tài liệu

| Nhu cầu | Nguồn chuẩn |
|---|---|
| Thành phần, dependency và luồng dữ liệu | [ARCHITECTURE](docs/ARCHITECTURE.md) |
| Retrieval, generation, citation và fallback | [RAG](docs/RAG.md) |
| HTTP và SSE contract | [API](docs/API.md) |
| Agent journey và review tĩnh | [AGENT_JOURNEY](docs/AGENT_JOURNEY.md) |
| Metric, corpus và nguồn nhãn | [EVALUATION](docs/EVALUATION.md) |
| Trust boundary và bảo mật | [SECURITY](docs/SECURITY.md) |
| Cài đặt, dữ liệu, model, release | [DEPLOY](deploy/DEPLOY.md) · [LOCAL_MODELS](deploy/LOCAL_MODELS.md) · [PRODUCTION](deploy/PRODUCTION.md) |
| Logs, metrics và traces | [MONITORING](deploy/MONITORING.md) |
| Data Lake bridge | [DATALAKE](docs/DATALAKE.md) |
| Quyết định kiến trúc | [ADR](docs/decisions/) |
| Trạng thái kiểm chứng và lịch sử thay đổi | [PROJECT_MEMORY](docs/PROJECT_MEMORY.md) · [CHANGELOG](CHANGELOG.md) |

Các nghiên cứu, kế hoạch và báo cáo cũ được giữ tại [reports/](reports/), [tasks/](tasks/),
[RESEARCH_ITLR](RESEARCH_ITLR.md) và [docs/superpowers/](docs/superpowers/). Đọc chúng theo
ngày/phạm vi ghi nhận; hướng dẫn vận hành hiện tại nằm ở các tài liệu trong bảng trên.
