# Acceptance tracking — 2026-12-07

Working record, not release certification. Preserve user scope G01–G15. All results
are scoped to the recorded run; concurrent edits require final regression/review.

Gate evidence from the isolated working-tree candidate is recorded under
`/var/tmp/itlr-ready.zW5fZX/`. The original bootstrap, CPU generation and human
evaluation evidence retains its original date and scope.

| Gate | Status | Evidence and outstanding work |
|---|---|---|
| G01 | PASS scoped, full CLI | RC3 and RC6 full builders exited 0 and returned inactive receipts at the default image UID. RC6 built 283 items and 3,944 chunks at 768 dimensions in 2,974.4 s. Each manifest payload hash was verified. Nine of the ten RC6 pickles match RC3, including every dense payload. The differing BM25 pickle matches both independent post-fix lexical builds. Version IDs, build paths and manifest hashes are release-specific. |
| G02 | PASS scoped | RC6 Python 1,048 passed in 267.39 s. Web 330/44 files twice, DataLake 31 tests, PG integration, Ruff, TypeScript, ESLint and builds passed. DataLake emits two Dagster deprecation warnings. |
| G03 | PARTIAL | API/Web/release image builds, Torch wheel hash, pinned Actions, npm/pip audit and signed Debian snapshot verified. OSV matches 81 API and 105 Web source-package advisories. Inspection of the runtime images found the specific executable named in 6 API and 7 Web advisories absent. The other 75 and 98 matches still need applicability review. Hosted CI remains open. |
| G04 | PASS scoped | Chromium passed the original Python search assertion, six diagnostic questions, ownership, uploads, SSE completion, persisted chat/progress and logout on the official RC6 CLI artifact behind Caddy and PostgreSQL. HTTP search matched the earlier full benchmark on 108/108 ranked lists. A separate TLS client verified CA, hostname and session cookie flags. |
| G05 | PARTIAL | Named audit defects have regression evidence. Source diff predates remediation and includes concurrent work. |
| G06 | PARTIAL | No page errors across the measured browser runs. Target environment still requires acceptance. |
| G07 | OPEN | On 108 frozen cases, full hybrid release Recall@5 fell from 0.9286 to 0.8571. Full confirmation 0.6875 vs lexical 0.8750. On the fixed full chunk index the catalog description raised dev recall from 0.8333 to 0.9167 and preserved 5/6 negative refusals. See the [paired results](rag/RESULTS.md). |
| G08 | HOLD | After trust-store initialization was moved before inference, authorized Jev shadow returned a label in 264 ms at 350 ms and in 361 ms at a diagnostic 2 s. Policy has no approved thresholds. |
| G09 | PASS scoped | Plan, evaluate and coach HTTP races each gave one 200 and one 409; replay preserved output. Three runs, one submission and one message pair in PG. Deploy journey passed twice. |
| G10 | PARTIAL | DeepSeek SSE returned a valid verbatim citation to the judged item on one public dev case, 2.174 s on the legacy index and 3.157 s on the full candidate. Offline chat passed 11/11. Human faithfulness and citation support remain null. |
| G11 | PASS scoped | Rolling back the official RC6 CLI release restored the legacy pointer and PostgreSQL publication marker to `20261206-193108-ca3e77c5c511` with 283 visible courses. Web returned 503 while the engine was stale. After API restart Chromium and TLS checks passed. Row fingerprints for all 11 enrollments, 11 conversations and 22 messages present before publication matched after both publication and rollback. |
| G12 | FAIL on measured CPU | Historical local generation 63.071/82.562 s against 45 s. With generation off, RC6 cold process reached ready at 67.2 s with a cached model and first search at 347.9 ms. At concurrency 1/2/4 warm search p95 was 325.4/506.0/816.3 ms (12 each). |
| G13 | PASS scoped | Restore into fresh PG, 4-table Parquet projection and backup hash verified. An 8-item archive recovered into empty Qdrant. The official RC6 archive recovered to a separate Qdrant instance, added one collection with 3,944 points and passed the engine probe. Qdrant pause/resume made API ready/search return 503/200. With PostgreSQL paused, HTTPS Web readiness returned 503 after 30.0 s and 200 in 0.03 s after resume. Production RTO/RPO still open. |
| G14 | PARTIAL | Updated operating docs, changelog, decision-provider history and project memory. Local link checks and scoped graph updated. |
| G15 | PARTIAL | RC6 local soak completed 602.0 s at concurrency two, paced every three seconds, generation off. 290 searches and 58 completed SSE streams, p95 559.9/589.4 ms. Cgroup memory first/peak sample/last 1,147/1,147/1,062 MiB. Target staging, long-window capacity and human approval remain open. |

## Verified issue backlog

| ID | Severity | Root cause | Dependency / acceptance | State |
|---|---|---|---|---|
| B01 | P2 | offline import discarded source display/category metadata | source config; metadata and stable-ID regressions | fixed, bootstrap evidence |
| B02 | P1 | engine probe hardcoded Kubernetes outside candidate corpus | candidate load; retrieve own stable ID without changing threshold | fixed, independent review |
| B03 | P2 | refresh fingerprint omitted source category override | SQLite source metadata; category triggers rebuild, crawl limit does not | fixed, RED→GREEN, 39 focused PASS |
| B04 | P2 | accented VI function words match BM25 documents | query tokenizer; content terms and legacy pickle preserved | fixed, RED→GREEN, scoped A/B no aggregate regression |
| B05 | P2 | hybrid cosine eligibility rejects relevant VI source before fusion | independently evaluated candidate strategy, retained no-answer quality | open; no accepted fix yet |

Independent review of B01–B04: no blocking finding, 65 focused tests PASS; this does
not substitute for review of the entire pre-existing working-tree diff. Historical
findings outside this table remain in their reports until individually reconciled.

The production API's UID 10001 could write installed Python code before the Compose
change. The rendered-config regression went red then green. With a read-only root
filesystem the running API could write its temp file and runtime volume. Chromium
and TLS checks passed on the restored legacy catalog.

**LOCAL GO** for development and isolated testing. **STAGING HOLD** pending retrieval
acceptance and a run on the target infrastructure. **PRODUCTION NO-GO** pending G03,
G07, human citation/faithfulness review, target latency/capacity and recovery objectives.
