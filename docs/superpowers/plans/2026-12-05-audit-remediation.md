# Audit Remediation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close reproducible audit defects without overwriting existing user changes, and produce honest evidence for every remaining gate.

**Architecture:** Preserve existing Python/Node/DataLake boundaries. First harden shared data integrity and SSRF boundaries, then web behavior, then DataLake/evaluation gaps. Every code change gets a focused regression test and runtime verification where dependencies exist.

**Tech Stack:** Python 3/.venv/pytest, FastAPI/httpx, Node TypeScript/Vitest, PostgreSQL when available, Docker/Ollama local-only, Spark/Delta only when installed.

**Spec:** `reports/AUDIT_20_FINDINGS_2026-12-05.md` and `reports/AUDIT_REMEDIATION_2026-12-05.md`.

## Global Constraints

- Do not overwrite or revert existing working-tree changes.
- Do not commit or push.
- Never call DeepSeek/OpenAI/cloud APIs; use Ollama local-only when inference is required.
- No new framework unless an existing dependency cannot solve the issue.
- Mark a finding FIXED only with a regression plus direct runtime evidence; otherwise PARTIAL/OPEN/NOT TESTED.

## Review Focus

- A lock older than 30 seconds must not be removed while its owner is active: cross-process Python/Node test.
- A hostname that rebinds between validation and connect must never reach a private IP: transport-level SSRF test.
- Older DM pages must expose a stable cursor and preserve ascending order: multi-page route/UI test.
- Optional recommender failure must not hold dashboard rendering for its full timeout: timeout test.
- Partial assembly failure must leave no committed ID mappings: rollback test.

### Task 1: Catalog and CollectStore Integrity

**Files:** `itlr/catalog_lock.py`, `web/src/services/dataset.ts`, catalog writers under `scripts/` and `itlr/data/`, `itlr/collect/store.py`, `itlr/collect/normalize.py`; tests in `tests/test_catalog_lock.py`, `web/src/services/dataset.test.ts`, `tests/test_collect_store_close.py` or a focused new test.

- [ ] Add failing tests for active >30s lock, owner crash recovery, concurrent Python/Node allocation, collision-safe merge, and rollback after assignment failure.
- [ ] Implement an owner-specific lock protocol shared by Python and Node. Never stale-delete a lock solely by age; recover only after proving owner liveness is absent, and preserve all rows during merge.
- [ ] Move CollectStore ID allocation/mutations into one transaction boundary used by normalization; rollback must remove all mappings created by the failed assembly.
- [ ] Run focused tests, then real cross-process Python–Node stress and full Python/Web suites.

### Task 2: Refresh and Snapshot Reconciliation

**Files:** `scripts/refresh_pipeline.py`, snapshot import/export/sync scripts, `tests/test_refresh_invalidation.py`, `tests/test_datalake_sync.py`, `tests/test_export_curated_snapshot.py`.

- [ ] Add failing tests for missing, restored, policy-changed, quality-changed, and export-to-new-directory cases by invoking `main()` directly.
- [ ] Implement the smallest invalidation/rebuild decision that covers each input and keeps imports idempotent and file handles bounded.
- [ ] Verify HTTP reload behavior, no-config behavior, replay, and partial failure without destructive cleanup.

### Task 3: SSRF and HTTP Boundary

**Files:** `itlr/collect/http.py`, HTTP tests.

- [ ] Add a failing test with a hostname resolving public during validation and private at connect time, plus redirect-chain variants.
- [ ] Implement a pinned-IP transport/resolver: validate the chosen address, connect only to that address, preserve the original Host/SNI semantics, and revalidate every redirect.
- [ ] Run HTTP regression tests and a local fake-server runtime test; document unavailable network/egress validation as NOT TESTED.

### Task 4: LLM, Evaluators, and LTR

**Files:** `itlr/chatbot/llm_client.py`, `eval/eval_generation.py`, `eval/build_ltr.py`, evaluator/LTR tests.

- [ ] Add failing tests for hard total deadlines during retries/stream iteration, NaN/Inf metrics, context-mismatched citations, excerpt groundedness, and relevant IDs excluded from negative sampling.
- [ ] Implement bounded numeric validation and deadline enforcement at the provider boundary; retain local-only routing.
- [ ] Run focused evaluator/LTR tests and local Ollama smoke/stream/inference only if Ollama is reachable.

### Task 5: Web Runtime and UX Contracts

**Files:** `web/src/routes/social.routes.ts`, client DM code/tests, `web/src/routes/pages.routes.ts`, learning routes/tests, chat handlers/stream/realtime tests.

- [ ] Add failing tests for cursor continuation over >400 messages, read receipts, dashboard recommender timeout, progress recomputation, contextual follow-up, and SSE close/error lifecycle.
- [ ] Return an explicit `next_before`/oldest cursor and wire the UI to consume it; keep read receipt authorization and ordering intact.
- [ ] Apply a short optional recommender timeout or independent rendering path; preserve persistence only after clean SSE completion.
- [ ] Run typecheck, lint, build, and full Vitest suite; run browser E2E if PostgreSQL/Ollama are available.

### Task 6: DataLake CDC, Grain, Metadata, and Security

**Files:** `DataLake/streaming/cdc_to_tables.py`, `DataLake` migration/jobs/utilities, DataLake tests.

- [ ] Add failing replay/partial-failure/delete/grain tests and migration-idempotency tests.
- [ ] Implement stable event identity with idempotent merge including deletes, preserve lesson-level grain, fit ML vocabulary on train only, and validate metadata/license/hash at ingestion.
- [ ] Run Spark/Delta and PostgreSQL/DataLake integration only if installed; otherwise retain explicit PARTIAL/NOT TESTED status.

### Task 7: QA Matrix and Evidence

**Files:** `reports/AUDIT_REMEDIATION_2026-12-05.md`, optionally a focused evidence script under `scripts/`.

- [ ] Run `.venv/bin/python -m pytest -q`, `cd web && npm test`, typecheck/lint/build, security audits, compile checks, and targeted runtime gates.
- [ ] Run `ollama list`; pull `qwen2.5:0.5b` only if absent; verify no cloud request, then run local-only smoke/stream benchmark.
- [ ] Run PostgreSQL integration, browser E2E, Docker smoke, and Spark/Delta where possible; record blockers rather than fabricating results.
- [ ] Update the matrix with root cause, exact files, FAIL-before/PASS-after evidence, and FIXED/PARTIAL/OPEN/NOT TESTED.

## Execution Order

Tasks 1–3 are release-critical and must complete before claiming catalog/SSRF remediation. Tasks 4–6 can run independently after their tests are scoped. Task 7 is final and must not convert infrastructure blockers into green status.
