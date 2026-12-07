# Quan sát local: metrics, logs và traces

Runbook cho [compose.monitoring.yml](../compose.monitoring.yml) ghép với
[compose.local.yml](../compose.local.yml). Không tự bật trong cấu hình production.
Bằng chứng lịch sử: [observability 2026-10-31](../reports/final-e2e-evidence/observability-2026-10-31/).
Các lệnh dưới chưa được chạy lại trong lần dọn tài liệu này.

Profile `monitoring` là opt-in: stack thường không khởi động các container này. Metrics runtime
có cardinality thấp (route template, mode, status, provider, artifact version); **không** ghi
query, prompt, user id hay secret vào label/log. Chỉ số offline (Recall@K, faithfulness) vẫn
đo bằng `eval/` — dashboard không tạo hay thay thế các số đó.

### Bật / tắt

```bash
# .env.docker: đặt GRAFANA_ADMIN_PASSWORD (>=12 ký tự).
# Muốn trace: thêm OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318 rồi recreate api.
dc() { docker compose --env-file .env.docker -f compose.local.yml -f compose.monitoring.yml "$@"; }
dc --profile monitoring up -d
```

| Dịch vụ | URL (loopback) | Ghi chú |
|---|---|---|
| Grafana | http://localhost:3001 | admin / `GRAFANA_ADMIN_PASSWORD`; anonymous tắt |
| Prometheus | http://localhost:9090 | scrape 15s, retention 7d / 512MB |
| Loki | http://localhost:3100 | log Docker của stack `itlr-local-*`, retention 168h |
| Tempo | http://localhost:3200 | trace OTLP, retention 24h |
| OTLP HTTP | http://localhost:4318 | collector nhận trace từ API |

Dashboard **ITLR RAG / LLM** (Grafana → folder ITLR): API request rate, latency p95/p99,
retrieval p50/p95, LLM p50/p95/p99 theo mode, TTFT, tokens/s, generation modes, SSE outcomes,
citation status, artifact version, container CPU/RAM, `pg_up`.

Tắt monitoring (giữ volume):

```bash
dc stop prometheus grafana loki promtail tempo otel-collector cadvisor node-exporter postgres-exporter
```

### Xem dashboard lần đầu (Grafana)

1. Mở http://localhost:3001 → đăng nhập `admin` / `GRAFANA_ADMIN_PASSWORD` trong `.env.docker`.
2. Vào **Dashboards → ITLR → ITLR RAG / LLM**. Chọn time range `Last 6 hours`, refresh `30s`.
3. Tạo tải thật: mở http://localhost:3000, tìm kiếm một chủ đề CNTT và gửi 1 câu hỏi chat.
4. Đọc panel:
   - **API request rate / p95-p99** (giây): tăng khi có request; đối chiếu SLO của môi trường đang đo.
   - **Retrieval p50/p95** (giây): E5 + Qdrant + BM25 + RRF; dùng để tách latency truy hồi khỏi generation.
   - **LLM latency theo mode**, **TTFT**: `llm_extractive` là generation có binding;
     `insufficient_evidence` có thể là từ chối hoặc fallback do lỗi, cần đọc `generation_error`.
   - **Tokens/s** (prompt/completion), **Generation modes**, **SSE outcomes** (done/error/aborted).
   - **Citation status**: `valid` là điều kiện accepted; `invalid` cần điều tra nguồn/chunk id.
   - **Artifact version / Items loaded**: đối chiếu `/health`; metric hash dùng prefix,
     fingerprint đầy đủ nằm trong API. Chỉ đổi sau `/admin/reload` thành công.
   - **Container CPU/RAM**, **pg_up**.
5. Trace: **Explore → Tempo → Search** chọn service `itlr-api`; span `http.request` chứa
   `retrieval.search`, `generation.chat` (không có nội dung câu hỏi/prompt).
6. Log: **Explore → Loki** query `{service="api"}` hoặc `{service="web"}`.
7. Alert: Prometheus → **Alerts** (11 rule: API down/5xx/p95, retrieval, lỗi agent, generation error, SSE,
   citation invalid, PostgreSQL down, RAM container, disk thấp).

Số liệu trên dashboard là **runtime**; Recall@K/faithfulness vẫn phải chạy `eval/` và không được
suy ra từ dashboard.

### Metrics phát ra

| Metric | Ý nghĩa |
|---|---|
| `itlr_http_requests_total`, `itlr_http_request_duration_seconds` | request API theo route template/method/status class |
| `itlr_retrieval_duration_seconds` | search (gồm E5 encode + Qdrant + BM25 + RRF) |
| `itlr_llm_request_duration_seconds`, `itlr_llm_ttft_seconds` | generation wall-clock và TTFT (SSE text đầu tiên) |
| `itlr_llm_tokens_total{kind=prompt\|completion}` | token provider báo (không nội dung) |
| `itlr_generation_modes_total`, `itlr_citation_status_total`, `itlr_sse_streams_total` | mode cuối, citation valid/invalid/missing, SSE done/error/aborted |
| `itlr_agent_runs_total{operation,outcome}` | lượt plan/evaluate/coach kết thúc, phân theo kết quả lập kế hoạch, rubric, chế độ coach hoặc lỗi run có cấu trúc |
| `itlr_artifact_info{version,manifest_sha256}`, `itlr_artifact_items` | snapshot artifacts đang phục vụ (chỉ đổi sau reload) |
| `itlr_web_*` | request Web, process/runtime Node, SSE outcome phía Web |

Trace: `http.request` → `retrieval.search` → `generation.chat`; batch pipeline phát
`crawler.run` / `crawler.pipeline` / `index.build` khi chạy với `OTEL_EXPORTER_OTLP_ENDPOINT`.
Ollama không có `/metrics` native: CPU/RAM container do cAdvisor thu; chất lượng/latency LLM đo
ở tầng API.

### Bảo mật và tài nguyên

- Tất cả cổng monitoring bind `127.0.0.1`; Grafana bắt buộc mật khẩu, không cho đăng ký.
- Prometheus scrape API/Web bằng token từ `ITLR_ADMIN_TOKEN`, ghi vào file trong container
  (không nằm trong config/repo); Web dùng cùng token qua `METRICS_TOKEN`.
- Promtail đọc `/var/run/docker.sock:ro`; cAdvisor cần `privileged` — nếu không chấp nhận, bỏ
  hai service này khỏi profile và giữ node-exporter + metrics ứng dụng.
- Footprint lịch sử (2026-10-31), không phải yêu cầu hay số đo hiện tại: **~383 MiB RAM**
  (prometheus 37, grafana 66, loki 56, tempo 58, collector 41, cAdvisor 74, promtail 32, exporter 19)
  và ~15–20% CPU lúc scrape khởi động; ổn định thấp hơn khi rảnh. Retention giới hạn như bảng trên.
- Không log prompt/PII: ứng dụng không log nội dung chat; dashboard chỉ dùng metrics tổng hợp.

### Troubleshooting

| Hiện tượng | Nguyên nhân / cách sửa |
|---|---|
| Prometheus target `itlr-api` DOWN | token khác `ITLR_ADMIN_TOKEN`, hoặc API chưa healthy; `dc logs prometheus api`; kiểm `curl -H "Authorization: Bearer $ITLR_ADMIN_TOKEN" localhost:8000/metrics/prometheus` |
| Web `/metrics` 403 | `METRICS_TOKEN` trong container Web phải bằng token scrape (compose đặt từ `ITLR_ADMIN_TOKEN`); hoặc scrape từ loopback |
| Grafana không có dữ liệu | chờ 15–30s cho scrape đầu; check datasources Prometheus/Loki/Tempo; `dc logs grafana` |
| Không thấy trace | thiếu `OTEL_EXPORTER_OTLP_ENDPOINT` hoặc chưa recreate API; `dc logs otel-collector tempo`; thử tạo 1 request |
| Loki không có log | promtail chỉ ship container tên `itlr-local-*`; kiểm `docker ps`; `dc logs promtail` |
| Cổng monitoring bị chiếm | đổi `PROMETHEUS_PORT`, `GRAFANA_PORT`, `LOKI_PORT`, `TEMPO_PORT` trong `.env.docker` |
| Tốn RAM | giảm retention Prometheus/Loki, tắt cadvisor/promtail nếu không cần, hoặc chạy profile khi debug |
