# Single-host deployment runbook

Thiết kế cho **một host Linux** với Caddy → Web → API/PostgreSQL, local filesystem, một
worker/replica mỗi service. Không phải thiết kế Cloud Run/multi-host: khóa artifacts, SQLite
và limiter trong RAM đều giả định một tiến trình.

## 1. Trạng thái kiểm chứng

Checkpoint staging bên dưới thuộc **2026-10-31**; không phải kiểm chứng của working tree
hiện tại. Trạng thái bàn giao hiện tại ở [PROJECT_MEMORY](../docs/PROJECT_MEMORY.md).

| Hạng mục | Trạng thái |
|---|---|
| Compose single-host cô lập (Caddy TLS nội bộ, PG16, E5, Qwen, Chrome 11/11, backup/restore, tamper, reload/rollback, restart) | **PASS scoped** — [certification §11](../reports/FINAL_E2E_CERTIFICATION.md) |
| Public DNS + ACME thật, cloud provisioning | **NOT VERIFIED** |
| Multi-host/HA, soak dài, capacity | **NOT VERIFIED** |
| SLO 45s với Qwen trên CPU | **FAIL** (prefill 40–51s; §12) |
| Production data migration | **NOT VERIFIED** trên môi trường đích |

Staging PASS không phải production-ready. **Verdict hiện hành: NO-GO production** — không
promote khi các gate dưới còn mở.

## 2. Điều kiện

- Host Linux riêng, Docker Engine + Compose v2, DNS trỏ về host, TCP 80/443 (và UDP 443 nếu
  muốn HTTP/3). Giới hạn SSH cho quản trị.
- Không expose 3000/8000/5432. Không dùng chung database với môi trường khác.
- Artifacts đã build/probe và model cache offline (`var/hf`), không rebuild/activate dữ liệu
  thật chỉ để thử template.

## 3. Cấu hình

Sao chép từng `deploy/*.env.example` thành `deploy/{compose,postgres,web,api}.env`, quyền
`600`, giá trị ngẫu nhiên riêng. Mật khẩu trong `DATABASE_URL` phải khớp `postgres.env` và
được URL-encode. `POSTGRES_*` chỉ khởi tạo volume rỗng — đổi không có nghĩa là rotate mật
khẩu DB đang chạy. Đặt `SITE_DOMAIN` và `APP_ORIGIN` nhất quán (HTTPS). Dùng image tag bất
biến. Compose ghim digest Caddy, PostgreSQL và Qdrant. Ghi digest API/Web
vào manifest bàn giao và đối chiếu cả năm image trước khi promote.

API chạy với root filesystem chỉ đọc. Jobs cần lưu dữ liệu dùng volume
`/app/var`. Thư mục `/tmp` là tmpfs riêng của container.

```bash
export ITLR_STACK_FILE=compose.production.yml
dc() { docker compose --env-file deploy/compose.env -f compose.production.yml -f compose.release.yml "$@"; }
dc config --quiet          # luôn dùng --quiet để không in credential
dc pull api web proxy postgres qdrant   # nếu dùng release images từ registry
dc build release
dc up -d --wait postgres qdrant
dc run --rm --no-deps web node dist/db/migrate.js
dc run --rm --no-deps api python -m scripts.provision_qdrant
dc run --rm --no-deps release --publish-current --sync-web
dc up -d api web proxy
dc ps
```

Release job dùng catalog đi kèm phiên bản đã probe. Địa chỉ Qdrant mặc định trong mạng
Compose là `http://qdrant:6333`. Web kiểm fingerprint của engine và catalog trong
PostgreSQL tại `/ready`.

Ghi chú quyền: Web chạy UID 1000 và cần đọc `var/data` + CSV. API chạy UID/GID `10001`
(`USER itlr`) và mount `./var` read-write; trước khi `up` phải
`install -d -o 10001 -g 10001 var var/data var/data/collect var/hf`. API chỉ ghi trong
`var/`; code image là read-only với user runtime. Catalog/lock directory dùng chung phải
cho cả UID Web và API ghi qua group/ACL phù hợp; không dùng `chmod 777` hoặc chown runtime
đang phục vụ chỉ để thử cấu hình.

## 4. Kiểm tra sau khi dựng

```bash
dc ps
dc logs --since 15m --tail 200 api web proxy
curl --fail https://$SITE_DOMAIN/health
curl --fail https://$SITE_DOMAIN/ready
dc exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=8).status)"
```

- Web `/health` kiểm liveness. Web `/ready` kiểm schema, publication đang chờ và digest
  tài nguyên crawl trong PostgreSQL so với engine đang phục vụ. Với release có receipt,
  endpoint còn đối chiếu version và manifest.
- API `/live` = liveness; `/ready` (và `/health` tương thích) trả `engine`, `items`, `cf`,
  `artifacts{version,manifest_sha256,catalog_sha256}`. Fingerprint chỉ đổi sau reload thành công. So với
  release manifest đã duyệt, không đọc `CURRENT.json` thay thế.
- Kiểm HTTPS, cookie `Secure`, CSRF, client IP sau proxy và SSE qua endpoint công khai trước
  khi promote.

## 5. Quan sát

Theo dõi: dung lượng đĩa, RAM/OOM, restart container, DB availability, API health, tỉ lệ 5xx
và latency. `/metrics` (API) trả đếm request + latency TB/max theo route (đòi
`X-Admin-Token` nếu đã cấu hình). Không có alert external được cấu hình trong primary stack. Profile monitoring local riêng
ở [MONITORING](MONITORING.md); không tự gắn các privileged mounts vào production.

Không log body chat, nội dung tệp hay secret. Web SIGTERM drain kết nối tối đa ~20s, đóng SSE
còn lại rồi drain pool DB; hard deadline 25s, Compose cho 30s.

## 6. Backup và phục hồi

Dừng Web và mọi job ghi (crawler/refresh) trong cửa sổ backup; API có thể tiếp tục đọc
artifacts active.

```bash
umask 077
mkdir -p deploy/backups
stamp=$(date -u +%Y%m%dT%H%M%SZ)
dc exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > deploy/backups/db-$stamp.dump
tar -czf deploy/backups/var-$stamp.tgz var
sha256sum deploy/backups/db-$stamp.dump deploy/backups/var-$stamp.tgz > deploy/backups/$stamp.sha256
```

Kiểm exit code từng lệnh; ghi image tag + version artifacts. Restore **trên instance staging
riêng** trước: xác minh hash/path, `pg_restore` vào database mới, trỏ Web staging vào đó rồi
kiểm account/progress/catalog. Không chạy `pg_restore --clean`, không ghi đè `var` đang chạy,
không `docker compose down -v`. Backup/restore 15 bảng đã drill trong staging (§11.3); restore
trên VM thật chưa thực hiện.

Trên host phục hồi, nạp collection Qdrant từ release đã kiểm hash trong bản backup.
Dùng cache encoder đúng revision và chạy API với quyền ghi file khóa trong thư mục
gốc artifacts. Đối chiếu version và manifest của API với marker trong PostgreSQL,
kiểm Web `/ready`, search và chat trước khi mở traffic. Khi cần rollback, kiểm
tương tự với release trước đó. [Nạp lại collection](qdrant/README.md)

## 7. Release và rollback

Giữ cặp DB/var đã backup, tag API/Web và version artifacts trước. Trong cửa sổ bảo trì:

```bash
dc stop proxy web api
dc build release
dc run --rm --no-deps --env-from-file deploy/api.env release --force-build --sync-web &&
  dc up -d --wait api web proxy
```

Coordinator phục hồi receipt dang dở khi chạy lại. Rollback dữ liệu dùng cùng lệnh
release với `--rollback --sync-web`; khởi động lại API/Web và kiểm `/ready` trước khi
mở traffic. Khi rollback code, chọn lại cặp image tương thích với schema hoặc khôi
phục cặp backup đã kiểm thử sang DB/volume mới.

- Trước khi promote: Docker build, restore drill, luồng PostgreSQL thật, browser/SSE, chất
  lượng RAG và đo tải phải PASS trên staging Linux.

## 8. Xử lý sự cố

| Hiện tượng | Hành động |
|---|---|
| Caddy không cấp cert | DNS/port 80/443, log Caddy; staging nội bộ dùng CA nội bộ + trust tường minh |
| Web 502/503 | `dc ps`, log web; `/ready` DB; API health |
| API 503 | thiếu artifacts/model; xem log, không thêm dữ liệu giả |
| SSE cắt giữa stream | kiểm provider/timeout; final không có `done` không được lưu |
| Reload 403 | token/header; không tắt auth |
| Reload 503 | artifacts/manifest lỗi; engine cũ vẫn phục vụ |
| Restart mất dữ liệu | kiểm volume `postgres_data`; không `down -v` |
| 429 hàng loạt | limiter/IP sau proxy; khai `TRUSTED_PROXIES` đúng, không tắt limiter production |
| Container bị OOM | giới hạn mem Compose, kích thước model/context, hardware |

## 9. Gate mở trước production

1. SLO 45s: phần cứng đạt prefill ≥65–70 tok/s + chạy lại frozen/cold-warm.
2. Human faithfulness/entailment (`null`) và đánh giá refusal.
3. Soak dài, cold concurrency >1, queue depth, multi-host/HA.
4. Kiểm lại non-root UID, quyền volume chung Web/API và secret rotation trên host đích.
5. Public DNS/ACME + restore drill trên VM thật.
