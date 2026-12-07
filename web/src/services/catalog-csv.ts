import type { FileHandle } from "node:fs/promises";

export const BASE_COLUMNS = "item_id,title,type,level,description,category,topics,instructor,platform,link";
export const PROVENANCE_COLUMNS = "origin,crawl_license,crawl_lang,crawl_hash,source_updated_at,source_fetched_at";

/** Whitelist columns before constructing COPY SQL or appending a catalog record. */
export async function readCatalogColumns(file: FileHandle): Promise<string[]> {
  // Read from the same inode that COPY will stream even if a publisher renames
  // the catalog concurrently. Position zero leaves the stream offset unchanged.
  const extended = BASE_COLUMNS + "," + PROVENANCE_COLUMNS;
  const buffer = Buffer.alloc(extended.length + 2);
  const { bytesRead } = await file.read(buffer, 0, buffer.length, 0);
  const header = buffer.toString("utf8", 0, bytesRead).split("\n", 1)[0].replace(/\r$/, "");
  if (header !== BASE_COLUMNS && header !== extended) throw new Error("Unsupported catalog CSV columns");
  return header.split(",");
}

/** Keep raw cells so a projection can retain existing CSV escaping and formulas.
 * Quoted fields may span physical lines. Validate the whole file before replacing it. */
export function catalogRecords(text: string): { columns: string[]; records: Map<number, string[]> } {
  const rows: string[][] = [];
  let row: string[] = [], start = 0, quoted = false;
  for (let i = 0; i <= text.length; i++) {
    const char = text[i];
    if (char === '"') {
      if (quoted && text[i + 1] === '"') i++;
      else quoted = !quoted;
    } else if (!quoted && (char === "," || char === "\n" || i === text.length)) {
      const value = text.slice(start, i);
      row.push(char !== "," ? value.replace(/\r$/, "") : value);
      start = i + 1;
      if (char !== ",") {
        if (row.length > 1 || row[0]) rows.push(row);
        row = [];
      }
    }
  }
  if (quoted) throw new Error("Unclosed quoted catalog field");
  const columns = rows.shift() || [];
  if (![BASE_COLUMNS, BASE_COLUMNS + "," + PROVENANCE_COLUMNS].includes(columns.join(","))) {
    throw new Error("Unsupported catalog CSV columns");
  }
  const records = new Map<number, string[]>();
  for (const cells of rows) {
    const raw = cells[0].replace(/^"([^"]*)"$/, "$1").trim();
    const id = Number(raw);
    if (cells.length !== columns.length || !/^\+?[0-9]+$/.test(raw) ||
        !Number.isInteger(id) || id < 1 || id > 2147483647 || records.has(id)) {
      throw new Error("Invalid or duplicate catalog record");
    }
    records.set(id, cells);
  }
  return { columns, records };
}
