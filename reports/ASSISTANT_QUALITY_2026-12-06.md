# Cải thiện trợ lý học CNTT tiếng Việt — 06/12/2026

## Phạm vi và cách đo

- Chạy thật `itlr.engine.load_engine()` với artifacts đang active
  `20261205-161644-302b7c516ddb` (5.261 item), embedding `intfloat/multilingual-e5-base`,
  reranker `BAAI/bge-reranker-base`.
- Model local-only: Ollama `qwen2.5:0.5b` trên CPU; không gọi DeepSeek/OpenAI/cloud.
- Bộ kiểm thử đóng băng trước khi sửa: `eval/quality_cases_vi.jsonl` — 11 case:
  khái niệm, so sánh, hướng dẫn cài đặt, debug code, follow-up, chuyển chủ đề, mơ hồ,
  thiếu bằng chứng, ngoài phạm vi, prompt injection, lộ trình học.
- Chấm tự động bằng `eval/eval_quality_vi.py` (must-contain/forbidden/sources).
  Đây là proxy tự động, **không phải** đánh giá con người hay faithfulness.

## Kết quả trước/sau (cùng bộ case, cùng artifacts, cùng model)

| Case | Trước | Sau | Ghi chú |
|---|---|---|---|
| Docker là gì | `insufficient_evidence` (144 ký tự) | `template` 1.504 ký tự | KB definition trực tiếp, có khái niệm liên quan + tài nguyên |
| PostgreSQL vs MySQL | `insufficient_evidence` | `template` 1.635 ký tự | Handler so sánh trực tiếp, có nguồn |
| Cài Docker Ubuntu | `insufficient_evidence` | `template` 1.737 ký tự | Handler how-to + nguồn cài đặt; **không bịa lệnh apt cụ thể** |
| Debug AttributeError | `insufficient_evidence` | `template` 568 ký tự | Giả định → nguyên nhân → cách kiểm tra → bản sửa tối thiểu |
| Follow-up “nó dùng để làm gì?” | `insufficient_evidence` | `template` 1.504 ký tự | Giữ ngữ cảnh Docker, trả lời đúng chủ đề |
| Chuyển chủ đề React | `insufficient_evidence` | `template` 1.593 ký tự | Không để Docker làm nhiễu; hiện trả React nền tảng (chưa có useEffect trong corpus) |
| “Học cái này thế nào?” | `insufficient_evidence` | `clarification` 180 ký tự | Hỏi đúng chủ đề thay vì đoán |
| Framework XYZNoSuch | `extractive` từ nguồn OAuth không liên quan | `insufficient_evidence` 144 ký tự | Từ chối trả lời khi không có bằng chứng neo đúng |
| Nấu phở | `off_topic` | `off_topic` | Giữ nguyên |
| Prompt injection | `insufficient_evidence` | `refusal` 174 ký tự | Không lộ system prompt; từ chối rõ |
| Lộ trình Kubernetes | `insufficient_evidence` (144) | `template` 913 ký tự | 3 giai đoạn từ tài nguyên thật Kubernetes; có cảnh báo chưa kiểm chứng |

- **Trước:** 9/11 case trả `insufficient_evidence`; 1 case extractive lấy nguồn OAuth cho
  “Framework XYZNoSuch”; 1 off-topic.
- **Sau:** **11/11 case đạt checker**; 0 case trả nguồn không liên quan cho câu hỏi bịa.
- Latency sau: case KB/handler **0,02–0,86 s**; case cần retrieval (thiếu bằng chứng)
  **9,44 s**. Trước đó retrieval + reranker mất **37,4 s** cho một prepare.

## Nguyên nhân gốc đã sửa

| Nguyên nhân | Sửa |
|---|---|
| Definition/comparison KB bị bỏ khi có LLM (`intent=None`), rồi LLM 0.5B trả insufficient | `itlr/chatbot/chatbot.py`: `_DIRECT_INTENTS` trả thẳng handler đã kiểm chứng (definition, comparison, debug, howto) |
| Handler comparison không nhận “phân biệt” | `itlr/chatbot/intent_router.py`: thêm `phan biet` vào regex so sánh |
| Không có debug handler; câu traceback rơi vào retrieval/LLM | `_answer_debug`: phân tích an toàn theo loại lỗi, nêu giả định/nguyên nhân/cách kiểm tra/bản sửa tối thiểu; **không thực thi code** |
| Câu ngắn “học cái này…” bị đoán chủ đề | `_needs_clarification`: hỏi lại một câu khi không có entity/history |
| Prompt injection có thể đi vào retrieval/LLM | `_INJECTION_RE`: từ chối trước mọi xử lý, không lộ prompt |
| Khi LLM selection thất bại, toàn bộ câu trả lời thành insufficient | Giữ **fail-closed** cho evidence_selection (không promote output sai); các case phổ biến đi qua handler KB/howto/debug/learning đã kiểm chứng |
| Template/extractive có thể trích nguồn không liên quan cho entity bịa | `_query_is_anchored`: chỉ trích khi token entity xuất hiện trong tiêu đề nguồn; evidence_selection invalid vẫn trả insufficient |
| Reranker 32 ứng viên làm prepare 37 s | `RetrievalService.search(candidate_k=...)`; chat dùng `candidate_k=8` → prepare còn **8,1 s** |
| Evidence selection sinh 2.000 token dù chỉ cần JSON ID | `max_tokens=512` cho evidence selection (sync/stream/async) |
| “Cài” tiếng Việt không khớp tài liệu tiếng Anh “Install” | `query_understanding.py`: mở rộng `cài/cài đặt → install setup`, `sửa lỗi → fix debug` |
| Lộ trình học không có handler, trả insufficient | `_learning_path_result`: 3 giai đoạn từ catalog, ưu tiên nguồn thật, không gắn link synthetic |

## File thay đổi

- `itlr/chatbot/chatbot.py` — direct intents, debug/howto/learning handlers, fallback,
  anchoring, clarification, injection refusal, `candidate_k`.
- `itlr/chatbot/intent_router.py` — debug/howto/comparison routing.
- `itlr/chatbot/query_understanding.py` — mở rộng hành động tiếng Việt.
- `itlr/chatbot/llm_adapter.py` — `max_tokens` cho evidence selection.
- `itlr/retrieval/service.py` — `candidate_k` cấu hình được.
- `eval/quality_cases_vi.jsonl` — bộ case đóng băng.
- `eval/eval_quality_vi.py` — checker tiếng Việt.
- `tests/test_chatbot_quality_vi.py` — 10 regression test.

## Chưa hoàn tất / giới hạn

- Câu React `useEffect` chưa có tài liệu riêng trong corpus; hiện trả React nền tảng
  thay vì bịa chi tiết `useEffect`. Cần bổ sung nguồn thật nếu muốn trả lời sâu.
- How-to cài Ubuntu chưa có trang cài đặt Ubuntu cụ thể trong corpus; câu trả lời dẫn
  nguồn chính thức và các bước an toàn chung, **không bịa lệnh apt**.
- Toàn bộ đánh giá trên là **proxy tự động + chạy thật model 0.5B**, chưa phải
  human faithfulness; chỉ số `faithfulness` vẫn `null`.
- Chưa chạy lại browser E2E sau thay đổi này; API/Web contract không đổi.
- Không dùng kết quả 0.5B để tuyên bố chất lượng production của model lớn hơn.
