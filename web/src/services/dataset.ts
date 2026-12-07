export { extractText } from "./dataset-extract";

export function cleanForCsv(text: string, max = 3000): string {
  return (text || "").replace(/\s+/g, " ").trim().slice(0, max);
}

export function spreadsheetSafe(s: string): string {
  // Neutralize spreadsheet formulas on untrusted user text (OWASP CSV injection).
  return /^[=+\-@\t\r]/.test(s) ? "'" + s : s;
}

export function csvField(v: unknown): string {
  const s = spreadsheetSafe(v == null ? "" : String(v));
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
