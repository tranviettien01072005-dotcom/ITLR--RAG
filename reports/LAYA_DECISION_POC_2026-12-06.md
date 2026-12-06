# Báo cáo POC: Laya Decision Model cho định tuyến ITLR–RAG

Ngày đo: 2026-12-06 (Asia/Bangkok). Phạm vi: POC local, **không production**.
Tài liệu hợp đồng/acceptance đóng băng trước holdout: [docs/DECISION_POC.md](../docs/DECISION_POC.md).

## 1. Kết luận điều hành

| Quyết định | Kết quả | Lý do |
|---|---|---|
| **POC** | **GO** | Seam, contract, fault injection, benchmark A/B/C/D và rollback đã chạy/tái lập được |
| **Assist** | **NO-GO** | 0 quyết định được chấp nhận trên holdout → không thể chứng minh accepted precision ≥97%; p95 vượt 350ms; Laya standalone thấp hơn baseline về Macro-F1 |
| **Production** | **NO-GO** | Kế thừa NO-GO hiện hành của repo; POC không đủ bằng chứng và không đạt latency/tài nguyên trên host này |

**Giữ `ITLR_DECISION_MODE=off`.** Baseline rule/RAG vẫn là đường phục vụ. Không rollout.

Điểm tích cực duy nhất: trên **unresolved slice** của holdout, Laya standalone đúng 12/27
(44,4%) so với baseline 4/27 (14,8%) — chênh 29,6 điểm %, Newcombe 95% CI [5,2; 49,9] điểm %.
Nhưng đây là **standalone**, không qua được cổng chấp nhận: assist áp dụng 0/27 vì không có
nhãn nào đạt threshold + margin + slot gate. Không được biến quan sát này thành rollout.

## 2. Baseline lock và kiểm thử

- Trước khi sửa: working tree đã dirty (nhiều thay đổi chưa commit của người dùng); không
  reset/revert. Baseline test: **705 test collected**, full run exit 0. Không sidecar, không
  gọi cloud; `DEEPSEEK_API_KEY`/`OPENAI_API_KEY` unset.
- Sau POC: **748 test collected**, full Python run **exit 0**; **222 Web PASS**, typecheck
  exit 0. Không bỏ assertion/skip để đạt PASS. Coverage không đo lại trong POC (giữ mốc cũ,
  không tuyên bố tăng/giảm).
- 41 test mới cho decision (contract/policy/client/fault/chatbot).

## 3. Kiến trúc đã triển khai

```
hard guards (injection)
  → query understanding
  → greeting / clarify
  → follow-up resolution
  → route_intent()  (baseline thuần, không đổi hành vi)
  → learning-path fallback (rule)
  → decision seam (chỉ khi rule None, không multi-intent)
       off: không gọi; shadow: gọi + metric, không đổi; assist: gate rồi mới đổi
  → off-topic gate (force chạy nếu nhãn do Laya chọn)
  → handler hiện tại → retrieval → evidence → generation
```

Một decision/request; không retry inline; không thay embedding/retrieval/generation/rubric/
authorization/journey/DB.

### File thay đổi (phần POC)

| File | Nội dung | Dòng |
|---|---|---|
| `itlr/decision/contracts.py` | 9 nhãn + câu hỏi pin, `DecisionResult`, validate schema/xác suất/truncation | 1–188 |
| `itlr/decision/client.py` | httpx sync, deadline, semaphore 1, cache, circuit, health digest | 1–161 |
| `itlr/decision/policy.py` | temperature, threshold/margin/allowlist, circuit, TTL cache | 1–147 |
| `itlr/decision/runtime.py` | mode off/shadow/assist, load calibration, lazy client, activate slot gate | 1–217 |
| `itlr/chatbot/chatbot.py` | seam sau rule unresolved; `force_gate` cho off-topic | 817–840; 559–569 |
| `itlr/chatbot/intent_router.py` | `slots_for_intent()` + tín hiệu debug đủ mạnh | 141–165 |
| `itlr/api/server.py` | startup/shutdown client optional | 41, 197–201 |
| `itlr/observability/metrics.py` | counter/histogram/gauge decision, label thấp | 45–56, 105–120 |
| `configs/decision_calibration.json` | pin model/digest/question/temperature/thresholds | — |
| `eval/build_decision_cases.py` | sinh dataset phân tầng + manifest | 1–330 |
| `eval/eval_decision_routing.py` | benchmark A/B/C/D, fit, fault metrics | 1–540 |
| `tests/test_decision_*.py` | 41 test contract/policy/client/chatbot/fault | — |
| `deploy/laya-poc/` | manifest pin, Dockerfile/compose mẫu, hướng dẫn | — |

Lưu ý: working tree đã có nhiều thay đổi chưa commit **trước** phiên này. `git diff --stat`
của `chatbot.py`/`server.py` bao gồm cả thay đổi của người dùng; các dòng nêu trên là phần
POC do phiên này thêm. Không reset/revert bất kỳ thay đổi nào.

## 4. Xác minh upstream (đã đọc source/model card, không dùng marketing)

| Hạng mục | Giá trị đã kiểm |
|---|---|
| Repo Laya | `NandhaKishorM/laya` @ `a105ae3e720666d8b75907ce2e77576344829718` (release 0.5.12), Apache-2.0 |
| Checkpoint dùng | `convaiinnovations/laya-multilingual` (mmBERT-base, 322M, 22 layer, hidden 768, context 1024; up to 8192) |
| Revision weights | `convaiinnovations/laya` @ `aa8c91ca088ec597df95a0d1c76b3063cb2ae5e8`, file `multilingual/model.safetensors` 643.835.514 bytes, blob `sha256:9d628fd9…aa8f204` |
| Tokenizer | cùng revision, 34.363.188 bytes, blob `sha256:609d8f4c…aab5b6f` |
| Tổng tải | **683.340.362 bytes** (đã kiểm trước khi tải: đĩa còn 839GB; RAM khả dụng ban đầu ~2,7GiB) |
| Serving | Ollaya `v0.18.0` linux-amd64, tarball 23.520.204 bytes, SHA256 `9d1d13cc…d7b084`; ONNX Runtime CPU |
| Manifest digest | `2840506e1f978aeb696a6f84af43ecc7fca95754cb63a67bafe6132532d384eb` (khớp `/api/tags`) |
| License | Apache-2.0 (repo + model card); attribution giữ trong `deploy/laya-poc/manifest.json` |

### Phân biệt rõ các runtime

- **Encoder multilingual cổ điển**: checkpoint đã dùng. Trả `choice`, `probabilities`,
  `confidence` (TypeSafe normalized top probability) và `laya.confidence`/`act_probability`
  nếu `extras:["laya"]`.
- **Laya 0.5 / Vega / reader**: engine mặc định từ 0.5.0 (reader 0.8B–27B + physics) —
  **không dùng** trong POC này. Không áp `abstain`, `prediction_set`, `unbound`, `route`
  của Vega sang encoder.
- **ONNX do Ollaya đóng gói**: cùng weights, graph ONNX fp32/fp16; CPU chọn F32. Không
  tuyên bố parity số học với PyTorch/MPS.
- **Confidence**: `confidence` là hàm của top probability, không phải xác suất đúng.
  Model card ghi checkpoint **ships uncalibrated**, temperature mặc định 1.0, ECE có thể
  0.314 → 0.106 sau khi fit. POC fit temperature 1.5 trên calibration; vẫn báo ECE/NLL.
- **Abstention**: encoder không có native abstention/conformal set. POC dùng threshold hậu
  kiểm, ghi `abstain_reason` là do policy, không gọi là abstention của model.

Không dùng các số "33ms", "calibrated", "100+ languages" làm acceptance; mọi số dưới đây
là đo trên host POC.

## 5. Dữ liệu benchmark

- `eval/decision_cases_vi.jsonl`: **173 case**, SHA256
  `3c39295eae45cc66cd39a15b1a791daeefdb781b293fdc5b48df2d1d3f2adfb8`
  (manifest: `eval/decision_cases_vi.manifest.json`).
- Split theo **family** (không tách biến thể cùng family): calibration 71 / dev 49 /
  holdout 53; routable 67/46/49.
- Provenance: **68 `ai-drafted` + 105 `synthetic-variant`**, **không có human ground truth**.
  Đây là hạn chế cốt lõi; kết luận accuracy chỉ là provisional. Bộ chờ review nằm trong
  `reports/laya-decision-poc-2026-12-06/REVIEW_QUEUE.csv`.
- Slice: base, unaccented, typo, code-switch, long_code, followup, multi_intent; nhãn
  8 intent + `other`; safety: off_topic/clarify/injection.
- Nhãn do người viết (AI) gán, không phải nhãn do model tạo; không chỉnh test set sau khi
  xem holdout.

## 6. Kết quả A/B/C/D

Cùng máy, cùng artifacts, unset `DEEPSEEK_API_KEY`/`OPENAI_API_KEY`, sidecar CPU 4 threads,
warm, cache off, concurrency 1. "Laya" = standalone top-1; "Assist" = rule-first + Laya có
gate + baseline fallback. `other` là lớp fallback.

### Holdout (53 case; 49 routable) — file `holdout_final.json`

| Arm | Acc | Macro-F1 | Unresolved n / acc | Accepted n / precision | Coverage | p50 / p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| A baseline rule | 0,429 | 0,431 | 27 / 0,148 | — | 0,449 | 1,1 / 6,9 |
| B Laya standalone | 0,449 | 0,394 | 27 / 0,444 | 0 (policy) | 0,980 | 507,4 / 580,3 |
| C rule-first + Laya assist | 0,429 | 0,431 | 27 / 0,148 | **0 / không ước lượng** | 0,449 | 494,7 / 573,4 |
| D logistic trên E5 (train C, test D+H) | 0,505 | 0,407 | — | — | — | ~embedding, không đo riêng |

- C **không khác A**: 0 accepted. Vì vậy "assist" không cải thiện unresolved slice.
- B hơn A +2,0 điểm accuracy nhưng **kém hơn 3,8 điểm Macro-F1**; ECE 0,073; Brier 0,732;
  NLL 1,797. Không phải "tốt hơn baseline" một cách nhất quán.
- D (train chỉ calibration, test dev+holdout) đạt 0,505 accuracy / 0,407 Macro-F1; riêng
  holdout 0,571 / 0,432. Đây là hướng **đáng thử POC riêng** vì tận dụng embedding sẵn có,
  nhưng dataset nhỏ, độ lệch cao; **không tích hợp** trong POC này.

### Per-class holdout (Laya standalone)

| Nhãn | P | R | F1 | n |
|---|---:|---:|---:|---:|
| definition | 0,833 | 0,556 | 0,667 | 9 |
| comparison | 0,625 | 0,714 | 0,667 | 7 |
| debug | 0,462 | 0,750 | 0,571 | 8 |
| howto | 0,000 | 0,000 | 0,000 | 8 |
| career_path | 0,000 | 0,000 | 0,000 | 2 |
| skill_gap | 0,083 | 0,500 | 0,143 | 2 |
| next_skill | 0,333 | 0,667 | 0,444 | 3 |
| time_estimate | 1,000 | 0,667 | 0,800 | 3 |
| other | 1,000 | 0,143 | 0,250 | 7 |

Laya có recall ở debug/next_skill nhưng precision thấp; `other` gần như không được chọn
(recall 0,143). Đây là lý do không thể gate an toàn.

### Calibration / dev (không dùng để tuyên bố generalization)

- Fit temperature = **1,5**; thresholds: definition/comparison/howto **0,99**, debug **0,50**;
  fit trên 15 case unresolved của calibration. Đây là mẫu rất nhỏ.
- Calibration sau fit (8 threads): assist 0,806 so baseline 0,761, **3 accepted** (đều đúng)
  — nhưng in-sample, đúng trên chính tập đã fit.
- Dev frozen: assist = baseline 0,457; **0 accepted**; Laya standalone 0,326.
- Kết luận: threshold học từ 15 case không generalize; holdout 0 accepted.

## 7. Latency, tài nguyên, vận hành

| Phép đo | Kết quả |
|---|---|
| Rule-only (baseline) | p50 ~1ms, p95 ~5ms |
| Decision HTTP, 4 threads, warm | p50 507ms, p95 580ms (holdout final); lần đo trước 480/512ms |
| Decision HTTP, 8 threads, warm | p50 449ms, p95 486ms (calibration) |
| Deadline 350ms | 5/7 request timeout ở ~352ms, circuit mở; coverage 0; baseline vẫn chạy |
| Cold load sidecar | 4,24–5,04s (model 322M, ONNX F32) |
| Cold load engine ITLR | 20,47s; max RSS 2,616GB |
| Sidecar RSS | 1,94–1,99GB (VmHWM ~2,04GB), 17 threads ở 8 threads |
| Host RAM | tổng 14GB; available 1,5–3,4GB; swap gần đầy → không đủ chạy đồng thời engine (2,6GB) + sidecar (2,0GB) |
| Concurrency 2 | coverage 0,13; 43/49 backend_unavailable; p95 495ms |
| Concurrency 4 | coverage 0,065; 46/49 backend_unavailable; p95 353ms |
| Cache dev | 0 hit (mọi query khác nhau); p50 442ms vs 480ms không cache (nhiễu) |
| Label-order (holdout 20 case) | agreement 0,70; 6 flip (definition↔skill_gap, career_path↔next_skill, time_estimate↔howto, …) |
| Timeout storm 5×100ms | 5 ReadTimeout; runner CPU +2,21s ngay, +9,24s sau 3s; RSS ổn định 1,94GB → HTTP timeout **không** dừng forward pass |
| Sidecar down | 5 transport failure → circuit mở; các call sau 0,0–0,4ms, fallback baseline |
| Runtime smoke thật | deadline mặc định 350ms → timeout/fallback; đặt 2000ms → shadow `next_skill` p=0,282 (không accepted), assist `debug` p=0,612 → `('debug', {})` |

**End-to-end assist thật chưa đo được** vì không đủ RAM cho engine + sidecar cùng lúc trên
host POC. Đây là blocker tài nguyên, không phải PASS ngầm. Đã đo riêng baseline `_prepare`
(engine 20,47s load; 3 query mẫu 101ms/146ms/4.498ms — query cuối bị retrieval chi phối,
không so với latency decision).

## 8. Acceptance gate (đối chiếu)

| Gate | Kết quả | Bằng chứng |
|---|---|---|
| G1 hard guards/quyền/rubric | PASS ở mức code/test: injection chạy trước decision; `force_gate` bảo vệ off-topic; không có quyền/tool/DB | `test_decision_chatbot_integration.py` |
| G2 assist không giảm >2 điểm % | PASS **nhưng vô nghĩa** vì assist = baseline (0 accepted); Laya standalone giảm 3,8 điểm Macro-F1 | `holdout_final.json` |
| G3 unresolved tăng ≥10 điểm %, CI>0 | **FAIL cho assist** (0 điểm); standalone +29,6 điểm, CI [5,2;49,9] nhưng không gate được | `holdout_final.json`, Newcombe |
| G4 accepted precision ≥97%, Wilson lower ≥90%, n≥30 | **FAIL/insufficient**: n_accepted = 0; không ước lượng được | `holdout_final.json` |
| G5 p95 ≤350ms | **FAIL**: 580ms (4 threads), 486ms (8 threads); deadline 350ms → 5/7 timeout | `holdout_final.json`, `calibration_8threads.json`, `deadline350.json` |
| G6 không crash/OOM, không tích tụ sau timeout | **FAIL một phần**: không OOM/crash, circuit/fallback đúng, nhưng timeout storm làm CPU/queue tăng sau khi client ngắt | `timeout_storm.txt` |
| G7 off/shadow parity | PASS ở mức unit test: off không tạo client; shadow trả response giống hệt; cache key đổi theo version | `test_decision_chatbot_integration.py` |

Không hạ gate. Không có "PASS" nào được suy ra từ số liệu lịch sử hay marketing.

## 9. Bảo mật, rollback, vận hành

- Sidecar: `OLLAYA_READ_ONLY=1`, API key bearer, bind loopback, model cố định server-side,
  không cho request người học pull/delete/create; `OLLAYA_MAX_QUEUE=8`; TLS do reverse proxy.
- Client: URL/model/allowlist cố định từ env/calibration; không nhận model/URL từ request;
  `trust_env=False`; không log raw query; metric chỉ có mode/outcome/reason/label.
- Cache: bounded 256, TTL 300s, key SHA256(scope + question/calibration/model/digest + nguyên
  văn state); không lưu raw query; không cache lỗi; đổi version → key đổi.
- Circuit: 5 lỗi hạ tầng (timeout/transport/5xx/429) → mở 30s → một half-open; 4xx/contract
  không mở circuit (tránh một query sai làm mất decision toàn cục); abstention không tính lỗi.
- Rollback: `ITLR_DECISION_MODE=off` là đủ; sidecar chết → fallback baseline; invalidate
  cache bằng restart/đổi `calibration_version`; model/image rollback theo `manifest.json`.
- Chưa làm: migration DB, endpoint decision cho browser, LLM judge/cloud fallback, tool/SQL/URL
  từ output model. Không commit/push; không rebuild/activate artifacts đang phục vụ.

## 10. Tái lập

```bash
# 0) Baseline lock (đã chạy)
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY .venv/bin/python -m pytest -q

# 1) Sidecar (xem deploy/laya-poc/README.md; pin SHA + digest)
# 2) Fit calibration (chỉ split C)
ITLR_DECISION_API_KEY=... .venv/bin/python eval/eval_decision_routing.py --fit --timeout-ms 2000

# 3) Dev / holdout (holdout một lần theo gate đã đóng băng)
ITLR_DECISION_API_KEY=... .venv/bin/python eval/eval_decision_routing.py --split dev --timeout-ms 2000
ITLR_DECISION_API_KEY=... .venv/bin/python eval/eval_decision_routing.py --split holdout --timeout-ms 2000 \
  --label-order --out reports/laya-decision-poc-2026-12-06/holdout_final.json

# 4) Deadline/vận hành
... --split calibration --timeout-ms 350
... --split dev --concurrency 2
... --split dev --concurrency 4
... --split dev --cache on

# 5) Arm D (sau khi tắt sidecar để đủ RAM)
... --embedding --out reports/laya-decision-poc-2026-12-06/embedding_arm.json

# 6) Rollback drill
ITLR_DECISION_MODE=off .venv/bin/python -m pytest -q tests/test_decision_chatbot_integration.py
```

## 11. Giới hạn và việc chưa kiểm chứng

1. **Nhãn chưa human-verified**: 173 case do AI soạn; accuracy chỉ provisional. Cần review
   queue trước khi dùng để tuyên bố chất lượng.
2. **Cỡ mẫu nhỏ**: holdout 49 routable, 27 unresolved; CI rộng. Gate G4 cần ≥30 accepted,
   thực tế 0.
3. **End-to-end assist thật chưa đo** vì thiếu RAM; chỉ đo seam/routing và các arm riêng.
4. **Docker/compose mẫu chưa build/chạy**; lệnh local đã chạy thật.
5. **Chưa thử fp16/GPU/nhiều core hơn**: 8 threads vẫn 486ms p95; không suy ra production.
6. **Chưa thử checkpoint khác** (laya-en, typed-decisions, Vega) — không áp benchmark chéo.
7. **Chưa kiểm chứng native abstention/conformal** vì encoder không cung cấp; POC dùng
   threshold hậu kiểm.
8. **Không có human evaluation câu trả lời** trên assist slice; chỉ đo nhãn định tuyến.
9. **Không so latency rule-only với toàn bộ HTTP/model** như cùng phạm vi; bảng tách cột.
10. **Không chạy web E2E với sidecar**; web tests/typecheck chỉ xác nhận không hồi quy phía Web.

## 12. Đề xuất tiếp theo (không mở rộng POC này)

- Nếu muốn tiếp tục decision layer: ưu tiên **arm D** (logistic trên E5 sẵn có) với dataset
  lớn hơn, nhãn human, calibration/holdout riêng; chi phí thêm gần như 0 vì tái dùng vector
  retrieval.
- Chỉ quay lại Laya khi có checkpoint/quantization đạt p95 ≤350ms trên hardware mục tiêu và
  có calibration set đủ lớn (≥ vài trăm unresolved) để chứng minh accepted precision.
- Không dùng Laya cho hard guards, quyền, rubric, tool/SQL/URL; không đưa vào `llm_client`.
