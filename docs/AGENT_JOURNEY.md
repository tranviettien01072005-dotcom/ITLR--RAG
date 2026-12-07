# Hành trình dự án có agent

Hai dự án thực hành: **API quản lý chi tiêu** (5 mốc, 10 nhiệm vụ) và **triển khai ứng dụng có sẵn với Docker** (5 mốc, 6 nhiệm vụ).
Hệ thống không chỉ chat: nó giữ mục tiêu, kế hoạch, bài nộp, kết quả rubric, bằng chứng và
bước tiếp theo trong PostgreSQL; agent Python chỉ đề xuất/phân tích.

Mục tiêu có deploy/deployment, triển khai, Docker hoặc DevOps chọn `deploy-app` khi dùng chế độ tự chọn theo mục tiêu. Người học cũng có thể chọn dự án tường minh. Nhánh deploy dùng quiz DevOps, nhận bài nộp dạng text/config/runbook và không yêu cầu viết lại ứng dụng bằng FastAPI. Hiện chỉ có hai mẫu trên, chưa sinh dự án tùy ý cho mọi lĩnh vực.

Lộ trình có mục tiêu phù hợp hiển thị **Mở dự án thực hành**, dẫn tới `/journey?new=1&project=deploy-app` hoặc `expense-api`. Journey chọn sẵn đúng dự án và quiz tương ứng; giá trị khác trở về lựa chọn tự động. Mở liên kết không ghi database hay thay kế hoạch; chỉ nút tạo kế hoạch mới thực hiện thay đổi.

Journey dùng sáu tình huống diagnostic v2 cho track Python hoặc DevOps. Server chấm
điểm và chuyển sang thang 0–3 cho hợp đồng lập kế hoạch của agent. Client cũ vẫn có
thể gửi ba đáp án 0–2 mà không khai báo phiên bản. Tạo kế hoạch ghi mục tiêu và
nhịp học riêng của dự án, đồng thời giữ nguyên hồ sơ lộ trình khi đã có diagnostic
được lưu kèm phiên bản.

Kế hoạch đã tạo không tự đổi nội dung: chọn **Đổi mục tiêu / tạo kế hoạch mới**, rồi chọn **Triển khai ứng dụng có sẵn**. Kế hoạch cũ được supersede, không xóa bài nộp.

Rubric deploy kiểm tra cấu trúc tài liệu bắt buộc, không chạy Docker, parse đầy đủ YAML, xác thực log hay chứng minh ứng dụng đã deploy. Kết quả luôn `execution=not_run`, `runtime_verified=false`. Cần áp dụng schema cập nhật CHECK `learning_plans_project_slug_check` cho database cũ trước khi tạo kế hoạch deploy; thay đổi không viết lại kế hoạch cũ.

## 1. Ranh giới trách nhiệm

| Thành phần | Sở hữu |
|---|---|
| Web (`web/src/routes/journey.routes.ts`, `services/journey.ts`) | người dùng, quyền, kế hoạch, trạng thái task, idempotency, transaction, ghi DB |
| Python (`itlr/agent/`) | template kế hoạch, phân tích tĩnh, rubric tất định, coach + retrieval |
| PostgreSQL | nguồn sự thật bền vững cho mọi thứ người học nhìn thấy |
| LLM (`itlr/chatbot/llm_client.py`) | chỉ soạn phản hồi/gợi ý; **không** quyết định đạt/chưa đạt |

Python không có quyền ghi DB Web. Mọi chuyển trạng thái do Web kiểm tra lại quyền và
điều kiện trước khi ghi.

## 2. State machine

Task (`plan_tasks.state`):

```
locked → available → in_progress → submitted → needs_revision → submitted → passed
                                       │
                                       └→ cancelled/failed ⇒ in_progress
```

- Chỉ task đầu tiên của kế hoạch là `available`; task kế tiếp mở sau khi task trước `passed`
  (tuần tự trong và giữa các mốc).
- Nhiệm vụ chỉ `passed` khi **mọi tiêu chí bắt buộc** có trạng thái `pass`.
  `fail` hoặc `unknown` ⇒ `needs_revision`.
- Mốc `completed` khi mọi task trong mốc `passed`; kế hoạch `completed` khi hết task.

Agent run (`agent_runs.status`): `running → succeeded | failed | cancelled | timed_out`.
Submission: `evaluating → evaluated | failed | cancelled`.

## 3. Idempotency và cạnh tranh

- `learning_plans (user_id, request_key)` unique + partial unique index một kế hoạch `active`.
- `task_submissions (user_id, idempotency_key)` unique; `(task_id, attempt)` unique.
- `agent_runs (user_id, request_key)` unique.
- Mọi cập nhật task dùng transaction + `SELECT ... FOR UPDATE`; kết quả đến sau khi run bị hủy
  bị từ chối, không ghi đè trạng thái.
- Restart Web: mọi run `running` không còn handle trong process bị đánh dấu
  `failed/interrupted`; không bao giờ thành công giả.

## 4. Đánh giá bài nộp

- Python: parse bằng `ast` (`analysis_mode=static_ast`), ghi bằng chứng theo dòng.
- JS/TS: kiểm tra pattern có giới hạn (`pattern`); văn bản: `text`.
- Không import, không chạy, không gọi shell/DB/URL từ bài nộp.
- `execution: "not_run"` luôn được trả và hiển thị; UI ghi rõ “review tĩnh”.
- Prompt injection trong bài nộp bị nhận diện (`injection_suspected`) và xử lý như dữ liệu.
- Web kiểm tra lại schema: nếu agent trả `outcome=passed` mà còn tiêu chí bắt buộc
  `fail`/`unknown`, Web từ chối (`502 invalid_result`) và giữ task `in_progress`.
- `runtime_verified=false` luôn được trả trong evaluation envelope: đạt rubric chỉ có nghĩa
  là đạt review tĩnh, không xác nhận chương trình chạy đúng.

## 5. Coach

Kế hoạch mới giải thích từng mốc và chia khoảng tuần theo ngân sách học.
Review ưu tiên tiêu chí bắt buộc bị fail rồi mới đến unknown, kèm dòng khi có bằng chứng.
Với nhiệm vụ lỗi HTTP, coach hỏi vòng lặp dừng ở đâu và trả gì. Các lựa chọn chẩn đoán
định tuyến theo luật sang bài luyện mã HTTP hoặc luồng return. Sau khi nhiệm vụ đạt review
tĩnh, Journey mở bài trắc nghiệm ISBN. Kết quả lưu trong metadata của task message
(`isbn_transfer_v1`), riêng với rubric dự án và tiến độ tài nguyên tự khai báo.
Đây là bằng chứng làm đúng hai tình huống trắc nghiệm, không xác nhận code chạy đúng
hoặc người học làm bài mà không được trợ giúp.

- Trả lời theo nhiệm vụ hiện tại; gợi ý theo mức 1–3; có thể đưa lời giải tham khảo khi được
  yêu cầu rõ, nhưng không tự đánh dấu đạt.
- History chỉ dùng cho câu hỏi ngắn/follow-up; chủ đề mới không bị nhiễu bởi lịch sử cũ.
- Tài nguyên tham khảo của plan có origin `crawl:` và URL HTTP(S).
  Coach chỉ dùng đoạn có `chunk_id` do retrieval cấp cho `source_text` để kiểm citation.
  Heading danh mục vẫn dùng để dẫn người học tới tài liệu. Plan cũ thiếu chunk ID vẫn đọc được.
- Nội dung task, bài nộp, nguồn, history và câu hỏi được escape trong các vùng prompt. Đây là bảo vệ cấu trúc, không chứng minh miễn nhiễm prompt injection về ngữ nghĩa.
- DeepSeek dùng `DEEPSEEK_THINKING=disabled` mặc định cho chat/stream và Coach có ngân sách token giới hạn. Có thể opt-in `enabled`; cần đo lại latency và completion trước khi dùng. [API chính thức](https://api-docs.deepseek.com/guides/thinking_mode). API key chỉ được cấp qua môi trường tiến trình backend, không gửi cho browser.
- Provider lỗi/timeout/tắt ⇒ trả template có nhãn `mode=template` và giới hạn rõ ràng.

## 6. Tool surface

Các tool cố định, không do model chọn: `search_resources`, `analyze_submission`,
`evaluate_rubric`, `build_plan`, `compose_feedback`. Mỗi tool có timeout riêng
(`ITLR_AGENT_*_TIMEOUT_S`, tối thiểu 0.5s) và lỗi có cấu trúc. Không có tool shell, SQL tùy ý,
filesystem tùy ý hoặc URL tùy ý.

Giới hạn: submission ≤ 50.000 ký tự, message ≤ 2.000, plan search 15s, evaluate 15s,
coach 30s (có thể chỉnh qua env), rate `AGENT` 20/phút, 4 run đồng thời.

Khi một tool đồng bộ quá hạn, run nhận lỗi có cấu trúc. Worker giữ slot đến khi hàm kết thúc và thu hồi ngoại lệ đến muộn. Test `test_late_tool_failure_after_timeout_is_consumed_by_event_loop` kiểm cả nhánh đã trả timeout nhưng worker mới phát sinh lỗi.

## 7. Bảng dữ liệu

`learning_plans`, `plan_milestones`, `plan_tasks`, `task_submissions`, `agent_runs`,
`agent_run_steps`, `task_messages`; mở rộng `learning_profiles` với `weekly_minutes`,
`self_rating`, `experience`, `project_slug`, `survey`. Schema áp dụng một chiều từ
`web/src/db/schema.sql`; migration phải chạy trên DB cô lập trước.

## 8. Kiểm chứng đã chạy

- `tests/test_agent.py`: plan, rubric pass/fail/unknown, syntax error, secret, injection,
  coach refusal/solution/hint/history, timeout envelope, API contract.
- `web/src/routes/journey.routes.test.ts`: validation, idempotency replay, cách ly user,
  task locked/passed, `needs_revision` không thành `passed`, chặn agent nói dối, render.
- E2E PostgreSQL cô lập `itlr_journey_test` + Web thật + FastAPI thật (LLM tắt):
  tạo kế hoạch → nộp sai (`needs_revision`) → nộp đúng (`passed`) → task kế mở → chat →
  user B bị 404 → restart Web vẫn giữ trạng thái.

**Chưa kiểm chứng:** hủy một run đang chạy thật giữa provider, rate limit dưới tải, chạy
nhiều Web replica, đánh giá bởi con người, và mọi hành vi runtime của code người học.
