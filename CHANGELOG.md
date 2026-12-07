# ITLR–RAG | Intelligent IT Learning Platform — Changelog

## Unreleased

- Discovery tìm thêm theo hai vế của truy vấn tuần tự khi câu đầy đủ có kết quả;
  mỗi lượt giữ ngưỡng cosine và bộ lọc loại. Benchmark có đối chứng một lượt
  (`--single-query`) và cặp câu cùng split (`--sequence-cases`).
- Policy Jev từ chối nhãn xếp sau trong phản hồi gần hòa. Harness chat đo hiệu quả
  định tuyến qua policy, slot và intent cuối trên từng split C/D/H.

- Compose production gắn root filesystem của API ở chế độ chỉ đọc, dùng tmpfs
  cho `/tmp` và volume `/app/var` cho dữ liệu. CI kiểm cấu hình Compose đã resolve.

- Tìm theo tên chủ đề trong catalog hoặc bí danh (ví dụ `Python`, `py`) dùng cùng truy vấn tài liệu nhập môn. Với tên chung như `Token`, search vẫn dùng chủ đề trong glossary để xác định ngữ cảnh.
- BM25 đếm tần suất tài liệu theo thứ tự xuất hiện của từ. Hai lần build lexical trên 283 tài liệu với Python hash seed khác nhau cho bốn pickle giống nhau từng byte.

- Lộ trình gắn kỹ năng yếu vào đúng chặng diagnostic. Browser gate hoàn thành cả sáu câu, kiểm final/done, nội dung chat sau reload và route được bảo vệ sau logout. Web tính version cache từ nội dung assets.
- Builder và engine dùng cùng revision encoder và cache model. V2 bổ sung mô tả ngắn vào vector discovery. Search bỏ bộ lọc toàn catalog trên truy vấn không giới hạn loại và chỉ tính lại cosine cho các ứng viên cần dùng.
- Coach giữ định danh đoạn từ retrieval khi kiểm citation. Plan/evaluate/coach có counter kết quả và alert lỗi riêng.
- Bridge Parquet và Bronze ITLR chọn cột tường minh. Docker/CI kiểm SHA-256 của wheel Torch CPU cho Linux x86-64 CPython 3.12. Ghim digest base image API/Web và commit của GitHub Actions.
- Image API/Web cài bản vá hệ điều hành từ chỉ mục Debian Security đã ghim SHA-256. Compose production ghim digest Caddy, PostgreSQL và Qdrant. Báo cáo Chromium ghi nguồn catalog thực tế của ca search.
- CrossEncoder BGE mặc định dùng commit đã đối chứng. Client Jev khởi tạo trust store một lần để việc đọc CA nằm ngoài deadline inference.

- Bỏ FAISS và ANN cục bộ khỏi runtime, builder, dependency và benchmark hiện hành. Qdrant là vector backend duy nhất. Build V2 probe Qdrant trước khi publish release.

- Nối Qdrant vào engine và quy trình build/probe theo phiên bản. BM25 chạy đồng thời với nhánh dense và hợp nhất qua RRF. Readiness báo 503 khi Qdrant mất khả dụng.
- Chunk mới mang tiêu đề, mục và URL, giữ định dạng code sau crawl và gộp đoạn trùng trong tài liệu. Metadata-only không được chọn làm bằng chứng.

- Giao diện học dùng nền xanh dịu, điều hướng sáng, chữ dễ đọc và đáp án có vùng bấm lớn; dashboard thêm lối vào lộ trình/dự án/trợ lý. Làm rõ hướng dẫn và trạng thái trên mobile, giữ API và tiến độ.

- Nối bài thực hành trong lộ trình với dự án Journey tương ứng; xác thực project trong deep link, chọn sẵn đúng mẫu và giữ kế hoạch hiện tại cho tới khi người dùng tạo kế hoạch mới.

- Sửa Dự án bỏ qua mục tiêu deploy: thêm lộ trình ứng dụng có sẵn/Docker, chọn dự án, quiz DevOps, bài nộp text/runbook và lưu đúng project/track. Mở rộng CHECK database để nhận deploy-app, giữ kế hoạch cũ.
- Rubric deploy chỉ review tài liệu tĩnh; kiểm USER cuối stage cuối của Dockerfile, không suy ra đã triển khai thành công.

- Coach escape nội dung không tin cậy trong các vùng prompt, ngăn chèn thẻ đóng giả.
- DeepSeek chat/stream đặt thinking=disabled mặc định để dành token cho phản hồi; cấu hình DEEPSEEK_THINKING cho phép opt-in enabled và từ chối giá trị sai.

- Refresh phát hiện category nguồn thay đổi dù crawl không có tài liệu mới; thay giới hạn crawl không kích hoạt rebuild thừa.
- BM25 bỏ các từ chức năng tiếng Việt có dấu ở query, giữ vocabulary và khả năng đọc pickle cũ.
- Import snapshot offline giữ platform, loại, cấp độ và category theo cấu hình nguồn.
- Probe engine tìm tài liệu thuộc candidate và kiểm đúng ID, thay truy vấn cố định Kubernetes.
- Search cộng điểm RRF theo tài nguyên trong chế độ discovery. Chat tiếp tục gộp theo đoạn nguồn. Nếu reranker tạm thời không khả dụng, dùng thứ tự RRF đã qua ngưỡng cosine.
- Chat kiểm các identifier viết hoa/số trong yêu cầu gốc với các đoạn nguồn trước khi trích hoặc sinh câu trả lời. Cross-encoder hiểu `DISABLE_RERANKER=0` là bật. Ví dụ cấu hình CPU chọn `1` theo [đối chứng](reports/engineering-20261207/rag/RESULTS.md).

- Làm rõ evaluation agent luôn `runtime_verified=false` và giữ semantics “đạt review tĩnh”.
- Coach loại bỏ phản hồi LLM có citation không hợp lệ thay vì chỉ xóa marker citation.
- Chatbot expose `answer_provenance=curated_knowledge|catalog|template` cho final response.

## 2026-12-07 — Sửa HTTP 500 của coach

- Coach đọc đúng kết quả retrieval gồm nhóm tài liệu và trạng thái, kể cả khi không tìm thấy nguồn.

## 2026-12-06 — Chẩn đoán 404 và bài áp dụng ISBN

- Kế hoạch mới ghi lý do và khoảng tuần của từng mốc. Review nêu tiêu chí ưu tiên
  và dòng bằng chứng khi có. Coach chọn bài luyện theo câu trả lời chẩn đoán 404.
- Sau khi rubric đạt, Journey mở bài ISBN và lưu kết quả trắc nghiệm riêng.
- Benchmark Laya bổ sung breakdown theo nhãn chuẩn trên các câu rule bỏ sót.

## 2026-12-06 — Luyện xử lý 404 theo kết quả review

- Nhiệm vụ lỗi HTTP đề xuất bài luyện khi tiêu chí 404 chưa đạt hoặc thiếu bằng chứng.
- Coach có bài luyện mã HTTP, luồng return và bài áp dụng ISBN theo mẫu tất định.

## 2026-12-06 — Mở rộng corpus CI/CD và ML

- Crawl bounded thêm 22 trang official: GitHub Actions (CC BY 4.0), GitLab CI/CD
  (CC BY-SA 4.0), scikit-learn và PyTorch tutorials (BSD-3-Clause). Lượt crawl
  294/294 trang thành công; catalog real-only có 283 tài liệu thật.
- Phân loại lại: OWASP/FastAPI security vào An ninh mạng; CI/CD vào DevOps; ML vào
  Trí tuệ nhân tạo. Thêm platform/level hiển thị và license attribution trong
  `data/licenses/`.
- Concept evidence gate vẫn giữ: query CI/CD chỉ trả tài liệu CI/CD thật; nếu corpus
  thiếu thì trả rỗng kèm ghi chú, không trả Docker/Kubernetes lan man.

## 2026-12-06 — Sửa tìm kiếm theo chủ đề và layout chat

- `engine.search` bỏ các cụm chung ("lộ trình học", "từ cơ bản đến nâng cao",
  "khóa học", "tài liệu"...) trước khi retrieval. Query dài
  "Lộ trình học An ninh mạng từ cơ bản đến nâng cao" nay trả tài liệu OWASP thay vì
  Kubernetes.
- `.chatlog` dùng `max-height` + `overflow-y`; chip gợi ý không còn chồng lên ô nhập
  và dòng lưu ý ở trang chat.
- Concept evidence gate: kết quả phải chứa thuật ngữ của concept trong title/topics.
  Query CI/CD khi corpus chưa có tài liệu trực tiếp trả rỗng kèm ghi chú thay vì
  Docker/Kubernetes lan man.

## 2026-12-06 — Phase 2: catalog P1, deep-module refactor và runtime deps

- Xác minh runtime catalog local: artifact đang active có 5.261 item (5.000
  `legacy:synthetic` + 261 crawl, digest `47d719…`), trong khi PostgreSQL/Web canonical có
  261 crawl (digest `47648d…`). Web `/ready` sẽ 503 và search đang trả item synthetic.
  Code hiện tại đã chặn tái diễn (`real_only`, `--include-legacy` cần `--no-activate`,
  verifier chỉ nhận crawl). Build real-only cho đúng 261 item, digest `47648d…`.
  **Không rebuild/activate artifact đang phục vụ**; cần phê duyệt vận hành.
- Refactor 5 hàm complexity cao: `code_review._python_facts` F66→A5,
  `_function_facts` F51→A1, `decision.parse_decision` E32→A2,
  `presentation.synthesize_answer` E31→A2, `refresh_pipeline.main` F54→E33.
  Rubric characterization 931 tiêu chí giữ nguyên SHA-256; 5 mode presentation giữ
  nguyên SHA-256.
- Thêm `synthetic_items`/`catalog_mode` vào artifact fingerprint (`/health`) và test
  chặn candidate synthetic hoặc build real-only lẫn legacy.
- Tách `requirements-runtime.txt` (runtime + ingest) và `requirements-eval.txt`. API image
  chỉ cài runtime với `-c requirements-cpu-py312.lock`; bỏ lightgbm/shap/matplotlib/pytest
  (eval trong image vốn không import được vì thiếu `libgomp`). `requirements.txt` vẫn đầy
  đủ cho dev/CI/eval.

## 2026-12-06 — Dọn dead code và giảm complexity rubric

- Gỡ module wrapper CLI `itlr/chatbot/opencode_client.py` (không caller), các hàm item-retrieval
  legacy trong `itlr/core/recommender.py`, helper không dùng trong coach/extract/plan/store
  và hai hằng cấu hình thừa. Không đổi REST/SSE/CLI/schema hay artifact.
- Tách `rubric._status_for` (radon F 97) thành evaluator theo `kind`; hàm điều phối còn
  A (5). Thông điệp, thứ tự tiêu chí và evidence giữ nguyên.
- Ignore `.claude/worktrees/`: workspace tạm ~108 MB, không phải source của repository.

## 2026-12-06 — Refactor catalog, embedding và HTTP client

- Exporter và verifier dùng chung quy tắc ID và URL crawl. Verifier dùng lại ID đã đọc
  khi so sánh metadata của từng hàng, kể cả khi nguồn có ID trùng.
- Builder legacy và V2 dùng chung char TF-IDF. Builder V2 và evaluator dùng
  `hashlib.file_digest` để đọc hash theo luồng. Rubric gom kiểm tra model đầu vào và
  xử lý bằng chứng thiếu cho kiểu trả về `list` hoặc `record`.
- Web đóng body upstream còn mở sau HTTP 503. JSON, agent và SSE dùng chung cơ chế
  dọn timer và listener khi request kết thúc. Gỡ cấu hình nodemon cũ của Web.

## 2026-12-06 — Đồng bộ catalog và phục hồi release

- Builder, exporter và PostgreSQL dùng cùng catalog đã probe. Search có thể bổ sung
  kết quả từ metadata đạt ngưỡng cosine. Chat tiếp tục trích dẫn các chunk nguồn.
- Builder xử lý được catalog nhỏ có trường TF-IDF phụ rỗng sau lọc. Refresh kiểm
  tên version và SHA-256 trong receipt mới trước khi ghi trạng thái chờ publish.
- Catalog giữ identity hai chiều cho tài nguyên crawl. Web giữ enrollment, ID nguồn
  cộng đồng và tombstone qua đồng bộ, retry và khởi động lại.
  CSV cũ nhập trực tiếp sau release đầu tiên bị từ chối nếu thay đổi dữ liệu crawl.
- CSV và snapshot dùng chung một pointer. Release coordinator ghi receipt bền vững,
  đồng bộ PostgreSQL trước activate, hỗ trợ retry, rollback và công bố lại version hiện tại.
- Web readiness đối chiếu catalog với engine. Video, Parquet và SSE xử lý dữ liệu theo
  lô hoặc theo tốc độ đọc của client. Reset mật khẩu đồng thời chỉ để lại một token hiệu lực.
- Rubric giới hạn bằng chứng theo handler, test và helper liên quan. Journey giữ được
  bằng chứng của task đã pass khi lịch sử phân trang. Sidecar kiểm dữ liệu và deadline.
- CI kiểm PostgreSQL, DataLake và bộ dependency Python CPU đã ghim phiên bản.

## 2026-12-06 — Kiểm tra tính nhất quán catalog và RAG

- Từ chối ID trùng theo kiểu INTEGER của PostgreSQL trước khi ghi catalog CSV.
- Giữ sàn ID SQLite tăng đơn điệu và từ chối va chạm với mapping đã cấp.
- Với refresh `--sync-web`, chỉ activate sau khi export, verify và đồng bộ PostgreSQL thành công. Xác nhận version khi reload.
- Áp deadline generation từ bước discovery cho chat và stream. Từ chối sự kiện đến sau tín hiệu kết thúc của provider.
- Từ chối artifact manifest là symlink hoặc JSON sai kiểu.

## 2026-12-06 — Cleanup và chuẩn hóa quy trình

- Tách bước publish catalog khỏi luồng điều phối refresh. Đồng bộ runbook Docker, DataLake và lệnh audit dependency với đường chạy hiện tại.

- Dùng chung xử lý tên và phần mở rộng upload. Giảm logic lặp trong agent, chat và scripts.
- `make clean` chỉ dọn output build/test. Thêm kiểm tra hồi quy bảo vệ dữ liệu runtime.
- Bổ sung Ruff vào CI, cập nhật mức tối thiểu của filelock và bỏ khai báo trực tiếp thừa.
- Tổ chức lại README, kiến trúc và runbook. Thêm hướng dẫn đóng góp và quy ước cho agent.


## 2026-12-06 — POC Laya decision routing (NO-GO cho assist)

- Thêm seam optional `itlr/decision/` (mode `off|shadow|assist`) sau rule unresolved;
  `off` là mặc định, không tạo client, baseline không đổi. `assist` chỉ đổi nhãn khi qua
  allowlist + threshold/margin + slot gate; nhãn không thay slot.
- Contract validate schema/nhãn/xác suất/truncation/model; client httpx có deadline,
  một inference đồng thời, cache bounded, circuit 5 lỗi/30s, fallback baseline; metric
  low-cardinality, không log raw query. Không thay retrieval/generation/rubric/quyền.
- Pin upstream: Ollaya 0.18.0 (SHA256 tarball) + `laya:multilingual` digest
  `2840506e…d384eb` (683.340.362 bytes), Apache-2.0; không dùng Vega/reader 0.8B–27B.
- Dataset 173 case tiếng Việt (AI-drafted, chưa human-verify) + benchmark A/B/C/D,
  fault injection, acceptance gate đóng băng trước holdout.
- **Kết quả: NO-GO assist.** Holdout: assist = baseline (0 accepted); Laya standalone
  Macro-F1 0,394 vs baseline 0,431; p95 580ms (4 threads) / 486ms (8 threads) > 350ms;
  deadline 350ms → 5/7 timeout, circuit mở; timeout không dừng CPU sidecar. Giữ `off`.
- Báo cáo: [LAYA_DECISION_POC_2026-12-06](reports/LAYA_DECISION_POC_2026-12-06.md);
  hợp đồng: [DECISION_POC](docs/DECISION_POC.md); deploy mẫu: `deploy/laya-poc/`.

## 2026-12-06 — Hành trình dự án có agent (MVP expense-api)

- Thêm lớp agent có giới hạn ở Python (`itlr/agent/`): kế hoạch 5 mốc/10 nhiệm vụ cho
  dự án API quản lý chi tiêu, rubric tất định bằng AST, coach theo nhiệm vụ qua
  `llm_client` và ba route `/api/agent/{plan,evaluate,coach}` với rate limit/concurrency
  riêng, timeout từng tool và lỗi có cấu trúc.
- Bài nộp chỉ được phân tích tĩnh; hệ thống **không chạy code**. Kết quả ghi rõ
  `execution: "not_run"`; tiêu chí thiếu bằng chứng là `unknown` và không thể đạt.
  Prompt injection trong bài nộp bị nhận diện và xử lý như dữ liệu.
- Web là nguồn sự thật: thêm bảng `learning_plans`, `plan_milestones`, `plan_tasks`,
  `task_submissions`, `agent_runs`, `agent_run_steps`, `task_messages`; mọi chuyển trạng
  thái nằm trong transaction + `FOR UPDATE`, có idempotency key và unique constraint.
- Thêm trang `/journey` + `/api/journey/*`: nhập mục tiêu/thời gian, xem kế hoạch,
  nộp bài, nhận phản hồi theo tiêu chí, hỏi coach, xem bằng chứng và hủy tác vụ.
  Web từ chối kết quả `passed` nếu còn tiêu chí bắt buộc `fail`/`unknown` (phòng thủ
  hai lớp, không tin lời agent).
- E2E trên PostgreSQL cô lập `itlr_journey_test`: bài sai → `needs_revision`, bài đúng →
  `passed`, request trùng không tạo bản ghi thứ hai, user B không đọc/nộp/hỏi được dữ
  liệu của A, trạng thái sống sót sau restart Web.

## 2026-12-06 — Cải thiện trợ lý học CNTT tiếng Việt

- Chạy thật bộ 11 case tiếng Việt với Ollama local `qwen2.5:0.5b` trước/sau; trước có
  9/11 case `insufficient_evidence`, sau 11/11 case đạt checker (không dùng cloud).
- Definition/comparison/debug/howto/learning-path dùng handler KB/catalog đã kiểm chứng
  thay vì để model 0.5B phá câu trả lời; thêm hỏi làm rõ khi câu ngắn mơ hồ và từ chối
  prompt injection trước retrieval.
- Evidence selection của LLM vẫn fail-closed: output sai không được promote thành câu trả
  lời; template/extractive chỉ trích nguồn khi identifier xuất hiện đúng trong tiêu đề.
- Retrieval chat dùng `candidate_k=8`, evidence selection `max_tokens=512`, giảm prepare
  từ 37,4s xuống 8,1s trên CPU; mở rộng hành động `cài/sửa` sang `install/fix`.
- Thêm `eval/quality_cases_vi.jsonl`, `eval/eval_quality_vi.py`,
  `tests/test_chatbot_quality_vi.py`; báo cáo
  [ASSISTANT_QUALITY](reports/ASSISTANT_QUALITY_2026-12-06.md).

## 2026-12-05 — Khắc phục audit P1/P2/P3 (security, data, RAG, vận hành)

- **Crawler:** mỗi redirect được kiểm tra lại; tắt redirect tự động; trần body 16 MiB
  (robots 512 KiB); `Content-Length` vượt trần bị từ chối trước khi đọc; giới hạn chuỗi
  redirect. Không còn buffer response không giới hạn.
- **API FastAPI:** trần body tổng 512 KiB (413), `extra="forbid"`, semaphore in-flight
  search/chat (429 + Retry-After), `/ready` tách khỏi `/live`, HSTS cho TLS, che secret
  trong log, nạp engine ngoài event loop cho SSE.
- **LLM:** deadline đơn điệu bao trọn retry + stream; chỉ retry lỗi transport/timeout/
  429/5xx; cloud base URL bắt buộc HTTPS trừ localhost proxy.
- **RAG:** search có `item_type` dùng chấm điểm exact thay ANN top-N — hết false negative
  khi item hợp lệ nằm ngoài top 128.
- **Web:** DM/export/polling/comment/chat có `LIMIT` + `has_more`; SSE ngắt client chậm;
  pool PostgreSQL có timeout; upload kiểm tra kích thước JPEG; CSV chặn formula injection;
  CSRF của avatar đi qua header, không còn trong URL; avatar/post image không ghi đè
  `Cache-Control`; timeout recommender validate và mặc định 15s; dashboard song song hoá;
  asset version ổn định theo release.
- **DataLake:** PostgreSQL `scram-sha-256`, chỉ loopback; bỏ credential mặc định; service
  bind `127.0.0.1`; bỏ Docker socket/root container; SQL comment tham số hoá; chatbot chỉ
  cho SELECT một câu, giới hạn 200 dòng; MinIO/Spark dùng biến môi trường.
- **Vận hành:** API image chạy UID 10001; Compose production bỏ `build:` (bắt buộc image
  digest/tag bất biến), thêm CPU/memory limit; `pyproject.toml` bổ sung dependency
  observability; `make clean` không xoá reports đã track; `npm audit` 0 lỗ hổng.

## 2026-12-05 — Sửa lỗi tái lập môi trường và đồng bộ tài liệu

- Chặn `opentelemetry-*` ở `<1.46` trong `requirements.txt`: bản 1.46 đổi
  `get_logger(version, logger_provider)` thành keyword-only, còn `fastapi 0.165` vẫn gọi
  positional nên mọi request API ném `TypeError`. Cài mới không pin trước đây làm 31 test
  API/observability fail; sau khi pin và thêm regression test, full Python suite **551 PASS**.
- `scripts/datalake_sync.py::import_resources --sync-web` kiểm tra thêm xung đột URL với
  catalog Web (URL đã tồn tại dưới `item_id` khác) trước khi ghi SQLite/Web, đúng như
  `docs/DATALAKE.md`; merge rows vào `ITEMS_CSV` để ID cộng đồng cấp tiếp sau ID lake và
  fail nếu ID cộng đồng đã trùng; không truyền `ITLR_LAKE_*` sang Node. Thêm regression test.
- `scripts/export_curated_snapshot.py` seed `item_map` từ snapshot hiện có trước khi cấp ID
  mới (DB collect rỗng không còn cấp lại ID 1..N trùng legacy) và từ chối URL trùng sau
  chuẩn hóa. `scripts/import_curated_snapshot.py` validate đủ trường bắt buộc, ID hợp lệ và
  uniqueness nội bộ trước khi mở DB, tránh ghi dở dang.
- Đồng bộ số liệu corpus hiện hành 263 trang (255 EN, 8 VI) trong README, `docs/RAG.md`,
  `AGENTS.md`; nêu rõ index chỉ đổi sau rebuild/probe/reload.
- Accessibility: `<main>` nhận `tabindex="-1"` cho skip link; `workspace.js` fallback
  `MediaQueryList.addListener` cho Safari cũ; license rỗng hiển thị “xem tại nguồn”.

## 2026-12-04 — Mở rộng corpus chính thức

- Crawl allowlist cuối 272 URL có robots/rate-limit, kết quả 263 snapshot sau loại 9 bản
  trùng hoàn toàn. Thêm 145 trang PostgreSQL/FastAPI/OWASP/Kubernetes/Docker, gồm 8 trang VI.
- Giữ nguyên 118 snapshot và stable IDs cũ. Thêm exporter snapshot atomic, policy/hash/ID
  validation. Duplicate mới được đánh quality='duplicate' để builder loại theo query hiện có.
- Lưu bốn giấy phép chính thức và attribution. Trang course hiển thị license từ nguồn.
- Publish/import qua lake đã cập nhật Web lên 269 item (263 nguồn thật + 6 demo), giữ 3
  enrollment. Không tự build/activate index RAG hoặc gọi LLM trả phí.
- [Kết quả và giới hạn](reports/corpus-expansion-2026-12-04/VERIFICATION.md).

## 2026-12-04 — Data Lake hai chiều

- Thêm bridge PostgreSQL → MinIO Parquet, manifest SHA256 và pointer cho snapshot hoàn tất.
- Thêm publish/import snapshot tài nguyên curated qua MinIO, dùng lại validator ingestion
  và transactional Web upsert. Giữ stable IDs, nguồn/license và enrollment; kiểm conflict trước ghi.
- CLI import curated cũ giữ entrypoint và defaults, cho phép truyền file/collect DB để reuse.
- MinIO native build từ source tag chính thức đã chạy thật. Round-trip 118 tài nguyên,
  Web courses 6 → 124, enrollment giữ 3, retry không nhân đôi. Export lỗi giữ pointer cũ.
- 74 Python test liên quan PASS; full Python/model/Spark/Dagster chưa chạy trong phiên này.
  [Kiểm chứng](reports/datalake-2026-12-04/VERIFICATION.md).

## 2026-12-04 — Đồng bộ giao diện workspace

- Chuyển CSS, mobile navigation và sidebar thành thành phần chung. Đồng bộ theme qua
  trang chủ/search/learning/chat/blog/friends/messages/account/profile/course và xác thực/quản trị.
- Điều hướng đánh dấu trang hiện hành, giữ badge realtime và form logout có CSRF.
  Menu mobile thay thanh điều hướng cũ. Các route và payload nghiệp vụ tiếp tục dùng hiện có.
- CSS `[hidden]` giữ nút Dừng ẩn khi chat idle. Bỏ animation entrance trì hoãn form và
  các khoảng trống tạm thời. Form đăng nhập được ưu tiên trước nội dung giới thiệu trên mobile.
- Typecheck/lint/build, **175 Web test PASS** (thêm 9 test header/navigation), lines 52,41%.
  Chrome thật kiểm tra 11 trang ở 320/390/1024/1440px, xác thực và bốn trang quản trị.
  [Bằng chứng](reports/workspace-ui-2026-12-04/VERIFICATION.md).

## 2026-12-04 — Dashboard workspace

- Thiết kế lại `/dashboard` với sidebar xanh mực, typography Inter tự host, vùng tiếp tục
  học và thư viện responsive. Thống kê tổng hợp từ enrollment đã có.
- Giữ endpoint, authentication, CSRF và các thao tác lưu/xóa/chia sẻ hiện hành.
- Hỗ trợ menu mobile, focus bàn phím và reduced motion. CSS được scope theo dashboard.
- Web typecheck/lint/build và 166 test PASS, lines 52,41%. Chrome kiểm tra bảy viewport
  320–1440px, lưu/xóa qua PostgreSQL thử nghiệm, empty/error và reduced motion.
- Gợi ý thành công dùng HTTP fixture synthetic. Xem
  [bằng chứng](reports/dashboard-redesign-2026-12-04/VERIFICATION.md).


## Review độc lập + regression test cho refactor chatbot — 2026-11-02

- Thêm `tests/test_chatbot_prepare_pipeline.py` (23 test, deterministic, không LLM thật):
  greeting không encode, off-topic chặn 1 encode, multi-intent ghép handler không LLM,
  handler trả None fall-through, extractive final citation inline `valid`, CF fallback
  hiệu chỉnh 0-100, evidence-selection schema + `llm_message`, `no_source_text` final,
  kb_block bật `want_llm` ở mode search (và ngược lại), legacy prompt khi không có chunk
  index, stream legacy/sync/async: chunk rỗng bị bỏ qua, không có chunk ⇒
  `generation_unavailable`, exception trước token ⇒ `generation_failed` (không đổi error
  semantics), selective chỉ phát tail AFTER khi có kết quả và vị trí text ngay trước `final`.
- Sửa fixture `build_service` thêm `origin='crawl:example.org'` (bug fixture: thiếu `origin`
  làm `source_contract` gán `evidence_kind='unknown'` — không phải sửa test che regression).
- **534 Python PASS** (+23); branch coverage `itlr/chatbot/chatbot.py` **58% → 71%**
  (missed statements 223 → 148); compileall OK. Không thay đổi runtime code trong phiên này.

## Refactor chatbot orchestration — 2026-11-02

- Tách `_prepare` (complexity **61**, 170 dòng) thành 5 giai đoạn có tên rõ trên
  `EducationalChatbot`: `_off_topic_result`, `_intent_stage`, `_gather_evidence`,
  `_extractive_final`, `_llm_context`; `_prepare` còn ~49 dòng (complexity **13**) chỉ
  điều phối thứ tự. Khử song song trùng finalize giữa `chat_stream`/`achat_stream` qua
  `_finalize_stream` (semantics `tail_text` sau `final` cho `llm_extractive` giữ nguyên).
- Không đổi hành vi: **511 Python / 166 Web PASS**, compileall OK, pyflakes 0 lỗi thật.
  Metrics đo bằng AST trên module: cyclomatic max **61 → 19** (`_prepare` 61/170 dòng →
  13/49 dòng; lớn nhất giờ `_intent_stage` 19, `_gather_evidence` 18). Tổng cyclomatic
  283 → 291: +8 do `_finalize_stream` dùng chung thay 2 bản chép inline — trao đổi nhỏ,
  ít trùng lặp hơn, thêm 2 guard tại 2 call site.
- Sửa link trong `docs/PROJECT_MEMORY.md` (thiếu `../` đến báo cáo 2026-11-02) — FAIL
  `test_tracked_markdown_file_links_resolve` trong baseline phiên này → GREEN.

## Audit cycle: chunk retrieval contract pinned — 2026-11-02

- Kiểm toán vòng mới trên working tree sạch `7feeb2d`: **510 Python + 1 test mới / 166 Web
  PASS**, typecheck/lint/build, compileall, pip check, pip-audit 0, npm audit 0, Bandit
  0 High (Low 38 / Medium 26, pickle+urllib đã nêu trong SECURITY/ADR).
- Thêm test characterization `test_min_relevance_gates_sparse_candidates_before_fusion`
  ghim hợp đồng hiện hành của `ChunkIndex.search`: ngưỡng dense `min_relevance` áp cho
  cả ứng viên BM25 TRƯỚC fusion, kết quả cuối luôn thỏa dense floor. Không phải bug —
  muốn tách candidate generation dense/sparse độc lập phải thay test có chủ ý + eval
  Recall@5 trên frozen benchmark + ADR.
- Production vẫn **NO-GO** (human faithfulness NOT VERIFIED, SLO 45s FAIL hardware-bound
  — xem PROJECT_MEMORY; không có bằng chứng mới thay đổi verdict).

## Final release hardening: host PG, host Ollama, model pull, human gap — 2026-10-31

- Native với PostgreSQL host: kết nối DB `itlr_web`, catalog 0→**178** bằng sync thật
  (users/messages giữ nguyên), Web native course 200/404 + dashboard, restart giữ DB/session.
  Write E2E trên DB người dùng **BLOCKED** (không có quyền tạo DB; tránh ghi dữ liệu thật).
- Docker host-Ollama override: PASS qua Ollama bind `0.0.0.0:11435` + host-gateway.
- Docker tải model mới: pull `qwen2.5:3b` 1.9GB vào volume, chat `llm_extractive` PASS.
- Docker logout/CSRF: 403 thiếu CSRF, logout 302, dashboard về login PASS.
- Human faithfulness: 40 case, rubric 0–3, 0 reviewer → **NOT VERIFIED** (không điểm giả).
- Gates: 510 Python / 166 Web, coverage 68,27% / 52,41%, security 0.
  [Report](reports/FINAL_RELEASE_READINESS.md). Production **NO-GO**.

## Dual-mode E2E + artifact override fix — 2026-10-31

- Chạy thật cả Native (uvicorn + node, PostgreSQL 16 container, Qwen host) và Docker full
  stack với 178 item thật: register/login, course 200/404, search, chat SSE
  `llm_extractive` + citation valid, persistence, cancel không lưu partial, restart Docker giữ DB.
- Fix root cause: `ITLR_ARTIFACTS_DIR` trỏ root có `CURRENT.json` bị dùng trực tiếp → API 503
  VersionError. Nay tự resolve version; staging phẳng vẫn dùng trực tiếp. Test RED→GREEN.
- Gates: **510 Python / 166 Web PASS**, coverage 68,27% / 52,41%; security 0.
  [Dual-mode report](reports/FINAL_DUAL_MODE_E2E.md). Production vẫn NO-GO.

## Observability profile + final engineering pass — 2026-10-31

- Thêm metrics Prometheus cardinality thấp cho API/Web (route template, mode, status, provider,
  artifact version), endpoint `/metrics/prometheus` (admin token hoặc Bearer) và `/metrics` Web
  (token/loopback); instrument search, chat/SSE (TTFT, tokens, citation, outcome).
- OTel tracing opt-in (`OTEL_EXPORTER_OTLP_ENDPOINT`) cho `http.request`, `retrieval.search`,
  `generation.chat`, `sse.chat`, `crawler.run`, `index.build`; no-op khi tắt.
- Compose profile `monitoring`: Prometheus + Grafana + Loki + Tempo + otel-collector + cAdvisor
  + node-exporter + postgres-exporter + promtail; dashboard 13 panel, 10 alert, retention/volume/
  loopback; footprint đo **~383 MiB RAM**.
- README: Docker full stack, Windows WSL2/Ubuntu, monitoring walkthrough, troubleshooting.
- Gates: **508 Python / 166 Web PASS**, coverage 68,22% / 52,41%; pip-audit/npm audit 0,
  Bandit 0 High. Production vẫn NO-GO (cold SLO 45s, human).

## Pipeline audit: catalog export/verify, source-link audit, 404 root cause — 2026-10-31

- Root cause 404 khi bấm khóa học: PostgreSQL Web chưa refresh sau khi build index (CSV
  no-clobber + pipeline không export/sync). Kiểm chứng thật: trước sync `/courses/5129` → 404,
  sau `npm run sync` → 200, id không tồn tại → 404.
- `export_web_catalog.py --refresh` (merge giữ row cộng đồng, ghi atomic), thêm
  `scripts/verify_web_catalog.py` và `scripts/audit_source_links.py`; `refresh_pipeline.py`
  tự export + verify sau build, `--sync-web` chạy `npm run sync`.
- `appendCatalogRow` cấp id theo max, tránh ghi đè khóa học thật.
- 9 test Python + 1 test Web mới. Gates: **503 Python / 163 Web PASS**, coverage
  67,63% / 51,45%; pip-audit 0, npm audit 0, Bandit 0 High. Production vẫn NO-GO.

## Final codebase freeze: dead-code cleanup, gates, freeze verdict — 2026-10-31

- Bỏ 1 import không dùng (`itlr/collect/normalize.py`), đổi 2 tham số không dùng thành `_req`;
  tsc strict unused sạch. Không xóa file, không đổi dependency/API/schema/model/ranking.
- Gates: 494 Python / **160 Web** PASS, coverage 67,63% / 51,42%; typecheck/lint/build,
  pip-audit 0, npm audit 0, Bandit 0 High, secret scan 0.
- [FINAL_CODEBASE_FREEZE](reports/FINAL_CODEBASE_FREEZE.md): **CODE FREEZE READY**,
  **PRODUCTION NO-GO** (cold SLO 49,80s, human faithfulness `null`).

## Final release hardening: business rules, cold/warm benchmark, human packet — 2026-10-31

- Xóa lesson **đã duyệt** chỉ admin (contributor không thể rút nội dung khỏi người học).
- `POST /account/logout-all` tăng `token_version` để thu hồi JWT trên mọi thiết bị; `/logout`
  vẫn chỉ xóa cookie thiết bị hiện tại.
- `/forgot` dọn reset token hết hạn/đã dùng >1 ngày (giữ bảng không phình).
- Benchmark cold/warm tách thành phần: cold 49,80s (load 6,21 + prefill 43,42s @31,9 tok/s),
  warm 0,33s; retrieval p50 145ms; stream warm p50 3,69s / max 32,61s. **SLO 45s vẫn FAIL.**
- Human packet: thêm `human_review_scoring_sheet.csv` (40 case, cột người chấm để trống).
- Gates: 494 Python / **160 Web** PASS, coverage 67,63% / 51,42%; pip-audit **0** (chạy lại);
  npm audit 0; Bandit 0 High; PG16 fresh/re-apply/legacy/rollback PASS; Chrome 11/11; cancel 78ms.
- [FINAL_RELEASE_READINESS](reports/FINAL_RELEASE_READINESS.md). Verdict **NO-GO** (SLO, human).

## Security/correctness audit: lesson progress, reset transaction, JWT revocation — 2026-10-31

- Lesson chưa duyệt không còn complete được và không bị tính vào progress; progress chỉ đếm
  lesson `approved`, tính bằng một câu SQL nguyên tử (hết race read-modify-write).
- Approve/delete lesson đồng bộ lại enrollment cho **mọi** người học bị ảnh hưởng.
- Reset mật khẩu chạy trong transaction (claim token + đổi mật khẩu + thu hồi session).
- JWT bị thu hồi sau đổi/reset mật khẩu bằng `users.token_version` (ALTER idempotent).
- Reset email có cooldown theo tài khoản (mặc định 60s) và chỉ giữ token mới nhất.
- Không đổi API/RAG model/threshold/prompt. **494 Python / 157 Web PASS**, coverage
  67,63% / 50,67%; npm audit 0, Bandit 0 High; pip-audit BLOCKED (PyPI timeout) lượt này.
- [FINAL_PRODUCTION_AUDIT](reports/FINAL_PRODUCTION_AUDIT.md). Verdict **NO-GO** (SLO 45s, human).

## Documentation rewrite: bộ tài liệu kỹ thuật hiện hành — 2026-10-31

- Viết lại `README`, `docs/ARCHITECTURE.md`, `AGENTS.md`, `CONSTRAINTS.md`, `deploy/DEPLOY.md`,
  `deploy/PRODUCTION.md`, `deploy/LOCAL_MODELS.md`; thêm `docs/RAG.md`, `docs/API.md`,
  `docs/TESTING.md`, `docs/EVALUATION.md`, `docs/SECURITY.md` và
  [ADR-013](docs/decisions/ADR-013-evidence-excerpt-budget.md).
- Sửa thông tin lỗi thời: Docker/HTTPS/backup không còn "NOT VERIFIED" chung chung mà ghi
  **PASS scoped** single-host; `/health` đã có fingerprint artifacts; bỏ mô tả "chưa có
  loaded-version evidence"; gom cấu hình về một nguồn ([DEPLOY](deploy/DEPLOY.md)).
- Không đổi code runtime, schema, test hay evidence. Số liệu giữ nguyên: 494 Python /
  146 Web PASS, coverage 67,63% / 47,05%, pip-audit 0, npm audit 0, Bandit 0 High, SLO 45s
  FAIL trên CPU, human faithfulness `null`, verdict **NO-GO**.

## Final remediation: latency SLO benchmark, human packet, reliability soak — 2026-10-31

- Benchmark inference thật (container cô lập, cùng model): prefill prompt 1387 token cold
  **40–51s** (27–34,5 tok/s); flash attention **+10,6%**, KV q8/batch lớn chậm hơn; cache
  hit 0,14s. Prompt compression `800` (11/12, mất `positive-12`) và `500` (10/12, mất
  `positive-07`,`positive-11`) đều regress → **giữ default `None`**. SLO 45s **FAIL**
  trên hardware này; cần prefill ≥65–70 tok/s (CPU mới/GPU) để kiểm chứng lại.
- Human eval: thêm `human_eval_supplement.jsonl` (20 case: hard negatives, VI/EN,
  multi-hop, prompt injection) và `HUMAN_REVIEW_PROTOCOL.md` (thang 0–3, quy ước nhãn,
  công thức chỉ số). Không có người chấm → `human_* = null`, **NOT VERIFIED**.
- Reliability staging: cold start 42s, cold chat 40,25s, conc 2/4 max 4,13/9,16s,
  search conc 8 ~1,7s, soak 120s 45/45 terminal `done`, cancel không phát final,
  crash recovery 1s, DB counts không đổi; soak dài/multi-host **NOT VERIFIED**.
- Không sửa code runtime; gates §11 vẫn là 494 Python / 146 Web PASS. Verdict **NO-GO**.

## Resume validation: char-budget A/B, Docker staging thật, gate 45s vẫn mở — 2026-10-31

- A/B có kiểm soát `ITLR_EVIDENCE_EXCERPT_CHAR_BUDGET` `None` vs `800` trên frozen 20 case
  (cùng SHA/model/budget 45s, arm ghim trong process, prompt chars ghi từng case):
  cả hai 11/12 positive accepted và 7/8 negative không-claim; prompt giảm 7,1%
  nhưng `positive-12` regress (accepted → `no_selected_evidence`). **Default giữ `None`**,
  promotion đang có trong working tree được revert bằng RED→GREEN (28 tests).
- Fresh gates: **494 Python / 146 Web PASS**, coverage **67,63% / 47,05%**; typecheck,
  lint, build, compileall, pip check PASS; pip-audit **0**, npm audit **0**, Bandit 0 High.
- Docker staging **PASS scoped** lần đầu chạy được trên máy này qua `sg docker`
  (user thuộc group docker; không cần sudo/pkexec): project cô lập, ports 19081/19444,
  image `--no-cache` (`api 3dac1619…`, `web 23e1a8ab…`), PostgreSQL 16 + Caddy TLS nội bộ
  + E5 + Qwen thật SSE + Chrome 11/11 (cancel đóng socket provider 55ms) + backup/restore
  15 bảng + tamper reject + reload/rollback + restart. Volumes giữ, ports đóng sau stop.
- Gate uncached 45s **vẫn FAIL** (frozen eval timeout 45,124s; không nới SLO);
  human faithfulness/entailment vẫn **NOT VERIFIED**. Verdict **NO-GO** production.
- [Certification §11](reports/FINAL_E2E_CERTIFICATION.md), [validation](reports/VALIDATION.md),
  evidence + `SHA256SUMS.txt` trong `reports/final-e2e-evidence/`.

## Evidence-bound extractive generation & readiness fingerprint — 2026-10-31

- Semantic chat có chunk retrieval mặc định dùng chế độ `llm_extractive`: model chọn
  chunk bằng JSON schema enum, engine trả quote nguyên văn từ excerpt đã lưu; câu
  không thể bind bị loại `insufficient_evidence` thay vì trả claim chưa kiểm chứng.
  SSE chỉ phát final text; citation_validation thêm `evidence_binding`.
  Frozen blind eval (dataset SHA `2a3a98e…`): 11/12 positive accepted valid và
  byte-verbatim 11/11 join-check PASS; negative 7/8 không trở thành claim.
- `/health` và `/admin/reload` thêm fingerprint artifacts đã load
  (`version` + `manifest_sha256`); readiness nhận diện snapshot đã verified,
  chỉ đổi sau reload thành công; failed reload giữ nguyên fingerprint cũ.
- Fresh full verification: **489 Python / 146 Web PASS**, coverage **67,37% / 47,05%**,
  typecheck/lint/build/compileall/pip check/pip-audit(0) PASS; Bandit 0 High,
  npm audit chỉ advisory dev-chain moderate. Endpoint + journeys thật: HTTP/DB 36/36,
  Chrome 9/9, backup/restore 15 bảng, TLSv1.3 smoke, artifact lifecycle 9/9 PASS.
- Uncached full prompt vẫn FAIL ~60s (prefill CPU-bound tại provider); Docker
  staging vẫn BLOCKED vì docker.sock quyền root:root, sudo noninteractive bị từ chối.
  Human faithfulness/remaining quality gates chưa có; verdict **NO-GO** cho production.
- [E2E certification](reports/FINAL_E2E_CERTIFICATION.md).

## Production blocker remediation — 2026-10-31

- API SSE dùng async transport và explicit cleanup; Browser Stop đóng socket Qwen
  thật khoảng64–77ms, không lưu partial output. Giữ sync APIs/V2/V3/pickle/schema.
- Async Ollama có total generation deadline và strict fragmented UTF-8 decoding;
  regression RED → GREEN, thêm7 TCP/ASGI tests và5 mocked SDK compatibility tests.
- **457 Python / 145 Web PASS**, coverage **67,24% / 46,55%**; không thêm dependencies.
  Uncached45s timeout và unsupported-passage citation vẫn tái hiện. Không đưa
  context-cut experiment vào runtime vì quality giảm. Docker/human gates chưa đạt.
- [Production blockers report, NO-GO](reports/PRODUCTION_BLOCKERS_RESOLUTION.md).

## Release validation — 2026-10-30

- UI chỉ render final và đổi conversation sau khi parser xác nhận stream hoàn chỉnh;
  lỗi EOF/UTF-8 không còn bị success flag che. Regression và Chrome thật PASS.
- PDF worker đưa Uint8Array cho parser; PDF hợp lệ từ HTTP500 → 200, giữ validation
  và resource limits. Real parser regression RED → GREEN.
- **445 Python / 145 Web PASS**, coverage **66,70% / 46,55%**. PostgreSQL18 isolated
  HTTP/DB, backup/restore, Chrome và E5 artifact lifecycle đã kiểm chứng.
- New source-disjoint AI-authored evaluation Recall@5 83,33%, không tuning.
  Generation reliability và production deployment vẫn **NO-GO**;
  [release evidence](reports/RELEASE_READINESS_FINAL.md).

## Production hardening và engineering review — 2026-10-30

- Calibrate search default 90 → 84 trên frozen dev data; giữ explicit thresholds,
  off-topic gate và ranking weights. Không rewrite query nếu không có correction;
  chỉ glossary-expand bare aliases. Có holdout/source-disjoint confirmation metrics.
- Web yêu cầu final/done hoàn chỉnh trước khi lưu history; từ chối stream dở dang,
  giới hạn message/context phù hợp FastAPI, giữ dữ liệu DB và Unicode.
- Sửa JSON NaN metadata trong recommendations; không gửi full snapshot bodies.
  Ollama có elapsed budget tại event boundaries, không nới completion validation.
- Atomic re-pickle giữ file gốc khi lỗi và không restamp sklearn mismatch; bỏ filter
  che version warning. Xóa preparation work không dùng, gom Ollama request payload.
- **445 Python / 140 Web PASS**, coverage **66,70% / 46,48%**. Không commit/push,
  schema change hoặc activation. [Engineering review và NO-GO](reports/FINAL_ENGINEERING_REVIEW.md).

## Full-system audit Linux local — 2026-10-30

- Ollama giữ model được chỉ định, kiểm tra non-stream completion, dùng history
  budget ở cả hai chế độ và tôn trọng `OLLAMA_TIMEOUT` đã ghi trong runbook.
  Regression có RED → GREEN; thiếu model/lỗi local không chuyển provider.
- Vitest dùng credentials fixture cô lập, chạy được khi không có `web/.env`;
  runtime vẫn yêu cầu credentials riêng. Bỏ quảng cáo 50.000 tài nguyên không có căn cứ.
- Sửa first-probe integrity mismatch: tạo `.activation.lock` trước manifest SHA256;
  giữ kiểm tra hash đầy đủ. Real E5 staging 118 items/1576 chunks probe PASS.
- Neural benchmark cho thấy recall thấp ở floor mặc định 0,90; giữ threshold và
  ghi NO-GO chờ calibration độc lập, không tối ưu điểm bằng thay nhãn hoặc bỏ gate.
- Fresh: 431 Python PASS/0 skip, coverage 66,13%; 132 Web PASS, lines 45,31%.
  Đã chạy E5/Qwen thật và Chrome public forms; không migration, activation, commit/push.
  [Bằng chứng và giới hạn production](reports/FULL_SYSTEM_AUDIT_2026-10-30.md).

## RAG quality và release validation — 2026-10-30

- Thêm 23 frozen queries/evidence trên 118 snapshot thật và evaluator tái lập K=1/5/10,
  latency/throughput/whole-process RSS; so sánh lexical với MMR. Nhãn engineer-authored,
  chưa exhaustive/human-independent; chưa đủ bằng chứng đổi ranking hoặc threshold.
- Giữ tương thích stream thiếu finish metadata nhưng log `completion unverified`,
  có regression FAIL → PASS. Sửa mô tả `/health`: chưa có loaded-version fingerprint.
- Bổ sung staging acceptance/restore drill cô lập, chưa thực thi vì thiếu môi trường.
- Fresh: **414 Python PASS/0 skip**, coverage **65,73%**; **132 Web PASS**, lines **45,31%**.
  Typecheck/lint/build/compileall/pip check PASS; online dependency audits 0 advisory;
  Bandit còn 27 Medium/47 Low, 0 High. [Release verdict: NO-GO](reports/RELEASE_VALIDATION_2026-10-30.md).

## Final architecture hardening — 2026-10-30

- Sửa bốn lỗi có regression FAIL → PASS: finish reason không hoàn tất bị coi là thành
  công; SSE nhận event sau done; Ollama bỏ qua JSON/error/EOF không hợp lệ; response
  prewarm không được đóng. Không retry lại phần text đã phát.
- Bổ sung kiểm thử history, strict fallback, cancellation và authorization order/denial.
- Fresh: **410 Python PASS/0 skip**, coverage **65,71%**; **132 Web PASS**, lines
  **45,31%**. Online pip-audit (88 distributions) và npm audit: không advisory;
  Bandit **0 High / 27 Medium / 47 Low**, chưa phải scanner sạch.
- Sửa mô tả Markdown trong ADR-009 và cập nhật contracts streaming. Production **NO-GO**;
  [bằng chứng và triage](reports/RESTRUCTURING_CONTINUATION_2026-10-30.md).

## Enterprise refactor continuation — 2026-10-30

- Tách display formatting sang `itlr/core/display.py`, giữ export cũ từ recommender;
  tách history/fallback adapter sang `itlr/chatbot/llm_adapter.py`, giữ import và call
  points cũ của chatbot. Không đổi ranking hoặc provider transport.
- Tách Web chat HTTP/SSE handlers sang `web/src/routes/chat.handlers.ts`; router giữ
  URL, authorization và thứ tự middleware. Bỏ bốn unused imports đã xác minh.
- Viết lại README, tách trạng thái hiện hành khỏi nhật ký memory, chuẩn hóa 11 ADR;
  rà 51 Markdown tracked và hai báo cáo checkpoint bổ sung. Giữ số liệu lịch sử.
- Fresh: **387 Python PASS/0 skip**, coverage statements **65,01%**; **124 Web PASS**,
  line coverage **45,01%**; typecheck/lint/build/compileall/pip check PASS.
  [Inventory và Before/After](reports/RESTRUCTURING_CONTINUATION_2026-10-30.md).
  Mermaid render và staging production chưa kiểm chứng; **NO-GO**.

## Portability, security và dedup — 2026-10-30

- Xóa API key thật khỏi `.env.example` working copy; thêm test chặn secret trong mọi env example.
- Sửa chuẩn hóa URL crawler: default port theo scheme, từ chối credential (regression FAIL → PASS).
- Bỏ `javascript:` bị CSP chặn; gom HTTP Range vào một helper; log fallback recommender;
  validate scheme `course.link` và base URL LLM; passcode admin constant-time và chặn
  open redirect qua `Referer`.
- Thêm benchmark lexical trên 118 tài liệu thật + 8 qrels một annotator; thêm test CSRF,
  admin cookie, passcode và upload-negative.
- `bench_chunks_v3` không còn phụ thuộc `resource`; test API/lifecycle dùng stub encoder
  thay vì import torch; `locking`/`versioning` có fallback Windows.
- Xử lý 20 ESLint warning (`any` → type hẹp), assert trong thư viện → exception.
- Windows: **384 Python pass/0 skip** (coverage 64,96%), Web **124 pass/25 files**
  (lines 45,01%), typecheck/build PASS, lint 0 warning; Bandit 0 High (31 Medium/61 Low),
  npm audit/pip-audit sạch. Docker/PostgreSQL/HTTPS/neural **chưa xác minh**.
  [Báo cáo](reports/AUDIT_PORTABILITY_2026-10-30.md).

## Audit continuation — 2026-10-30

- Reject timeout LLM không hữu hạn/không dương bằng LLMError.
- Sửa suffix/open/oversized/malformed/unsupported video Range ở post và message; giữ kiểm quyền.
- Regression FAIL → PASS; 339 Python và 94 Web tests PASS. Release gates deployment và human RAG còn thiếu.

## Chưa phát hành — 2026-10-30: regression-safe audit increment

- Chặn chunk vượt bound từ tail merge/overlap; sửa zero overlap và validate limits.
- Tái dùng query vector trong một semantic chat request, giữ API legacy và điểm cosine.
- Giữ filters; sửa tháng đảo chiều, graph hết cạnh, regex top và empty roadmap.
- Artifacts integrity lỗi trả 503; admin token bytes comparison và rate-limit ADMIN.
- CF builder từ chối manifest-bearing destination, pin input/output cùng directory;
  reranker init thread-safe và log fallback; thêm row_id, giữ key row cũ.
- Export catalog không ghi đè file hiện hữu chứa community uploads.
- Sửa LLM numeric env parsing trả LLMError; clamp oversized HTTP Range end ở hai route media.
- Full Python **329 pass/0 skip**, Web **78 pass**; typecheck/build PASS, lint 0 lỗi/20
  cảnh báo, npm audit/pip-audit không có advisory đã biết, Bandit 0 High (28 Medium/57 Low).
  [Bằng chứng và công việc còn lại](reports/AUDIT_INCREMENT_2026-10-30.md).

## 2026-10-30 - Verified architecture increment

- Separate offline answer presentation from chatbot orchestration while preserving existing helper imports and Markdown output.
- Fix upload append for provenance catalogs: use the same 10/16-column contract as PostgreSQL sync; reject unsupported headers before writes.
- Log streaming generation failures consistently and remove redundant console fallback branches.
- Add template characterization, catalog regression and Web HTTP health/readiness tests.
- Actual results and release blockers: [architecture checkpoint](reports/ARCHITECTURE_REFACTOR_2026-10-30.md).
- Serialize catalog CSV appends and recompute the last ID inside the write queue; the documented single-worker limit remains.

## 2026-10-30 - Deployment preparation and process boundaries

- Add an opt-in production Compose stack with HTTPS proxy, private Web/API/PostgreSQL and persistent volumes.
- Keep credentials outside Git; document release jobs, backup/recovery and coordinated index/catalog rollback.
- Separate Express composition (`app.ts`) from process lifecycle (`server.ts`); add bounded SIGTERM draining.
- Container startup now serves traffic only: migration/catalog sync must run explicitly before launch.
- Runtime verification deferred at user request; no cloud deployment or new dependency installation.

## 2026-10-30 - SSE transport hardening

- Server and browser reject malformed UTF-8 and incomplete code points at EOF.
- Browser checks complete frame size before JSON parsing and event delivery.
- Regressions reproduced RED -> GREEN; see [checkpoint](reports/PRODUCTION_CHECKPOINT_2026-10-30.md).

## Chưa phát hành — 2026-10-30: correctness và tài liệu sản phẩm

- V3: Top-K không bị cắt ngầm ở 32; tìm tài nguyên loại trùng item trước giới hạn ứng viên;
  truy hồi bằng chứng vẫn giữ nhiều chunk. Cosine được chặn trong [-1, 1], so ngưỡng với sai số float32.
- Hybrid: RRF đếm một tài liệu một lần trong mỗi ranking; pipeline tái sử dụng điểm nền đã tính.
- Evaluation: dùng retrieval model của engine đã nạp, hoạt động khi không có CF; đóng file LTR sau đọc.
- Probe: truyền đường dẫn staging qua môi trường, kiểm tra cả exit code và sentinel.
- Web: chặn redirect có backslash; quyền user được lấy từ database hiện tại sau xác minh JWT.
- Crawler: đồng bộ policy/provenance khi cập nhật; không tái sử dụng full text đã bị thu hồi trong lần
  export tiếp theo. Listing/article không phải 2xx bị từ chối; redirect kiểm robots và rate-limit mỗi hop.
- Viết lại toàn bộ Markdown tracked theo thương hiệu thống nhất; giữ số liệu và phạm vi lịch sử,
  phân biệt implemented/verified/experimental/planned. Không thêm giấy phép hay dịch vụ memory ngoài.
- Kết quả thực chạy và giới hạn triển khai: [Validation](reports/VALIDATION.md).
  Thu hồi policy không sửa artifacts đang active; cần rebuild, probe và activate có kiểm soát.


## 2026-10-30 — BM25 và đóng gói Web (checkpoint lịch sử)

- Sửa BM25 refit, thêm inverted postings và hỗ trợ pickle cũ; ngăn race công bố postings dở.
- Build Web đóng gói EJS/public/schema; bỏ copy trùng trong Dockerfile.
- Viết lại hướng dẫn hiện hành quanh web3000/PostgreSQL/API8000, không yêu cầu Claude-Mem.
- Rà soát Markdown, gắn ngữ cảnh lịch sử, sửa nhãn mô phỏng và kiểm tra local links.
- Bỏ khai báo MIT của package, giữ thông báo bản quyền bên thứ ba.
- Kiểm chứng cuối:260 Python pass/0 skip,59 Web pass; build/typecheck/wheel/links pass,lint20 cảnh báo cũ.
- Bằng chứng, benchmark và giới hạn xem reports/VALIDATION.md.

## Phạm vi lịch sử


Các mục dưới ghi trạng thái tại thời điểm thay đổi, không phải chứng nhận runtime hiện tại.
Phiên bản package hiện vẫn là `1.0.0`; tiêu đề `2.0.0` bên dưới là nhãn lịch sử, không xác nhận một release tag.
Bằng chứng mới nhất: [Validation](reports/VALIDATION.md).

Định dạng theo [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [2.0.0] - 2026-10-29

## Added — dữ liệu thật + vận hành (crawling & versioned index)
- **Crawler Python** (`itlr/collect/`): `http.py` (HTTPX + retry exponential-backoff,
  robots.txt + Crawl-delay, rate-limit per-host), `extract.py` (chọn content theo mật độ
  `_pick_main`, chống listing-junk), `sources.py`/`adapters.py` (JSON API · RSS · HTML
  listing; `link_pattern` lọc trang mục lục VnExpress), `store.py` (SQLite docs + item_map
  item_id ổn định), `quality.py` (too_short/dup/hash), `chunk.py` (900 chars/overlap 120),
  `runner.py` (lượt chạy + tổng kết `last_run.json`), `normalize.py` (schema ITLR +
  chống trùng legacy, provenance `origin/crawl_license/crawl_lang/crawl_hash`).
- **`scripts/collect_data.py`** — crawl CLI: `--sources`,`--stats-only`,`--verbose`;
  lượt đầu: 85 docs (devto 25 · fCC 10 · MDN 25 · VnExpress 25 snippet-only).
- **`scripts/build_all_v2.py`** — catalog V2 (legacy 5000 + crawl thật, item_id từ 5001)
  → build staging → probe 3 mức → activate nguyên tử → GC keep=3; `--dry-run`,
  `--no-activate`, `--no-probe`, `--with-cf`, `--online`, `--max-items`.
- **`scripts/refresh_pipeline.py`** — cron entry một lệnh (crawl → build nếu có docs mới;
  mọi nguồn lỗi ⇒ không build).
- **Index phiên bản hóa** (`itlr/versioning.py` + `itlr/indexv2.py`): `versions/<id>`,
  MANIFEST probe, `CURRENT.json` ghi nguyên tử, `rollback()`, `garbage_collect(3)`;
  con trỏ được `itlr.config.current_dir()` re-read mỗi lần gọi — engine thấy version mới
  khi restart/reload.
- **Embeddings V2** (`itlr/pipelines/build_embeddings_v2.py`): encode TỪNG CHUNK
  (max 900/overlap 120), vector item = mean + L2 → giữ hợp đồng 1 hàng ↔ 1 item;
  thêm `chunk_meta.pkl`; ANN/faiss + char n-gram như cũ.
- **API admin có token** (`itlr/api/server.py`): `/admin/reload` đòi
  `X-Admin-Token` khớp env `ITLR_ADMIN_TOKEN`; env trống ⇒ 403 (fail-closed).
- **CF thành tùy chọn** (`itlr/engine.py`): thiếu `cf_model.pkl` ⇒ log WARNING, engine
  chạy bình thường; `/api/personas`,`/api/for-you` trả 503 (`CFUnavailable`);
  `/health` và `/admin/reload` báo `"cf": true|false`.
- **`eval/eval_v2_real.py`** — số đo thực trên index active: Recall@5/10, MRR@10,
  NDCG@10 (qrels rule-based, đánh dấu trung thực), latency p50/p95, citation accuracy.
- **Deployment**: `Dockerfile` (healthcheck, smoke-import, var/ volume),
  `docker-compose.yml` (api + refresh profile), `bin/refresh_env.sh`,
  `deploy/DEPLOY.md` (cron + systemd service/timer + rollback + giám sát).
- **Docs**: ADR-005 (CF optional), ADR-006 (nguồn/licensing/robots), ADR-007
  (versioning), ADR-008 (admin token); README phần V2 + sơ đồ build.
- **Tests mới** (+21): `test_collect_utils.py`, `test_http_layer.py`,
  `test_versioning.py`, `test_collect_crawl.py`, `test_collect_runner.py`,
  `test_normalize.py`, `test_index_probe.py`, `test_admin_security_cf.py`,
  `test_build_model_load.py` — tổng: **152 passed / 5 skipped** (tăng ratchet so 131).

## Changed
- `itlr/pipelines/build_model.py`: `load_catalog_items()` — chỉ loại hàng khuyết cột cốt
  lõi (có log), ô tùy chọn rỗng giữ "" thay vì NaN (bug âm thầm nổ 5000 hàng).
- `configs/collect.sources.json` — license mô tả trung thực; VNE thêm `link_pattern`.
- `requirements.txt`/`pyproject.toml` — thêm httpx/beautifulsoup4/feedparser; đóng gói
  theo packages.find (itlr*).
- `.env.example` — ITLR_ADMIN_TOKEN + cấu hình crawler.

## Fixed
- `itlr/collect/extract.py`: stale-attrs crash sau decompose (attrs=None guard) và
  trích xuất rỗng cho fCC (container `post-and-sidebar` khớp nhầm "sidebar") — chọn
  main content theo mật độ thay vì chặt rác cấp cao.
- `scripts/collect_data.py`: precedence bug khi ghi `last_run.json` (mkdir sai đường dẫn).
- `itlr/versioning.py`: `_id()` strftime trên struct_time (crash build V2 lần đầu).

## [1.0.0] - 2026-10-27

## Added
- **DeepSeek làm LLM chính**: `itlr/chatbot/llm_client.py` — tầng LLM thống nhất
  (DeepSeek → OpenAI → Ollama), retry/backoff + timeout, token/chi phí tracking,
  `mask_key` chống lộ key, `LLMError` báo rõ (không nuốt lỗi); chatbot chỉ delegate.
- **SYSTEM_PROMPT rule 10** — chống prompt-injection + bắt buộc CITE `[item_id:ID]`
  (context LLM giờ kèm `item_id` từng item).
- **`itlr/pipelines/generate_interactions.py`** — tương tác MÔ PHỎNG latent-persona
  (1.800 users, seed=7, MIN_HISTORY=5, EXPLORATION_CAP=1); backup interactions cũ
  tại `var/data/interactions_backup_500users.csv`.
- **`scripts/build_all.py`** — build artifacts một lệnh, idempotent, có
  `--dry-run/--force/--step`; artifacts ghi vào `var/artifacts` theo `itlr.config`.
- **`eval/eval_generation.py`** — quality generation đo trực tiếp citation
  `[item_id:ID]` (valid/in-context) + hallucination rate; groundedness/relevancy ghi
  rõ là proxy rule-based; `--llm` fail-fast khi chưa có key.
- **`var/data/eval/offtopic_testset.csv`** — 121 câu hand-curated (60 IT / 61 ngoài
  chủ đề) để chốt ngưỡng cổng off-topic bằng dữ liệu.
- **`AGENTS.md` + `docs/PROJECT_MEMORY.md`** — bộ nhớ trong repo về kiến trúc, cấu hình không chứa secret, ADR, build/test/eval và giới hạn.
  Lịch sử có tham chiếu notes #102–#107; giao thức cũ đó đã được thay bằng đọc và cập nhật
  file trong repo. Không tích hợp hoặc yêu cầu Claude-Mem.
- Kết quả eval mới chạy rc=0: `reports/offtopic_eval.md`
  (AUC 0.9825; ngưỡng hiện 0.55 → F1 0.663; tối ưu F1 0.800 → P 0.881 / R 0.983 / F1 0.929)
  và `reports/generation_eval_template.{csv,md,json}`
  (template: groundedness proxy 0.385, relevancy proxy 0.929, refusal off-topic 0/21,
  false-refusal IT 0/29).
- **`tests/`** — 70 test pytest (path-regression, ANN, pickle-handles, llm_client,
  chatbot adapter, generate_interactions, eval generation, scripts/config,
  API-integration khi đã build artifacts).
- Docs: `README.md`, `CONSTRAINTS.md` (sàn quality), `docs/decisions/ADR-001..004`,
  `pyproject.toml`, `requirements.txt`, `Makefile`, `.env.example`.
- `itlr/config.py`: `ITLR_ARTIFACTS_DIR` (override artifacts cho sandbox/test).

## Fixed
- `eval/*.py` — 12 file tính sai ROOT (`dirname × 3` → ×2; `import itlr` hỏng khi
  chạy từ ngoài repo); `eval/run_all.py` path cũ `scripts/eval/…` → `eval/…`.
- `itlr/core/ann.py` — mặc định `artifacts_dir` tương đối (theo CWD) → dùng
  `config.ARTIFACTS_DIR` lazily; `faiss.read_index` giờ fail-safe; file handle
  `pickle.load/dump(open(...))` → `with`-block (ann, engine, build_model,
  build_embeddings, build_cf).
- `itlr/api/server.py` — prewarm Ollama bỏ lại khi cấu hình DeepSeek/OpenAI key.

## Security
- Không log API key; `.env` được loại khỏi repo (chỉ `.env.example`); mask key
  trong mọi chuỗi log/lỗi LLM (`test_exhausted_retries_raise_llmerror_no_key_leak`).

## Changed
- DeepSeek là mặc định generation; `DEEPSEEK_MODEL=deepseek-flash` override qua env.
  Tên model + base_url đã verify với docs chính thức (https://api-docs.deepseek.com/,
  2026-10-27); chưa verify LIVE call vì môi trường không có `DEEPSEEK_API_KEY`.

## 2026-10-29 — Security/runtime remediation (unreleased)

- Static UI renders external values safely; restricts Markdown and URLs; local scripts and CSP.
- Web requires explicit credentials, validates upload signatures and protects pending attachments.
- Constrain proxy trust and single-worker deployment; bound metric path cardinality.
- Verify artifact hashes/path confinement and pin active directory per engine load.
- Add Python/TypeScript/security CI and offline fixture pipeline regression.
- Full production release remains gated; actual results: reports/FINAL_REMEDIATION.md.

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

## Streaming continuation - 2026-10-30

- Accept usage-only terminal chunks without reporting a false interrupted stream; fake DeepSeek/OpenAI regression: 2 FAIL to PASS, client suite 34 PASS.
- [Evidence and unresolved gates](reports/HARDENING_STREAM_2026-10-30.md); no retrieval configuration change or production readiness claim.

## Restructuring continuation - 2026-10-30

- Isolate mutable provider usage counters in snapshots (regression FAIL to PASS); remove unused private pointer helper and redundant builder path conversion.
- Update architecture/data-flow documentation and ADR-011 status; preserve historical audit evidence. [Validation](reports/RESTRUCTURING_CONTINUATION_2026-10-30.md).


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
