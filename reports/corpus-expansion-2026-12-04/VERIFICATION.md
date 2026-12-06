# Corpus expansion — 2026-12-04

## Dữ liệu được thu thập

Từ 118 lên **263 tài nguyên curated** (+145, khoảng 2,23 lần). Tất cả item ID, metadata
và nội dung của 118 snapshot cũ được giữ nguyên, đã đối chiếu từng row với Git HEAD.
Các trang cũ dùng cache, ngày fetch gốc được giữ. Các trang mới được fetch trong phiên này.

| Nguồn | Snapshot |
|---|---:|
| Python official | 70 |
| MDN official | 36 |
| Docker official | 13 |
| PostgreSQL official, documentation 18 | 42 |
| FastAPI official | 36 |
| OWASP Cheat Sheet Series | 30 |
| Kubernetes official EN | 28 |
| Kubernetes official VI | 8 |
| Tổng | 263 |

255 EN / 8 VI, 2.463.139 ký tự source text. 263 ID, URL và SHA256 text khác nhau, nội dung
ngắn nhất 679 ký tự. Kiểm tra title không có challenge/access-denied/redirect placeholders.
Đây là kiểm tra tự động, chưa có người chấm mức độ hữu ích/đúng theo câu hỏi người học.
Level trang mới là `Chưa phân mức`, các category/topics lấy theo nguồn đã cấu hình.

## Cách crawl và lọc

- Dùng HttpFetcher/RobotsCtx/RateLimiter hiện hữu, HTTPS host allowlist, 1 giây/request/host
  + jitter, timeout/retry có giới hạn. Không API trả phí, DEEPSEEK_API_KEY/OPENAI_API_KEY unset.
- Allowlist cuối 272 URL; 9 trang có text trùng hoàn toàn được loại khỏi snapshot và gắn
  quality `duplicate` trong SQLite để builder hiện hữu lọc. Không xóa doc/item_map.
- Lượt đầu chọn 264 URL, 258 thành công (gồm 118 cache), 6 lỗi. Tìm canonical cho các trang
  PostgreSQL/FastAPI/OWASP 404 và trang JWT meta-refresh rồi chạy lại. Thêm 12 bản dịch
  Kubernetes, 4 trả 404; hai đường thay thế khác cũng 404. Allowlist cuối giữ 8 trang VI
  đã lấy được. Các URL lỗi được giữ trong báo cáo từng lượt, không ghi là crawl thành công.
- Giấy phép mới tải từ PostgreSQL/official GitHub repositories, lưu đầy đủ tại `data/licenses/`.
  PostgreSQL License, FastAPI MIT, OWASP CC-BY-SA-4.0, Kubernetes CC-BY-4.0.
  Author/license/source URL giữ trong snapshot, extraction/truncation được ghi ở metadata.
  Trang course hiển thị tác giả và license. Giấy phép của nội dung bên thứ ba tiếp tục áp dụng.
- Export snapshot validate trước atomic replace. Dùng lại CollectStore.assign_item_id và
  validate_row. Không thay qrels, ngưỡng retrieval hay assertions về chất lượng để nâng điểm.

## Lake và Web

- Snapshot 263 được publish vào MinIO, kiểm hash/allowlist khi import về SQLite và dùng
  transactional Web upsert. PostgreSQL có 269 course = 263 nguồn thật + 6 demo synthetic.
- Ba enrollment demo giữ nguyên user/course/status/progress. Learning snapshots được export
  lại vào lake. Xem `lake-sync.json`.
- Chrome thật kiểm 5 nhóm nguồn mới × 3 viewport 1440/390/320px, HTTP 200, license hiện đủ,
  không tràn ngang. Homepage hiện 7 category cards. `browser.json` và ảnh VI là evidence.

## Kiểm chứng và giới hạn

- 78 targeted Python test PASS, gồm collection/snapshot/lake, lexical benchmark và frozen
  engineering judgments. Web 175 PASS; typecheck/lint/build PASS. Compileall phần đổi,
  uv pip check environment kiểm thử và git diff --check PASS.
- Lexical-only benchmark trên 263 item, 8 câu hỏi engineer-authored cũ, 160 request nội bộ
  hàm Python. Recall@5 1,0, MRR@5 0,9375, nDCG@5 khoảng 0,9539. Chi tiết latency trong JSON,
  không phải HTTP/SLO production. Không có LLM calls. Metadata benchmark đã đổi từ count
  hardcode 118 sang count thực, kèm regression assertion.
- Chưa có qrels độc lập cho các chủ đề mới. Chưa chạy neural retrieval/generation benchmark,
  full Python suite hoặc human faithfulness trong phiên này. Số chunk 1576 trước đây thuộc
  corpus cũ, không phải số đo của corpus 263 trang.
- Chưa build/probe/activate/reload index RAG. App demo search/chat vẫn dùng HTTP fixture;
  corpus mới đã sẵn ở SQLite/lake/catalog và trang chi tiết Web. Verdict production NO-GO
  giữ theo certification hiện hành. Chưa thiết lập lịch crawl hoặc sync tự động.

## Evidence

- [Corpus summary](summary.json)
- [Crawl lượt đầu](collection.json)
- [Retry và bản dịch](collection-retry.json)
- [Thử đường dẫn bản dịch thay thế](collection-final.json)
- [Allowlist cuối](collection-accepted.json)
- [Lexical eval](lexical-eval.json)
- [Lake/Web counts](lake-sync.json)
- [Chrome matrix](browser.json)
- [Trang Kubernetes VI](vietnamese-course.png)
- [SHA256 snapshot/config/license files](sha256.json)
