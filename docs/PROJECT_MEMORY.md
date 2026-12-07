# ITLR–RAG — Bộ nhớ kỹ thuật hiện hành

## Discovery hai bước và Jev shadow · 07/12/2026

- RC6: Qdrant cô lập, 108/108 ranking qua HTTP khớp kết quả engine. Release Recall@5
  0,8571 → 0,9048; confirmation 0,6875. So sánh câu gốc/chuẩn hóa, biên chunk,
  tiêu đề và tập câu tuần tự độc lập ở [kết quả RAG](../reports/engineering-20261207/rag/RESULTS.md).
- `eval.compare_chat_decisions --routing-split C|D|H` đi qua chat thật với baseline off.
  Jev shadow trả về 10/13, 18/29 và 28/31 lượt chạm điểm định tuyến ở ba split.
  Policy thí nghiệm khóa từ C (`comparison` 0,85, `debug` 1,0) chỉ cho ba biến thể
  cùng family vượt policy và đủ slot trên H. Không có lần kích hoạt. Config phục vụ
  mặc định off. Chi tiết [Jev](JEV_DECISION.md).
- Working tree dùng `main@ff894a7e`; artifacts/bench/log của lượt thử nằm tại
  `/var/tmp/itlr-query-14hD9g/`. G07, đánh giá bởi người và acceptance trên staging đích còn mở.

## Remediation từ working tree ngày 07/12/2026

Baseline là `main@ff894a7eb91e4385079b15ddafe7d20525f238cc` cùng 187 tệp
tracked khác HEAD và 46 mục untracked theo short status. SHA-256 của binary diff
trước khi sửa là `7a00886af542eab796bae83fc2902e810f0561b9b67f79b7c038838ce7f33bf4`.
Các số bên dưới thuộc bộ thử cô lập. Bản sao trước sửa, JSON từng truy vấn, receipt,
inventory và log được giữ trên máy thử ở `/var/tmp/itlr-ready.zW5fZX/`.

- Diagnostic dùng stage của producer `assessDiagnostic`; browser gate kiểm sáu câu,
  final/done, reload, logout và loại catalog. Hai build chỉ khác CSS cho version URL
  khác nhau; restart giữ version và `ASSET_VERSION` vẫn có hiệu lực.
- Counter plan/evaluate/coach tách khỏi generation/citation. Coach chỉ mang chunk ID
  lấy từ đoạn nguồn thực. Ba race qua HTTP/PostgreSQL cho một 200 và một 409 mỗi
  operation; replay đồng nhất, DB có đúng ba run, một submission, một cặp message.
- Encoder E5/builder/probe dùng cùng commit và cache. Bỏ lọc toàn catalog khi
  không chọn loại tài nguyên. ABBA trên 108 truy vấn/release 3.566 chunk giữ thứ
  tự kết quả, p95 A/B/B/A 239,6 / 281,1 / 223,4 / 298,9 ms. Chưa chứng minh
  giảm p95. Thêm mô tả ngắn vào vector catalog trên chunk index cố định giúp
  dev Recall@5 từ 0,8333 lên 0,9167. Confirmation giữ 0,6875.
- Trên release cũ, DeepSeek qua ASGI SSE trả `llm_extractive`, ID đúng và
  binding verbatim ở một câu dev (2.174 ms). Jev shadow timeout ở 350 ms và trả
  kết quả trong 385 ms ở budget chẩn đoán 2.000 ms. Jev giữ off; human
  faithfulness/citation support đều `null`.
- PostgreSQL → Parquet và Dagster Bronze dùng projection cho cả bốn bảng;
  kiểm schema drift bằng cột canary. Restore 47 đối tượng PG, 283 courses,
  10 messages và 6 enrollments. Drill rollback 283 → 8 → 283 kiểm cả marker DB
  và manifest. Từ archive đã kiểm SHA, nạp 8 tài liệu vào Qdrant rỗng, probe đạt.
- Qdrant pause/resume làm ready/search trả 503 rồi 200. Load 72/72 HTTP 200;
  soak 180,8 s trên release cũ, 90 search và 18 SSE, p95 430,3/436,7 ms.
  Memory cgroup đầu/đỉnh/cuối 1.069/1.079/1.065 MiB. Tắt generation khi đo.
- Ghim SHA GitHub Actions, base API/Web và wheel Torch CPU. `npm audit` và
  `pip-audit` không tìm advisory trong phạm vi đã quét, gồm phép kiểm phiên bản
  upstream Torch riêng. Bandit 1.9.4 trên RC3 ghi 0 high, 26 medium, 48 low.
  APT cài bản vá từ snapshot đã kiểm chữ ký và hash. OSV trên source package
  Debian qua hai image giảm 99 → 81 và 113 → 105 advisory tương ứng. Tracker còn
  79 open/2 undetermined ở API, 104 open/1 undetermined ở Web. Đây là số match
  theo package/version. Phạm vi ảnh hưởng của từng advisory còn cần đánh giá.
- `npm test` hai lượt 330 PASS/44 file, lint/typecheck/build đạt. DataLake 31 PASS
  (hai cảnh báo deprecation của Dagster). Chromium trên catalog thật hai lượt
  và deploy journey hai lượt đạt. Với image đã vá, thêm lượt qua Caddy/PG16
  bookworm từ dump/Qdrant, HTTPS xác minh CA và hostname bằng client riêng;
  cookie đăng nhập Secure/HttpOnly/SameSite=Lax. Chromium cho phép CA tự ký
  trong context thử. Chi tiết gate ở [acceptance](../reports/engineering-20261207/ACCEPTANCE.md).

- Full candidate `20261207-085709-e97991e7ac82` có 283 tài liệu, 3.944 chunk.
  API ban đầu trả toàn tài liệu scikit-learn cho `python`. Glossary thêm Machine
  Learning vào query. Sau sửa, `python` và `py` cùng trả bốn tài liệu Python Docs;
  Chromium qua nguyên assertion trên stack HTTPS. Full suite RC6 đạt 1.048 PASS
  trong 267,39 s. 108 ranking trên sáu tập giữ nguyên sau khi sửa bí danh.
- Build lexical trước sửa khác SHA tại riêng từ điển IDF của BM25 do duyệt
  `set(tokens)`. Sau sửa, hai lần chạy module `itlr.pipelines.build_model` trên cùng
  catalog 283 dòng với `PYTHONHASHSEED=1` và `2` tạo bốn pickle trùng từng byte.
  SHA-256 của `retrieval_model.pkl` là `e7fd94d715617469b17339613f87f65e9434418d6abaa8f6a102178a101da379`.
- Trên full candidate, DeepSeek qua ASGI SSE trả `llm_extractive`, đúng expected
  item và binding verbatim trong 3.157 ms cho một câu dev công khai. Sau khi
  khởi tạo trust store trước inference, Jev shadow trả `definition` trong 264 ms
  ở deadline 350 ms. Hai smoke chỉ kiểm đường tích hợp. Kết quả so sánh giữa
  các index ở [báo cáo RAG](../reports/engineering-20261207/rag/RESULTS.md).
- Rollback RC6 trên bộ thử đưa con trỏ và marker PostgreSQL về release
  `20261206-193108-ca3e77c5c511`, còn 283 tài liệu. Web trả 503 trong lúc API
  giữ index cũ. Sau restart, Chromium qua các bước đăng nhập, tìm kiếm, chat và
  đọc lại tiến độ. Client TLS xác minh CA, hostname và cookie. Đối chiếu lại
  `CURRENT.json`, SHA-256 manifest, marker DB và HTTPS `/ready` đạt.
- Với generation tắt, soak 602 s ở concurrency 2 ghi 290 search và 58 SSE,
  p95 lần lượt 559,9 và 589,4 ms. Chưa có số đo tải trên staging đích. Đối chiếu
  executable trong hai image với snapshot Debian Tracker cho thấy 6/81 match API
  và 7/105 match Web chỉ đích danh tiện ích vắng mặt trong image. Inventory theo
  advisory ở `osv/*-rc6-components.json` trong bộ thử. 75 và 98 match còn lại
  cần xét tính áp dụng.
- API production từng có quyền ghi `itlr/engine.py` và thư mục chứa nó dù chạy
  dưới UID 10001. Check cấu hình Compose đã resolve trả `false` trước sửa và
  `true` sau sửa. API từ Compose với root chỉ đọc nạp được model, ghi được file
  tạm và qua Chromium trên release legacy. CI giữ phép kiểm quyền root filesystem
  và volume `/app/var`.
- ABBA riêng bước retrieval với Qdrant thật trên index 3.944 chunk và 108 vector
  E5 tính sẵn giữ nguyên thứ tự item/chunk. p95 trước/sau/sau/trước là
  86,35 / 70,57 / 69,06 / 96,34 ms. Lượt đối chứng vector catalog cộng centroid
  chỉ chạy ở dev, giữ nguyên cả recall, MRR và số câu âm trả rỗng.
- Hai container chạy `python -m scripts.build_all_v2 --real-only --no-activate`
  với `--result-file` riêng đều thoát 0 và trả receipt. RC6 tạo release
  `20261207-094946-20488e52a267` trong 2.974,4 s, manifest
  `031b1a3c18a0fa2a9aecc55164e1067df2f8e9a470acaf77d2fc2c9a1c210958`.
  Đã đối chiếu mọi SHA-256 trong manifest. Chín trong mười pickle trùng RC3,
  gồm toàn bộ vector và chunk metadata. Pickle BM25 trùng cả hai bản build
  lexical sau sửa. Trong lượt đo, quota builder RC6 tăng từ 2 lên 3 CPU sau khi
  RC3 kết thúc. Thời gian build chỉ mô tả lượt chạy này.
- Trên đúng receipt RC6, FastAPI trả cùng danh sách ID ở 108/108 truy vấn.
  HTTPS Chromium, client TLS và SSE đạt với API có root filesystem chỉ đọc.
  Sau publish và sau rollback về legacy, fingerprint của 11 enrollment, 11 hội
  thoại và 22 message đã tồn tại trước phép thử giữ nguyên. Bản nén của release
  RC6 có SHA-256 `4be018a72cf08e4a80803f8671980c59eec8ab76b65006e044ad03ea91d9153d`.
  Giải nén, kiểm từng SHA trong manifest và chạy `scripts.provision_qdrant` trên
  instance phục hồi đã thêm một collection gồm 3.944 point, `ENGINE_PROBE_OK 8`.

## Qdrant là vector backend duy nhất · 2026-12-07

- Gỡ FAISS/hnswlib khỏi đường serving, hai embedding builder và dependency.
  Build V2 kiểm collection Qdrant trước khi activate. Compose local/production có
  Qdrant nội bộ. [Runbook nạp collection](../deploy/qdrant/README.md).
- Qdrant 1.20.3 trên loopback, bản sao 283 tài liệu: `scripts.provision_qdrant`
  thành công. Chặn import hai thư viện cũ rồi kiểm `/ready`, `/api/search` (3 kết quả)
  và `/api/chat` (extractive). Không gọi provider trả phí.
- Build và probe 8 tài liệu thật, 12 đoạn bằng E5 offline. Thư mục mới không có
  `ann_*`. Engine mở lại collection theo cùng manifest ở chế độ chỉ đọc.
  Compose local/production và release overlay qua `config --quiet`.
- Full `python -m pytest -o addopts= -q` với khóa provider unset: 1.017 PASS (98,25 s).
  Web typecheck/lint/build và 308 Vitest PASS. Ruff và `git diff --check` PASS.
- Chưa đổi runtime, con trỏ release hoặc xóa artifacts đang phục vụ. Release cũ
  có thể nạp lại vào Qdrant từ `chunk_meta.pkl` và `chunk_embeddings.pkl` sau kiểm integrity.

## Qdrant hybrid · 2026-12-07

- Nạp và mở collection Qdrant 1.20.3 theo SHA manifest/catalog trong engine, probe trước
  activate và trả 503 khi backend mất khả dụng. Kiểm FastAPI `/ready`, search, lỗi
  Qdrant mô phỏng và phục hồi với collection thật trên loopback. Bản sao 283 nguồn
  dùng artifacts cũ để đối chiếu. Builder mới chạy offline với multilingual E5 và
  probe thành công trên 8 tài liệu thật, 12 chunk. Chưa xác nhận rebuild toàn bộ corpus
  với cách chia đoạn mới. Runtime, database và pointer đang phục vụ giữ nguyên.
- `python -m eval.compare_retrieval --arm hybrid --out …` trên cùng bản sao 283 nguồn,
  chạy riêng từng backend, mỗi arm một thread BLAS. Qdrant và FAISS trả cùng thứ tự
  item ở cả 108 query có nhãn do kỹ sư soạn. Confirmation Qdrant Recall@5
  `0,6875`, từ chối đúng `5/6` câu negative, p95 `124,8 ms`; FAISS p95
  `109,6 ms`. Đây là phép đo tuần tự, không phải kết quả tải đồng thời.
- `--min-pct 82/86 --sets engineering`: 82 cho holdout recall 1,0 nhưng chỉ từ chối
  `2/6` negative. 86 giữ `5/6` negative ở holdout nhưng recall còn `0,4167`.
  Giữ 84 cho discovery. Web áp chính sách nội bộ, API vẫn nhận `min_pct`.
- `--arm rerank --sets confirmation`: CrossEncoder BGE ở CPU, pool mặc định tối đa
  32, recall vẫn `0,6875`, MRR giảm từ `0,6875` xuống `0,6250`, p95 tăng từ
  `124,8 ms` lên `7.743,3 ms` và mean CPU từ `97,9` lên `1.545,3 ms`.
  Giữ rerank tắt mặc định cho Qdrant. Số đo CPU/RSS là của tiến trình Python.
- Kết quả từng query và hash input lưu tại
  [qdrant-hybrid-2026-12-07](../reports/final-e2e-evidence/qdrant-hybrid-2026-12-07/).
  Human entailment và human citation support vẫn `null`.
- Smoke có ủy quyền với khóa chỉ qua stdin/bộ nhớ. DeepSeek trả phản hồi 1.082 ms
  với nguồn Docker truy hồi từ Qdrant nhưng không bind được citation. Với một fixture
  có bằng chứng hiển nhiên, DeepSeek bind quote đúng và citation valid trong 1.465 ms.
  Jev `jev-1.14.0` trả schema hợp lệ, nhãn `comparison`, 309 ms trong chế độ shadow.
  Các phép đo đơn lẻ không thay calibration hoặc cấu hình provider đang phục vụ.
- Web chạy `npm run typecheck`, `npm run lint`, `npm run build` và `npx vitest run`;
  308 test PASS. Ruff và `git diff --check` PASS.
- Full Python `python -m pytest -o addopts= -q` với khóa provider unset, model offline,
  rerank tắt và một thread BLAS: 1.029 PASS (91,59 s). Compose local + release profile
  Qdrant qua `docker compose config --quiet`.

## Giao diện học · 2026-12-07

- Áp dụng frontend-design/frontend-ui-engineering: palette xanh lá trầm, sidebar sáng, body 16px, vùng bấm radio lớn, focus rõ, đường chặng học, dashboard có lối vào ba cách học. Cập nhật copy trợ lý/dự án/lộ trình; không đổi API, DB hay model.
- `web`: typecheck/lint/build PASS; Vitest 306 PASS (7,49s). Chrome trên stack cô lập với 283 nguồn, hai lượt PASS: dashboard/learning/chat/journey tại 1440/390/320px không tràn ngang, menu mobile, radio bàn phím, diagnostic → liên kết dự án → tạo/nộp/reload, giữ kế hoạch cũ. 0 page exception/HTTP 5xx. Đã xem ảnh dashboard desktop, learning desktop và chat mobile. Independent scoped review không có blocker.
- Evidence: `reports/engineering-20261207/study-ui/verification.json`, screenshots và SHA256. Không phải full WCAG audit; generation tắt trong test, không đo lại model. Không thay Python nên không chạy lại pytest trong lượt UI. Giữ các blocker/gate rộng hơn ở checkpoint trước.

## Liên kết lộ trình → dự án · 2026-12-07

- Roadmap đã có `projectUrl` nhưng view bỏ qua; Journey không đọc project query. Bổ sung nút mở dự án, allowlist hai slug và chọn sẵn mẫu. GET không thay kế hoạch; POST vẫn giữ validation/quyền và lịch sử.
- Regression mới: 7 FAIL trước sửa → PASS; focused 44 PASS. Full Web `npx vitest run`: 306 PASS; typecheck/lint/build PASS. Chrome trên PostgreSQL/FastAPI/Web cô lập với 283 nguồn chạy hai lượt PASS: diagnostic v2 → link deploy → reload → tạo kế hoạch → nộp bài; giữ kế hoạch cũ, 0 page exception/HTTP 5xx. Generation tắt; không chứng minh real-model.
- Full Python (provider keys unset): `968 passed in 87.43s (0:01:27)`. Independent review liên kết không có blocker.
- Evidence: `reports/engineering-20261207/project-links/`. Web localhost:3000 đã restart với môi trường cũ; backend DeepSeek không restart. Không migrate database đang phục vụ.
- Phạm vi nâng cấp assistant/placement rộng hơn vẫn chưa hoàn tất; đặc biệt stage diagnostic 0–2 và roadmap 1–3 cần regression tích hợp và đồng bộ ở lượt tiếp theo. Không coi suite xanh là xác nhận đúng việc ưu tiên kỹ năng yếu. Laya giữ off: held-out lịch sử assist không kích hoạt quyết định nào, chưa đủ cơ sở bật phục vụ.

Cập nhật: 2026-12-06. Thứ tự ưu tiên: yêu cầu phiên hiện tại → AGENTS/CONSTRAINTS →
code và bằng chứng chạy mới → nhật ký lịch sử. Kế hoạch cũ không cấp quyền commit,
publish, migration hoặc gọi provider trả phí.

### Agent + DeepSeek · 2026-12-07 (ủy quyền provider trực tiếp từ người dùng)

- Coach escape dữ liệu trong prompt và giới hạn trên chuỗi sau escape, tổng system/user ≤12.000 ký tự; giữ ranh giới các vùng và ưu tiên câu hỏi. RED: 5 ca chèn thẻ; review độc lập tìm thêm ca mở rộng `&` vượt ngân sách, RED trước sửa và PASS sau sửa.
- Client DeepSeek chat/stream gửi `thinking=disabled` mặc định, opt-in `DEEPSEEK_THINKING=enabled`, từ chối cấu hình sai. RED 5 ca trước sửa. Đọc tài liệu chính thức và gọi `/models` thật xác nhận `deepseek-flash`. A/B một prompt: mặc định 1,495s/340 completion tokens, disabled 1,051s/262; không coi là benchmark thống kê hoặc nguyên nhân đã chứng minh của LLMError đầu tiên.
- Fresh full Python **931 PASS (87,65s)**; Web **248 PASS / 40 files**, typecheck/lint/build PASS; focused **158 PASS**. [Logs, scripts và kết quả](../reports/engineering-20261207/deepseek-agents/verification.json). Unit tests unset cả hai provider keys.
- API thật trên localhost:8000: plan/review tĩnh/Coach/refusal/chat SSE trả 200; Coach có phản hồi DeepSeek thật 0,915s và có fallback do citation sai. Chat final `llm_extractive`; không đánh đồng với prose generation hoặc entailment. Browser Chrome chỉ kiểm trang đăng nhập localhost:3000, HTTP 200/0 exception, chưa authenticated E2E trong lượt này.
- API/Web đang chạy local. Key chỉ ở bộ nhớ tiến trình backend, không lưu vào source/env/log/report; restart cần cấp lại. Web thiếu hàng `catalog_sync_release`: xác minh checksum 283 resources khớp engine, không pending publication, lock transaction rồi insert identity hiện hành; không sửa catalog/users/schema. Hai readiness trả 200 sau đó.
- Chưa đạt toàn bộ G01–G15; CF model vẫn thiếu, citation fallback vẫn có, human faithfulness chưa đo.

### Dự án deploy thay vì ép FastAPI · 2026-12-07

- Tái hiện API: mục tiêu “Tôi muốn thực hành deploy ứng dụng” vẫn trả `expense-api`/POST expenses. Nguyên nhân là template, Web payload/schema/SQL, quiz và CHECK PostgreSQL đều khóa dự án FastAPI.
- Thêm `deploy-app` (5 mốc/6 nhiệm vụ), chọn auto hoặc tường minh; query retrieval theo dự án; quiz DevOps, nộp text/config/runbook, ghi project/track đúng. `/journey?new=1` tạo kế hoạch thay thế, giữ kế hoạch cũ. Chỉ hỗ trợ hai template, chưa hỗ trợ dự án tùy ý.
- Rubric deploy review tài liệu tĩnh, `execution=not_run`/`runtime_verified=false`; không chạy Docker, xác minh log hoặc bảo đảm YAML hợp lệ. Independent review phát hiện USER bị ghi đè; bốn ca RED rồi sửa kiểm USER stage cuối.
- Browser thật PostgreSQL/FastAPI/Express/Chrome **2 lượt PASS**: tạo FastAPI rồi chuyển deploy, quiz DevOps, không có nhiệm vụ FastAPI, nộp nhiệm vụ đầu đạt review tĩnh/mở nhiệm vụ kế, reload giữ tiến độ; DB giữ hai kế hoạch superseded và hai deploy active/track devops. 0 browser exception/5xx. Lượt đầu phát hiện CHECK database chỉ cho expense-api (502), đã sửa; một lỗi harness đọc response body sau navigation được giữ riêng.
- **963 Python tests PASS (85,19s)**, **252 Web tests PASS**, typecheck/lint/build/Ruff/diff PASS. [Bằng chứng](../reports/engineering-20261207/deploy-journey/verification.json).
- Runtime localhost:8000/3000 đã restart, DeepSeek giữ trong bộ nhớ backend. Nâng duy nhất CHECK `learning_plans_project_slug_check` của DB local; checksum toàn bộ 3 kế hoạch trước/sau không đổi. API thật trả deploy-app/6 nhiệm vụ; Web ready 200. Không tự thay mục tiêu hay kế hoạch đang học của người dùng.

## Chu kỳ mới nhất

### Refresh metadata invalidation và BM25 · 2026-12-07

- Sau sửa, full Python chạy hai lượt liên tiếp: **919 PASS / 85,78s**, **919 PASS / 90,95s** với provider keys unset, generation/reranker tắt và một thread BLAS. [Logs và SHA256](../reports/engineering-20261207/category-regression/SHA256SUMS.txt). Independent review B01–B04 không có finding chặn, **65 test PASS**; chỉ review các sửa đổi này, không thay full-diff review.
- [Chrome chat/Journey](../reports/engineering-20261207/chat-journey-browser/verification.json) chạy hai lượt thật: SSE, click nguồn, lịch sử sau reload; tạo Journey, needs_revision, coach và persistence. Generation tắt; chưa chứng minh successful assessment/cancellation hoặc real-model E2E.

- Tái hiện refresh bỏ rebuild khi đổi `Source.category` trong `extras_json` mà crawl báo unchanged. Fingerprint nay gồm category; chỉ đổi `max_items_per_run` vẫn idempotent. Regression qua `refresh.main()` trên SQLite/artifacts tạm FAIL trước sửa, PASS sau. `tests/test_refresh_invalidation.py`: **39 PASS**, 1,93s; assertion bổ sung crawl-limit được chạy lại **1 PASS**. Logs `/tmp/itlr-category-red.log`, `/tmp/itlr-category-green.log`.
- BM25 query bỏ function words tiếng Việt có dấu, giữ document vocabulary/length và legacy pickle. Parent chạy độc lập BM25/chunks/retrieval: **24 PASS**, 2,72s. A/B dev/holdout/challenge không đổi recall hoặc negative-empty; không coi là giải quyết G07. Bằng chứng [rag-stopwords](../reports/engineering-20261207/rag-stopwords/comparison.json).
- Rerun full Python trước hai thay đổi trên: **916 PASS**, 84,06s; [bằng chứng lưu kèm SHA256](../reports/engineering-20261207/recheck-20261206T230151Z/provenance.json). Đây không phải chứng nhận tree sau sửa. Dense/hybrid all-set đã chạy đồng thời: timing chỉ quan sát, không dùng làm benchmark SLO so sánh cô lập.
- Chrome stack thật cô lập chạy register/search/details hai lần; [scope và gaps](../reports/engineering-20261207/browser-current/verification.json). Chat/Journey/social/upload/admin/reset chưa được chứng minh bởi các lượt này. [Security/resilience](../reports/engineering-20261207/security-resilience/verification.json): restore/restart PostgreSQL fixture PASS, không chứng minh HTTP toàn stack sau recovery; torch CPU audit chưa bao phủ, Bandit cần triage.

### Bootstrap offline corrections · 2026-12-07

- Import snapshot giữ metadata nguồn từ cấu hình; engine probe kiểm title và đúng ID thuộc candidate thay truy vấn cố định Kubernetes. Parent review diff và chạy lại `env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY USE_OLLAMA=0 DISABLE_RERANKER=1 .venv/bin/python -m pytest tests/test_index_probe.py tests/test_export_curated_snapshot.py -o addopts='' -q`: **24 PASS (3,10s)**. CHANGELOG và runbook DEPLOY đã cập nhật; `git diff --check` PASS.
- Bằng chứng của nhánh bootstrap: [verification.json](../reports/engineering-20261207/bootstrap/verification.json), kèm logs/SHA256. Import 283 nguồn, Docker build/pip check PASS; build network-disabled 8 tài liệu/85 chunk, self-retrieval 8/8. Chưa build embedding toàn bộ 283 tài liệu hoặc xác minh PostgreSQL/browser; không coi G01 toàn stack đã đạt.

### Hybrid confirmation diagnostic · 2026-12-07

- Reranker confirmation mới: `eval.compare_retrieval --arm rerank --sets confirmation --out /tmp/itlr-rerank-confirmation-fresh.json` với cùng env offline bên dưới exit 0. Recall@5 `0,6875`, MRR `0,625`, negative-empty `5/6`, p95 `7.445,6 ms`, peak RSS `2.465,4 MiB`. Không tăng recall so với hybrid, không đủ bằng chứng để bật phục vụ.

- Chạy lại `env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 USE_OLLAMA=0 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m eval.compare_retrieval --arm hybrid --sets confirmation --diagnose --out /tmp/itlr-hybrid-confirmation-diagnostic.json` trên artifact real-only 283 item; lệnh exit 0. Input hashes trong JSON được giữ để đối chiếu tập frozen.
- Confirmation Recall@5 hybrid = 0,6875; lexical lần chạy mới = 0,8750 (`/tmp/itlr-rag-lexical-recheck-20261207.json`). Hybrid từ chối đúng 5/6 câu negative; lexical 0/6. Năm câu VI `5031`, `5062`, `5073`, `5084`, `5109` đều có `ceiling_recall=0` khi áp ngưỡng cosine 0,84 trước ranking; 4/5 query không bị chuẩn hóa đổi nội dung. Đây là mất ứng viên trước RRF/reranker, chưa có bản sửa được kiểm chứng; **G07 chưa đạt**. Không hạ ngưỡng hoặc đổi frozen judgments để hợp thức hóa PASS.
- Kiểm BM25 chunk trực tiếp trên cùng artifact: điểm chunk tốt nhất của năm tài liệu đúng lần lượt `9,75 / 11,12 / 13,23 / 26,53 / 6,41`; top chunk thường thuộc tài liệu CI/CD khác (`5266–5273`) với điểm cao hơn. Câu negative cũng có BM25 cao đến `45,7`. Vì vậy mở cổng chỉ dựa điểm BM25 tuyệt đối sẽ tăng false positive; cần thiết kế và đánh giá cổng độc lập trên held-out trước khi sửa serving.
- Fresh full-arm rerun (cùng input/corpus SHA nêu trên, artifact `20261206-193108-ca3e77c5c511`, model cache offline, keys unset): `python -m eval.compare_retrieval --arm dense --out /tmp/itlr-dense-all-fresh.json` và `--arm hybrid --out /tmp/itlr-hybrid-all-fresh.json` đều exit 0. Recall@5 theo release/dev/holdout/confirmation: dense `0,9286/0,8333/0,7500/0,6875`; hybrid `0,9286/0,8333/1,0000/0,6875`. Negative-empty lần lượt dense `1/0,8333/0,8333/1`, hybrid `1/0,8333/0,8333/0,8333`. Peak process RSS khoảng 1.556 MiB mỗi arm, p95 truy vấn hybrid khoảng 155–197 ms theo split trong lần chạy này. Chưa chạy reranker full-arm mới; các phép đo trước đó vẫn chỉ là lịch sử.

### Sửa HTTP 500 của coach · 2026-12-07

- Log FastAPI xác nhận `run_coach` gọi `.get()` trực tiếp trên tuple do retrieval
  trả về. Đọc nhóm tài liệu từ tuple trước khi gọi coach.
- Hai ca API với fixture engine (có nguồn và không có nguồn) tái hiện HTTP 500
  trước sửa, rồi PASS sau sửa. `env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY ITLR_AGENT_LLM=0 .venv/bin/python -m pytest tests/test_agent.py -o addopts='' -q`
  đạt 57 PASS. `git diff --check` PASS. Chưa restart API đang phục vụ.

### Chẩn đoán 404 và bài áp dụng ISBN · 2026-12-06

- Kế hoạch có lý do và nhịp từng mốc; review có tiêu chí ưu tiên; coach phân nhánh
  chẩn đoán theo lựa chọn. Bài ISBN chấm theo luật trong Web và lưu riêng ở task messages.
- PASS: `env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY .venv/bin/python -m pytest tests/test_agent.py tests/test_chatbot_quality_vi.py -o addopts='' -q` (68),
  `cd web && npm run typecheck && npx vitest run src/routes/journey.routes.test.ts src/services/journey.test.ts src/views/views.test.ts` (36),
  `node --check web/src/public/journey.js`, `git diff --check`.
- `.venv/bin/python -m eval.eval_decision_routing --summarize-saved reports/laya-decision-poc-2026-12-06/holdout_final.json`
  đọc 27 câu rule bỏ sót, 0 assist accepted. Chưa đo Laya mới hoặc thử điều phối
  sư phạm. Chưa chạy full suite hay E2E trình duyệt/PostgreSQL cho bài ISBN.

### Bài luyện 404 trong Journey · 2026-12-06

- Reviewer gợi ý bài luyện theo tiêu chí 404. Coach cung cấp hai nhánh tự chọn
  và bài áp dụng ISBN. Chưa chấm bài áp dụng, chưa đo Laya cho quyết định sư phạm.
- PASS: `env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY .venv/bin/python -m pytest tests/test_agent.py -o addopts='' -q` (53),
  `cd web && npm test -- --run src/routes/journey.routes.test.ts src/views/views.test.ts` (28),
  `node --check web/src/public/journey.js` và `git diff --check`.
- Chưa chạy full suite hoặc E2E trình duyệt.

### Mở rộng corpus CI/CD & ML · 2026-12-06

- Thêm 22 trang official vào `configs/curated.resources.json`: GitHub Actions
  (CC-BY-4.0), GitLab CI/CD (CC-BY-SA-4.0), scikit-learn và PyTorch tutorials
  (BSD-3-Clause). Crawl **294/294 trang, 0 lỗi**; catalog real-only **283 tài liệu**.
- Phân loại theo source: OWASP/FastAPI security → An ninh mạng; CI/CD → DevOps;
  scikit-learn/PyTorch → Trí tuệ nhân tạo. Snapshot hiện tại: Lập trình 108, DevOps 61,
  AI 47, CSDL 40, An ninh mạng 27.
- Thêm `platform`/`level` hiển thị (hết lặp “author · author”), license files trong
  `data/licenses/`, và category override trong `Source.extras_json`.
- Search: bỏ cụm chung (“lộ trình”, “cơ bản”, “khóa học”...), concept evidence gate chỉ
  giữ title/topics khớp concept. CI/CD trả GitLab/GitHub docs; ML trả scikit-learn;
  An ninh mạng trả OWASP; query thiếu dữ liệu trả rỗng kèm ghi chú.
- Candidate đã được copy vào `var/artifacts/versions/20261206-193108-ca3e77c5c511`
  và **activate**: `CURRENT.json` trỏ bản real-only 283 (`items=283`,
  `catalog_mode=real`). PostgreSQL/Web sync 283, `/ready` API/Web đều 200. Bản mixed
  5.261 cũ vẫn còn trong `history` để rollback. Full gate: **877/877 Python PASS**,
  **238/238 Web PASS**; search CI/CD/ML/An ninh mạng đã kiểm trực tiếp.

### Phase 2 — catalog P1, deep-module refactor và runtime deps · 2026-12-06

**P1 runtime catalog (local).** Pointer `20261205-161644-302b7c516ddb` trỏ artifact
5.261 item: 5.000 `legacy:synthetic` (ID 1–5000) + 261 crawl (ID 5001–5273). Engine
digest `47d719…`; PostgreSQL `courses` có 261 crawl, digest `47648d…`; Web `/ready`
so digest crawl-subset của PG với digest đầy đủ của engine ⇒ **503** nếu Web chạy, còn
search FastAPI đang trả 95% item synthetic. Code hiện tại đã chặn tái diễn: build mặc
định `real_only=True`, `--include-legacy` bắt buộc `--no-activate`,
`verify_web_catalog._check_index_rows` từ chối candidate synthetic. Chạy
`build_catalog(real_only=True)` cho đúng 261 item, digest `47648d…` khớp PG/Web.
**Không rebuild/activate artifact đang phục vụ** trong lượt điều tra P1 ban đầu; cần
phê duyệt vận hành để build real-only → probe → activate → reload → sync Web. Đây là
blocker local, không phải verdict production. **Đã remediate sau đó:** candidate 283
real-only được probe PASS, activate và sync PostgreSQL/Web; xem mục “Mở rộng corpus
CI/CD & ML”.

**Refactor (5 hàm mục tiêu).** `code_review._python_facts` F66→A5,
`_function_facts` F51→A1; `decision.parse_decision` E32→A2;
`presentation.synthesize_answer` E31→A2 (5 builder theo mode);
`scripts/refresh_pipeline.main` F54→E33 (`_build_candidate`,
`_resume_pending_release`). Rubric characterization 190 lượt/931 tiêu chí vẫn
SHA-256 `a9e9ff98…`; 5 mode presentation vẫn khớp SHA-256 đã freeze. Không đổi
REST/SSE/CLI/schema/pickle contract.

**Quan sát catalog.** Fingerprint engine thêm `synthetic_items` và `catalog_mode`
(`real|mixed|unknown`) để `/health` phát hiện artifact lẫn synthetic. Test mới chặn
candidate synthetic, real-only catalog lẫn legacy, và provenance real/mixed/unknown.

**Dependency/Docker.** `requirements-runtime.txt` (runtime + ingest) tách khỏi
`requirements-eval.txt`. API image cài runtime với `-c requirements-cpu-py312.lock`
(constraint), không còn `-r lock` kéo toàn bộ eval. Image `2,76 GB → 2,6 GB`
(−160 MB), package `100 → 87`; `lightgbm/shap/matplotlib/pytest` không còn trong image
(trước đó import còn lỗi `libgomp.so.1`). `requirements.txt` vẫn full cho dev/CI/eval.

**Kiểm chứng.** 875/875 Python PASS, coverage `itlr/` 77,46% (6.549/8.455);
238/238 Vitest PASS (53,07% dòng), Web typecheck/lint/build PASS. DataLake 30/30 PASS
(Python 3.11 + Dagster 1.5.9, 2 warning deprecation). PostgreSQL disposable: migrate
schema hiện tại + `web/integration/catalog.cjs` PASS (identity, tombstone, retry,
concurrency, enrollment). Retrieval lexical (261 item, 23 query, 3 repeat): Recall@5
0,9762, MRR@5 0,7714, nDCG@5 0,8195; peak RSS 442,8 MiB. Docker build PASS; container
không artifacts `/live` 200, `/health`/`/ready` 503, `/metrics` 403; với volume artifacts
`/ready` 200 và `/health` trả `items=5261`, `synthetic_items=5000`, `catalog_mode=mixed`.
Bandit 0 High, pip-audit 0 advisory trên gói audit được (torch CPU không audit được),
npm audit 0. **NOT VERIFIED:** serving/browser E2E trên PG (bị chặn bởi artifact P1),
backup/restore, soak dài, human faithfulness và production SLO.

### Dọn dead code và giảm complexity rubric · 2026-12-06

Phạm vi: chỉ source Python đã kiểm chứng zero-reference; không đổi REST/SSE/CLI/schema,
artifact hay đường retrieval. Baseline và sau sửa đo trên cùng working tree.

- Gỡ `itlr/chatbot/opencode_client.py` (27 dòng, không caller), 119 dòng item-retrieval
  legacy trong `itlr/core/recommender.py` (`recommend`, `recommend_by_query`,
  `query_item_score`, `hybrid_score`, `compute_similarity`, `tags_to_corpus`), helper
  không dùng (`coach.retrieval_queries`, `extract._clean_html_soup`,
  `plan.all_task_slugs`, `store.reactivated_count`) và hằng `VERSIONS_DIR`,
  `LAST_RUN_JSON`.
- Tách `rubric._status_for` (radon F 97) thành evaluator theo `kind`; dispatcher còn A (5).
  Giữ nguyên message, evidence, thứ tự tiêu chí và semantics. Thêm test chặn drift giữa
  `_CODE_KINDS` và `_KIND_EVALUATORS`.
- `.claude/worktrees/` (108 MB, 4 worktree tạm) vào `.gitignore`; không xóa worktree.

**Đo.** Python 33.186 → 33.046 dòng (−140). Radon trung bình 5,56 → 5,52; `itlr/` không
còn F/E ngoài `code_review` (F 66/F 51), `presentation.synthesize_answer` (E 31) và
`decision.parse_decision` (E 32) — giữ nguyên vì là đường xử lý đã được kiểm chứng.
`ruff`, `compileall`, `git diff --check` PASS.

**Kiểm chứng.** 872/872 Python PASS; 238/238 Vitest PASS (53,07% dòng); typecheck/lint
PASS. Coverage statements `itlr/` 76,65% → 77,26% (8.455 → 8.381 câu lệnh). Rubric
characterization 190 lượt/931 tiêu chí cho output SHA-256 `a9e9ff98…` khớp baseline.
Bandit 0 High (27 Medium), pip-audit 0 advisory trên gói audit được (torch CPU
không audit được), npm audit 0, `uv pip check` 103 gói tương thích. Docker image build
từ working tree; container `/live` 200, `/ready` 503 khi không mount artifacts (đúng
hành vi fail-closed). Uvicorn trên host với artifacts hiện có: `/ready` 200,
`items=5261`, version `20261205-161644-302b7c516ddb`. Lexical diagnostics hiện tại
(261 item, 23 query, 3 repeat, không rerank): Recall@5 0,976, MRR@5 0,771, nDCG@5 0,820,
p95 93,4 ms; đây là số của bộ query hiện tại, không phải A/B với baseline 8 query cũ.

**Không chạy lại.** DataLake suite (thiếu Dagster trong venv local), PostgreSQL/Web
integration và E2E browser (không đổi code Web/PG), human faithfulness và production
SLO (vẫn `null`/NO-GO). Retrieval A/B không cần vì diff chỉ xóa hàm zero-reference.

**Debt còn lại.** `code_review._python_facts/_function_facts`, `presentation.synthesize_answer`,
`decision.parse_decision` và `scripts/refresh_pipeline.main` vẫn là hàm dài; chỉ nên tách
khi có nhu cầu sửa hành vi và test bao phủ tương ứng.

### Refactor sau LOCAL READY · 2026-12-06

Checkpoint trong lúc kiểm chứng. Baseline là working tree sau remediation, gồm 1.186
file trong `/tmp/itlr-refactor.6d02013x/before`. Đối chiếu từng file bằng
`before-sha256.json`. Đợt này đã sửa catalog, embedding, rubric, provenance của eval
và vòng đời request Web. Hướng dẫn native đã cập nhật thứ tự migrate, build và publish.

Suite Python cuối đạt 871 PASS, coverage statements trên `itlr/` 76,65%. Web đạt
238 PASS, coverage dòng 53,07%. DataLake đạt 30 PASS. Hai test mới tái hiện trường
hợp rubric bỏ qua handler hỏng sau một handler hợp lệ. Sau sửa, bộ 931 kết quả
tiêu chí trên 190 lượt đánh giá khớp baseline từng byte.

Build E5 toàn corpus đang chạy ở `/tmp/itlr-refactor.6d02013x/full-rebuild`.
Đợt Docker/PG cuối lấy đường dẫn từ `/tmp/itlr-refactor.6d02013x/system/final-directory`.
Chỉ chốt verdict sau khi có kết quả của hai phép kiểm trên.

### Remediation tiếp nối từ `ff894a7` · 2026-12-06

**LOCAL READY**, Linux single-host. Cả 21/21 finding trong phạm vi yêu cầu và một
lỗi build corpus nhỏ phát hiện lúc kiểm chứng đã VERIFIED local. OPEN, IN PROGRESS
và BLOCKED đều bằng 0 trong phạm vi này. [Bằng chứng, metrics và danh sách file](../reports/final-e2e-evidence/remediation-2026-12-06/verification.json)
có [SHA-256](../reports/final-e2e-evidence/remediation-2026-12-06/SHA256SUMS.txt).
Log gốc ở `/tmp/itlr-remed.fKGnU8` trừ khi ghi đường dẫn khác.

| Finding | Trạng thái | Nguyên nhân, thay đổi và bằng chứng |
|---|---|---|
| P1-01 Catalog consistency | VERIFIED | CSV từng xuất từ corpus khác index. Candidate đã probe nay cung cấp catalog cho build, export và PG. So đủ 16 trường của 261 tài nguyên, 0 thiếu hoặc lệch. Chrome mở đúng 8/8 detail với mỗi ngưỡng 0 và 84. Xem `/tmp/itlr-closeout-e2e.NYDG79/browser/gate.log`. |
| P1-02 Resource identity | VERIFIED | ID từ CSV cũ có thể trỏ sang tài nguyên khác. Kiểm owner và link hai chiều, tách miền ID và giữ tombstone. PG16 kiểm enrollment, blank link, metadata, retry và concurrent append. Sau release đầu tiên, chỉ coordinator được đổi hàng crawl. Bốn batch chứa CSV cũ bị rollback. Xem `floor-green.log`, `stale-crawl-green.log` và `web/integration/catalog.cjs`. |
| Publication và idempotency | VERIFIED | Các bước ghi rời nhau có thể thực hiện lặp lại. Request key, transaction PG, receipt và replay theo version cho phép hoàn tất sau gián đoạn. Kiểm qua `web/integration/catalog.cjs` và `pinned-release-faults.log`. |
| Atomic CSV/snapshot | VERIFIED | Ghi hai đích riêng từng để lộ snapshot cũ. Hai alias đọc một generation có pointer nguyên tử. Đã ngắt process tại từng rename khi chuyển file legacy. Xem `tests/test_export_web_catalog.py`. |
| Immutable release candidate | VERIFIED | Mirror có thể đổi giữa build và export. Catalog nằm cùng index, tạo version độc quyền, kiểm SHA-256 khi retry. Receipt mới sai tên version hoặc thiếu digest hợp lệ bị từ chối trước khi ghi trạng thái pending. Bản cũ chỉ dựng catalog từ index đã kiểm integrity. Xem `release-review-final.log`, `private-version-green.log`. |
| Refresh khi fingerprint giữ nguyên | VERIFIED | Nhánh bỏ build từng bỏ qua publish/sync/reload còn chờ. Coordinator dùng lại version và receipt đang chờ. Xem `tests/test_refresh_invalidation.py`. |
| Build policy fingerprint | VERIFIED | Đổi preset, bật CF hoặc đổi kích thước/overlap chunk cần index khác. Các tham số này cùng nội dung nguồn tham gia fingerprint. Xem `final-refresh-green.log`. |
| Retention và deferred activation | VERIFIED | GC từng có thể xóa candidate chờ sync hoặc ảnh hưởng artifact legacy. Khóa candidate, marker deferred, active pointer và rollback target xác định bản cần giữ. Xem `tests/test_versioning.py`. |
| Pointer, history và rollback | VERIFIED | Ghi mirror thất bại sau commit từng báo sai kết quả activate. Pointer chứa lịch sử chính, mirror lỗi phát warning và được sửa khi retry. Process exit rồi rollback có test riêng. Xem `release-review-final.log`. |
| DB → CSV | VERIFIED | Sau commit hoặc khôi phục CSV từ backup, projection có thể cũ. Outbox lưu source và tombstone. Projector chạy lại khi file đổi hoặc restart. Xem `identity-reconcile-green.log`. |
| Stale lock và multiline CSV | VERIFIED | Việc thu hồi marker cũ có race, còn tách vật lý từng dòng làm vỡ field có newline. Flock dùng cùng inode giữa Node/Python, parser đọc record CSV. Có kiểm tra concurrent writers và SIGKILL. |
| FAISS full-corpus ranking | VERIFIED | Dense path từng sắp xếp cả corpus. Tính cosine theo tập đủ điều kiện rồi chọn top-k, giữ floor, tie-break và unique item. Xem `resume-chunks-{baseline,current}.log`. |
| Rubric evidence | VERIFIED | Bằng chứng ở hàm ngoài scope có thể đổi điểm task. Phân tích AST theo handler/test, scope của helper và thân dependency. Xem `independent-final.log`. |
| Sidecar validation | VERIFIED | Model list, digest hoặc scalar sai kiểu có thể được chấp nhận. Kiểm contract và giới hạn thời gian gồm cả chờ slot. Test dùng sidecar fixture, decision mặc định off. |
| Readiness | VERIFIED | PG nhận kết nối vẫn có thể thiếu schema hoặc lệch index sau commit. Web kiểm schema, outbox, digest catalog và release của engine. PG16 và FastAPI thực trả 503 khi lệch rồi 200 sau reload. Xem `served-pg.log`. |
| Password reset | VERIFIED | Các lần phát token đồng thời có thể chồng lên nhau. Khóa hàng user và đóng token cũ trong transaction. Bốn request HTTP đồng thời để lại một token hiệu lực. Xem `web/integration/serving.mjs`. |
| Video và Parquet | VERIFIED | Buffer toàn video/bảng làm tăng bộ nhớ theo dữ liệu. Video đọc slice có kiểm quyền, Parquet dùng named cursor và file tạm. Range 785.363 byte khớp nguồn, Parquet 2.200 hàng qua 3 row group, 6 lỗi upload giữ pointer cũ. Xem `real-media.log`, `real-parquet.log`. |
| SSE backpressure | VERIFIED | Web từng tiếp tục đọc upstream khi downstream đầy. Chờ drain có deadline và abort khi close. Xem `coverage-focused.log`. |
| HF_HOME | VERIFIED | Probe hoặc smoke từng ghi đè cache được cấp. Tôn trọng biến môi trường tại các entrypoint. Xem `hf-smoke-green.log` và log build offline. |
| Journey evidence | VERIFIED | Giới hạn trang lịch sử làm mất bài đã pass. Truy vấn bù submission theo task và owner, PG integration giữ đúng evidence sau 70 bài mới. |
| CI và reproducibility | VERIFIED | CI thêm job DataLake, PG integration và lock CPU 3.12. Đã chạy migration → catalog → authenticated HTTP trên cùng DB. Image local khớp 99/99 package. Xem `ci-web-order.log`, `ci-lock-closure.json`. GitHub-hosted chưa chạy. |
| Phát hiện bổ sung — build corpus nhỏ | VERIFIED | Với 8 tài nguyên có cùng topics, `max_df=0.88` loại hết vocabulary của trường phụ ở cả baseline và mã trước sửa. Builder ghi warning và bỏ trường phụ rỗng, vẫn bắt buộc trường `full`. Build offline đủ 63 chunk, self-retrieval 8/8, engine probe PASS. Trên 261 tài nguyên, vocabulary, IDF và 3 ma trận lexical khớp từng giá trị. Xem `/tmp/itlr-small-corpus.gA8Nny`. |

**Đo lại.** Lexical TF-IDF + BM25 dùng đúng 261 item, 8 query và 160 request. Recall@5
1,000, MRR@5 0,938 và nDCG@5 0,954 bằng baseline. Microbenchmark chunk dùng seed 7,
32 chiều, 2 warmup, 25 lần đo, BLAS/OMP một luồng. Trên cùng máy, baseline `ff894a7`
đo lại p95 4,65/29,52/223,53 ms và working tree 1,65/10,82/33,67 ms cho 1k/10k/50k.
Số baseline lịch sử là 1,71/25,08/139,45 ms. Đây là số đo local có tải nền.

Trên cùng candidate 261 tài nguyên, E5 offline, tắt reranker, baseline và working tree
trả cùng top 5 cho từng truy vấn trong 8 qrels của một người gán nhãn. Recall/MRR/nDCG@5
là 0,750/0,385/0,478 ở ngưỡng 84 và 0,375/0,181/0,227 ở ngưỡng 0. Không gọi generation.

**Full regression.** Python 865/865, Vitest 237/237 và DataLake 30/30 PASS. Hai warning
deprecation của Dagster/Pydantic ở suite DataLake. Typecheck, lint, build, Ruff, compileall,
`uv pip check` và npm audit PASS. Vitest line coverage 52,79% (1.163/2.203), so với
58,10% trước remediation. Integration PG chạy ở tiến trình riêng. Bandit 0 High,
27 Medium (trước đó 26 Medium). Cảnh báo tăng thêm nằm ở đường đọc pickle từ staging
hoặc candidate đã kiểm manifest. Pip-audit bỏ qua wheel `torch 2.15.0+cpu`.

**Recovery.** Khi cắt process ngay sau commit của PG16, DB đã chuyển từ 261 sang
24 tài nguyên nhưng file và pointer vẫn ở bản 261. Retry hoàn tất publication và rút
đúng 237 tài nguyên. Rollback đưa cả ba store về 261, giữ ID, origin, URL, timestamp
và tiến độ enrollment 37%. Logical backup phục hồi sang DB thứ hai khớp 25 bảng, một
view và 19 sequence, gồm hai enrollment, outbox, tombstone và release. Log đầy đủ
ở `/tmp/itlr-closeout-e2e.NYDG79` và `/tmp/itlr-deep-restore.jJaC5w`.

**Docker.** Ba image build lại từ working tree. API và release khớp 136/136 file
runtime và 99/99 package trên Python 3.12.16. Web và release khớp 209/209 file
Web biên dịch sạch. Bootstrap, retry, rollback qua hai corpus thật 261 → 24 → 261
đều đưa hai endpoint `/ready` về HTTP 200 sau restart. Lỗi trước PG commit giữ
đúng version cũ. Chi tiết ở `/tmp/itlr-last-docker.icc0dcn3/flowcheck.log`.

**Điểm nghiệm thu local 4/8 → 8/8.** Mỗi gate đạt được một điểm. Cả hai mốc qua
ba full suite và chất lượng lexical. Bốn gate chỉ đạt sau sửa gồm search → detail,
CSV/snapshot cùng generation, từ chối catalog rỗng hoặc ID trùng theo PostgreSQL,
và báo đúng kết quả pointer commit khi ghi history mirror lỗi. Lỗi baseline được ghi
ở `/tmp/itlr-principal.yZHdjO/{parity-e2e,probes}.log`. Rubric không đo chất lượng
toàn hệ thống production. Human faithfulness, staging/TLS và production SLO chưa có
bằng chứng mới.

Đã kiểm cả 15 đường dẫn người dùng sửa trước remediation và snapshot đối chiếu ở
`/tmp/itlr-principal.yZHdjO/tree`. Một số file được sửa tiếp trong phạm vi yêu cầu.
Áp `/tmp/itlr-remed.fKGnU8/pre-remediation-user.patch` lên bản sao sạch của
`ff894a7` tái tạo đủ 15/15 file khớp từng byte với snapshot trước remediation.
`.claude/` vẫn untracked, không có checksum lịch sử để xác nhận từng byte.

### Checkpoint các vòng trước

- Audit nhất quán catalog và RAG (2026-12-06, **NO-GO production**). Bộ hồi quy mới
  xác nhận 13 FAIL trước sửa và 13 PASS sau sửa. Export từ chối ID trùng theo PostgreSQL
  INTEGER, floor SQLite giữ nguyên mapping, provider adapter kiểm terminal và áp deadline
  từ discovery, loader từ chối manifest sai kiểu/symlink. Refresh native `--sync-web`
  chỉ activate sau sync và kiểm version API trả về khi reload.
- Python chính 769/769 PASS (209,81 giây) với provider off. Web typecheck/lint/build và
  230/230 Vitest PASS (58,10% lines). DataLake unit 30/30 PASS
  trong dependency env tạm Python 3.11. Ruff, compileall, `uv pip check` và npm audit PASS.
  Bandit 0 High, 26 Medium cần triage theo trust boundary. Pip-audit không audit được torch CPU.
- E2E HTTP cô lập gồm Express, PostgreSQL 16 và FastAPI với artifacts sao chép. Đăng ký,
  search, mở trang item và chat SSE `final → done` PASS. Một lần đo search 426 ms,
  stream Web 601 ms ở mode `template`, E5 từ cache, BGE tắt, Laya off. Không đo generation
  neural, browser, TLS, soak hoặc recovery sau crash. Lexical trên 261 item, 8 truy vấn
  và 160 request đạt Recall@5 1,000, MRR@5 0,938, nDCG@5 0,954, p50/p95 285/388 ms.
  Log tạm nằm trong `/tmp/itlr-audit-*.log`.
- Còn mở transactional outbox và idempotency upload, ID allocator liên store, stale-lock
  TOCTOU đã tái hiện bằng interleaving điều khiển, release Docker và recovery đa store.
  Deadline socket 150 ms cho lượt cold có lần FAIL trước khi server nhận POST, giữ nguyên gate.

- Cleanup repository (2026-12-06): **756 Python PASS**, **230 Web PASS / 40 file**,
  Web lines **58,10%**. Baseline 755/222. Ruff, compileall, Web typecheck/lint/build
  và kiểm tra link local PASS. Chrome + PostgreSQL 16 cô lập xác nhận đăng ký, 7 route
  và cập nhật tiến độ 40% → 100%. Audit npm 0, pip-audit 0 advisory trên gói kiểm được
  (wheel torch CPU chưa audit được), Bandit 0 High trong itlr/scripts. Chưa đo lại
  Python coverage, model, human faithfulness hoặc DataLake E2E. Production vẫn NO-GO.

- POC Laya decision routing (2026-12-06, **NO-GO assist**): seam `itlr/decision/` mode
  `off|shadow|assist`, mặc định off; contract/validate + httpx deadline + cache + circuit +
  slot gate; API lifespan optional; metric riêng. Pin Ollaya 0.18.0 + `laya:multilingual`
  digest `2840506e…d384eb` (683.340.362 bytes, Apache-2.0); không dùng Vega/reader. Dataset
  173 case AI-drafted (chưa human-verify), split theo family 71/49/53; holdout chỉ chạy sau
  khi đóng băng gate. Kết quả holdout: assist = baseline (0 accepted), Laya standalone
  Macro-F1 0,394 vs 0,431; p95 580ms/486ms (4/8 threads) >350ms; 350ms deadline làm 5/7
  timeout và mở circuit; timeout không dừng CPU sidecar. Arm D (logistic trên E5) holdout
  0,571 acc nhưng chưa đủ mẫu/calibration, không tích hợp. **Giữ `ITLR_DECISION_MODE=off`**;
  chưa đo end-to-end assist thật vì engine 2,6GB + sidecar 2,0GB vượt RAM khả dụng.
  [Báo cáo](../reports/LAYA_DECISION_POC_2026-12-06.md) · [hợp đồng](DECISION_POC.md) ·
  `deploy/laya-poc/`. Baseline trước POC 705 test collected (full run exit 0); sau POC 748 collected/full run exit 0; Web 222 PASS, typecheck exit 0.

- Tiếp tục remediation (2026-12-06, chưa bàn giao): catalog reject collision và khóa xuyên
  preflight/publish; reserve CSV trước Web DB commit. Refresh fingerprint gồm stored text,
  metadata/membership/policy; retry build lỗi và deferred reload. Import snapshot dùng
  transaction chung, rollback toàn bộ khi lỗi và restore tài liệu missing. Crawler pin IP,
  giữ Host/SNI, tắt proxy env. Web/RAG/DataLake có các bản sửa và regression mới; full suite
  đang được kiểm lại, chưa thay checkpoint hoặc verdict NO-GO. Còn cần xử lý monotonic ID
  floor chung cho Web/crawl, provider-discovery deadline và text sau terminal stop. Không
  commit/push, gọi API trả phí hoặc thay database đang phục vụ. Logs đang ở /tmp/itlr-go-*.

- Audit 05/12 remediation (2026-12-05): báo cáo audit gốc không có trên đĩa (phiên audit
  hết quota trước khi ghi); findings được dựng lại từ 32 transcript và xác minh lại source.
  Đã sửa và có regression test cho: crawler body cap/redirect, DM/comment/chat limits, SSE
  backpressure, in-flight semaphore, FastAPI body cap, LLM deadline + retry policy, filtered
  ANN false-negative, PostgreSQL pool timeout, DataLake SQL injection/default creds/loopback,
  JPEG bomb, CSV formula, CSRF avatar URL, cache headers, non-root API image, compose limits.
  Còn mở: cold SLO 45s, human faithfulness, DataLake full-stack E2E, crawler IP pinning/egress,
  pickle signing, release atomicity/backup. **665 Python PASS**, **182 Web PASS**, coverage
  70,53%/54,11%; pip-audit/npm audit 0; Bandit 0 High. Verdict vẫn **NO-GO production**.
  [Báo cáo](../reports/AUDIT_REMEDIATION_2026-12-05.md).

- Crawl corpus mở rộng (2026-12-04): 263 snapshot = 118 cũ bất biến + 145 mới. Nguồn mới
  PostgreSQL42/FastAPI36/OWASP30/KubernetesEN28/VI8 + Docker1. 272 URL accepted, 9 exact
  duplicates được đánh quality duplicate. Các URL 404/meta redirect đã chỉnh theo canonical,
  những bản dịch không tồn tại được bỏ khỏi allowlist; logs lỗi vẫn lưu trong reports.
  Source/license metadata và 4 license files được lưu. Exporter snapshot atomic giữ stable
  IDs và original content, các nguồn mới level='Chưa phân mức'. Lake/Web sync lên 269 item,
  3 enrollment giữ nguyên. Corpus chưa được build/reload vào neural RAG; serving demo vẫn
  dùng HTTP fixture từ phiên UI. [Evidence](../reports/corpus-expansion-2026-12-04/VERIFICATION.md).

- Data Lake hai chiều (2026-12-04): `scripts/datalake_sync.py` trao đổi PostgreSQL snapshot
  và tài nguyên curated với MinIO. Credentials trong `deploy/datalake.env` gitignored 600.
  Native MinIO compile từ official source tag 2025-04-22, API localhost:19000/console:19001,
  dữ liệu `var/data/lake` gitignored. Docker registry cũ và download binary thất bại, source
  build native thành công; compose/Dockerfile source build đã thêm nhưng image chưa build.
  Snapshot 4 bảng xuất thành Parquet; import 118 real-source resources vào SQLite + Web,
  courses 6 → 124, 3 enrollment giữ nguyên, retry idempotent. PostgreSQL hiện là instance
  demo từ phiên UI. 74 targeted Python PASS. Chưa chạy full Python, build/reload RAG hoặc
  materialize Dagster/Spark. Đồng bộ on-demand, chưa thiết lập schedule tự động.
  [Bằng chứng](../reports/datalake-2026-12-04/VERIFICATION.md).

- Đồng bộ workspace (2026-12-04, yêu cầu tiếp nối): `workspace.css`, `workspace.js` và
  `partials/workspace-nav.ejs` dùng chung qua header người dùng, thay assets dashboard riêng.
  Theme áp dụng cả xác thực và quản trị. CSS `[hidden]` giữ trạng thái nút chat, form hiện
  ngay; mobile ưu tiên login form. Các endpoint, truy vấn và payload nghiệp vụ giữ nguyên.
  175 Web PASS (9 regression header/navigation), typecheck/lint/build PASS, lines 52,41%.
  Chrome thật trên 11 route × 4 viewport, 3 route xác thực, 4 route admin × 2 viewport.
  Runtime localhost:3000 dùng PostgreSQL disposable, recommender HTTP fixture synthetic.
  Chưa chạy Python/model thật trong phiên UI.
  [Bằng chứng](../reports/workspace-ui-2026-12-04/VERIFICATION.md).

- Dashboard redesign (2026-12-04), giới hạn presentation `/dashboard`. Sidebar,
  tiếp tục học, thống kê enrollment, thư viện hàng, gợi ý, mobile menu và reduced motion.
  CSS riêng và header conditional giữ giao diện các route khác. Web 166 PASS,
  typecheck/lint/build PASS, lines 52,41%. Chrome thật qua Playwright trên Express +
  PostgreSQL disposable, bảy viewport 320–1440px không tràn ngang, empty/error/lưu/xóa
  và reduced motion đã thử. Gợi ý thành công dùng fixture synthetic, chưa thử backend
  Python/model thật trong phiên UI. Python suite chưa chạy trong phiên này.
  [Bằng chứng](../reports/dashboard-redesign-2026-12-04/VERIFICATION.md).

- Review + tests độc lập cho refactor chatbot (2026-11-02): thêm
  `tests/test_chatbot_prepare_pipeline.py` (23 test, no-LLM); **534 Python PASS**;
  branch coverage chatbot.py **58% → 71%**. Fixture `build_service` thêm `origin`
  (src_contract cần provenance). Chưa phủ còn: continue-branches trong vòng multi,
  rec thiếu 'score'; stream cancellation trung gian đã có ở `test_stream_cancellation`.
- Refactor chatbot orchestration (2026-11-02): `_prepare` (complexity 61/170 dòng) tách
  thành `_off_topic_result` → `_intent_stage` → `_gather_evidence` → `_extractive_final`
  / `_llm_context`; `_prepare` còn 13/49 dòng. `chat_stream`/`achat_stream` cùng dùng
  `_finalize_stream`. Hành vi bất biến: **511 Python / 166 Web PASS**; đo complexity bằng
  AST script ad-hoc (không commit vào repo). Baseline phiên còn bắt FAIL link trong
  PROJECT_MEMORY (thiếu `../`), đã sửa.
- Audit cycle 2026-11-02 (HEAD `7feeb2d`, tree sạch): baseline chạy thật **510 Python PASS**
  (sau thêm test: **511**), **166 Web PASS**, lines 52,41%; pip check/npm audit 0, Bandit
  **High 0** (Low 38/Medium 26 — pickle+urllib, đã nêu SECURITY/ADR), pyflakes 0 lỗi thật
  (38 re-export cố chủ ý). Xác minh `ChunkIndex.search`: ngưỡng dense áp cho cả ứng viên
  BM25 TRƯỚC fusion là **hợp đồng có chủ đích** (kết quả cuối luôn thỏa min_relevance),
  đã ghim test characterization `test_min_relevance_gates_sparse_candidates_before_fusion`;
  tách candidate generation độc lập giữ làm backlog (cần frozen benchmark + ADR). Không thay
  đổi runtime. [Báo cáo](../reports/AUDIT_CYCLE_2026-11-02.md). Production **NO-GO** (không
  thay đổi so với checkpoint 2026-10-31: human faithfulness NOT VERIFIED, SLO 45s FAIL).

## Trạng thái đã kiểm chứng

- Resume validation (2026-10-31, phiên nối tiếp, working tree sạch `f14c428…`):
  **494 Python / 146 Web PASS**, coverage **67,63% / 47,05%**; typecheck/lint/build,
  compileall, pip check, pip-audit **0**, npm audit **0**, Bandit 0 High PASS.
  Docker staging fresh `--no-cache` **PASS scoped** qua `sg docker` (user thuộc group
  docker; không cần sudo): project `itlr-resume-1031c`, ports 19081/19444, PG16 +
  Caddy TLS nội bộ + E5 + Qwen thật SSE + Chrome **11/11** + cancel đóng socket
  provider **55ms** + backup/restore 15 bảng + tamper reject + reload/rollback +
  restart; volumes giữ, ports đóng sau stop. A/B `ITLR_EVIDENCE_EXCERPT_CHAR_BUDGET`
  `None` vs `800`: 11/12 và 11/12 positive, 7/8 và 7/8 negative, prompt −7,1% nhưng
  `positive-12` regress → **giữ default `None`**. Benchmark cold sau đó: prefill prompt
  đầy đủ 40–51s (27–34,5 tok/s), flash attention +10,6%, budget 500 chỉ còn 10/12 →
  **SLO 45s FAIL, hardware-bound** (cần prefill ≥65–70 tok/s). Human faithfulness `null`
  nhưng packet + protocol chấm đã sẵn sàng. Reliability: cold start 42s, soak 120s
  45/45 `done`, crash recovery 1s, DB counts không đổi.
  **NO-GO** production. [Certification §11](../reports/FINAL_E2E_CERTIFICATION.md).
- Final E2E certification (2026-10-31, checkpoint trước): **489 Python / 146 Web PASS**,
  coverage **67,37% / 47,05%**; điển hình gates thật: HTTP/DB 36/36, Chrome 9/9,
  backup/restore 15 bảng fingerprint bằng, TLSv1.3 verified-cert smoke, artifact
  lifecycle 9/9, CF-absent 503 đúng, health fingerprint lock/reload PASS.
- Chế độ `llm_extractive` (evidence-bound) là default khi có chunk retrieval: model
  chọn chunk theo JSON schema, engine bind quote nguyên văn byte-verbatim; frozen
  blind eval 20 case (SHA `2a3a98e2d207…`): 11/12 positive accepted valid, 1 timeout
  45s; negative 7/8 không trở thành claim (2 template gate, 1 extractive search,
  3 `no_selected_evidence`, 2 timeout). Uncached full prompt vẫn FAIL (60s không
  xong; prefill CPU-bound). Docker daemon socket root:root, sudo noninteractive bị
  từ chối, thiếu newuidmap → Docker staging **BLOCKED**. Human metrics vẫn null.
  **NO-GO** production. [E2E certification](../reports/FINAL_E2E_CERTIFICATION.md).
- Blocker remediation (2026-10-30 → 2026-10-31): **457 Python / 145 Web PASS**,
  coverage **67,24% / 46,55%**. API SSE dùng async I/O, total generation deadline,
  strict UTF-8 và explicit iterator cleanup; sync public paths vẫn giữ tương thích.
  Real Chrome→Express→API→Qwen Stop đóng socket sau64/77ms, DB không lưu partial;
  request model kế tiếp khoảng0,3s. Chưa có model-internal cancellation ACK.
  Direct uncached prompt vẫn timeout45s; rút context làm giảm quality nên không áp dụng.
  Có counterexample citation passage không hỗ trợ claim. Docker bị socket/uidmap
  block, human metrics null. **NO-GO**, không commit/push/production migration/activation.
  [Báo cáo và evidence mới](../reports/PRODUCTION_BLOCKERS_RESOLUTION.md).
  Các checkpoint dưới là lịch sử, không phải lần chạy mới.
- Release validation mới: **445 Python / 145 Web PASS**, coverage **66,70% / 46,55%**.
  Sửa UI báo success trước EOF/done và PDF Buffer/parser incompatibility bằng RED→GREEN.
  Bộ nguồn mới Recall@5 83,33%, EN6/6 VI4/6; không tuning, AI labels chưa phải human.
  PostgreSQL18 native cô lập: migration2 lần, HTTP/DB36 checks, Chrome9, backup/restore15 bảng.
  Real E5 artifact copy load/reload/rollback/tamper rejection PASS trên temporary root.
  Qwen smoke thật hoàn tất, RAG requests budget45s timeout/fallback trên máy dùng chung;
  chưa chứng minh cancellation upstream, token budget, capacity/faithfulness. **NO-GO**.
  [Release report](../reports/RELEASE_READINESS_FINAL.md); các số phía dưới là checkpoint trước.
- Engineering review hiện tại: **445 Python PASS/0 skip**, statements **66,70%**;
  **140 Web PASS**, lines **46,48%**. [Báo cáo](../reports/FINAL_ENGINEERING_REVIEW.md).
- Search default **84**, chọn trên dev; giữ explicit overrides, RRF weights và gate
  chatbot 0,80. Query không có typo/abbreviation giữ nguyên; chỉ mở rộng bare alias.
  Raw release Recall@5 4,76% → 92,86%; engine holdout 83,33%, confirmation 62,50%.
  Negatives đều bị loại trong các tập cuối; labels không phải human panel độc lập.
- Đã sửa Web final-before-done persistence, EOF thiếu done, giới hạn message/history
  khớp FastAPI mà không sửa DB, JSON NaN trong recommendations. Giữ strict citation.
- Ollama elapsed budget kiểm tại NDJSON boundaries; test thật 2 s dừng sau 2,14 s.
  Live API HTTP404 chat/stream khoảng 6 s, citation hợp lệ nhưng entailment chưa đo.
  Prompt/sampling experiments chưa đủ chất lượng nên không đưa vào runtime.
- Re-pickle dùng atomic replacement, giữ original khi lỗi, từ chối sklearn mismatch;
  runtime không còn che warning version. Không chạy migration vào artifacts thực.
- Baseline/full-system audit trước: **431 Python PASS/0 skip**, coverage statements
  **66,13%**; **132 Web PASS**, lines **45,31%**. E5 768d inference offline và Qwen2.5
  3B generation/stream/truncation/cancellation thật đã chạy; public login/register
  qua Chrome ở 390/1280px PASS. [Full-system audit](../reports/FULL_SYSTEM_AUDIT_2026-10-30.md)
  phân biệt các gate và dữ liệu staging. Không activation/migration/commit/push.
- Bốn lỗi Ollama đã sửa: explicit model bị thay, non-stream thiếu completion
  validation, bỏ history budget, bỏ `OLLAMA_TIMEOUT`; Vitest đã cô lập credentials.
- Sửa first-flat-probe integrity mismatch do `.activation.lock` sinh sau inventory;
  giữ hash checks. E5 staging riêng 118 docs/1576 chunks probe PASS, không activation.
  Raw-query neural Recall@5 với floor 0,90 chỉ 4,76%; diagnostic floor 0 đạt
  Recall@10 100% nhưng trả cả negatives. Giữ defaults, NO-GO chờ calibration độc lập.
- API staging HTTP/SSE/reload PASS protocol nhưng generation không đạt: non-stream
  61,15 s thiếu citation, SSE 533,73 s bị cắt, final đánh dấu insufficient_evidence.
  Có một loky semaphore warning lúc shutdown; chưa có bằng chứng soak/leak đã sạch.
- Số 414/132 Windows dưới đây là checkpoint trước phiên Linux này.
- Python: **414 PASS/0 skip**, 86,51s; 5603 statements / 1920 missed, khoảng 65,73%.
- Web: **132 PASS/25 files**, line coverage 45,31%; typecheck/lint/build PASS.
- Compileall và pip check PASS. Lệnh, log và inventory:
  [restructuring continuation](../reports/RESTRUCTURING_CONTINUATION_2026-10-30.md).
- Đây là kết quả local Windows; không chứng nhận production-ready.

## Ranh giới và quyết định hiện hành

- Web/Express/PostgreSQL là giao diện chính; FastAPI phục vụ engine RAG.
- Shared retrieval cho chunk artifacts; V2 và BM25 pickle shim được giữ.
- Display formatting ở core/display.py; provider history/fallback ở chatbot/llm_adapter.py;
  chat HTTP/SSE ở web/src/routes/chat.handlers.ts. Export/import cũ được giữ tương thích.
- Builders offline, staging/probe/activate/rollback; không tự rebuild hay migrate khi serve.
- Một worker/replica, filesystem Linux local. Deferred config/versioning/locking cycle
  được giữ vì gắn với cấu hình lazy; graph top-level không có cycle được phát hiện.
- Nguồn thật, interactions synthetic và qrels metadata/hand-authored phải ghi riêng.
  Citation identity chưa chứng minh faithfulness.

## Blockers

Docker/PG16/Caddy lifecycle trong staging đã chạy thật (2026-10-31 resume: PASS scoped,
single-host CPU-only, artifacts dùng một lần), nhưng chưa phải deployment production
nhiều host. Còn mở: uncached full prompt >45s (prefill CPU ~30s/case, timeout thật
45,124s), independent human faithfulness/entailment (`null`), model-internal
cancellation ACK/capacity/soak/cold start. Transport cancellation đã đo thật
(socket provider đóng 55ms trong staging). Không production DB/index changes,
paid API, commit/push. Xem [certification §11](../reports/FINAL_E2E_CERTIFICATION.md)
và evidence trong `reports/final-e2e-evidence/`.

## Nhật ký lịch sử

Phần sau bảo toàn nguyên nội dung checkpoint trước; các từ “mới nhất/hiện hành”
trong nhật ký chỉ có nghĩa tại thời điểm ghi.

Release validation: 23 frozen engineer-authored queries over 118 real snapshots; lexical versus MMR measured, neural/generation NOT MEASURED. No ranking/threshold change. See [release evidence](../reports/RELEASE_VALIDATION_2026-10-30.md).

<details>
<summary>Mở nhật ký checkpoint trước</summary>

# ITLR–RAG | Intelligent IT Learning Platform — Trạng thái dự án

Current verification entrypoint: [restructuring continuation](../reports/RESTRUCTURING_CONTINUATION_2026-10-30.md). Baseline 386 Python / 124 Web; older checkpoint paragraphs below are historical.

Historical checkpoint (superseded by the verification entrypoint above): Checkpoint mới: Windows dev host **384 Python pass/0 skip**, coverage 64,96%; Web **124 pass/25 files**, lines 45,01%; lint 0 warning, Bandit 0 High, npm audit/pip-audit sạch. Đã xóa API key thật khỏi `.env.example` working copy (không có trong git history), sửa normalize URL default port/credential, passcode admin constant-time/open redirect, portability `resource`/torch test, HTTP Range dedup và toàn bộ ESLint warning. Production vẫn Linux local; Docker/PostgreSQL/HTTPS và human/neural RAG gates chưa xác minh; **NOT READY**. Xem [audit](../reports/AUDIT_PORTABILITY_2026-10-30.md).

Cập nhật: 2026-10-30. Đây là bộ nhớ kỹ thuật trong repository; không cần dịch vụ memory ngoài.
Hướng dẫn hiện hành: [README](../README.md), [CONSTRAINTS](../CONSTRAINTS.md),
[Deployment](../deploy/DEPLOY.md). Bằng chứng theo lần chạy: [Validation](../reports/VALIDATION.md).
Tài liệu chuẩn theo chủ đề: [RAG](RAG.md), [API](API.md), [Testing](TESTING.md),
[Evaluation](EVALUATION.md), [Security](SECURITY.md), [ADR-013](decisions/ADR-013-evidence-excerpt-budget.md).

## Trạng thái hiện hành

Checkpoint trước trên nhánh refactor: **329 Python pass/0 skip (50,19s)** so với
baseline nhánh **288/0**. Sửa chunk bounds/zero overlap, request-local vector reuse,
handler/filter bugs, integrity 503/admin guard, CF target pinning, reranker init lock,
store row_id, exporter no-clobber, LLM numeric env contract và oversized media Range.
Không đổi GC/active artifacts/database. Sau bổ sung toolchain cô lập: **78 Web pass**,
typecheck/build PASS, lint 0 lỗi/20 cảnh báo, npm audit/pip-audit không có advisory đã
biết; Bandit 0 High (28 Medium/57 Low). Ponytail Ultra không có trong model
registry. Chi tiết và backlog: [audit increment](../reports/AUDIT_INCREMENT_2026-10-30.md).
Các số 280/64 bên dưới là checkpoint trước, không phải lượt chạy mới này.

- **Implemented:** Web Express/TypeScript/EJS (3000), PostgreSQL; API FastAPI (8000).
  SQLite lưu nội dung thu thập; artifacts pickle/FAISS được version hóa trên filesystem Linux local.
- **Implemented:** chunk dense + BM25 + RRF và reranker tùy chọn qua shared retrieval service;
  artifacts legacy vẫn dùng đường V2. Giữ shim `itlr/core/bm25.py` để unpickle bản cũ.
- **Implemented:** citation kiểm ID item/chunk trong evidence đã chọn, SSE provisional rồi final;
  thiếu bằng chứng trả trạng thái rõ ràng. Kiểm ID không đo entailment/faithfulness.
- **Verified trước phiên:** 260 Python/0 skip, 59 Web tests. **Verified trong phiên:** baseline Python
  260/0 skip (48.90s) ngoài sandbox; final **280/0 skip (57.36s)**; Web **64 pass**, line coverage **27.06%**, lint 0 lỗi/20 cảnh báo.
- **Experimental:** real E5 trên 8 snapshot/98 chunk, nhãn item-level. Không suy rộng sang corpus lớn,
  generation hoặc tải nhiều người dùng. Metric chưa đo giữ `null`.
- **Planned:** passage qrels độc lập, calibration V3/off-topic, benchmark reranker và capacity,
  browser E2E có đăng nhập, diễn tập backup/restore và triển khai đầy đủ.

## Thay đổi phiên audit sản phẩm

1. Top-K V3, đa dạng item trước giới hạn ứng viên và sai số cosine: đã tái hiện FAIL rồi sửa PASS.
2. RRF không cộng điểm trùng trong một ranking; pipeline không tính nền hai lần.
3. Evaluation tái sử dụng model trong engine để tránh trộn version; CF thiếu không làm hỏng retrieval eval.
4. Probe không nội suy path thành Python code và yêu cầu subprocess thoát thành công.
5. Web xác thực user/role hiện tại trong PostgreSQL; redirect login không chấp nhận backslash.
6. Crawler kiểm HTTP status, robots trên redirect và rate-limit từng request; policy/license mới được
   ghi vào bản refetch, thu hồi full-text chặn export tiếp theo mà không xóa snapshot.
7. Markdown được viết lại theo thương hiệu sản phẩm, giữ giới hạn thực nghiệm và provenance lịch sử.

Không thay index active, không migration database đang chạy, không gọi LLM trả phí, không commit/push.
Thu hồi quyền nội dung không tự xóa bằng chứng trong artifacts đã active: operator cần rebuild/probe/activate.
Untracked `node_modules/` đầu phiên được giữ nguyên. Không xóa dependency hoặc shim khi chưa chứng minh an toàn.

Thử nghiệm E5 offline sau sửa: 8 snapshot/98 chunk, 8 qrels item-level tự soạn; cả hai cấu hình
Recall@5/MRR@5/nDCG@5=1.0, p95 114.30/115.33ms, CPU 106.80/107.68ms/query, peak process RSS
1486.51MiB. Không generation/reranker; không kết luận cải thiện toàn corpus.
Raw: [chunks_v3_audit_experiment.json](../reports/chunks_v3_audit_experiment.json).

## Các quy tắc tiếp nối

- Đọc Git diff và Validation trước khi sửa; không dùng test count cũ làm bằng chứng mới.
- Dùng Ponytail Ultra; mỗi bug có RED → GREEN → review. Không bỏ/skip/làm yếu assertion.
- Khi test local, unset DeepSeek/OpenAI keys và tắt Ollama nếu không chủ đích kiểm local inference.
- Giữ nguyên thông báo bản quyền nguồn; không gán giấy phép cho toàn dự án.
- API admin fail-closed; CF là tùy chọn; một worker/service, filesystem Linux local.

## Các checkpoint lịch sử

Các đoạn dưới là snapshot trước đây, không phải giao thức hiện hành; số liệu, phiên bản môi trường
và các tham chiếu công cụ cũ chỉ có giá trị tại thời điểm ghi. Hướng dẫn hiện hành không yêu cầu
Claude-Mem; không thực hiện các chỉ dẫn memory trong lịch sử.

## 1. Kiến trúc & pipeline (trạng thái hoàn thiện 2026-10-27)

- **Stack:** Python 3.14.4 (`.venv`), package `itlr/` (pyproject.toml), FastAPI
  `itlr.api.server:app` + UI tĩnh `/static`.
- **Luồng chính:** query → retrieval song song
  - dense: `intfloat/multilingual-e5-base` 768d qua FAISS IndexFlatIP;
  - từ vựng: TF-IDF + BM25 (k1=1.4, b=0.75); char n-gram TF-IDF chống typo/không dấu;
  → RRF fusion → [tùy chọn] Stage2 rerank cross-encoder `BAAI/bge-reranker-base` + MMR
  diversity → generation grounded (bắt buộc cite `[item_id:ID]`, chống prompt-injection)
  → recommendation CF item-item cosine (top-32/item) cho trang "Dành cho bạn".
- **Tầng LLM duy nhất:** `itlr/chatbot/llm_client.py` — chuỗi DeepSeek → OpenAI → Ollama;
  retry/backoff, timeout, usage tracking, mask key khi log; LLMError báo lỗi rõ ra ngoài.
  `chatbot.py` chỉ delegate (`try_llm_response` / `try_llm_response_stream` /
  `_llm_available`); hợp đồng None/generator rỗng → template offline (log WARNING,
  không nuốt lỗi âm thầm).
- **Cổng off-topic:** chấm `query_relevance_max`. Ngưỡng runtime hiện **0.55**; eval
  2026-10-27 (121 câu) khuyến nghị **0.800** (tối ưu F1) — chưa đổi runtime.
- **Knowledge assets:** 360 khái niệm glossary, 19 career roles.
- **Build một lệnh:** `python scripts/build_all.py` → 11 artifacts `var/artifacts/*.pkl`
  (thời gian đo thật: retrieval ~187.6s, embeddings+ANN ~908.1s, CF ~1s; 5.000 items).
  Artifacts không đưa vào VCS (`.gitignore` loại trừ `var/artifacts/`).
- **Đường dẫn tập trung** `itlr/config.py` (ADR-002): `ARTIFACTS_DIR`, `DATA_DIR`; env
  override `ITLR_ARTIFACTS_DIR` cho sandbox/test.
- **Repo đã là git repo** — đã push lên `origin/main`; `.gitignore`, `pyproject.toml`,
  `Makefile`, `.env.example` đã có sẵn cho tương lai.

## 2. Cấu hình LLM & embeddings (không chứa secret nào)

| Mục | Giá trị |
|---|---|
| LLM chính (chỉ generation) | DeepSeek, OpenAI-compatible SDK |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` (verified docs chính thức 2026-10-27) |
| `DEEPSEEK_MODEL` | `deepseek-flash` — hợp lệ hiện hành, served by DeepSeek-V4.1-Flash-1017 (verified); override được (vd `deepseek-chat`, `deepseek-v4-pro`) |
| Retry/timeout | `DEEPSEEK_RETRIES=3`, `DEEPSEEK_TIMEOUT_S=90`, `DEEPSEEK_STREAM_TIMEOUT_S=240` |
| Giá token | `PRICE_PER_1M` trong `llm_client.py` là **ước tính** (chưa verify trang pricing) |
| Embedding | `intfloat/multilingual-e5-base` (768d), prefix query/passage chuẩn E5; FAISS `set_ef(64)` |
| Bảo mật | key không log (mask `sk-***xxxx`); không commit `.env`; không hardcode key/path |

- `eval_generation.py --llm` **FAIL-FAST rc=2** khi thiếu `DEEPSEEK_API_KEY`
  (không fallback âm thầm gắn nhãn "llm"); env chết `ITLR_FORCE_LLM` đã xóa.
- Đổi `EMBEDDING_MODEL` ⇒ phải `build_all.py --force --step embeddings_ann`.

## 3. Lỗi đã sửa & quyết định kỹ thuật (audit 2026-10-27)

Biên bản review: `docs/review-2026-10-27.md` (9 findings — mọi Required đã đóng).

- `eval_generation.py`: sửa NaN-groundedness; `--llm` fail-fast; JSON NaN → null;
  `run_case` đọc `chat()` trả list item dict trực tiếp (`s.get("item") or s`).
- `itlr/core/ann.py`: `read_index` fail-safe; `set_ef(64)`; đóng pickle bằng
  context-manager (fix cả file-handle CF engine + embeddings).
- `eval/run_all.py`: sửa path traversal (tìm repo-root từ vị trí file); rework
  import-probe template theo sentinel path; đổi tên báo cáo
  `tables_noisy.md` → `tables_kw_noisy.md` (đã đồng bộ tên ở README).
- `scripts/build_all.py`: docstring chính xác (bỏ hứa "engine kiểm nạp", bỏ `plan()` thừa).
- `chatbot/`: dọn imports chết (AST check); adapter dùng `_history_msgs`
  (`chatbot.py` ~line 751); logic Ollama chuyển hết vào `llm_client`.
- Test: fix fake-FAISS return-ordering → **70/70 pytest pass (0 skip)**.
- **ADR-001** DeepSeek là LLM chính (gen-only); **ADR-002** đường dẫn tập trung + env
  `ITLR_ARTIFACTS_DIR`; **ADR-004** thiết kế eval (qrels rule-based từ metadata,
  bootstrap CI, LTR query-level holdout).
- `CONSTRAINTS.md`: sàn floor-only 6 mục (tests passing · không fallback âm thầm ·
  không hardcode secret · không hardcode path · trung thực dữ liệu · ratchet mode).

## 4. Lệnh tại checkpoint 2026-10-27 (tham khảo lịch sử)

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env                      # điền DEEPSEEK_API_KEY, rồi: set -a; . ./.env; set +a

python scripts/build_all.py               # [--dry-run | --force | --step retrieval|embeddings_ann|collaborative]
uvicorn itlr.api.server:app --host 127.0.0.1 --port 8000     # UI: http://localhost:8000
.venv/bin/python -m pytest -q             # 70/70 pass

python eval/run_all.py [--quick | --with-ltr]        # 8 bước eval đầy đủ
python eval/eval_offtopic.py                         # AUC/F1 ngưỡng cổng off-topic
python eval/eval_generation.py [--llm]               # --llm cần DEEPSEEK_API_KEY
eval/build_ltr.py --no-cross                         # LTR (tùy chọn, chậm)

python -m itlr.pipelines.generate_interactions       # tái sinh interactions 1.800 users (seed=7)
python scripts/build_all.py --force --step collaborative
```

- **Deps đã cài thật** (Linux, Python 3.14.4): torch 2.14.1 · sentence-transformers 6.2.0 ·
  faiss-cpu 1.15.1 (cần pyarrow cho pickle catalog) · lightgbm 4.7.0 · shap 0.54.1 ·
  matplotlib 3.11.2.
- Endpoints: `/health` `/metrics` `/api/search` `/api/chat` `/api/chat/stream` (SSE)
  `/api/personas` `/api/for-you` + UI tĩnh. API integration test: 5/5 TestClient.
- Backup dữ liệu cũ: `var/data/interactions_backup_500users.csv`.

## 5. Datasets & phương pháp đánh giá (trung thực về nguồn nhãn)

- **SYNTHETIC:** catalog 5.000 items; interactions 1.800 users (seed=7). 360 khái niệm,
  19 career roles. KHÔNG phải người thật.
- **Phân loại nhãn (không được báo cáo sai):**
  - qrels retrieval = rule-based từ metadata catalog (không dùng retrieval → không vòng tròn);
  - "human" ở `--simulate-human` = **MÔ PHỎNG** (n=228, Cohen's kappa 0.7190, đồng thuận
    ~88%) — phải thay nhãn thật trước khi dùng làm số liệu chính thức (ADR-003);
  - CF/off-policy = click mô phỏng (reward biết trước).
- Generation: citation/hallucination đo TRỰC TIẾP trên ID nguồn; groundedness/relevancy
  chỉ là proxy rule-based (muốn chuẩn: LLM-as-judge + kiểm tra thủ công).
- Seed cố định mọi nơi (judgments 20240623; interactions 7; bootstrap CI 20240623).
- LTR holdout ở mức query (tránh leakage giữa các câu cùng chủ đề).

## 6. Kết quả benchmark thực đo (nguồn: reports/, ngày 2026-10-27)

| Hạng mục | Số thực đo | File |
|---|---|---|
| Retrieval ablation (clean, 76 queries) | E5 hybrid tốt nhất — **NDCG 0.2555**, CI95 bootstrap | `reports/tables.md` |
| Retrieval robustness (noisy, 78 queries) | Hybrid +L1 — **NDCG 0.5919**, p<0.05 vs mọi baseline | `reports/tables_kw_noisy.md` |
| CF (1.800 users) | **HitRate@10 = 0.4863** vs popularity 0.0288 | `reports/cf_eval.md` |
| Off-policy | SNIPS/DR phủ ground-truth; naive lệch **−0.104**; ESS 4686/6000 | `reports/off_policy.md` |
| Latency (CPU) | FAISS **49.8ms** vs brute 150.5ms; full no-rerank p95 **195ms**; Stage2 rerank p50 **6.18s** | `reports/latency.md` |
| Human eval (MÔ PHỎNG) | n=228, kappa **0.7190** | `reports/human_eval.md` |
| Off-topic gate (121 câu) | **AUC 0.9825**; ngưỡng 0.55 → F1 0.663; tối ưu **0.800 → F1 0.929** (P 0.881, R 0.983) | `reports/offtopic_eval.md` |
| Generation (template, 50 IT + 21 off-topic) | groundedness proxy **0.385**, relevancy proxy **0.929**; citation 0 (hallucination 0% trivial); **refusal off-topic 0/21**; false-refusal IT 0/29 | `reports/generation_eval_template.{csv,md,json}` |

- Eval đầy đủ `eval/run_all.py` chạy thành công **8/8 bước (rc=0)**.
- LTR `reports/ltr.md` **chưa sinh** (chưa chạy `--with-ltr`) — tùy chọn, chậm.
- Số generation **LLM sống** chưa có (thiếu key) — chạy `eval_generation.py --llm` khi có key.

## 7. Hạn chế còn lại & tech debt

1. **Chưa verify:** DeepSeek live (thiếu `DEEPSEEK_API_KEY`) + `--llm`; giá `PRICE_PER_1M`
   là ước tính; LTR chưa build.
2. **Hiệu năng:** Stage2 rerank p50 6.18s là điểm nghẽn chính — hướng: rerank top-k nhỏ hơn,
   batch, cache, hoặc cross-encoder nhỏ/quantized.
3. **Cổng off-topic:** đề xuất đổi ngưỡng 0.55 → 0.800 sau khi mở rộng bộ test (hiện 121 câu);
   runtime chưa đổi vì mẫu còn nhỏ.
4. **Template mode không từ chối câu off-topic** (refusal 0/21) — chỉ đúng khi chạy offline
   template; với LLM sống, SYSTEM_PROMPT grounded + refusal là nét chính.
5. **Repo đã là git** — `.gitignore` chặn `var/artifacts/` và runtime V2, `reports/` giữ
   trong repo; `main` đã đồng bộ với GitHub.
6. **Dịch vụ memory ngoài** từng gặp quota cooldown. Đây là lịch sử công cụ, không phải
   dependency hay bước vận hành hiện hành; không khởi động hoặc tích hợp lại.

## 8. Nhật ký phiên (append khi có thay đổi quan trọng)

| Ngày | Sự kiện |
|---|---|
| 2026-10-27 (sáng) | Nghiên cứu repo, xuất `RESEARCH_ITLR.md`; các note giai đoạn nghiên cứu #1…#23. |
| 2026-10-27 (chiều) | Audit + review 9 findings; sửa eval/ann/paths/chatbot; 70/70 tests; build 11 artifacts thật với 1.800 users; `eval/run_all.py` 8/8 OK; ADR-001…004; CHANGELOG/README/CONSTRAINTS; DeepSeek verified docs chính thức. |
| 2026-10-27 (chìều muộn) | `eval_offtopic.py` rc=0 (AUC 0.9825, ngưỡng tối ưu 0.800); `eval_generation.py` template rc=0; lưu 6 memory #102–#107 + xác minh truy xuất; tạo `AGENTS.md` + `docs/PROJECT_MEMORY.md`. |
| 2026-10-29 | Commit/push V2 data collection, versioning, deployment assets và test suite lên `origin/main`; health item count hardening bổ sung; working tree sạch. |

## Security remediation — 2026-10-29 (current session)

Preserved pre-existing uncommitted Python and web changes. Added safe static rendering/CSP,
fail-closed web configuration, upload signature/access boundaries, single-worker/proxy constraints,
SHA256 artifact inventory/path confinement and CI gates (ADR-009).
Actual runtime differs from historical memory: Python 3.14.3, no neural model cache/artifacts;
Node22 downloaded to /tmp for web checks. See reports/FINAL_REMEDIATION.md for authoritative
current test counts, dependency audit and unverified release gates. Historical benchmark numbers
are not current execution evidence. Claude-Mem tools unavailable; no save_memory call claimed.

Current remediation evidence: Python 200 passed/5 pre-existing skips; web 22 passed;
full neural RAG/DeepSeek/PostgreSQL/browser remain NOT VERIFIED.

## Local models install — 2026-10-29 (in progress)

Installed Torch 2.15.0+cpu, sentence-transformers 6.2.0, FAISS 1.15.1, pyarrow26.
Model caches: var/hf (E5-base), var/ollama/models (qwen2.5:3b). Ollama executable
0.40.13 in var/ollama/bin; full runtime archive is partial, llama-server not yet present.
Downloads encountered github DNS failures and HF timeouts. Do not claim inference PASS.
Fixed resolve_preset(full HF ID) to preserve registered E5 query/passage prefixes;
regression reproduced FAIL then PASS. Full Python suite:201 passed,5 skipped (33.37s),
before usable neural index. Caches/downloads excluded from git. Claude-Mem unavailable.

## Local model verification complete — 2026-10-29

E5-base weights downloaded, real768d embedding smoke PASS; Qwen2.5:3b downloaded,
SHA256 verified and CPU inference PASS through Ollama0.40.13. V2 build/probe/activate
PASS on5,000 synthetic items (version20261029-204546). Real HTTP health/search/chat200;
API Qwen response57.01s with valid retrieved citation2716. Reranker disabled, CF unbuilt.
Direct80-token Qwen smoke omitted citation; no general groundedness/hallucination claim.
Evidence reports/LOCAL_MODELS.md and raw JSON; startup deploy/LOCAL_MODELS.md.
DeepSeek, PostgreSQL/browser and other release gates remain unverified.

## Audit checkpoint — 2026-10-29 (Ponytail ultra)

Confirmed and fixed rolling-feed false missing detection (explicit complete-inventory opt-in),
strict JSON booleans for collection policy, V2 nDCG reuse of standard logarithmic metric,
and small-catalog self-retrieval probe bounds. Regression tests reproduced failures before fixes.
Full suite outside sandbox: 228 passed / 5 existing conditional skips (233 collected).
Web: 59 passed; typecheck/build pass; lint 0 errors / 20 warnings; line coverage 25.01%.
Sandbox FastAPI TestClient hangs in AnyIO portal; outside-sandbox suite passes.
No paid LLM calls, data deletion, activation, migrations or deployment performed.
V3 chunk-vector retrieval and overlapping refresh safety remain unfinished; live DeepSeek,
PostgreSQL, browser, Docker and production load/quality gates remain unverified.
Evidence and scoped audit/review: reports/AUDIT_2026-10-29.md. Claude-Mem unavailable.

## V3 implementation checkpoint — 2026-10-30

Added real chunk-vector FAISS + existing BM25/RRF retrieval to chatbot semantic path,
optional bounded passage CrossEncoder, chunk citation identity validation and persistence of
chunk vectors. Existing V2 item/API search paths remain; no active index rebuild/activation.
Added Linux lifecycle locks, serialized CLI crawl/build and refresh parent jobs, unique staging IDs,
rollback transition tracking, GC staging/rollback preservation, and load-before-swap engine reload.
Temporary versioned API fixtures replace all 5 artifact-conditional skips without deleting assertions.
Final regression:245 Python passed,0 skipped (44.60s);Web59 passed, coverage lines25.01%.
Real E5 experiment:8 source snapshots/98 chunks,8 hand-authored item qrels; both mean-dense and
chunk-hybrid Recall@5/MRR@5/nDCG@5=1.0;p95=117.41/118.36ms. No quality/speed improvement claimed.
Generation faithfulness/hallucination/citation accuracy unmeasured; no paid calls.
Release blockers:V2 API/off-topic paths, real reranker validation, crash-durable pointer/history,
DeepSeek live,PostgreSQL,Docker/browser and full-corpus eval. Claude-Mem tools unavailable.
Evidence:reports/V3_PROGRESS_2026-10-30.md and reports/chunks_v3_experiment.json.

## Shared V3 retrieval and repository migration — 2026-10-30

Baseline245/0 retained;latest full suite256 Python passed/0 skipped (44.63s),Web59 passed.
Web typecheck/build pass;lint0 errors/20 existing warnings;compileall/diff checks pass.
Search,off-topic,semantic chat and quick resources use itlr.retrieval.service for chunk artifacts;
legacy artifact paths remain. V3 generation now requires valid chunk references per cited item.
BM25 implementation moved with git mv to itlr/retrieval/bm25.py; old core module is a pickle/import shim.
CURRENT.json atomically commits pointer+history with fsync; legacy history file remains a mirror.
Process-exit/restart test proves rollback survives pointer/mirror interruption. Corrupt version
reload preserves loaded engine. No runtime data/index activation,paid call or DB migration.
Real E5 experiment8 docs/98 chunks:item mean vs chunk RRF scores all1.0;p95=129.07/130.23ms;
CPU=113.98/114.98ms per query;whole-process peakRSS1468.86MiB. Generation quality unmeasured.
Mapping/review/release limits:reports/V3_RESTRUCTURING_2026-10-30.md and ADR-010.
Docker/psql/postgres absent from PATH;browser/live DeepSeek/real reranker/full-corpus gates pending.
Claude-Mem tools unavailable; fallback memory updated only, no save_memory claim.

Packaging verification: initial namespace discovery stalled at metadata; setting namespaces=false
(regular packages all have __init__.py) allowed offline wheel build to complete. The first wheel
then failed asset inspection: zero static assets. Added explicit itlr.api static HTML/JS/CSS package
data; rebuilt wheel successfully and verified all four UI assets, retrieval modules and legacy
BM25 shim are present. No dependency downloads (--no-index --no-deps --no-build-isolation).


## Production hardening checkpoint ? 2026-10-30 (Windows)

Read Ponytail skill directly; applied Ultra per AGENTS. Preserved V3/V2 boundaries and runtime data.
Fixed incomplete UTF-8 acceptance in server/browser SSE and complete-frame size bypass in browser,
with observed RED ? GREEN regressions. Current session is Windows/Python3.12/Node26, not the
historical Linux environment. See reports/PRODUCTION_CHECKPOINT_2026-10-30.md for actual checks
and unresolved release gates; do not infer production readiness or fresh neural benchmarks.


## Deployment-first steering - 2026-10-30

User stopped further installation and requested deployment/code structure work, deferring tests.
Added compose.production.yml and deploy/PRODUCTION.md: single Linux host, Caddy HTTPS,
private API/Web/PostgreSQL, explicit migration/catalog sync, backup/restore and rollback procedure.
Split Web Express composition into app.ts and lifecycle into server.ts; added bounded SIGTERM drain.
Web entrypoint no longer migrates/seeds automatically. Existing API-only Compose is preserved.
No paid calls, cloud resources, database migrations or runtime artifact changes performed.
Latest deployment/lifecycle changes are NOT runtime-verified; user will test later.
Earlier Python full suite failed collection on Windows fcntl (4 errors); selected 46 tests passed.
Earlier SSE Web checks passed; they predate the app/lifecycle split and are not fresh verification.

## Architecture refactoring verification - 2026-10-30

Latest request reinstated verification using installed dependencies; no installation performed.
Extracted 27 unchanged presentation definitions from chatbot.py (1516 -> 951 lines)
into presentation.py (595 lines), preserving legacy helper imports and 5 Markdown fingerprints.
Fixed Web 10/16-column append mismatch with a shared catalog header reader/whitelist;
regressions reproduced 2 FAIL -> PASS. Fixed missing streaming WARNING log with 1 FAIL -> PASS.
Added Web app HTTP liveness/readiness contracts using a stub database.
Fresh results: selected Python 90 PASS; full Python FAIL (4 fcntl collection errors on Windows).
Web 75 PASS, typecheck/build PASS, lint 0 errors/20 existing warnings; line coverage 35.42%.
Compileall, Bandit high-severity gate and pip check PASS. No quality gates weakened.
Template benchmark: identical output; p95 before/after 3.654/3.662ms, no speedup claim.
Static graph: no top-level Python/static Web cycles; deferred config/versioning/locking cycle remains.
No migrations, real data/index changes, paid calls, cloud deployment, commits or pushes.
Evidence and remaining release gates: reports/ARCHITECTURE_REFACTOR_2026-10-30.md and ADR-011.

## Final audit increment - 2026-10-30 (Windows)

Removed a real-looking DeepSeek key from the tracked `.env.example` working copy (not in
git history) and added an env-example secret guard. Fixed URL normalization (default port,
credentials), `resource` portability in the benchmark, and test-fixture imports that pulled
torch unnecessarily, unblocking 11 API/lifecycle tests. Extracted shared HTTP Range logic,
removed the CSP-blocked `javascript:` link, limited LLM base URLs to http(s), replaced
library asserts with exceptions, and removed all 20 explicit-any lint warnings.

Fresh: Python 384 pass/0 skip, coverage 64.96% statements (metrics 97.3%, diversity
93.4%); Web 124 pass/25 files, lines 45.01%, typecheck/build PASS, lint 0 warnings.
Bandit 0 High/31 Medium/61 Low (pickle and operator-configured URLopen remain accepted
risks; full triage in reports/BANDIT_TRIAGE_2026-10-30.md); npm audit and pip-audit clean.
Added a real-snapshot lexical benchmark (118 items, 8 single-annotator qrels):
Recall@5 1.0, MRR@5 0.9375, nDCG@5 0.9539, p50/p95 52.1/62.0 ms, 18.7 qps; neural and
generation metrics remain null. Admin passcode comparison is constant-time and
post-action redirects are same-origin.
Still BLOCKED/NOT MEASURED: Docker/PostgreSQL/HTTPS/browser E2E, migrations, Linux flock
runtime, neural/reranker/human evaluation. NOT READY.
Details: reports/AUDIT_PORTABILITY_2026-10-30.md.

## Stream hardening continuation - 2026-10-30

Shared client ignores terminal chunks with empty choices; 2 reproduced failures to PASS, 34 client tests PASS. Initial main f8ad595 clean. No paid calls, data/index changes, commits or pushes. Fresh Web 124 PASS, lines 45.01%; Python default Windows encoding baseline 378 PASS/6 FAIL. See reports/HARDENING_STREAM_2026-10-30.md for fresh verification and limitations.

Final fresh full Python verification: 386 PASS / 0 skip, coverage 65% rounded, 188.40s, UTF-8 environment; reports/hardening-utf8.log. Outside-sandbox diagnostic failed on temporary-directory permissions (4 FAIL / 129 setup errors); retained separately. Focused portability 21 PASS; client/link review 35 PASS.

Restructuring verification: 387 Python PASS/0 skip (91.94s), coverage 65% rounded; 124 Web PASS, line coverage 45.01%; typecheck/lint/build/compileall/pip check PASS. One usage snapshot isolation regression added (observed FAIL to PASS). No runtime data/index changes. See restructuring continuation report for scope and remaining gates.

</details>

## Resume validation — 2026-10-31 (A/B char budget + Docker staging thật)

Nối tiếp handoff 2026-10-31 trên checkout `main` sạch `f14c428…`, không audit lại,
không commit/push, không đổi active artifacts hay dữ liệu thật. WIP `budget=800`
được đánh giá rồi revert có bằng chứng.

- Ứng viên `generation-eval-budget800` cũ **không dùng được làm bằng chứng**: code sửa
  lúc 11:22:45 sau khi run 20 case kết thúc 11:20, runner không set env, không launch
  record. Đã chạy A/B có kiểm soát (`frozen_eval_ab.py`, arm ghim trong process,
  `prompt_chars` từng case): `None` 11/12 positive + 7/8 negative; `800` 11/12 + 7/8;
  prompt p50 4926 → 4578 (−7,1%). `positive-06` timeout 45,124s được cứu nhưng
  `positive-12` regress thành `no_selected_evidence`; latency p50 không dùng được vì
  prompt-prefix cache. **Quyết định: default giữ `None`**, revert code+test RED→GREEN
  (ImportError → 28 passed); bản promote lưu `/tmp/opencode/itlr-e2e/reverted-800/`.
- Fresh gates (`run_quality_gates.sh` qua `sg docker`): 494 Python / 146 Web PASS,
  coverage 67,63% / 47,05%; typecheck/lint/build/compileall/pip check PASS; pip-audit 0;
  npm audit 0 (minimatch 11.0.3 deduped); Bandit 0 High / 27 Medium / 46 Low.
- Docker staging lần đầu chạy được trên máy này: user **thuộc group docker (972)** nhưng
  shell thiếu supplementary group → `sg docker` là đường hợp lệ, không cần sudo/pkexec.
  Project `itlr-resume-1031c`, subnet 172.29.234.0/24, ports 19081/19444, image
  `--no-cache` (`api sha256:3dac1619…`, `web sha256:23e1a8ab…`), artifacts staging
  docker-a/docker-b, HF/model read-only, volumes riêng, không `down -v`. Kết quả:
  27/28 driver check PASS (check thứ 28 sai tham số probe `num_predict=8`, chạy lại
  đúng → PASS); Chrome 11/11, cancel socket provider 55ms, backup/restore 15 bảng,
  tamper reject, reload/rollback `docker-a↔docker-b`, restart giữ dữ liệu, ports đóng.
- Blocker còn lại: uncached 45s (FAIL, không nới), human faithfulness/entailment
  (`null`), capacity/soak/cold start, multi-host. Verdict **NO-GO** production.
- Evidence + SHA256: `reports/final-e2e-evidence/SHA256SUMS.txt`,
  `docker-resume-1031c/`; chi tiết trong [certification §11](../reports/FINAL_E2E_CERTIFICATION.md).

## Final release hardening — 2026-10-31 (host PG, host Ollama, model pull)

Native với PostgreSQL host thật: sync catalog thật 0→178 vào `itlr_web` (không xóa users/
messages/enrollments); Web native `/ready`, course 200/404, dashboard, restart giữ DB/session.
Write E2E trên DB người dùng BLOCKED (không có CREATEDB; tránh ghi dữ liệu thật). Docker
host-Ollama override PASS (Ollama 0.0.0.0:11435 + host-gateway); pull model 1.9GB vào volume và
chat `llm_extractive` PASS; logout/CSRF PASS. Human faithfulness vẫn **NOT VERIFIED** (0
reviewer, 40 case ready). Gates 510 Python / 166 Web, coverage 68,27%/52,41%, security 0.
[Report](../reports/FINAL_RELEASE_READINESS.md). Production **NO-GO**.

## Dual-mode E2E — 2026-10-31 (Native + Docker, artifact override fix)

Chạy thật 2 mode: Native (API 18080/Web 13080/PG16 container 15434, Qwen host) và Docker
(compose.local + model mount, API 18000/Web 13000/PG 55432). Cả hai: health 178 item, search,
chat SSE `llm_extractive` + citation valid, register/login, course 200/404, chat lưu DB,
cancel không lưu partial; Docker restart giữ 4 message + session. Fix `ITLR_ARTIFACTS_DIR`
trỏ root pointer → VersionError (test RED→GREEN, config resolve CURRENT.json). Gates 510
Python / 166 Web, coverage 68,27%/52,41%, security 0. [Report](../reports/FINAL_DUAL_MODE_E2E.md).
Production **NO-GO** (cold SLO, human).

## Observability & final engineering pass — 2026-10-31

Thêm metrics Prometheus (API/Web), tracing OTel opt-in, compose profile `monitoring` gồm
Prometheus/Grafana/Loki/Tempo/collector/cAdvisor/node/postgres-exporter/promtail; dashboard
13 panel + 10 alert; token Bearer cho scrape, cổng loopback, retention giới hạn. Smoke thật:
13 container healthy, 5/5 target up, chat SSE `llm_extractive`, trace có `sse.chat`, Loki có log,
Grafana dashboard/datasource OK, overhead ~383 MiB. Gates 508 Python / 166 Web PASS, coverage
68,22%/52,41%, security 0. [Final review](../reports/FINAL_ENGINEERING_REVIEW.md).
Production **NO-GO** (cold SLO 49,80s, human null).

## Pipeline audit — 2026-10-31 (catalog sync, link audit, 404 root cause)

Root cause 404: index 178 item thật đã build/activate nhưng PostgreSQL Web chưa sync; CSV
`web_items.csv` bị no-clobber nên không refresh được. Sửa: export `--refresh` (merge giữ row
cộng đồng, atomic), `verify_web_catalog.py`, `audit_source_links.py`, tích hợp export+verify
vào `refresh_pipeline.py` (`--sync-web` tùy chọn), `appendCatalogRow` lấy id max. Kiểm chứng
thật: 178 row; trước sync `/courses/5129`=404 → sau sync 200, id lạ 404; audit mẫu 6 link MDN
200/robots OK. Tests 503 Python / 163 Web PASS, coverage 67,63%/51,45%, security 0.
[Pipeline audit](../reports/PIPELINE_AUDIT_2026-10-31.md). Production **NO-GO**.

## Final maintainability review — 2026-10-31

Refactor bảo toàn hành vi: prewarm Ollama dùng `llm_client.base_url/default_model`, thêm
`_history_payload`; Web gom rule SMTP về `isMailConfigured()`; thêm 2 test mailer; ARCHITECTURE
có mục trace request. 494 Python / **162 Web** PASS, coverage 67,63% / 51,42%, security 0.
Không đổi API/schema/model/ranking, không xóa file. [Review](../reports/FINAL_MAINTAINABILITY_REVIEW.md).

## Final codebase freeze — 2026-10-31

Cleanup cuối: bỏ import `content_hash` không dùng, đổi 2 tham số `req` không dùng thành `_req`;
`tsc --noUnusedLocals --noUnusedParameters` sạch; 39 cảnh báo pyflakes còn lại là re-export/noqa
có chủ ý (compat pickle/legacy). Không xóa file, không đổi dependency/API/schema/model. Gates:
494 Python / 160 Web PASS, coverage 67,63% / 51,42%, pip-audit 0, npm audit 0, Bandit 0 High,
secret scan 0. Verdict: **CODE FREEZE READY**, **PRODUCTION NO-GO** (cold SLO 49,80s, human
`null`). [FINAL_CODEBASE_FREEZE](../reports/FINAL_CODEBASE_FREEZE.md).

## Final release hardening — 2026-10-31 (business rules, cold/warm benchmark)

Đóng nốt các quyết định business: xóa lesson đã duyệt chỉ admin; `/account/logout-all` thu hồi
mọi JWT; `/forgot` dọn token cũ >1 ngày. Xác minh AUD-01→06 trên PostgreSQL 16 (rollback giữ
`old-hash/tv=0`; migration fresh/re-apply/legacy; recompute idempotent 50%→50%). Benchmark
cold/warm: cold 49,80s (prefill 43,42s @31,9 tok/s, load 6,21s), warm 0,33s; retrieval p50
145ms; stream warm p50 3,69s. **SLO 45s vẫn FAIL** trên CPU này. Gates: 494 Python / 160 Web,
coverage 67,63% / 51,42%, pip-audit 0, npm audit 0, Bandit 0 High; Docker staging 25/25 check
trước khi server restart cắt, Chrome 11/11, cancel 78ms, load conc1/2/4 + soak 120s. Human
scoring sheet 40 case sẵn sàng nhưng **NOT VERIFIED**. Verdict **NO-GO**.
Chi tiết: [FINAL_RELEASE_READINESS](../reports/FINAL_RELEASE_READINESS.md).

## Final production audit — 2026-10-31 (web correctness/security fixes)

Audit 824 file Git-tracked (manifest: `reports/audit-file-manifest-2026-10-31.tsv`), sửa 6 lỗi
có test RED→GREEN: (1) lesson chưa duyệt vẫn complete được và bị tính vào progress;
(2) approve/delete lesson không đồng bộ enrollment của người học khác; (3) reset password
không transaction nên có thể đốt token mà không đổi mật khẩu; (4) JWT cũ vẫn dùng được sau
khi đổi/reset mật khẩu; (5) spam email reset theo tài khoản; (6) race giữa hai lần đọc khi
tính progress. Thêm `users.token_version` (ALTER idempotent) + `withTransaction` và SQL
progress một câu. Không đổi API/schema cũ khác, không đổi RAG model/threshold/prompt.
Kết quả: 494 Python / 157 Web PASS, coverage 67,63% / 50,67%; npm audit 0; Bandit 0 High;
pip-audit BLOCKED (PyPI timeout) trong lượt này. SLO 45s vẫn FAIL, human `null`. NO-GO.
Chi tiết: [FINAL_PRODUCTION_AUDIT](../reports/FINAL_PRODUCTION_AUDIT.md).

## Final production remediation — 2026-10-31 (latency SLO, human packet, reliability)

Không sửa code runtime, không đổi model/SLO/hardware, không commit/push. Mục tiêu là đo
và kết luận trung thực thay vì hợp thức hóa PASS.

- **SLO 45s**: prompt thật 4893 chars / 1387 token. Sweep container Ollama cô lập:
  prefill cold 40–51s (27–34,5 tok/s), baseline 31,2; flash attention **34,5 (+10,6%)**;
  `num_batch=256` 34,0; `num_thread=6` 31,5; KV q8_0 26,9 (chậm hơn). Cache hit 0,14s.
  Compression `800` 11/12 (mất `positive-12`), `500` 10/12 (mất `positive-07`,`positive-11`)
  → giữ `None`. Kết luận: **SLO không đạt trên CPU này**; cần prefill ≥65–70 tok/s
  (CPU P-core mới hoặc GPU) và phải chạy lại frozen + cold/warm. Không nới SLO.
- **Human eval**: `human_eval_supplement.jsonl` (20 case: 8 positive, 6 hard-negative,
  3 multi-hop, 3 injection; VI 11/EN 9; SHA `818e3b35…`, frozen SHA không đổi) +
  `HUMAN_REVIEW_PROTOCOL.md` (SHA `f8a72a21…`, thang 0–3, quy ước human/AI/heuristic/judge,
  công thức unsupported-claim rate, citation precision, refusal accuracy).
  Chưa có reviewer → `human_* = null`, **NOT VERIFIED**.
- **Reliability/capacity** (staging single-host, volumes giữ): cold start 42s; chat cold
  đầu 40,25s; conc 2/4 max 4,13/9,16s (warm cache, 1 LLM worker); search conc 8
  1,69–1,84s so với 0,28s; soak 120s 89 vòng/45 chat, tất cả terminal `done`,
  p50 2,22s; cancel dừng ở `meta`, không `final/done`, health sau 5ms; kill -9 api →
  healthy 1s, DB counts users 1/messages 8/conversations 4/courses 3 không đổi;
  RSS api 921 MiB → 1,125 GiB, ollama 2,135 → 2,164 GiB. Soak dài, cold concurrency >1,
  multi-host **NOT VERIFIED**.
- Gates không đổi (không sửa code): 494 Python / 146 Web PASS, coverage 67,63%/47,05%,
  pip-audit 0, npm audit 0, Bandit 0 High. Verdict **NO-GO** với blocker ưu tiên
  hardware SLO, human labels, soak/HA. Evidence: `reports/final-e2e-evidence/bench-latency/`,
  `reliability-load/`, `SHA256SUMS.txt`; chi tiết §12 trong certification.

## Hành trình dự án có agent — 2026-12-06 (MVP expense-api)

Không commit/push, không gọi provider trả phí, không sửa DB/artifacts đang phục vụ. Dữ liệu
E2E nằm trong PostgreSQL cô lập `itlr_journey_test`; migration được áp từ
`web/src/db/schema.sql` trên DB mới.

- **Python (`itlr/agent/`)**: `build_plan` sinh 5 mốc/10 nhiệm vụ cho API quản lý chi tiêu;
  `code_review` phân tích tĩnh bằng `ast` (JS/TS dùng pattern, text dùng text) không import
  hay chạy code; `rubric` quyết định pass/fail/unknown; `coach` dùng retrieval + `llm_client`
  với prompt injection là dữ liệu và fallback template có nhãn. Ba route
  `/api/agent/{plan,evaluate,coach}` + `/capabilities`, bucket `AGENT` 20/phút, 4 run đồng
  thời, timeout từng tool, envelope `{ok,result,error,steps}`; lỗi/timeout trả `result:null`.
- **Web**: bảng `learning_plans`, `plan_milestones`, `plan_tasks`, `task_submissions`,
  `agent_runs`, `agent_run_steps`, `task_messages`; mở rộng `learning_profiles`. Trang
  `/journey` và `/api/journey/{start,tasks/:id/submit,tasks/:id/chat,runs/:id/cancel}`.
  State machine tuần tự; idempotency key + unique constraint; transaction + `FOR UPDATE`;
  run mồ côi sau restart → `failed/interrupted`; kết quả đến sau khi hủy bị bỏ.
  Web từ chối `outcome=passed` nếu còn tiêu chí bắt buộc `fail/unknown` (phòng thủ hai lớp).
- **Đo**: Python **688 passed** (0 skip), coverage statements **72%** (`itlr/`, gồm pipeline);
  Web **209 passed**; `npm run typecheck`, `lint`, `build` PASS. E2E thật (FastAPI +
  Web + PostgreSQL cô lập, LLM tắt): bài sai → `needs_revision`; bài đúng → `passed`; task kế
  mở; request trùng replay không tạo bản ghi thứ hai; user B không đọc/nộp/hỏi được dữ liệu A;
  restart Web vẫn giữ `passed` và task kế `available`.
- **Chưa kiểm chứng**: hủy run đang chạy giữa provider, rate limit dưới tải, nhiều Web
  replica, human evaluation, và mọi hành vi runtime của code người học (hệ thống không chạy
  code). Bandit/pip-audit không có trong `.venv` phiên này → NOT VERIFIED.
- Tài liệu: [AGENT_JOURNEY](AGENT_JOURNEY.md), API/ARCHITECTURE/README/CHANGELOG đã cập nhật.


## 2026-12-06 — Decision client fault corrections

- HTTP inference now sends a digest-pinned model reference and server queue deadline.
  The synchronous boundary uses cancellable async HTTP on the calling thread; total
  deadline includes admission wait, response body and parsing. Trickle responses are rejected.
- Half-open circuit exits on contract/HTTP failures and busy/cache paths.
- Benchmark `other` is a valid class, distinct from fallback/abstention; reports now
  expose policy acceptance separately. Saved assist-only outputs were recomputed in
  `reports/laya-decision-poc-2026-12-06/metrics_correction.json`; no inference rerun.
- Regression evidence: three new client cases failed before changes; focused/full
  verification recorded in current session. Existing model benchmark remains historical.
  Assist remains NO-GO and default off; no production deployment or paid provider calls.

Verification: full Python run 753 PASS (121.33s); final decision-focused run 48 PASS
(4.08s), including two canonical model-reference cases added after full-suite collection.
compileall and git diff --check PASS. No Web source changed; Web suite not rerun.
