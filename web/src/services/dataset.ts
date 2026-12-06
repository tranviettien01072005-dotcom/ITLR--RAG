import { promises as fsp } from "node:fs";
import { ITEMS_CSV } from "../config/catalog";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { readCatalogColumns } from "./catalog-csv";

export { extractText } from "./dataset-extract";

export function cleanForCsv(text: string, max = 3000): string {
  return (text || "").replace(/\s+/g, " ").trim().slice(0, max);
}

const CSV = ITEMS_CSV;
let catalogWrite = Promise.resolve();

async function withCatalogLock<T>(fn: () => Promise<T>): Promise<T> {
  // The in-process queue is not enough when more than one Node worker appends; the
  // exclusive lock file serializes read-max-id + append across processes.
  const lock = `${CSV}.lock`;
  await fsp.mkdir(path.dirname(lock), { recursive: true });
  for (let attempt = 0; attempt < 200; attempt++) {
    try {
      const handle = await fsp.open(lock, "wx");
      try {
        await handle.writeFile(String(process.pid), "utf8");
        return await fn();
      } finally {
        await handle.close().catch(() => {});
        await fsp.unlink(lock).catch(() => {});
      }
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code !== "EEXIST") throw err;
      try {
        const st = await fsp.stat(lock);
        if (Date.now() - st.mtimeMs > 30_000) {
          const raw = (await fsp.readFile(lock, "utf8")).trim();
          const pid = Number(raw);
          let alive = Number.isInteger(pid) && pid > 0;
          if (alive) {
            try { process.kill(pid, 0); } catch (probe) {
              alive = (probe as NodeJS.ErrnoException).code === "EPERM";
            }
          }
          if (!alive) await fsp.unlink(lock).catch(() => {});
        }
      } catch {}
      await new Promise((resolve) => setTimeout(resolve, 25));
    }
  }
  throw new Error("Catalog CSV lock timeout");
}

function readLastId(): number {
  if (!existsSync(CSV)) return 0;
  // Use the maximum id, not the last line: merged catalogs are not guaranteed sorted,
  // and reusing an existing id would overwrite a real course row on upsert.
  const lines = readFileSync(CSV, "utf8").trimEnd().split(/\r?\n/);
  let max = 0;
  for (let i = 1; i < lines.length; i++) {
    const n = parseInt(lines[i].split(",")[0], 10);
    if (!Number.isNaN(n) && n > max) max = n;
  }
  return max;
}

function csvField(v: unknown): string {
  let s = v == null ? "" : String(v);
  // Neutralize spreadsheet formulas on untrusted user text (OWASP CSV injection).
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
  return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

export interface CatalogRow {
  title: string;
  description: string;
  type?: string;
  level?: string;
  category?: string;
  topics?: string;
  instructor?: string;
  platform?: string;
  link?: string;
}

export async function appendCatalogRow(row: CatalogRow): Promise<number> {
  const write = catalogWrite.then(() => withCatalogLock(async () => {
    const columns = await readCatalogColumns(CSV);
    const id = readLastId() + 1;
    const rec: Record<string, unknown> = {
      item_id: id,
      title: row.title || `Tài liệu ${id}`,
      type: row.type || "Tài liệu",
      level: row.level || "",
      description: cleanForCsv(row.description || row.title || ""),
      category: row.category || "Tài liệu cộng đồng",
      topics: row.topics || "",
      instructor: row.instructor || "",
      platform: row.platform || "Tải lên",
      link: row.link || "",
    };
    const line = columns.map((c) => csvField(rec[c])).join(",") + "\n";
    await fsp.appendFile(CSV, line, "utf8");
    return id;
  }));
  catalogWrite = write.then(() => undefined, () => undefined);
  return write;
}
