# 20-finding audit remediation — 05/12/2026

Source of truth: the latest audit list supplied with this remediation request. The original
report file was not present in the checkout, so each finding below was re-verified against
current source and given a regression test; no unrelated audit was substituted.

Environment: Ubuntu 26.04, `.venv`, Ollama 0.40.21 local `qwen2.5:0.5b` (CPU-only),
`ITLR_LLM_LOCAL_ONLY=1`; no DeepSeek/OpenAI/cloud call, no paid token, no commit/push.

| # | Finding | Root cause | Fix / files | Regression & evidence | Status |
|---|---|---|---|---|---|
| 1 | SSE session revocation | Live SSE sockets were kept after `token_version` bump; JWT revocation did not terminate an already-open stream. | `web/src/services/realtime.ts` `revokeUser()` closes all streams for a user; called after logout-all, password reset, password change (`auth.routes.ts`). | `session-revocation.test.ts`, `realtime.test.ts`; **runtime**: open SSE → POST `/account/logout-all` → stream closed (`/tmp/opencode/sse_revoke_test.py`, PASS). | **FIXED** |
| 2 | CSV race condition | Only an in-process promise queue protected `readLastId()+append`; Python full-file writers and Node appenders used different locking. | Shared protocol: `itlr/catalog_lock.py` and `web/src/services/dataset.ts` both use `<csv>.lock`; Python `export_web_catalog`, `datalake_sync`, `generate_items` now lock read/merge/write. | Vitest multi-instance test; Python cross-process test; **cross-language runtime**: Python held lock 1.5 s, Node append waited **1.345 s**, ID 1; 6 concurrent Node processes allocated IDs **[1..6]**, 6 rows (`csv_cross_process.py`, `csv_node_stress.py`). | **FIXED** |
| 3 | Ingestion missing/restored | Snapshot import opened `sqlite3.connect` per row with `with` (commits but never closes), leaking FDs on every restore/retry; reconcile invariants themselves were correct. | `scripts/import_curated_snapshot.py` + `export_curated_snapshot.py`: `_sqlite_connection()` commits and closes in `finally`. | `test_datalake_sync.py`: FD count bounded after two 261-row imports; missing/restored tests still pass. | **FIXED** |
| 3b | Refresh invalidation (new regression) | `refresh_pipeline.py` activated a new `CURRENT.json` but never invalidated the running API engine; cron could serve the old index indefinitely. | `scripts/refresh_pipeline.py`: after successful build, POST `/admin/reload` with `X-Admin-Token` when `ITLR_API_URL`/`ITLR_ADMIN_TOKEN` set; failure marks refresh rc=1. | `tests/test_refresh_invalidation.py` real HTTP server checks path/token/payload; no-config path logs skip. | **FIXED** |
| 4 | Citation evaluator | `citation_stats` counted fabricated IDs, but `hallucination` only checked catalog existence, not **context membership**; a real catalog ID outside supplied context was scored as non-hallucination. | `eval/eval_generation.py`: new `citation_hallucination()` requires valid **and** in-context; report wording updated. | `test_eval_generation.py::test_citation_hallucination_includes_context_mismatch`. Runtime `run_case` evidence below. | **FIXED** |
| 5 | SQL DataLake | Comment search and chatbot built SQL by string interpolation; LLM SQL ran with write authority. | `DataLake/app/pages/1_...Show_comments.py` parameterized; `3_...Chatbot.py` `_safe_readonly_sql` (SELECT/WITH only, no comments/semicolon, LIMIT 200), read-only role env. | `tests/test_datalake_security.py` source scan; no `execute(f"...")` remains. | **PARTIAL** (source-level; full Streamlit boot not run) |
| 6 | Learning progress | `/api/learning/progress` trusted client `status/progress`; a user could self-report 100% for a course with lessons. | `web/src/routes/learning.routes.ts`: if approved lessons exist, recompute from `lesson_progress`; client values only for lesson-less resources. | `learning.routes.test.ts`: forged completed/100 ignored, returns computed 33%. | **PARTIAL** (route test with mocked DB; no real PostgreSQL lesson flow) |
| 7 | Follow-up retrieval | V3 `RetrievalService` path did not call `enrich_query_with_history`; follow-ups dropped prior turn. Legacy path did. | `itlr/chatbot/chatbot.py::_semantic_retrieve`: enrich query and discard stale pre-enrichment vector when history exists. | `test_chatbot_retrieval_fixes.py`; **runtime API**: “nó dùng để làm gì?” with Docker history returned 5 Docker sources. | **FIXED** |
| 8 | Provider routing | Cloud keys took priority even with `USE_OLLAMA=1`; no hard local-only switch. | `itlr/chatbot/llm_client.py`: `local_only()` honors `ITLR_LLM_LOCAL_ONLY`/`USE_OLLAMA=1` before keys; `provider_status` returns ollama/none. Server label/prewarm updated. | `test_llm_client.py` fake keys + local-only; `test_api_hardening.py` provider label. | **FIXED** |
| 9 | Hard deadline | Per-operation SDK timeout did not cover retries/stream iteration. | `llm_client.py`: monotonic deadline across attempts, TLS/stream checks, bounded sleeps. | Existing `test_llm_client.py`/`test_llm_async.py`; 665 Python PASS. | **PARTIAL** (unit deadline tests; no slow-provider runtime) |
| 10 | Streaming completion | Web persistence must require `final` + `done` + clean EOF; error/missing frames must not save. | `web/src/services/chat-stream.ts` already enforces sequence; handler saves only after generator completes. Re-verified. | `chat-stream.test.ts` (missing done, duplicate final, event after done) + `chat.routes.test.ts`. | **VERIFIED** |
| 11 | DM pagination | Initial history was bounded but API only supported forward `after`; no older-page cursor. | `social.routes.ts`: `before=<id>` returns previous 200 in ascending order; `has_older`; initial `has_more` preserved. | **Runtime**: 205 messages → older page 200, `has_older=true`, newer page 200, `has_more=true`, ascending IDs (`/tmp/opencode/dm_runtime_test.py`). | **FIXED** |
| 12 | DM read receipt | Mark-read updates only recipient’s messages and emits `dm_read`; friendship is checked. | Existing route + page, re-verified. | **Runtime**: POST `/api/messages/<id>/read` returned `count=205` for the seeded unread thread. | **FIXED** |
| 13 | Groundedness evaluator | Source text for n-gram proxy used catalog title/description only, omitting supplied excerpt/full text. | `eval_generation.py`: prefer `source.excerpt`/`full_text`, then metadata. | `test_eval_generation.py` excerpt case returns groundedness **1.0**; real `run_case` Kubernetes case 0.93. | **FIXED** |
| 14 | LTR sampling | Positives beyond `pos_cap` could be sampled as hard negatives and labelled 0. | `eval/build_ltr.py`: `sample_negatives()` excludes **all** relevant IDs before hard/random sampling. | `tests/test_ltr_sampling.py`. | **PARTIAL** (sampling unit test; LTR training not run) |
| 15 | Metadata ingestion | Source/row metadata completeness not independently reproduced from the latest report. | No change; existing snapshot validator checks required fields/license/hash/origin. | `test_curated_collection.py`, `test_import_curated_snapshot` paths. | **OPEN** (no reproducible defect found) |
| 16 | CDC idempotency | `foreachBatch` append could duplicate a retried batch; deletes were skipped. | `DataLake/streaming/cdc_to_tables.py`: stable `_cdc_event_id`, Delta `MERGE` on retry; Python JSON parse preserves event identity. | No Spark runtime available; not executed. | **PARTIAL** |
| 17 | DataLake grain | Silver deduplicated by `(user_id,item_id,event_type)`, collapsing multiple lesson completions. | `silver_itlr.py`: `dropDuplicates()` on full row, preserving event time/lesson grain. | No Spark runtime available. | **PARTIAL** |
| 18 | ML leakage | TF-IDF `fit_transform` ran on all rows before train/test split. | New `DataLake/.../utils/ml_text.py`; `ml.py` splits raw text first, fits train only, transforms test. | `tests/test_datalake_ml.py` proves test-only token is absent from vocabulary and test matrix is empty. | **PARTIAL** (helper test; Spark ML job not run) |
| 19 | Credentials | Hardcoded `minio123` remained in Hive/Spark XML, Trino properties and notebooks. | Replaced with env placeholders/`os.environ`; security scan extended to `.xml`, `.properties`, `.ipynb`. | `tests/test_datalake_security.py` scan passes. | **FIXED** |
| 20 | Dependency vulnerabilities | Old `minimatch`/`cross-spawn` advisories; Python audit. | `web/package.json` overrides + lockfile; Python deps already pinned/clean. | `npm audit` **0**; `uvx pip-audit` **0**; `bandit -ll` **0 High**. | **FIXED** |

## Runtime evidence (this round)

- SSE revocation: `{'logout': 302, 'sse_ready': True, 'closed_after_revoke': True}`.
- Follow-up retrieval through real API/Ollama: 5 sources, all `What is Docker?`, total ~20.4 s.
- Local RAG benchmark: full run cold 20.89 s, warm stream p95 24.87 s, 4×2 concurrency
  p95 46.41–48.78 s, API peak 4.40 GB, Ollama 617 MB. Post-fix quick run: warm stream
  p95 21.39 s, non-stream p95 11.70 s, 2-concurrency p95 20.87 s, API peak 3.34 GB.
- Browser E2E: register → dashboard → search → chat, Chrome/Playwright **PASS**; latest
  `qwen2.5:0.5b` answer was a 144-char `insufficient_evidence` fallback with 10 source links
  (the earlier run produced 3,739 chars). UI path is verified; answer quality is model-limited.
- Citation evaluator runtime: `run_case` one answer with 5/5 valid+in-context citations,
  groundedness 0.93; one answer refused with 0 citations. No fabricated/context-lost citation.
- Full Python suite after these changes: **665 passed**, 0 failed, 0 skipped.
- Web suite: **182 passed / 33 files**; typecheck/lint/build PASS.
- Docker: rebuilt `itlr-api:audit2`, container `USER=itlr`; `/live` 200; `/ready` 503
  fail-closed without artifacts (expected). Image-level smoke PASS.
- No cloud provider request; model was `qwen2.5:0.5b` local CPU. Results are not evidence of larger-model quality.

## Honest residual work

- Findings 11/12/13 need a full >200-message DM runtime and an excerpt-specific evaluator test.
- Findings 16/17 need a Spark/Delta runtime; code is changed but not executed here.
- Finding 15 has no reproducible defect; it remains OPEN rather than falsely closed.
- Crawler IP pinning/egress, pickle signing, DataLake full-stack boot, human faithfulness and
  larger-model cold SLO remain outside this 20-item pass.
