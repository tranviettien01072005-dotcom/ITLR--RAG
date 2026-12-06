# Evidence index — Laya decision POC (2026-12-06)

Primary decision report: [../LAYA_DECISION_POC_2026-12-06.md](../LAYA_DECISION_POC_2026-12-06.md).
Contract/gates: [../../docs/DECISION_POC.md](../../docs/DECISION_POC.md).

| File | Nội dung |
|---|---|
| `holdout_final.json` | **Primary holdout** (49 routable, 4 threads, 2s deadline, latency corrected) |
| `holdout_frozen.json` | Holdout lần đầu cùng policy; dùng đối chiếu tính ổn định |
| `dev_frozen.json` | Dev với calibration đóng băng (0 accepted) |
| `calibration_2s.json` | Calibration trước fit, 4 threads |
| `calibration_8threads.json` | Calibration sau fit, 8 threads; in-sample assist 3 accepted |
| `calibration_raw.json` | Calibration với deadline 350ms: toàn bộ timeout/circuit |
| `deadline350.json` | Full calibration ở deadline 350ms; coverage 0 |
| `concurrency_2.json`, `concurrency_4.json` | Bounded queue; coverage giảm |
| `dev_cache_on.json` | Cache on; 0 hit vì query khác nhau |
| `embedding_arm.json` | Arm D logistic trên E5 (train C, test D+H) |
| `benchmark_summary.json` | Tổng hợp máy đọc được + hash evidence |
| `timeout_storm.txt` | 5 request timeout 100ms; CPU sidecar vẫn tăng sau khi client ngắt |
| `deadline_metrics.txt` | 7 call ở 350ms: 1 ok, 5 timeout, circuit mở |
| `circuit_down_drill.txt` | Sidecar down: transport fail → circuit open/fallback |
| `rollback_drill.txt` | `mode=off`, cache key đổi theo calibration_version |
| `runtime_smoke.txt` | Runtime thật: 350ms timeout; 2s shadow/assist activation |
| `resources_8threads.txt` | `free`, `/api/tags`, `/api/ps`, RSS/CPU/threads |
| `split_check.txt` | 0 family leakage; split C/D/H 71/49/53 |
| `REVIEW_QUEUE.csv` | 173 case chờ human review (provenance/status) |
| `SHA256SUMS` | SHA256 của dataset, calibration, report, evidence |

Không có raw query trong metric/Prometheus; `REVIEW_QUEUE.csv` chứa query do người viết
(AI) soạn cho mục đích review, không phải dữ liệu người học thật.
