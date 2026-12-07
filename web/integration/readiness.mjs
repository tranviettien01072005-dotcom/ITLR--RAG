import assert from "node:assert/strict";
const { fetch } = globalThis;
import { createHash } from "node:crypto";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pool } from "../dist/db/pool.js";
import { syncCourses } from "../dist/db/sync-courses.js";
import { recommender } from "../dist/services/recommender.js";
import { BASE_COLUMNS, PROVENANCE_COLUMNS } from "../dist/services/catalog-csv.js";

// Use the actual HTTP route, migrated PostgreSQL view and transactional sync.
// The in-process double represents the last artifact fingerprint served by FastAPI.
export async function checkReadiness(origin) {
  const directory = await mkdtemp(join(tmpdir(), "itlr-readiness-"));
  const file = join(directory, "catalog.csv");
  const row = ["900000", "Tài liệu\n\"SQL\"", "Doc", "", "Fixture", "", "", "", "",
    "https://example.test/900000", "crawl:fixture", "CC0", "vi", "hash", "", ""];
  const header = BASE_COLUMNS + "," + PROVENANCE_COLUMNS;
  const csv = fields => fields.map(cell => '"' + cell.replaceAll('"', '""') + '"').join(",");
  const hash = fields => createHash("sha256").update(JSON.stringify(fields)).digest("hex");
  const priorReady = recommender.ready;
  const artifacts = { version: "old", manifest_sha256: "1".repeat(64), catalog_sha256: hash(row) };
  recommender.ready = async () => ({ status: "ok", engine: "ready", items: 1, artifacts });
  const status = async () => (await fetch(origin + "/ready")).status;
  try {
    await writeFile(file, header + "\n" + csv(row) + "\n");
    await syncCourses(file, { version: "candidate", manifestSha256: "2".repeat(64) });
    assert.equal(await status(), 503, "DB commit precedes next engine reload");
    artifacts.version = "candidate";
    assert.equal(await status(), 503, "same version with wrong manifest");
    artifacts.manifest_sha256 = "2".repeat(64);
    assert.equal(await status(), 200, "engine and served database projection agree");
    await pool.query("DELETE FROM catalog_sync_release WHERE singleton");
    assert.equal(await status(), 503, "matching PostgreSQL rows alone cannot attest a release");
    await syncCourses(file, { version: "candidate", manifestSha256: artifacts.manifest_sha256 });
    await pool.query("UPDATE courses SET title='wrong resource' WHERE item_id=900000");
    assert.equal(await status(), 503, "same count and stale sync marker with different served rows");
    await syncCourses(file, { version: "candidate", manifestSha256: artifacts.manifest_sha256 });
    await pool.query("INSERT INTO catalog_publications(source_key) VALUES ('community:post:900001')");
    assert.equal(await status(), 503, "publication outbox has work");
    await pool.query("UPDATE catalog_publications SET pending=false, item_id=900000 WHERE source_key='community:post:900001'");
    assert.equal(await status(), 503, "ready must use the same visibility filter as course detail");
    await pool.query("DELETE FROM catalog_publications WHERE source_key='community:post:900001'");
    const replacement = [...row];
    replacement[0] = "900001";
    replacement[9] = "https://example.test/900001";
    await writeFile(file, header + "\n" + csv(replacement) + "\n");
    await syncCourses(file, { version: "next", manifestSha256: "3".repeat(64) });
    assert.equal(await status(), 503);
    Object.assign(artifacts, { version: "next", manifest_sha256: "3".repeat(64), catalog_sha256: hash(replacement) });
    assert.equal(await status(), 200);
    assert.equal((await pool.query("SELECT 1 FROM courses WHERE item_id=900000")).rowCount, 1);
    assert.equal((await pool.query("SELECT 1 FROM courses_available WHERE item_id=900000")).rowCount, 0);
  } finally {
    recommender.ready = priorReady;
    await rm(directory, { recursive: true, force: true });
  }
}
