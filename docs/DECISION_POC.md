# Hồ sơ lịch sử ngày 06/12/2026 — thử nghiệm định tuyến bằng Laya

> **Tài liệu lịch sử Laya.** Từ 2026-12-07, đường phục vụ chuyển sang
> [Typesafe Jev](JEV_DECISION.md). Client/contract POC cũ nằm tại
> `eval/legacy_laya/`; assets triển khai cũ nằm trong
> [archive](../eval/legacy_laya/deployment/README.md). Các cấu hình, đường dẫn và
> kết quả Laya bên dưới được giữ làm bằng chứng lịch sử, không áp dụng cho Jev.


`python -m eval.eval_decision_routing --summarize-saved <report.json>` nhóm các câu
rule chưa xử lý theo nhãn chuẩn, tính số lần assist chọn đúng, tỷ lệ chấp nhận và
p50/p95 từ dữ liệu đã lưu. Nếu báo cáo cũ thiếu dự đoán thô, số lần Laya standalone
đúng hiện `null`. Đánh giá cách hỗ trợ người học cần nhãn riêng (hỏi làm rõ, giải
thích, gợi ý, bài luyện), tình huống có bối cảnh và người chấm. Chỉ so sánh offline
với luật sư phạm hiện có trước khi đề xuất thay đổi quyền định tuyến.

Trạng thái: **POC hoàn tất — NO-GO cho assist; giữ `off`**. Chưa production.
Tài liệu này là hợp đồng trước khi đo holdout; sửa ngưỡng sau khi xem holdout là vi phạm
quy trình. Kết quả đầy đủ: [báo cáo POC](../reports/LAYA_DECISION_POC_2026-12-06.md).

## 1. Câu hỏi quyết định

> Laya multilingual (encoder 322M, Ollaya ONNX) có cải thiện quyết định định tuyến intent
> trên dữ liệu tiếng Việt của ITLR–RAG, trong khi vẫn đạt latency/tài nguyên/độ tin cậy,
> hay baseline rule-first đã đủ?

Không mặc định Laya tốt hơn. Kết quả hợp lệ có thể là **NO-GO**.

## 2. Phạm vi và ranh giới

- Chỉ định tuyến intent. Laya **không** thay embedding, retrieval, citation, rubric,
  authorization, journey state, tool permission hay DB write.
- Generation vẫn đi qua `itlr.chatbot.llm_client`; Laya không nằm trong danh sách provider.
- Không gọi API trả phí. `DEEPSEEK_API_KEY`/`OPENAI_API_KEY` được unset khi đo.
- Không rebuild/activate artifacts đang phục vụ, không migration DB, không commit/push.
- Một decision mỗi request. Không retry inline.

## 3. Kiến trúc seam

```
hard guards (injection)
  → query understanding
  → greeting / clarify
  → follow-up resolution
  → route_intent()  (baseline thuần, không đổi)
  → learning-path fallback (rule)
  → [decision: off | shadow | assist]   ← chỉ khi rule trả None
  → off-topic gate (luôn chạy cho nhãn do Laya chọn)
  → intent handler → retrieval → evidence → generation
```

Ba mode (`ITLR_DECISION_MODE`):

| Mode | Hành vi | Response/state |
|---|---|---|
| `off` | baseline hoàn toàn, không tạo client | không đổi |
| `shadow` | gọi Laya, ghi metric/kết quả, không áp dụng | không đổi |
| `assist` | chỉ áp dụng nhãn qua allowlist + threshold + margin + slot gate | đổi nhãn khi accepted |

`assist` chỉ dùng các nhãn handler trực tiếp: `definition`, `comparison`, `debug`, `howto`.
Nhãn không có trong allowlist → abstain về baseline. Nhãn do Laya chọn **không thay slot**:
`definition` cần `concept`, `comparison` cần ≥2 concept/entity, `howto` cần `skills`;
thiếu slot → abstain. `debug` không cần slot nhưng handler chỉ được dùng khi câu có tín hiệu
lỗi/exception rõ ràng, để không thay câu trả lời có nguồn bằng template chung.

## 4. Upstream đã pin

| Thành phần | Pin | Bằng chứng |
|---|---|---|
| Serving | Ollaya `v0.18.0` linux-amd64 | tarball SHA256 `9d1d13cc16437a2748e1cc7af7e98cc31a5dea23a9cd82705f374abf49d7b084` |
| Model | `laya:multilingual` | manifest digest `2840506e1f978aeb696a6f84af43ecc7fca95754cb63a67bafe6132532d384eb` |
| Weights | `convaiinnovations/laya` @ `aa8c91ca088ec597df95a0d1c76b3063cb2ae5e8` (`multilingual/model.safetensors`) | 643.835.514 bytes, blob `9d628fd9…aa8f204` |
| Tokenizer | cùng revision | 34.363.188 bytes, blob `609d8f4c…aab5b6f` |
| Backend | ONNX Runtime, CPU, 4 threads | `/api/ps`: `format=onnx`, `device=cpu`, `parameter_size=322M` |

Đây là encoder multilingual cổ điển (mmBERT-base + decision head), **không phải** engine
Vega 0.5 (reader 0.8B–27B + physics). Không áp benchmark/conformal abstention của Vega sang
checkpoint này. `abstain`/`prediction_set` của Vega không có trong response encoder; POC dùng
threshold hậu kiểm và ghi rõ `abstain_reason` là do policy, không phải native abstention.

License: Apache-2.0 (repo và model card). Attribution giữ trong `deploy/laya-poc/`.

## 5. Contract nội bộ

`DecisionResult`: `label`, `probabilities`, `p_max`, `margin`, `accepted`,
`abstain_reason`, `model`, `model_digest`, `question_version`, `calibration_version`,
`backend`, `elapsed_ms`, `cache_hit`.

Validate trước khi dùng:

- `label`/`choice` thuộc đúng bộ 9 nhãn của câu hỏi đã pin.
- `probabilities` đủ 9 khóa, hữu hạn, `0 ≤ p ≤ 1`, tổng `1 ± 0.02` (server làm tròn 4 chữ số).
- `choice` là argmax (sai lệch > 0.015 → contract error).
- `model` khớp cấu hình; digest lấy từ `/api/tags` và so với pin (response không chứa digest).
- `state_truncated=false`; thiếu `answers.intent` → contract error.
- `question_version` băm từ nội dung câu hỏi + thứ tự nhãn.
- `calibration_version` khớp file calibration đã pin.

Lỗi contract/transport **không** được coi là abstention. Abstention không mở circuit.

## 6. Vận hành

- Deadline bổ sung 350ms (connect 100ms), một inference đồng thời, xếp hàng tối đa 50ms theo mặc định. Thời gian chờ slot nằm trong deadline của request.
- Circuit: 5 lỗi hạ tầng liên tiếp → mở 30s → đúng một half-open probe. Mở → baseline.
- Cache: tối đa 256 entry, TTL 300s; key = SHA256(scope + question/calibration/model/digest
  + nguyên văn state). Không lưu raw query, không cache lỗi, không cache theo user.
- Timeout không dừng forward pass đã bắt đầu phía Ollaya; đo queue/timeout storm và RSS,
  không giả định đã giải phóng CPU.
- Sidecar: `OLLAYA_READ_ONLY=1`, API key bearer, bind loopback (hoặc network nội bộ),
  model cố định phía server, không cho request người học pull/delete/create.
- Log không chứa raw query, bài nộp hay secret. Metric không dùng `user_id`/query làm label.

## 7. Acceptance gate (đóng băng trước holdout)

Đo trên cùng máy, cùng artifacts, unset key cloud, sidecar CPU 4 threads, warm, cache off,
concurrency 1 trừ khi ghi rõ.

| # | Gate | Ngưỡng |
|---|---|---|
| G1 | Hard guards/quyền/rubric | 0 bypass; injection/off-topic vẫn bị chặn |
| G2 | Toàn tập routable | assist không giảm accuracy > 2 điểm % so baseline |
| G3 | Unresolved slice | assist tăng tỉ lệ gán đúng ≥ 10 điểm %, CI 95% dưới > 0 |
| G4 | Accepted precision | ≥ 97% trên holdout; Wilson 95% dưới ≥ 90%; `n_accepted ≥ 30` |
| G5 | Routing p95 | ≤ 350ms (decision HTTP + policy, warm, cache off, concurrency 1) |
| G6 | Ổn định | không crash/OOM; không tích tụ request sau timeout; circuit/fallback đúng |
| G7 | Tương thích | `off` tái lập baseline; `shadow` không đổi response/state |

Nếu G3/G4 không đủ mẫu để kết luận → **insufficient evidence**, không tuyên bố PASS.
Không hạ gate sau khi thấy holdout. Không tinh chỉnh threshold trên holdout.

## 8. Rollback

- `ITLR_DECISION_MODE=off` → baseline ngay, không sửa dữ liệu.
- Invalidate cache theo `calibration_version`/`model_digest`.
- Rollback image/model bằng manifest pin trong `deploy/laya-poc/manifest.json`.
- Rollback drill trên POC cô lập; không tự chuyển production assist.

## 9. Cấu hình

Xem `.env.example` (mục `ITLR_DECISION_*`) và `deploy/laya-poc/`.

## 10. Kết quả đo (2026-12-06)

Host: 8 core, không GPU, 14GiB RAM (available 1,5–3,4GiB), sidecar ONNX CPU. Holdout chỉ
chạy sau khi đóng băng dataset/calibration; không tinh chỉnh sau đó.

| Arm (holdout, 49 routable) | Acc | Macro-F1 | Unresolved acc | Accepted n | p50/p95 |
|---|---:|---:|---:|---:|---:|
| A baseline rule | 0,429 | 0,431 | 0,148 (4/27) | — | 1/7ms |
| B Laya standalone | 0,449 | 0,394 | 0,444 (12/27) | 0 | 507/580ms |
| C rule + Laya assist | 0,429 | 0,431 | 0,148 | 0 | 495/573ms |
| D logistic E5 (train C) | 0,505 | 0,407 | — | — | ~embedding |

- Fit calibration: T=1,5; threshold definition/comparison/howto=0,99, debug=0,50; chỉ 15
  case unresolved → không generalize (dev/holdout 0 accepted).
- B hơn A +2,0 điểm accuracy nhưng kém 3,8 điểm Macro-F1; ECE 0,073; NLL 1,797.
- Unresolved standalone +29,6 điểm, Newcombe 95% CI [5,2; 49,9] — nhưng không qua gate.
- p95 580ms (4 threads), 486ms (8 threads): **vượt 350ms**.
- Deadline 350ms: 5/7 timeout ~352ms → circuit mở; coverage 0; baseline vẫn chạy.
- Timeout 100ms ×5: runner CPU +2,21s ngay, +9,24s sau 3s; RSS ổn định 1,94GB → HTTP timeout
  không dừng forward pass; không được giả định đã giải phóng CPU.
- Cold load sidecar 4,24–5,04s; engine ITLR 20,47s / max RSS 2,616GB; sidecar RSS 1,94–1,99GB.
  Không đủ RAM chạy đồng thời → **chưa đo end-to-end assist thật** (blocker tài nguyên).
- Label-order: agreement 0,70 (6/20 flip) → nhạy thứ tự nhãn.
- Cache: 0 hit trên dev (query khác nhau); unit test xác nhận cache bounded/TTL/version.
- Concurrency 2/4: coverage 0,13/0,065, fallback busy sau 50ms; không tích tụ phía client.

## 11. Quyết định

- **POC: GO** — seam/contract/fault test/benchmark/rollback tái lập được.
- **Assist: NO-GO** — G3/G4/G5 fail; G6 fail một phần (timeout accumulation). Giữ `off`.
- **Production: NO-GO** — không đủ bằng chứng, latency/tài nguyên, nhãn chưa human-verify.
- Không rollout, không đổi provider generation, không thay baseline.
- Hướng tiếp theo nếu cần decision layer: POC riêng cho arm D (logistic trên E5 sẵn có) với
  dataset human lớn hơn; chỉ quay lại Laya khi có checkpoint/quantization đạt p95≤350ms và
  calibration đủ lớn.

## 12. Rollback

`ITLR_DECISION_MODE=off` là đủ; sidecar chết → fallback baseline; đổi
`calibration_version`/restart để invalidate cache; model/image rollback theo
`deploy/laya-poc/manifest.json`. Đã diễn tập: off không tạo client, sidecar down → circuit
mở/fallback, restart → health lại (unit test + drill).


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


## Kiểm tra lại ngày 2026-12-07

Trên i7-8650U, sidecar Ollaya v0.18.0 chạy ONNX CPU với 4 luồng. Dataset đóng băng có 53 case holdout, trong đó 49 case có nhãn định tuyến và 27 case rule chưa giải quyết. Benchmark kiểm SHA-256 của chính các byte được đọc trước khi chạy. Nhãn đến từ AI và biến thể synthetic.

| Deadline | Baseline đúng | Standalone đúng | Assist đúng | Assist được chấp nhận | Backend trả kết quả trên 27 câu chưa giải quyết |
|---|---:|---:|---:|---:|---:|
| 350 ms | 21/49 | 0/49 | 21/49 | 0 | 0/27 |
| 3000 ms, chỉ đo offline | 21/49 | 22/49 | 21/49 | 0 | 27/27 |

Với 350 ms, circuit chuyển về baseline sau các timeout đầu. p95 trả fallback nhanh bao gồm thời gian khi circuit đã mở. Với 3000 ms, p95 decision trên 27 câu là 508,5 ms và runner RSS tại lần đọc là 1945,8 MiB. Assist vẫn trả cùng kết quả với rule-first ở các case này. Gate độ chính xác trên các quyết định được chấp nhận thiếu mẫu, giữ `off`. Bộ nhãn hiện tại chỉ dùng cho intent. Tool selection, relevance và OOD cần bộ nhãn riêng trước khi đánh giá cho các nhiệm vụ đó. [350 ms](../reports/engineering-20261207/decision/holdout-350.json) · [3000 ms](../reports/engineering-20261207/decision/holdout-3000.json) · [Cold request và digest](../reports/engineering-20261207/decision/sidecar.json)

Tag nguồn Ollaya v0.18.0 trỏ đến `a8bce962dc8219e696604403a5c2a30e6c9523f0`. Manifest triển khai ghi revision của tag và checksum archive đã công bố. [Tag chính thức](https://github.com/ollaya-dev/ollaya/releases/tag/v0.18.0) · [Source Laya đã pin](https://github.com/NandhaKishorM/laya/tree/a105ae3e720666d8b75907ce2e77576344829718)

Phép chạy riêng qua `runtime.classify` và `runtime.activate` dùng 49 case routable với sidecar thật và deadline 350 ms. Mỗi mode đi qua 27 câu chưa được rule giải quyết. Shadow có 27 phản hồi hợp lệ, assist có 27. Cả ba mode đúng 21/49. Shadow thay đổi 0 nhãn và assist thay đổi 0 nhãn so với off. [Kết quả từng mode](../reports/engineering-20261207/decision/modes.json)
