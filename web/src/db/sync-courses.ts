import { open } from "node:fs/promises";
import { pipeline } from "node:stream/promises";
import { from as copyFrom } from "pg-copy-streams";
import { pool } from "./pool";
import { ITEMS_CSV } from "../config/catalog";
import { PROVENANCE_COLUMNS, readCatalogColumns } from "../services/catalog-csv";

interface CatalogRelease { version: string; manifestSha256: string }

export async function syncCourses(csv = ITEMS_CSV, release?: CatalogRelease) {
  if (release && (!/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$/.test(release.version) ||
                  !/^[0-9a-f]{64}$/.test(release.manifestSha256))) {
    throw new Error("Invalid catalog release identity");
  }
  const file = await open(csv, "r");
  try {
    await importCourses(file, release);
  } finally { await file.close(); }
}

async function importCourses(file: Awaited<ReturnType<typeof open>>, release?: CatalogRelease) {
  const columns = await readCatalogColumns(file);
  const header = columns.join(",");
  const client = await pool.connect();
  try {
    await client.query("BEGIN");
    await client.query("CREATE TEMP TABLE courses_stage (LIKE courses INCLUDING DEFAULTS) ON COMMIT DROP");
    const preserveEmpty = columns.includes("origin") ? `, FORCE_NOT_NULL (${PROVENANCE_COLUMNS})` : "";
    await pipeline(file.createReadStream({ autoClose: false }), client.query(copyFrom(`COPY courses_stage (${header}) FROM STDIN WITH (FORMAT csv, HEADER true${preserveEmpty})`)));
    // Serialize the identity check and upsert with concurrent publishers.
    await client.query("LOCK TABLE courses IN SHARE ROW EXCLUSIVE MODE");
    const invalid = await client.query(`SELECT item_id FROM courses_stage GROUP BY item_id
      HAVING item_id <= 0 OR count(*)>1 LIMIT 1`);
    if (invalid.rowCount) throw new Error("Catalog IDs must be positive and unique");
    if (!columns.includes("origin")) {
      // Ten-column exports cannot carry provenance. Preserve known external
      // ownership only when the nonempty link identifies the original course.
      await client.query(`UPDATE courses_stage s SET origin=c.origin FROM courses c
        WHERE s.item_id=c.item_id AND s.link=c.link AND s.link<>'' AND c.origin LIKE 'crawl:%'`);
    }
    // Source-owned publications are written by the transactional projector.
    // A stale CSV cannot rename or resurrect one, even with a valid numeric ID.
    const reserved = await client.query(`SELECT s.item_id FROM courses_stage s
      LEFT JOIN catalog_publications p USING (item_id)
      WHERE (p.source_key IS NOT NULL AND (p.payload IS NULL OR s.origin <> p.source_key))
         OR (s.origin ~ '^community:(post|attachment):' AND p.source_key IS NULL)
      LIMIT 1`);
    if (reserved.rowCount) throw new Error("Catalog retired or conflicting identity at item " + reserved.rows[0].item_id);
    await client.query("DELETE FROM courses_stage s USING catalog_publications p WHERE s.item_id=p.item_id AND s.origin=p.source_key");
    const conflict = await client.query(`SELECT s.item_id FROM courses_stage s JOIN courses c USING (item_id)
      WHERE COALESCE(NULLIF(c.origin,''),'legacy:synthetic') <> COALESCE(NULLIF(s.origin,''),'legacy:synthetic')
         OR COALESCE(c.link,'') <> COALESCE(s.link,'')
         OR (coalesce(s.link, '') = '' AND
             array_replace(ARRAY[c.title,c.type,c.level,c.description,c.category,c.topics,c.instructor,c.platform],NULL,'')
             <> array_replace(ARRAY[s.title,s.type,s.level,s.description,s.category,s.topics,s.instructor,s.platform],NULL,''))
      LIMIT 1`);
    if (conflict.rowCount) throw new Error("Catalog identity conflict at item " + conflict.rows[0].item_id);
    const alias = await client.query(`SELECT s.item_id FROM courses_stage s
      JOIN courses c ON c.link=s.link AND c.item_id<>s.item_id
      WHERE s.link<>'' AND (s.origin LIKE 'crawl:%' OR c.origin LIKE 'crawl:%')
      UNION ALL
      SELECT min(item_id) FROM courses_stage WHERE link<>''
      GROUP BY link HAVING count(*)>1 AND bool_or(origin LIKE 'crawl:%') LIMIT 1`);
    if (alias.rowCount) throw new Error("Catalog resource identity has multiple IDs at item " + alias.rows[0].item_id);
    if (!release && (await client.query("SELECT 1 FROM catalog_sync_release WHERE singleton")).rowCount) {
      // Once a release owns the crawl projection, a standalone import may replay it
      // alongside legacy/community data. Only the coordinator can change those rows.
      const changed = columns.filter(c => c !== "item_id")
        .map(c => `coalesce(s.${c},'') <> coalesce(c.${c},'')`).join(" OR ");
      const stale = await client.query(`SELECT s.item_id FROM courses_stage s
        LEFT JOIN courses c ON c.item_id=s.item_id AND c.catalog_active
        WHERE s.origin LIKE 'crawl:%' AND (c.item_id IS NULL OR ${changed}) LIMIT 1`);
      if (stale.rowCount) throw new Error("Crawl catalog changes require a coordinated release at item " + stale.rows[0].item_id);
      await client.query("DELETE FROM courses_stage WHERE origin LIKE 'crawl:%'");
    }
    const updates = columns.filter(c => c !== "item_id").map(c => `${c}=EXCLUDED.${c}`).join(",");
    const result = await client.query(`INSERT INTO courses (${header}) SELECT ${header} FROM courses_stage WHERE true ON CONFLICT (item_id) DO UPDATE SET ${updates}`);
    if (release) {
      if (!columns.includes("origin") || !(await client.query(
        "SELECT 1 FROM courses_stage WHERE origin LIKE 'crawl:%' LIMIT 1")).rowCount) {
        throw new Error("A coordinated release requires a nonempty crawl catalog");
      }
      // Keep retired course IDs and enrollments while serving only this release.
      await client.query(`UPDATE courses c SET catalog_active=EXISTS (
        SELECT 1 FROM courses_stage s WHERE s.item_id=c.item_id)
        WHERE c.origin LIKE 'crawl:%' AND c.catalog_active IS DISTINCT FROM
          EXISTS (SELECT 1 FROM courses_stage s WHERE s.item_id=c.item_id)`);
      await client.query(`INSERT INTO catalog_sync_release(singleton,version,manifest_sha256)
        VALUES (true,$1,$2) ON CONFLICT (singleton) DO UPDATE SET
        version=excluded.version,manifest_sha256=excluded.manifest_sha256`,
      [release.version, release.manifestSha256]);
    }
    await client.query("COMMIT");
    console.log(`[sync] Imported ${result.rowCount} resources; existing enrollments preserved`);
  } catch (error) {
    await client.query("ROLLBACK");
    throw error;
  } finally { client.release(); }
}

if (require.main === module) {
  const version = process.env.ITLR_SYNC_VERSION;
  const manifest = process.env.ITLR_SYNC_MANIFEST_SHA256;
  const release = version || manifest ? { version: version || "", manifestSha256: manifest || "" } : undefined;
  syncCourses(ITEMS_CSV, release).catch(error => { console.error("[sync]", error.message); process.exitCode = 1; }).finally(() => pool.end());
}
