# Kết nối ITLR và Data Lake

Cầu nối `scripts/datalake_sync.py` dùng MinIO/S3, chạy on-demand. Hai hướng độc lập và có
thể retry. Tầng serving tiếp tục dùng PostgreSQL và artifacts local, không truy vấn lake
trong mỗi HTTP request.

## Luồng dữ liệu

```mermaid
flowchart LR
    PG[(ITLR PostgreSQL)] -->|export-learning| S[MinIO learning snapshots]
    R[Curated resources đã duyệt] -->|publish-resources| A[MinIO approved resources]
    A -->|import-resources| C[(Collect SQLite)]
    A -->|import-resources --sync-web| PG
    C --> B[Build + probe staging]
    B --> V[Activate + API reload]
```

`DataLake/` có job Dagster `sync_itlr_interactions` riêng cho Bronze/Silver/Gold. Bridge
xuất snapshot Parquet để trao đổi và kiểm tra độc lập. Các object `itlr/learning/` không
phải bảng Delta của Spark. Snapshot không giữ lịch sử mọi click hoặc mọi thay đổi trạng
thái, không dùng snapshot để suy ra event analytics đầy đủ.

## Cấu hình

Cài `requirements-datalake.txt` trong Python environment riêng. Serving/Spark có
requirements và phiên bản khác nhau. Sao chép `deploy/datalake.env.example` thành
`deploy/datalake.env` (gitignored, chmod 600), đặt credentials riêng và PostgreSQL nguồn.

- `ITLR_LAKE_ENDPOINT` là origin HTTP(S), ví dụ `http://127.0.0.1:19000`.
- `ITLR_LAKE_BUCKET` là bucket, dùng `lakehouse` khi chia sẻ với stack `DataLake/`.
- `ITLR_LAKE_ACCESS_KEY`, `ITLR_LAKE_SECRET_KEY` là credentials MinIO. Production dùng
  quyền bucket/prefix cụ thể. Môi trường local kiểm chứng dùng tài khoản MinIO riêng.
- `DATABASE_URL` trỏ đến Web PostgreSQL. Export chỉ đọc, nên dùng role read-only.
  `--sync-web` cần role có quyền upsert courses và cấu hình env Web hiện hành.

Khởi động object storage riêng bằng `compose.datalake.yml`. Dockerfile build MinIO từ
source tag chính thức, giữ LICENSE trong image vì endpoint binary/image cũ đã không
khả dụng trong phiên kiểm chứng.

```bash
docker compose --env-file deploy/datalake.env -f compose.datalake.yml -p itlr-lake up -d --build
```

Nếu đã có MinIO, đặt endpoint/credentials đến instance đó. Job Dagster lấy PostgreSQL
qua `ITLR_PG_HOST/PORT/DATABASE/USER/PASSWORD` trong `DataLake/.env`. Các biến này độc lập
với PostgreSQL metadata nội bộ Dagster. Container cần truy cập được host nguồn qua mạng
được cấu hình. PostgreSQL demo hiện bind loopback nên bridge native truy cập trực tiếp.

## Chạy

Nạp các biến trong file env vào process theo cơ chế deployment hiện có, sau đó chạy
các lệnh sau với `DEEPSEEK_API_KEY` và `OPENAI_API_KEY` unset.

```bash
python scripts/datalake_sync.py export-learning
python scripts/datalake_sync.py publish-resources --snapshot data/curated_resources.jsonl
python scripts/datalake_sync.py import-resources --sync-web
```

- Export đọc courses/enrollments/lessons/lesson_progress trong transaction read-only
  repeatable-read. Snapshot v1 chỉ xuất các cột liệt kê tại `TABLE_COLUMNS` trong
  `scripts/datalake_sync.py`. Bronze ITLR của Dagster có danh sách riêng theo nhu cầu
  Silver/Gold, ví dụ bảng courses chỉ xuất `item_id` và `category`. Cột mới trong
  PostgreSQL phải được duyệt trước khi thêm vào từng projection. Cả hai đường đều bỏ
  bảng users. Object từng run bất biến, manifest có SHA256/counts.
  `itlr/learning/CURRENT.json` chỉ được cập nhật sau khi cả run đã upload xong. Run lỗi
  có thể để object staging mồ côi, pointer cũ tiếp tục dùng được. Export đồng thời dùng
  last-completed-writer. Cursor PostgreSQL đọc từng lô 1.024 hàng. Parquet được ghi
  ra file tạm, tính checksum và upload từ file đó.
- Publish kiểm nguồn, license và content hash theo `configs/curated.resources.json` rồi
  ghi `itlr/resources/approved/<sha256>.jsonl` và pointer. Chỉ chấp nhận nguồn đã duyệt
  trong allowlist này. Khi thêm nguồn, cần xét quyền nội dung và cập nhật manifest.
- Import kiểm hash, row count, ID, URL và allowlist trước ghi. SQLite giữ stable IDs,
  không đánh missing khi snapshot thiếu một trang. Web dùng `syncCourses` hiện hữu để
  transaction upsert, giữ enrollment. Xung đột ID/URL phải fail trước khi nhập.
- Trước khi upsert PostgreSQL, bridge merge và giữ chỗ ID trong catalog CSV của Web (`ITEMS_CSV`, mặc định
  `var/data/web_items.csv`). Sequence PostgreSQL cấp ID cộng đồng giảm dần từ 2³¹−1 đến 2³⁰. Nếu một ID cộng
  đồng đã trùng ID lake, lệnh fail để người vận hành xử lý thay vì ghi đè. Credentials
  `ITLR_LAKE_*` không được truyền sang tiến trình Node.
- SQLite và PostgreSQL không có distributed transaction. Nếu Web sync lỗi sau ingestion,
  CSV có thể đi trước PostgreSQL. Sửa nguyên nhân rồi retry cùng snapshot để giữ nguyên ID.
- Hash kiểm integrity. Người có quyền ghi cả pointer và object vẫn có thể thay nội dung.

## Đưa tài nguyên vào search/chat

Sau import, dữ liệu sẵn cho builder. Web catalog được sync qua `--sync-web`, còn index
RAG cần build/probe và reload riêng theo runbook hiện có.

```bash
python scripts/build_all_v2.py --real-only --no-activate
```

Chỉ activate bản probe đạt, rồi reload API và kiểm fingerprint `/health` theo
[quy trình deployment](../deploy/DEPLOY.md). Lệnh import không tự activate index đang phục vụ.
Để duy trì CSV Web khi phát hành index, tiếp tục export/verify/sync theo runbook hiện có.

## Kiểm chứng

[Báo cáo](../reports/datalake-2026-12-04/VERIFICATION.md) ghi kết quả thực chạy và phạm vi
chưa đo. Bridge là trao đổi snapshot được gọi tường minh. Chưa cài lịch tự đồng bộ.
