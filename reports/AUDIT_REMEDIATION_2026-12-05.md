# Audit remediation — 05/12/2026

## Scope and evidence note

Latest 20-item matrix: [AUDIT_20_FINDINGS_2026-12-05](AUDIT_20_FINDINGS_2026-12-05.md).

The audit session of 05/12/2026 did not leave a report artifact on disk; its final write
failed after the session exhausted its quota. Findings were reconstructed from the 32
sub-agent transcripts (`/tmp/audit_findings/`, read-only working copies) and re-verified
against the current working tree before any edit. Historical findings were not treated as
automatically true: each code item below was reproduced or inspected in current source.

`graphify-out/graph.json` was absent, so Graphify/Understand could not query a project graph; no graph was fabricated. Verification used current source, targeted reproductions and the test suites.

Worktree at start: branch `main`, HEAD `ce53b14`, dirty with user changes (including an
untracked `DataLake/` tree, UI work, new tests and reports). No user change was reverted,
reset, cleaned or overwritten. Nothing was committed or pushed.

Validation labels used below:

- **VERIFIED** — regression test or explicit command reproduced the behavior and passes.
- **PARTIAL** — the exploitable code path is bounded, but a residual condition remains.
- **NOT FIXED** — requires infrastructure, hardware, data or a product decision.
- **NOT TESTED** — no environment/evidence in this session.

## P0 / release blockers

| Finding | Status | Evidence / remaining risk |
|---|---|---|
| DataLake PostgreSQL accepted `trust` from `0.0.0.0/0` | **VERIFIED fixed** | `DataLake/pg_hba.conf` uses `scram-sha-256` for local and `172.28.0.0/16`; Compose pins that subnet and publishes `127.0.0.1:5432`. `tests/test_datalake_security.py`. |
| DataLake default credentials and broad service exposure | **VERIFIED fixed (local stack)** | `env.example` has empty secrets; Compose uses `${VAR:?}`; all host ports bind `127.0.0.1`; `minio123`, `admin/admin`, `root:admin` removed from tracked files. |
| LLM-generated SQL executes with database authority | **PARTIAL** | `_safe_readonly_sql()` allows one `SELECT`/`WITH`, rejects comments/`;`/write keywords, appends `LIMIT 200`; prefer `MYSQL_CHATBOT_USER`. Root fallback still exists for local dev; a DB-level read-only role is the residual control. |
| Cold generation 49.80s vs 45s SLO | **PARTIAL** | Historical large-model failure unchanged. Real local `qwen2.5:0.5b` run: cold **20.89 s**, warm stream p95 **24.87 s**, but 4×2 concurrency p95 **46.41–48.78 s** fails. Not evidence for larger models. |
| Human answer faithfulness unverified | **NOT TESTED** | Remains `null`; the 0.5B machine citation check (`valid` 2/8) is not entailment. Two-reviewer evaluation still required. |

## Local-only enforcement (05/12/2026 follow-up)

- `ITLR_LLM_LOCAL_ONLY=1` (and explicit `USE_OLLAMA=1`) now bypasses DeepSeek/OpenAI
  even when their API keys are present. `provider_status()` returns `ollama` or `none`;
  there is no cloud failover.
- `ITLR_LLM_LOCAL_ONLY=1` is set in `.env.example` and `deploy/api.env.example`.
- Ollama was installed user-local at `~/.local/ollama` (v0.40.21) and
  `qwen2.5:0.5b` was pulled; CPU-only, no cloud API was called.
- Embedding model and retrieval index remain on the configured multilingual-e5 pipeline;
  artifacts are rebuilt only because no active index existed in this checkout.
- Benchmark evidence: [LOCAL_OLLAMA_BENCHMARK_2026-12-05](LOCAL_OLLAMA_BENCHMARK_2026-12-05.md).
  `qwen2.5:0.5b` results validate the local pipeline only; they are not a production
  quality claim for larger models.

## P1

| Finding | Status | Changes / evidence |
|---|---|---|
| Crawler DNS-rebinding/redirect SSRF | **PARTIAL** | Redirects are manual; every hop passes `_validate_public_url`; redirect chain capped. IP pinning and network egress policy remain infrastructure controls. |
| Crawler fully buffers untrusted responses | **VERIFIED fixed** | Streaming read with a hard 16 MiB cap, early `Content-Length` rejection, robots 512 KiB cap. `tests/test_http_layer.py`. |
| Unbounded DM history, export, polling, feed comments, selected chat | **VERIFIED fixed** | `LIMIT 200` page + `has_more`, export cap 10,000 with notice, latest-20 comments per post, latest-200 chat messages. |
| SSE fan-out ignores backpressure and retains dead clients | **VERIFIED fixed** | `write()` drops and ends stalled/ended clients; tested in `web/src/services/realtime.test.ts`. |
| No in-flight cap for expensive chat/search | **VERIFIED fixed** | Non-blocking semaphores (`ITLR_CONCURRENCY_*`), 429 + `Retry-After`, released in `finally`; unit test in `tests/test_api_hardening.py`. |
| LLM has no request-wide deadline | **VERIFIED fixed** | One monotonic deadline covers connect, iteration, retries and sleeps for sync/async paths. |
| Retries hit deterministic provider failures | **VERIFIED fixed** | Only `OSError`/timeouts/429/5xx retry; 401/400 fail on first attempt. `tests/test_llm_client.py`. |
| FastAPI has no aggregate body cap | **VERIFIED fixed** | ASGI byte counter returns 413; models use `extra="forbid"`. Oversized/unknown-field tests pass. |
| PostgreSQL pool can wait indefinitely | **VERIFIED fixed** | `connectionTimeoutMillis`, `idleTimeoutMillis`, `query_timeout`, `statement_timeout`, pool max 10. |
| Filtered legacy ANN returns false negatives | **VERIFIED fixed** | Filtered searches use exact embedding scores instead of ANN top-N. `tests/test_filtered_ann_recall.py` proves the ANN path is bypassed and the valid item is returned. |
| DataLake SQL injection in comment search | **VERIFIED fixed** | All query fragments use `%s` placeholders; result capped at 500. Source regression test. |
| DataLake root containers / Docker socket / privileged access | **VERIFIED fixed (configuration)** | Compose has no `docker.sock`, `privileged`, or `user: root`; Spark/Jupyter/ETL images set non-root users. Not runtime-tested with a full DataLake boot. |
| Production API runs as root with writable host data | **VERIFIED fixed (configuration)** | Dockerfile creates UID 10001 and `USER itlr`; Compose pins `10001:10001`. Host `var/` must be chowned, documented in `deploy/DEPLOY.md`. |
| Mutable production images / rebuildable Compose | **VERIFIED fixed (configuration)** | `build:` removed from `compose.production.yml`; `API_IMAGE`/`WEB_IMAGE` are required. Tags must still be replaced by digests in a release manifest. |
| Optional recommender blocks page rendering 60–120s | **VERIFIED improved** | Search timeout defaults to 15s (validated integer, bounded); dashboard runs personas and enrolled-course query in parallel and does at most one extra round-trip. |
| Global JS bundle + SSE on every page | **PARTIAL** | SSE now opens only on social/dashboard pages. The shared `app.js` bundle remains for progressive enhancement. |
| Asset version busts cache on every restart | **VERIFIED fixed** | `ASSET_VER` is `ASSET_VERSION` or the release version, not `Date.now()`. |
| Pickle deserialization RCE after artifact tampering | **PARTIAL / accepted risk** | Manifest SHA-256 and trusted-builder boundary remain the control. No signing key was introduced; an attacker who can rewrite artifacts and `MANIFEST.json` still wins. |
| DataLake ingestion materializes full source tables | **NOT FIXED** | `SELECT *` + `read_database` + `.to_pandas()` unchanged; needs column projection/incremental Spark reads and a real dataset to verify. |
| Release/rollback not atomic across code, DB, catalog, artifacts | **NOT FIXED** | Operational process gap; needs a release manifest and tested rollback drill. |

## P2 / P3

| Finding | Status | Changes / evidence |
|---|---|---|
| Web timeout env vars accept NaN/negative/unbounded | **VERIFIED fixed** | `timeoutMs()` validates integer range at startup. |
| Engine/model load blocks the SSE event loop | **VERIFIED fixed** | `await asyncio.to_thread(_engine)` on the streaming endpoint. |
| SQLite leaks in `CollectRunner` and normalization | **VERIFIED fixed** | Ownership-aware `close()`/context manager; `closing()` around the normalization store. |
| Duplicate `Cache-Control` overwrote `no-store` | **VERIFIED fixed** | Single correct header for avatars and post images. |
| JPEG decompression bomb | **VERIFIED fixed** | SOF dimensions parsed without decoding; >25 MP rejected. `uploads.test.ts`. |
| CSV formula injection | **VERIFIED fixed** | Leading `= + - @ tab CR` neutralized with an apostrophe. `dataset.test.ts`. |
| CSRF token in avatar URL | **VERIFIED fixed** | Upload sends `X-CSRF-Token` via the existing `cfetch`; URL no longer contains the token. |
| Profile update invalidated sessions | **VERIFIED fixed** | Re-signs with `token_version` preserved. |
| API rate limit shared behind Express proxy | **VERIFIED fixed (configuration)** | Backend trusts `X-Forwarded-For` only from `ITLR_TRUSTED_PROXIES`; web forwards `req.ip`; production sets `172.30.0.0/24`. |
| Direct FastAPI responses lack HSTS | **VERIFIED fixed** | Added for `ITLR_HSTS=1` or HTTPS forwarded proto. |
| Raw exception/secret text in API logs | **VERIFIED fixed** | `_log()` redacts `sk-…` and bearer tokens. |
| `/health` conflates liveness/readiness | **VERIFIED fixed** | `/live` = liveness, `/ready` = artifact readiness, `/health` remains the documented readiness payload; container healthcheck uses `/ready`. |
| Production Compose lacks resource limits | **VERIFIED fixed (configuration)** | API 4 CPU/8 GiB, web 2 CPU/1 GiB; `compose config` validates. |
| Python dependency mismatch / no reproducible install | **PARTIAL** | `pyproject.toml` now includes observability packages; no hash-pinned lockfile was added. |
| `make clean` deleted tracked reports | **VERIFIED fixed** | Only runtime artifacts and `reports/pytest.xml` are removed. |
| Undocumented web env vars | **VERIFIED fixed** | `web/.env.example` documents recommender timeouts, metrics token and reset cooldown. |
| DM polling overlap | **VERIFIED fixed** | In-flight guard prevents queued polls. |
| Media intrinsic dimensions / layout shift | **NOT FIXED** | Presentation-only; requires view templates and real-device CLS measurement. |
| Upload transient heap (memoryStorage before aggregate check) | **PARTIAL** | Dimensions and per-file caps reduce decode risk; aggregate byte budget is still checked after buffering. |
| DataLake CDC drops deletes, single-node Kafka, detached jobs, backups, external alerts | **NOT FIXED** | Infrastructure/operational scope; not verifiable in this environment. |
| Bulk lake export minimization/encryption | **NOT FIXED** | Needs product/data-retention decision. |
| Monitoring privileged mounts / plaintext telemetry | **NOT FIXED / not present in production Compose** | Production stack has no monitoring profile. |

## Verification runs

| Gate | Result | Command / note |
|---|---|---|
| Full Python suite | **PASS** | `pytest tests/ -o addopts='' -q -ra` — **665 passed**, 0 failed, 0 skipped, ~77s; statements **4419/6265 = 70,53%**. |
| Python compile | **PASS** | `python -m compileall -q itlr scripts eval` (+ DataLake pages). |
| Web typecheck | **PASS** | `npm run typecheck`. |
| Web lint | **PASS** | `npm run lint`. |
| Web build | **PASS** | `npm run build`. |
| Web tests | **PASS** | **182 passed / 33 files**; lines **54.11%**, statements 50.28%. |
| npm audit (prod + dev) | **PASS** | 0 vulnerabilities after overriding `minimatch`/`cross-spawn` to patched versions. |
| pip check | **PASS** | `uv pip check --python .venv/bin/python` — all compatible. |
| pip-audit | **PASS** | `uvx pip-audit` — no known vulnerabilities. |
| Bandit | **PASS (0 High)** | `uvx bandit -q -r itlr -ll` — 0 High, 26 Medium, 38 Low; triage remains for Medium/Low. |
| Compose production config | **PASS** | `docker compose config` with temporary placeholder env files; no `build:`; `user: 10001:10001`; limits present. |
| Docker image build | **PASS** | `docker build -t itlr-api:audit .` completed; image export succeeded. Container smoke result below. |
| Docker container smoke | **PASS (image level)** | Container `USER=itlr` (UID 10001); `/live` → 200 `{"status":"ok"}`; `/ready` → 503 because artifacts are not built, which is the documented fail-closed behavior. |
| Browser E2E | **PASS** | Real Chrome via Playwright: register → dashboard → search → chat (3,739 chars, 10 source links). Screenshots in `/tmp/opencode/pw/`. |
| Local Ollama RAG benchmark | **PASS single / FAIL concurrent SLO** | Cold 20.89 s; warm stream p95 24.87 s; 4×2 concurrency p95 46.41–48.78 s. Details: [LOCAL_OLLAMA_BENCHMARK](LOCAL_OLLAMA_BENCHMARK_2026-12-05.md). |
| Human faithfulness | **NOT TESTED** | No independent human reviewers; 0.5B citation machine-check is not faithfulness. |
| DataLake full stack boot | **NOT TESTED** | Stack was not started; configuration-level tests and `compose config` only. |

## Final verdict

**NO-GO for production.** The remediated code paths are covered by regression tests and
the local suites are green, but the release gates that failed before this audit remain
failed: cold generation exceeds the 45s SLO, human faithfulness is unmeasured, the DataLake
stack has not been booted end-to-end, and release/rollback is not atomic across code,
database, catalog and artifacts. The crawler SSRF control is partial (no IP pinning/egress
policy) and pickle trust still depends on the builder boundary.

The repository is suitable for a scoped, single-host staging/demo deployment after the
`var/` ownership step in `deploy/DEPLOY.md`; it is not evidence of production readiness.
