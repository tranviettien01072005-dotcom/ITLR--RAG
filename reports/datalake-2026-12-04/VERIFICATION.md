# Data Lake integration verification — 2026-12-04

## Đã chạy

- MinIO build native từ source tag chính thức `RELEASE.2025-04-22T22-12-26Z`, Go 1.24.6.
  Server trả health 200 trên 127.0.0.1:19000, console 127.0.0.1:19001. Runtime data
  `var/data/lake`, credentials trong file `deploy/datalake.env`, gitignored/chmod 600.
- SDK MinIO thật + PostgreSQL demo thật. Repeatable-read export 4 bảng → Parquet,
  tải lại từng object, kiểm SHA256/row count. Cả bảng rỗng giữ schema cột typed.
- Snapshot curated thật 118 trang → approved object MinIO → CollectStore SQLite →
  hàm Web `syncCourses` hiện hữu. PostgreSQL courses 6 → 124; 3 enrollment giữ nguyên.
  6 courses/enrollments gốc là dữ liệu demo synthetic, 118 snapshot là nguồn curated.
- Retry import cùng snapshot không tăng số docs/items/enrollment. Fault-injection export
  upload lỗi giữ nguyên CURRENT.json trước đó.
- Chrome kiểm tra trang course được nhập và homepage sau sync.
- Targeted tests (datalake + curated + collect utils/runner/reconcile/crawl/store) 74 PASS.
  `compileall` phần thay đổi và `uv pip check` environment bridge PASS. `git diff --check` PASS.
- Tests ban đầu bắt validator từ chối item_id kiểu string trong snapshot hiện có và chỗ
  SQLite connection còn dùng global path sau refactor. Đã sửa, giữ test round-trip/retry.
- Test conflict ID ở SQLite và Web, nguồn ngoài allowlist, checksum tamper và publish lỗi
  đều kiểm việc từ chối trước ghi hoặc giữ pointer cũ.

## Giới hạn đã xác định

- Đồng bộ on-demand. Chưa cài schedule. Full Spark/Dagster materialization chưa chạy.
- Quay/Docker Hub từ chối image MinIO cũ, endpoint binary trả 410. Native source build
  là fallback đã thực chạy. `compose.datalake.yml` và source-build Dockerfile có config
  validation PASS; image theo Dockerfile chưa được build trong phiên này.
- Python serving environment/model cache chưa có. Chưa build/probe/activate/reload RAG,
  FastAPI chưa chạy. Search/chat trên app demo tiếp tục dùng HTTP fixture từ phiên UI.
  Tài nguyên lake đã vào ingestion và hiển thị trên course/homepage của Web.
- Full Python suite chưa chạy. Bộ Web 175 PASS là checkpoint phiên UI trước yêu cầu này.
- SQLite và PostgreSQL không có distributed transaction. Retry tiếp tục đồng bộ khi Web
  lỗi sau SQLite. Bridge bảo toàn dữ liệu đã có, không xóa bản ghi vắng trong snapshot.
- Incoming resources giới hạn nguồn/license trong manifest curated đã duyệt. SHA256
  kiểm toàn vẹn, quyền ghi bucket/pointer vẫn là trust boundary.

## Evidence

- [Counts before/after](roundtrip.json)
- [Live round-trip log](roundtrip.log)
- [Course nhập từ lake](course.png)
- [Homepage sau sync](home.png)
