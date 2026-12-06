# Đóng góp cho ITLR–RAG

Bắt đầu từ [README](README.md), [kiến trúc](docs/ARCHITECTURE.md) và
[sàn chất lượng](CONSTRAINTS.md). [AGENTS](AGENTS.md) ghi quy ước làm việc với coding agent.

## Trước khi sửa

- Đọc source/callers/tests liên quan và `git status`/diff; working tree có thể chứa công
  việc chưa commit. Giữ các thay đổi đó và dữ liệu runtime.
- Phân biệt trạng thái hiện tại trong [PROJECT_MEMORY](docs/PROJECT_MEMORY.md) với báo cáo
  lịch sử. Test counts và kết quả model chỉ có giá trị ở lần đo đã ghi.
- Giữ phạm vi nhỏ: refactor nội bộ bảo toàn hành vi, routes, CLI, schema, SSE và pickle
  compatibility. Không đổi dependency/kiến trúc chỉ để rút số dòng.

## Cài đặt và dữ liệu

Theo [DEPLOY](deploy/DEPLOY.md) cho native/Docker local. Dùng `.env.example` làm mẫu,
credentials riêng trong file bị gitignore hoặc env; không đưa secret vào source, diff,
log hay báo cáo. Python không tự source `.env`.

Cài thêm công cụ phát triển sau dependencies ứng dụng:

```bash
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m ruff check itlr scripts eval tests
```

Phiên bản Ruff được pin trong `pyproject.toml`; CI dùng cùng gate. Không thêm ignore
toàn bộ thư mục hoặc tự động reformat file ngoài phạm vi thay đổi.

Tests dùng fixture/thư mục tạm và database cô lập. Không migrate, seed, rebuild/activate
artifacts hay chạy ingestion lên môi trường đang phục vụ để kiểm một chỉnh sửa nhỏ.
Dữ liệu curated, synthetic và nhãn đánh giá có mục đích khác nhau; đọc
[data/README.md](data/README.md) trước khi thay dữ liệu.

## Thay đổi và kiểm chứng

1. Với bug, ghi nhận đầu vào tái hiện và test **FAIL trước**, sửa nguyên nhân, test **PASS sau**.
2. Giữ validation, authorization, cleanup và assertion. Không thêm skip/xfail, nới timeout
   hoặc hạ coverage/lint để che lỗi.
3. Chạy focused checks đúng vùng sửa; trước bàn giao code chạy các gate ở
   [TESTING](docs/TESTING.md). Chỉ sửa tài liệu thì kiểm nội dung, link và diff.
4. Khi thay contract/hành vi có chủ đích, cập nhật tài liệu nguồn chuẩn và CHANGELOG.
   Quyết định kiến trúc khó đảo ngược dùng format ADR hiện có; không viết ADR cho đổi tên nhỏ.
5. Ghi rõ đã kiểm/chưa kiểm, dữ liệu giả/thật, giới hạn môi trường và lệnh chạy.
   Không đổi kết quả unit tests thành tuyên bố production-ready.

Các lệnh Python kiểm local nên unset `DEEPSEEK_API_KEY`/`OPENAI_API_KEY`; bật Ollama hoặc
provider khác chỉ khi cần và được yêu cầu. Model tests/fake SDK không đo faithfulness.
Không tự commit/push, publish, gửi thông báo hoặc gọi API trả phí ngoài phạm vi được giao.

## Review và bàn giao

Mô tả vấn đề và hành vi sau thay đổi, tệp chính, checks đã chạy và giới hạn còn lại.
Reviewer cần thấy diff liên quan đến yêu cầu, không phải thay format toàn repo.
Giữ báo cáo lịch sử, license/attribution và ví dụ third-party; tài liệu live nên liên kết
nguồn chuẩn thay vì chép nhiều bảng counts/cấu hình dễ lệch nhau.
