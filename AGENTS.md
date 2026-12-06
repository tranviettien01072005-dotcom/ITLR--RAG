# Quy ước làm việc với ITLR–RAG

Quy ước này được viết lại ngày 2026-12-06, thay file AGENTS cũ đã được thu hồi. Yêu cầu
và ủy quyền hiện hành của người dùng xác định phạm vi; báo cáo hoặc kế hoạch cũ không tự
cấp thêm quyền commit/publish/migration.

## Bắt đầu một thay đổi

- Đọc [README](README.md), [CONTRIBUTING](CONTRIBUTING.md), [CONSTRAINTS](CONSTRAINTS.md)
  và source/tests liên quan; kiểm `git status`/diff trước khi sửa.
- Dùng [PROJECT_MEMORY](docs/PROJECT_MEMORY.md) để biết checkpoint và việc còn mở.
  Báo cáo/benchmark cũ là bằng chứng lịch sử, không phải lần chạy mới.
- Giữ thay đổi chưa commit, runtime, database và artifacts. Không clean/reset/chạy migration
  hoặc rebuild dữ liệu đang phục vụ nếu không thuộc yêu cầu.
- Không dùng hoặc tích hợp Claude-Mem. Không commit/push hay gọi provider trả phí nếu chưa
  được giao rõ. Dùng model local hoặc fixture khi phù hợp với phép kiểm.

## Ranh giới code

| Vùng | Trách nhiệm |
|---|---|
| `web/` | Express/TypeScript/EJS, auth/quyền và dữ liệu PostgreSQL; UI chính |
| `itlr/api/`, `engine.py` | FastAPI, contract HTTP/SSE và engine snapshot |
| `itlr/retrieval/`, `core/chunks.py` | retrieval dùng chung, chunk/ranking/gates |
| `itlr/chatbot/` | intent, evidence/citation; generation qua `llm_client.py` |
| `itlr/agent/` | plan, review tĩnh/rubric, coach; không ghi DB Web hay chạy bài nộp |
| `itlr/decision/` | POC tùy chọn, mặc định off; không đổi quyền/rubric |
| `itlr/collect/`, `pipelines/`, `scripts/` | ingestion/build/versioning có chủ đích |
| `DataLake/` | lakehouse/ví dụ upstream tùy chọn, ngoài primary serving stack |

Chi tiết: [ARCHITECTURE](docs/ARCHITECTURE.md). Giữ REST/SSE/CLI/schema và compatibility
pickle khi refactor; không đổi/xóa `itlr/core/bm25.py` nếu chưa xử lý pickle cũ.
Không suy khóa local/limiter RAM thành hỗ trợ multi-host hay nhiều replica.

## Chất lượng và bằng chứng

- Thay đổi nhỏ nhất giải quyết đủ yêu cầu. Với bug: tái hiện FAIL → sửa → PASS.
  Không bỏ assertion, che lỗi hoặc hạ quality gate.
- Tests ghi vào fixture/temp root hoặc DB cô lập; local checks unset
  `DEEPSEEK_API_KEY` và `OPENAI_API_KEY`. Lệnh đầy đủ ở [TESTING](docs/TESTING.md).
- Chỉ sửa tài liệu: kiểm diff, nội dung, paths/links; không chạy ingestion/migration để
  chứng minh thay đổi văn bản.
- Thay hành vi phải cập nhật tài liệu liên quan và CHANGELOG; checkpoint bàn giao ghi
  lệnh/kết quả/giới hạn trong PROJECT_MEMORY. Không tự tạo báo cáo audit cho tác vụ nhỏ.
- Citation đúng ID/nguyên văn không chứng minh entailment. Nhãn heuristic/synthetic/AI
  không gọi là human; chỉ tiêu chưa đo ghi `null`.
- Giữ license/attribution từng nguồn và báo cáo lịch sử. Không tự gán MIT cho repository.

Không in secret, token, mật khẩu hay nội dung riêng vào output. Khi bàn giao, nêu rõ phần
đã chạy và chưa kiểm chứng; chỉ tuyên bố production-ready khi các gate tương ứng có bằng chứng.
