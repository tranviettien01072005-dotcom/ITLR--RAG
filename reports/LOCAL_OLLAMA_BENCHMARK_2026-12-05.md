# Local-only Ollama RAG benchmark — 05/12/2026

## Environment (actual)

- OS: Ubuntu 26.04 LTS, 8 vCPU, 14 GiB RAM, CPU-only (Ollama dropped the Intel iGPU).
- Ollama: v0.40.21 installed user-local at `~/.local/ollama`, serving
  `127.0.0.1:11434`; no sudo, no system service.
- Model: `qwen2.5:0.5b`, Q4_K_M, 397 MB, context 4096.
- Cloud keys: unset for every run. Additionally `ITLR_LLM_LOCAL_ONLY=1` and
  `USE_OLLAMA=1` force `provider_status() == "ollama"` even when fake
  `DEEPSEEK_API_KEY`/`OPENAI_API_KEY` are present (verified by
  `tests/test_llm_client.py`).
- Retrieval: real `intfloat/multilingual-e5-base` + FAISS + BM25/TF-IDF +
  `BAAI/bge-reranker-base`. The checkout had no active index, so a full artifact build
  was required: **5.261 items / 8.316 chunks**, ANN=faiss, probe self-retrieval 30/30.
- **No production quality claim for Qwen 2.5 0.5B.** It is used to exercise the real
  local pipeline; larger models were not tested.

## Result summary

| Gate | Result | Evidence |
|---|---|---|
| Local-only enforcement | **PASS** | No cloud key in process env; `provider_status()=ollama` with fake keys; API logs contain no cloud request. |
| API cold start to `/ready` | **PASS** | **21.33 s** from process start; RSS 2,122 MB. |
| Cold generation (Ollama unloaded) | **PASS (<45 s)** | **20.89 s** total, 5 sources. No text delta (final mode `insufficient_evidence`), so TTFT is N/A. |
| Warm stream total | **PASS (<45 s)** | n=8: p50 **17.88 s**, p95 **24.87 s**, p99 **25.03 s**, success 8/8. |
| Warm stream TTFT | **PASS when text is emitted** | n=5/8: p50 **12.66 s**, p95 **22.65 s**, p99 **24.59 s**. 3/8 emitted no text. |
| Warm non-stream | **PASS (<45 s)** | n=6: p50 **13.24 s**, p95 **15.18 s**, p99 **15.45 s**, success 6/6. |
| Concurrency 4×2 streams | **FAIL SLO p95** | 8/8 succeeded, wall 63.8 s, **0.125 req/s**, total p50 **31.61 s**, p95 **46.41 s**, p99 **46.59 s** (repeat run p95 48.78 s). TTFT p95 43.51 s. |
| RAM | **measured** | API 2.12 GB after ready, 2.78 GB after first chat, **peak 4.40 GB** under concurrency; Ollama runner peak **617 MB**. |
| Citation machine-check | **PARTIAL** | Warmup valid (`cited_ids=[5021]`). 8-query stream set: `llm_extractive` 2, `insufficient_evidence` 5, `template` 1; citation `valid` 2, `missing` 3, `not_applicable` 3. |
| Answer quality | **FAIL / low** | 0.5B often produced `insufficient_evidence` or extractive quote; one answer hallucinated Docker ownership ("Alibaba Cloud"). Not a production model. |
| Web E2E (HTTP) | **PASS** | Register→dashboard→search→CSRF reject→non-stream chat (5 sources, valid citation, 3,815 chars, course link)→SSE final (5 sources)→persisted conversation. |
| Browser E2E (Chrome) | **PASS** | Playwright + system Chrome: register, dashboard, search, chat answer **3,739 chars**, **10 source links**, screenshots `chat.png`/`dashboard.png`. |
| Full Python suite | **PASS** | **665 passed**, 0 failed, 0 skipped; coverage 4,419/6,265 = **70.53%**. |
| Web suite | **PASS** | 182 passed / 33 files; lines 54.11%. |

## Interpretation

- Single-request local RAG generation on this CPU stays below the 45 s SLO, including
  a cold Ollama load.
- Under 4 concurrent streams the p95 crosses 45 s (46.4–48.8 s); the platform has no
  capacity proof for concurrent production traffic at this model/hardware.
- `qwen2.5:0.5b` does not satisfy the citation/faithfulness quality bar: most answers
  were `insufficient_evidence`; the two validated answers were extractive quotes.
  This must not be used to claim quality for larger Qwen/DeepSeek models.
- The benchmark used the real retrieval index and real Ollama inference; no mocked
  inference, no cloud API, no paid tokens.

## Evidence files

- `/tmp/opencode/cold_start_local.json` — API cold start + cold/warm generation.
- `/tmp/opencode/bench_local_rag.json` — 8 warm streams, 6 non-stream, concurrency, RSS.
- `/tmp/opencode/bench_concurrency.json` — repeat concurrency with correct API PID/RSS.
- `/tmp/opencode/e2e_web_local.py` output — HTTP E2E.
- `/tmp/opencode/pw/e2e.mjs`, `chat.png`, `dashboard.png` — browser E2E.
- `/tmp/opencode/api-bench.log`, `/tmp/itlr-web.log`, `/tmp/ollama-serve.log`.

## Post-fix quick re-run (same local-only setup)

After the SSE/CSV/learning/follow-up/LTR/evaluator changes, a shorter real run used
4 warm streams, 2 non-stream and 2 concurrent streams:

| Metric | Result |
|---|---|
| Warm stream total | p50 **11.58 s**, p95 **21.39 s**, p99 **22.57 s**, 4/4 OK |
| Warm stream TTFT | n=3/4, p50 **10.09 s**, p95 **12.76 s** |
| Warm non-stream | p50 **10.63 s**, p95 **11.70 s**, 2/2 OK |
| Concurrency 2 | 2/2 OK, p50 **19.28 s**, p95 **20.87 s** — below 45 s at this low concurrency |
| API RSS | peak **3.34 GB**; Ollama runner **587 MB** |
| Citations | 1 `valid`, 1 `missing`, 1 `not_applicable`; modes `llm_extractive`/`insufficient_evidence`/`template` |

This is a small post-fix sample, not a replacement for the full 4×2 concurrency run, which
still showed p95 46.4–48.8 s. Evidence: `/tmp/opencode/bench_postfix.json`.
