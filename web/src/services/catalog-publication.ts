import { promises as fs } from "node:fs";
import { createHash, randomUUID } from "node:crypto";
import path from "node:path";
import { ITEMS_CSV } from "../config/catalog";
import { query, withTransaction, type QueryFn } from "../db/pool";
import { BASE_COLUMNS, PROVENANCE_COLUMNS, catalogRecords } from "./catalog-csv";
import { withCatalogLock } from "./catalog-lock";
import { cleanForCsv, csvField, spreadsheetSafe, type CatalogRow } from "./dataset";

const columns = (BASE_COLUMNS + "," + PROVENANCE_COLUMNS).split(",");
const originColumn = columns.indexOf("origin");
const linkColumn = columns.indexOf("link");
const sourcePattern = /^community:(attachment|post):[1-9][0-9]*$/;

function cellValue(field = "") {
  return field.startsWith('"') ? field.slice(1, -1).replaceAll('""', '"') : field;
}

async function upgradeLegacyRows(q: QueryFn, records: Map<number, string[]>) {
  const known = await q<{ item_id: number; link: string; provenance: string[] }>(
    `SELECT item_id,link,ARRAY[${PROVENANCE_COLUMNS}] AS provenance FROM courses
     WHERE origin LIKE 'crawl:%' AND item_id=ANY($1::integer[])`, [[...records.keys()]],
  );
  for (const row of known) {
    const cells = records.get(row.item_id)!;
    if (cellValue(cells[linkColumn]) !== row.link || !row.link) {
      throw new Error("Catalog identity conflict at item " + row.item_id);
    }
    // Already stored provenance is CSV-escaped without transforming its value.
    cells.push(...row.provenance.map(value => '"' + value.replaceAll('"', '""') + '"'));
  }
  for (const cells of records.values()) {
    while (cells.length < columns.length) cells.push("");
  }
}

export async function queuePublication(q: QueryFn, key: string, payload: CatalogRow | null) {
  if (!sourcePattern.test(key)) throw new Error("Invalid catalog source");
  await q(
    `INSERT INTO catalog_publications(source_key,payload) VALUES ($1,$2)
     ON CONFLICT(source_key) DO UPDATE SET payload=excluded.payload,pending=true
     WHERE catalog_publications.payload IS DISTINCT FROM excluded.payload`,
    [key, payload],
  );
}

interface Publication { source_key: string; item_id: number | null; payload: CatalogRow | null; pending: boolean }

function recordValues(id: number, key: string, row: CatalogRow): Record<string, string> {
  return {
    item_id: String(id), title: row.title, description: cleanForCsv(row.description || row.title),
    type: row.type || "Tài liệu", level: row.level || "", category: row.category || "Tài liệu cộng đồng",
    topics: row.topics || "", instructor: row.instructor || "", platform: row.platform || "Tải lên",
    link: row.link || "", origin: key,
  };
}

// Atomic renames from another writer or a restored backup require a replay even
// if the outbox is empty. This cache only skips reads of a previously checked file.
let checkedFile: string | undefined;
async function fileRevision(csv: string) {
  const stat = await fs.stat(csv, { bigint: true });
  return [csv, stat.dev, stat.ino, stat.size, stat.ctimeNs].join(":");
}

export async function flushPublications(csv = ITEMS_CSV) {
  const [state] = await query<{ pending: boolean; allocated: boolean }>(`SELECT
    EXISTS (SELECT 1 FROM catalog_publications WHERE pending) AS pending,
    EXISTS (SELECT 1 FROM catalog_publications WHERE item_id IS NOT NULL) AS allocated`);
  if (!state.pending && (!state.allocated || checkedFile === await fileRevision(csv))) return;
  await withCatalogLock(csv, async () => {
    const recheck = checkedFile !== await fileRevision(csv);
    const { columns: currentColumns, records } = catalogRecords(await fs.readFile(csv, "utf8"));
    // Commit the ID reservation and row projection before touching the file.
    // The outbox remains pending across crashes until both sides agree.
    const { data, dirty } = await withTransaction(async q => {
      await q("LOCK TABLE courses IN SHARE ROW EXCLUSIVE MODE");
      const fresh = await q<Publication>("SELECT * FROM catalog_publications WHERE pending AND item_id IS NULL AND payload IS NOT NULL ORDER BY source_key FOR UPDATE");
      for (const row of fresh) {
        let id: number;
        for (;;) {
          [{ id }] = await q<{ id: number }>("SELECT nextval('community_catalog_ids')::integer AS id");
          if (!records.has(id) && !(await q("SELECT 1 FROM courses WHERE item_id=$1", [id])).length) break;
        }
        await q("UPDATE catalog_publications SET item_id=$1 WHERE source_key=$2", [id, row.source_key]);
      }
      // A source committed after reservation is picked up by the next pass.
      const dirty = await q<Publication>(`SELECT * FROM catalog_publications WHERE (pending OR $1)
        AND (item_id IS NOT NULL OR payload IS NULL) ORDER BY source_key FOR UPDATE`, [recheck]);
      if (recheck) {
        const owners = new Map(dirty.map(row => [row.source_key, row.item_id]));
        for (const [id, fields] of records) {
          const source = cellValue(fields[originColumn]);
          if (sourcePattern.test(source) && owners.get(source) !== id) {
            throw new Error("Catalog identity conflict at item " + id);
          }
        }
      }
      let changed = dirty.some(row => row.pending && row.item_id !== null);
      for (const { item_id: id, source_key: key, payload, pending } of dirty) {
        if (id !== null) {
          const existing = records.get(id);
          if (existing && cellValue(existing[originColumn]) !== key) throw new Error("Catalog identity conflict at item " + id);
          if (payload) {
            const values = recordValues(id, key, payload);
            const fields = columns.map(c => values[c] || "");
            const cells = fields.map(csvField);
            if (!existing || cells.some((cell, index) => existing[index] !== cell)) {
              records.set(id, cells);
              changed = true;
            }
            if (!pending) continue;
            const rows = await q(
              `INSERT INTO courses (${columns.join(",")}) VALUES (${columns.map((_, i) => "$" + (i+1)).join(",")})
               ON CONFLICT (item_id) DO UPDATE SET ${columns.slice(1).map(c => c + "=excluded." + c).join(",")}
               WHERE courses.origin=excluded.origin RETURNING item_id`, fields.map(spreadsheetSafe),
            );
            if (!rows.length) throw new Error("Catalog identity conflict at item " + id);
          } else if (records.delete(id)) changed = true;
        }
      }
      if (!changed) return { data: null, dirty };
      // Upgrade legacy headers without relabeling historical resources.
      if (currentColumns.length < columns.length) await upgradeLegacyRows(q, records);
      const data = [columns.join(",")];
      for (const fields of records.values()) {
        data.push(fields.join(","));
      }
      return { data: data.join("\n") + "\n", dirty };
    });
    if (data !== null) await publishCsv(csv, data);
    const pending = dirty.filter(row => row.pending);
    if (pending.length) {
      await withTransaction(async q => {
        for (const { source_key: key, payload } of pending) {
          // A newer source mutation may commit while the file is being written.
          await q(`UPDATE catalog_publications SET pending=false WHERE source_key=$1
            AND pending AND payload IS NOT DISTINCT FROM $2::jsonb`, [key, payload]);
        }
      });
    }
    checkedFile = await fileRevision(csv);
  });
}

async function syncDirectory(directory: string) {
  const handle = await fs.open(directory, "r");
  try { await handle.sync(); } finally { await handle.close(); }
}

async function writeCatalog(pathname: string, data: string, mode: number) {
  const file = await fs.open(pathname, "wx", mode);
  try {
    await file.chmod(mode & 0o777);
    await file.writeFile(data);
    await file.sync();
  } finally { await file.close(); }
}

// Python's exporter exposes catalog.csv and snapshot.jsonl through one "current"
// symlink. Preserve that commit point and both file aliases on a community-only edit.
async function publishCsv(csv: string, data: string) {
  const releases = path.join(path.dirname(csv), "." + path.basename(csv) + ".releases");
  const current = path.join(releases, "current");
  const oldPath = await fs.realpath(csv);
  const mode = (await fs.stat(oldPath)).mode;
  if (!(await fs.lstat(csv)).isSymbolicLink() ||
      path.resolve(path.dirname(csv), await fs.readlink(csv)) !== path.resolve(current, "catalog.csv")) {
    const temp = oldPath + "." + randomUUID() + ".tmp";
    try {
      await writeCatalog(temp, data, mode);
      await fs.rename(temp, oldPath);
      await syncDirectory(path.dirname(oldPath));
    } finally { await fs.rm(temp, {force:true}); }
    return;
  }
  const generation = await fs.mkdtemp(path.join(releases, "g-"));
  // mkdtemp uses 0700. Keep the directory readable by the same serving users.
  const next = path.join(releases, ".next-" + randomUUID());
  try {
    await fs.chmod(generation, (await fs.stat(path.dirname(oldPath))).mode & 0o777);
    const snapshot = path.join(generation, "snapshot.jsonl");
    await fs.copyFile(path.join(path.dirname(oldPath), "snapshot.jsonl"), snapshot);
    const copy = await fs.open(snapshot, "r");
    try { await copy.sync(); } finally { await copy.close(); }
    await writeCatalog(path.join(generation, "catalog.csv"), data, mode);
    await syncDirectory(generation);
    await syncDirectory(releases);
    await fs.symlink(path.basename(generation), next);
    await fs.rename(next, current);
    await syncDirectory(releases);
  } finally {
    await fs.rm(next, { force: true });
    // No other writer can stage a generation while this catalog lock is held.
    // Inspect the pointer itself so a failure after rename retains the commit.
    const active = path.basename(await fs.realpath(current));
    for (const entry of await fs.readdir(releases, { withFileTypes: true })) {
      if (entry.isDirectory() && /^g-(?:[a-zA-Z0-9]{6}|[a-f0-9]{32})$/.test(entry.name) && entry.name !== active) {
        await fs.rm(path.join(releases, entry.name), { recursive: true });
      }
    }
  }
}

export function submissionDigest(content: string, ...files: (Express.Multer.File | undefined)[]): string {
  const hash = createHash("sha256").update(JSON.stringify(content));
  for (const file of files) {
    if (!file) { hash.update("null"); continue; }
    hash.update(JSON.stringify([file.originalname, file.mimetype, file.buffer.length])).update(file.buffer);
  }
  return hash.digest("hex");
}

type SubmissionResult<T> = { conflict: true } | { conflict: false; created: boolean; result: T };

export async function pruneSubmissionRequests() {
  // Keep at least 24 hours of retry history. A bounded batch keeps routine
  // maintenance short and lets an in-flight submission finish independently.
  const expired = await query(`WITH due AS (
    SELECT scope, request_key FROM catalog_submission_requests
    WHERE created_at < now() - interval '24 hours'
    ORDER BY created_at LIMIT 1000 FOR UPDATE SKIP LOCKED
  ) DELETE FROM catalog_submission_requests r USING due
    WHERE r.scope=due.scope AND r.request_key=due.request_key RETURNING 1`);
  return expired.length;
}

export function submitOnce<T>(scope: string, key: string | undefined, digest: string, create: (q: QueryFn) => Promise<T>): Promise<SubmissionResult<T>> {
  return withTransaction(async q => {
    if (key === undefined) return { conflict: false, created: true, result: await create(q) };
    if (typeof key !== "string" || !/^[A-Za-z0-9._-]{1,128}$/.test(key)) return { conflict: true };
    for (;;) {
      const claim = await q(
        "INSERT INTO catalog_submission_requests(scope,request_key,digest) VALUES($1,$2,$3) ON CONFLICT DO NOTHING RETURNING scope",
        [scope, key, digest],
      );
      if (claim.length) break;
      const [saved] = await q<{digest:string; result:T}>("SELECT digest,result FROM catalog_submission_requests WHERE scope=$1 AND request_key=$2", [scope,key]);
      if (saved) return saved.digest === digest ? { conflict: false, created: false, result: saved.result } : { conflict: true };
      // Retention can remove an expired conflict before this statement's snapshot.
    }
    const result = await create(q);
    await q("UPDATE catalog_submission_requests SET result=$3 WHERE scope=$1 AND request_key=$2", [scope,key,JSON.stringify(result)]);
    return { conflict: false, created: true, result };
  });
}
